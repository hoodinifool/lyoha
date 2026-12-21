"""LLM-провайдер Claude (Anthropic Messages API) для xiaozhi-esp32-server.

Сервер хранит диалог в формате OpenAI (role/content/tool_calls/tool_call_id),
здесь он переводится в формат Messages API, а потоковые события Claude —
обратно в то, что ждёт core/connection.py.
"""

import json
from collections import OrderedDict
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import anthropic

from config.logger import setup_logging

try:  # учёт расходов для «какой у меня баланс» (модуль из server/planner)
    import lyoha_planner_db as usage_db
except Exception:  # pragma: no cover
    usage_db = None
from core.providers.llm.base import LLMProviderBase

TAG = __name__
logger = setup_logging()

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# xiaozhi-server между запросами перерисовывает system prompt и меняет список tools,
# поэтому устаревшие thinking-блоки просим отбрасывать, а не падать с 400.
THINKING_BINDING_BETA = "thinking-binding-controls-2026-08-01"

TZ = ZoneInfo("Europe/Moscow")
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
CACHE = {"type": "ephemeral"}  # кэш промпта, 5 минут, продлевается при каждом попадании


class LLMProvider(LLMProviderBase):
    def __init__(self, config):
        self.model_name = config.get("model_name") or "claude-opus-5-5"
        self.max_tokens = int(config.get("max_tokens") or 8000)
        # Голосу важна скорость отклика: по умолчанию effort=low (у Opus 5.5 дефолт medium).
        self.effort = config.get("effort") or "low"
        self.refusal_text = config.get("refusal_text") or "Не, на эту тему я не буду говорить."
        api_key = config.get("api_key") or None  # None -> берётся из ANTHROPIC_API_KEY
        self.client = anthropic.Anthropic(api_key=api_key, timeout=60.0)
        # Сервер (память) проверяет llm.api_key строкой; сам ключ берётся из окружения.
        self.api_key = "env:ANTHROPIC_API_KEY"
        # Инструменты сервера, которые не показываем Claude (get_lunar сервер подключает принудительно).
        self.exclude_tools = set(config.get("exclude_tools") or [])
        # Веб-поиск Anthropic (серверный инструмент, выполняется на стороне API).
        self.web_search = None
        if config.get("web_search", True):
            self.web_search = {
                "type": "web_search_20260209",
                "name": "web_search",
                "max_uses": int(config.get("web_search_max_uses") or 3),
                "user_location": {
                    "type": "approximate",
                    "city": config.get("web_search_city") or "Moscow",
                    "country": config.get("web_search_country") or "RU",
                    "timezone": config.get("web_search_timezone") or "Europe/Moscow",
                },
            }
        # Полные блоки ответов Claude, вызвавших инструменты: id tool_use -> content.
        # Нужны, чтобы вернуть thinking-блоки текущего хода без изменений.
        self._assistant_blocks = {}
        # Метки времени реплик: (session, текст, номер повтора) -> «22.11, воскресенье, 01:20».
        # Метка ставится один раз и дальше не меняется, чтобы начало запроса оставалось
        # одинаковым и попадало в кэш.
        self._time_notes = OrderedDict()

    # ---------- конвертация диалога ----------

    def _tools(self, functions):
        if not functions:
            return None
        tools = []
        for f in functions:
            fn = f.get("function", f)
            if fn["name"] in self.exclude_tools or (self.web_search and fn["name"] == "web_search"):
                continue
            tools.append({
                "name": fn["name"],
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            })
        return tools

    @staticmethod
    def _strip_fewshot(dialogue):
        """Убирает учебные примеры, которые сервер подкладывает в начало диалога
        (connection.py: «给我讲个故事吧» → direct_answer, «拜拜» → handle_exit_intent).
        Claude принимал их за настоящий разговор и «вспоминал» обещанную сказку."""
        def is_fewshot_call(m):
            calls = m.get("tool_calls") or []
            return bool(calls) and all(str(tc.get("id", "")).startswith("fewshot_") for tc in calls)

        out = []
        skip_reply = False
        for i, m in enumerate(dialogue):
            role = m.get("role")
            nxt = dialogue[i + 1] if i + 1 < len(dialogue) else {}
            if role == "user" and nxt.get("role") == "assistant" and is_fewshot_call(nxt):
                continue
            if role == "assistant" and is_fewshot_call(m):
                continue
            if role == "tool" and str(m.get("tool_call_id", "")).startswith("fewshot_"):
                skip_reply = True
                continue
            if skip_reply and role == "assistant" and not m.get("tool_calls"):
                skip_reply = False
                continue
            skip_reply = False
            out.append(m)
        return out

    def _time_note(self, session_id, text, nth):
        key = (session_id, text, nth)
        note = self._time_notes.get(key)
        if note is None:
            t = datetime.now(TZ)
            note = f"[служебно: реплика от {t:%d.%m.%Y}, {WEEKDAYS[t.weekday()]}, {t:%H:%M} по Москве]"
            self._time_notes[key] = note
            while len(self._time_notes) > 2000:
                self._time_notes.popitem(last=False)
        return note

    def _convert(self, dialogue, session_id=""):
        dialogue = self._strip_fewshot(dialogue)
        seen = {}
        system_parts = []
        messages = []

        # Индекс последней реплики пользователя: thinking-блоки возвращаем только
        # для ходов после неё (текущий цикл вызова инструментов). Более ранние
        # отбрасываются с начала истории, что API допускает.
        last_user = max(
            (i for i, m in enumerate(dialogue) if m.get("role") == "user"), default=-1
        )

        def append(role, blocks):
            if messages and messages[-1]["role"] == role:
                messages[-1]["content"].extend(blocks)
            else:
                messages.append({"role": role, "content": list(blocks)})

        for i, m in enumerate(dialogue):
            role = m.get("role")
            content = m.get("content")
            if role == "system":
                if content:
                    system_parts.append(content)
            elif role == "user":
                if content:
                    seen[content] = seen.get(content, 0) + 1
                    append("user", [
                        {"type": "text", "text": content},
                        {"type": "text", "text": self._time_note(session_id, content, seen[content])},
                    ])
            elif role == "assistant" and m.get("tool_calls"):
                ids = [tc.get("id") for tc in m["tool_calls"]]
                raw = self._assistant_blocks.get(ids[0]) if ids else None
                if i > last_user and raw is not None:
                    append("assistant", raw)
                    continue
                blocks = []
                for tc in m["tool_calls"]:
                    fn = tc.get("function", {})
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    blocks.append({
                        "type": "tool_use", "id": tc.get("id"),
                        "name": fn.get("name"), "input": args,
                    })
                append("assistant", blocks)
            elif role == "assistant":
                if content:
                    append("assistant", [{"type": "text", "text": content}])
            elif role == "tool":
                append("user", [{
                    "type": "tool_result",
                    "tool_use_id": m.get("tool_call_id"),
                    "content": str(content or ""),
                }])

        # Диалог должен начинаться с пользователя.
        while messages and messages[0]["role"] != "user":
            messages.pop(0)
        return "\n\n".join(system_parts), messages

    # ---------- запрос ----------

    @staticmethod
    def _record_usage(final, searches):
        if usage_db is None:
            return
        try:
            u = final.usage
            usage_db.record_usage(
                final.model, u.input_tokens or 0, u.output_tokens or 0,
                getattr(u, "cache_read_input_tokens", 0) or 0,
                getattr(u, "cache_creation_input_tokens", 0) or 0,
                searches,
            )
        except Exception as e:
            logger.bind(tag=TAG).warning(f"Не удалось записать расход: {e}")

    def _model_note(self):
        name = self.model_name
        pretty = name
        # claude-sonnet-5-5 -> Claude Sonnet 5.5
        parts = name.split("-")
        if len(parts) >= 3 and parts[0] == "claude":
            pretty = "Claude " + parts[1].capitalize() + " " + ".".join(parts[2:])
        return (f"<о_себе>Технически ты работаешь на языковой модели {pretty} от компании Anthropic "
                f"(идентификатор {name}). Если спросят, на какой модели или нейросети ты работаешь, "
                f"так и скажи. Речь распознаёт GigaAM, голос синтезирует Silero, всё это крутится "
                f"на домашнем сервере хозяина.</о_себе>")

    def _stream(self, dialogue, functions, server_tools=False, session_id=""):
        system, messages = self._convert(dialogue, session_id)
        # Кэш: точка 1 — конец system (вместе с ним кэшируются и tools, они идут раньше),
        # точка 2 — последний блок истории (следующий запрос того же разговора начнётся так же).
        if messages and messages[-1]["role"] == "user" and messages[-1]["content"]:
            last = dict(messages[-1]["content"][-1])
            last["cache_control"] = CACHE
            messages[-1] = {"role": "user", "content": messages[-1]["content"][:-1] + [last]}
        params = dict(
            model=self.model_name,
            max_tokens=self.max_tokens,
            messages=messages,
            output_config={"effort": self.effort},
            thinking={"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}},
            betas=[FALLBACK_BETA, THINKING_BINDING_BETA],
            extra_body={"fallbacks": "default"},
        )
        system = (system + "\n\n" if system else "") + self._model_note()
        params["system"] = [{"type": "text", "text": system, "cache_control": CACHE}]
        tools = self._tools(functions) or []
        if server_tools and self.web_search:
            tools.append(self.web_search)
        if tools:
            params["tools"] = tools

        tool_index = -1
        tool_ids = []
        searches = 0
        # pause_turn: серверный инструмент (поиск) прервал ход — продолжаем тем же запросом.
        for _ in range(4):
            final = None
            for item in self._stream_once(params, tool_ids, tool_index):
                if isinstance(item, dict):
                    final, tool_index = item["final"], item["tool_index"]
                else:
                    yield item
            step_searches = getattr(getattr(final.usage, "server_tool_use", None), "web_search_requests", 0) or 0
            searches += step_searches
            self._record_usage(final, step_searches)
            if final.stop_reason != "pause_turn":
                break
            params["messages"] = params["messages"] + [
                {"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in final.content]}
            ]

        if final.stop_reason == "refusal":
            logger.bind(tag=TAG).warning(f"Claude отказался отвечать: {final.stop_details}")
            yield self.refusal_text, None
        if tool_ids:
            raw = [b.model_dump(exclude_none=True) for b in final.content]
            for tid in tool_ids:
                self._assistant_blocks[tid] = raw
        u = final.usage
        logger.bind(tag=TAG).info(
            f"Claude {final.model}: вход {u.input_tokens}, выход {u.output_tokens}, "
            f"кэш: прочитано {getattr(u, 'cache_read_input_tokens', 0) or 0}, "
            f"записано {getattr(u, 'cache_creation_input_tokens', 0) or 0}, "
            f"поисков {searches}, stop={final.stop_reason}"
        )

    def _stream_once(self, params, tool_ids, tool_index):
        """Один потоковый запрос. Отдаёт кортежи (text, tool_calls), в конце — dict с final и tool_index."""
        with self.client.beta.messages.stream(**params) as stream:
            for event in stream:
                if event.type == "content_block_start":
                    block = event.content_block
                    if block.type == "tool_use":
                        tool_index += 1
                        tool_ids.append(block.id)
                        yield None, [SimpleNamespace(
                            index=tool_index, id=block.id,
                            function=SimpleNamespace(name=block.name, arguments=""),
                        )]
                elif event.type == "content_block_delta":
                    if event.delta.type == "text_delta":
                        yield event.delta.text, None
                    elif event.delta.type == "input_json_delta" and tool_index >= 0:
                        yield None, [SimpleNamespace(
                            index=tool_index, id=None,
                            function=SimpleNamespace(name=None, arguments=event.delta.partial_json),
                        )]
            final = stream.get_final_message()
        yield {"final": final, "tool_index": tool_index}

    def response(self, session_id, dialogue, **kwargs):
        for text, _ in self._stream(dialogue, None, session_id=session_id):
            if text:
                yield text

    def response_with_functions(self, session_id, dialogue, functions=None, **kwargs):
        yield from self._stream(dialogue, functions, server_tools=True, session_id=session_id)
