# Лёха: копия mem_local_short из xiaozhi-esp32-server с русским промптом и без учебных примеров.
from ..base import MemoryProviderBase, logger
import time
import json
import os
import yaml
from config.config_loader import get_project_dir
from config.manage_api_client import generate_and_save_chat_summary
import asyncio
from core.utils.util import check_model_key


short_term_memory_prompt = """
Ты ведёшь краткий профиль пользователя голосового помощника Лёхи (настольный робот, Москва).
На входе: свежий разговор, прежний профиль (если есть) и текущее время. Обнови профиль: добавь новое
важное, исправь устаревшее, убери то, что больше не актуально. Пиши только по-русски.

Что сохранять: как зовут пользователя и как к нему обращаться; устойчивые факты о нём (работа, город,
семья, питомцы, здоровье — только если он сам сказал); предпочтения и интересы (что любит смотреть,
слушать, есть, о чём любит спрашивать); близкие люди и кто они ему; важные события с датой;
как ему удобнее общаться (коротко/подробно, юмор и т.п.); его просьбы к поведению Лёхи.

Что НЕ сохранять: дела, встречи и списки (фильмы, покупки) — они хранятся в отдельной базе;
технические настройки и отладку робота (громкость, эхо, прошивка, сбои распознавания);
пересказ того, что отвечал Лёха; разовые вопросы без значения для будущего; догадки — только то,
что пользователь сказал или явно показал. Ничего не выдумывай и не добавляй примеры из этой инструкции.

Держи профиль коротким: не больше 900 символов. Объединяй похожее, старое и мелкое удаляй.

Ответ — только JSON без пояснений, в блоке ```json:
```json
{
  "имя": "",
  "о_пользователе": [],
  "интересы": [],
  "люди": [],
  "события": [{"дата": "ГГГГ-ММ-ДД", "что": ""}],
  "как_общаться": [],
  "просьбы_к_лёхе": []
}
```
"""


def extract_json_data(json_code):
    start = json_code.find("```json")
    # 从start开始找到下一个```结束
    end = json_code.find("```", start + 1)
    # print("start:", start, "end:", end)
    if start == -1 or end == -1:
        try:
            jsonData = json.loads(json_code)
            return json_code
        except Exception as e:
            print("Error:", e)
        return ""
    jsonData = json_code[start + 7 : end]
    return jsonData


TAG = __name__


class MemoryProvider(MemoryProviderBase):
    def __init__(self, config, summary_memory):
        super().__init__(config)
        self.short_memory = ""
        self.save_to_file = True
        self.memory_path = get_project_dir() + "data/.memory.yaml"
        self.load_memory(summary_memory)

    def init_memory(
        self, role_id, llm, summary_memory=None, save_to_file=True, **kwargs
    ):
        super().init_memory(role_id, llm, **kwargs)
        self.save_to_file = save_to_file
        self.load_memory(summary_memory)

    def load_memory(self, summary_memory):
        # api获取到总结记忆后直接返回
        if summary_memory or not self.save_to_file:
            self.short_memory = summary_memory
            return

        all_memory = {}
        if os.path.exists(self.memory_path):
            with open(self.memory_path, "r", encoding="utf-8") as f:
                all_memory = yaml.safe_load(f) or {}
        if self.role_id in all_memory:
            self.short_memory = all_memory[self.role_id]

    def save_memory_to_file(self):
        all_memory = {}
        if os.path.exists(self.memory_path):
            with open(self.memory_path, "r", encoding="utf-8") as f:
                all_memory = yaml.safe_load(f) or {}
        all_memory[self.role_id] = self.short_memory
        with open(self.memory_path, "w", encoding="utf-8") as f:
            yaml.dump(all_memory, f, allow_unicode=True)

    async def save_memory(self, msgs, session_id=None):
        # 打印使用的模型信息
        model_info = getattr(self.llm, "model_name", str(self.llm.__class__.__name__))
        logger.bind(tag=TAG).debug(f"使用记忆保存模型: {model_info}")
        api_key = getattr(self.llm, "api_key", None)
        memory_key_msg = check_model_key("记忆总结专用LLM", api_key)
        if memory_key_msg:
            logger.bind(tag=TAG).error(memory_key_msg)
        if self.llm is None:
            logger.bind(tag=TAG).error("LLM is not set for memory provider")
            return None

        if len(msgs) < 2:
            return None

        msgStr = ""
        for msg in msgs:
            # Лёха: учебные примеры сервера («给我讲个故事吧», «拜拜») помечены is_temporary —
            # это не слова пользователя, в память их не берём.
            if getattr(msg, "is_temporary", False):
                continue
            content = msg.content

            # Extract content from JSON format if present (for ASR with emotion/language tags)
            try:
                if content and content.strip().startswith("{") and content.strip().endswith("}"):
                    data = json.loads(content)
                    if "content" in data:
                        content = data["content"]
            except (json.JSONDecodeError, KeyError, TypeError):
                # If parsing fails, use original content
                pass

            if msg.role == "user" and content:
                msgStr += f"Пользователь: {content}\n"
            elif msg.role == "assistant" and content:
                msgStr += f"Лёха: {content}\n"
        # После локального отклика в истории могут быть только системный
        # промпт и учебные примеры. Обновлять профиль через OpenAI незачем.
        if not msgStr:
            return None
        if self.short_memory and len(self.short_memory) > 0:
            msgStr += "Прежний профиль:\n"
            msgStr += self.short_memory

        # 当前时间
        time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        msgStr += f"\nТекущее время: {time_str}"

        if self.save_to_file:
            try:
                result = self.llm.response_no_stream(
                    short_term_memory_prompt,
                    msgStr,
                    max_tokens=2000,
                    temperature=0.2,
                )
                json_str = extract_json_data(result)
                json.loads(json_str)  # 检查json格式是否正确
                self.short_memory = json_str
                self.save_memory_to_file()
            except Exception as e:
                logger.bind(tag=TAG).error(f"Error in saving memory: {e}")
        else:
            # 当save_to_file为False时，调用Java端的聊天记录总结接口
            summary_id = session_id if session_id else self.role_id
            await generate_and_save_chat_summary(summary_id)
        logger.bind(tag=TAG).info(
            f"Save memory successful - Role: {self.role_id}, Session: {session_id}"
        )

        return self.short_memory

    async def query_memory(self, query: str) -> str:
        return self.short_memory
