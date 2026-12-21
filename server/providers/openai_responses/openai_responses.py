"""Потоковые ответы OpenAI для голосового сервера xiaozhi."""

from collections import OrderedDict
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from openai import OpenAI
from core.providers.llm.base import LLMProviderBase
import lyoha_planner_db as db

TZ = ZoneInfo("Europe/Moscow")
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


class LLMProvider(LLMProviderBase):
    def __init__(self, config):
        self.model_name = config.get("model_name") or db.DEFAULT_MODEL
        self.client = OpenAI(api_key=config.get("api_key") or None, timeout=60.0)
        self.api_key = self.client.api_key
        self.max_tokens = int(config.get("max_tokens", 8000))
        self.exclude_tools = set(config.get("exclude_tools", []))
        self.web_search = config.get("web_search", True)
        self.search_limit = int(config.get("web_search_max_uses", 3))
        self.city = config.get("web_search_city", "Moscow")
        self._time_notes = OrderedDict()

    @staticmethod
    def _strip_fewshot(dialogue):
        """Убирает учебные примеры, которые сервер подкладывает в начало диалога
        (connection.py: «给我讲个故事吧» → direct_answer, «拜拜» → handle_exit_intent).
        Робот принимал их за настоящий разговор и «вспоминал» обещанную сказку."""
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

    def _input(self, session_id, dialogue):
        items = []
        seen = {}
        for msg in self._strip_fewshot(dialogue):
            role, content = msg["role"], msg.get("content")
            if role == "tool":
                items.append({"type": "function_call_output", "call_id": msg["tool_call_id"],
                              "output": str(content or "")})
                continue
            if content:
                if role == "user":
                    seen[content] = seen.get(content, 0) + 1
                    content += "\n" + self._time_note(session_id, content, seen[content])
                items.append({"role": role, "content": content})
            for call in msg.get("tool_calls") or []:
                fn = call["function"]
                items.append({"type": "function_call", "call_id": call["id"],
                              "name": fn["name"], "arguments": fn.get("arguments") or "{}"})
        return items

    def _stream(self, session_id, dialogue, functions, search, max_tokens):
        tools = []
        for definition in functions or []:
            fn = definition.get("function", definition)
            if fn["name"] not in self.exclude_tools:
                tools.append({"type": "function", **fn, "strict": False})
        params = {}
        if search and self.web_search:
            tools.append({"type": "web_search", "user_location": {
                "type": "approximate", "city": self.city, "country": "RU", "timezone": "Europe/Moscow"}})
            params["max_tool_calls"] = self.search_limit
        with self.client.responses.create(
            model=self.model_name, input=self._input(session_id, dialogue),
            instructions=f"Ты работаешь на модели {self.model_name} от OpenAI. Речь распознаёт GigaAM, голос синтезирует Silero.",
            tools=tools, max_output_tokens=max_tokens or self.max_tokens,
            reasoning={"effort": "none"}, stream=True, store=False, **params,
        ) as stream:
            index = 0
            for event in stream:
                if event.type in ("response.output_text.delta", "response.refusal.delta"):
                    yield event.delta, None
                elif event.type == "response.output_item.done" and event.item.type == "function_call":
                    call = event.item
                    yield None, [SimpleNamespace(index=index, id=call.call_id,
                                  function=SimpleNamespace(name=call.name, arguments=call.arguments))]
                    index += 1
                elif event.type in ("response.completed", "response.incomplete"):
                    db.record_openai_usage(event.response)
                    return
                elif event.type in ("error", "response.failed"):
                    raise RuntimeError("OpenAI не смог завершить ответ")
            raise RuntimeError("Поток OpenAI оборвался")

    def response(self, session_id, dialogue, **kwargs):
        for text, _ in self._stream(session_id, dialogue, None, False, kwargs.get("max_tokens")):
            if text:
                yield text

    def response_with_functions(self, session_id, dialogue, functions=None, **kwargs):
        yield from self._stream(session_id, dialogue, functions, True, kwargs.get("max_tokens"))
