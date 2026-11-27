import json
import re
import requests
from flask import current_app
from app.models import AppSetting


def strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def parse_json_payload(raw_text: str) -> dict | list:
    cleaned = strip_json_fences(raw_text)
    try:
        return json.loads(cleaned)
    except ValueError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


class BaseLLMProvider:
    name = "base"
    model = "base"

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        raise NotImplementedError

    def chat_with_tools(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """Return {'content': str, 'tool_calls': [{'id': str, 'name': str, 'arguments': dict}]}."""
        raise NotImplementedError


class OpenAICompatibleLLMProvider(BaseLLMProvider):
    def __init__(self, api_key: str, model: str, base_url: str = "", timeout: int = 45, is_openrouter: bool = False):
        self.api_key = api_key
        self.is_openrouter = is_openrouter
        self.name = "openrouter" if is_openrouter else "openai"
        self.model = model or ("openrouter/free" if is_openrouter else "gpt-4o-mini")
        default_url = "https://openrouter.ai/api/v1" if is_openrouter else "https://api.openai.com/v1"
        self.base_url = (base_url or default_url).rstrip("/")
        self.timeout = timeout

    def _headers(self) -> dict:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.is_openrouter or "openrouter.ai" in self.base_url:
            headers["HTTP-Referer"] = "http://localhost:5000"
            headers["X-Title"] = "PantryAI Smart Meal Planner"
        return headers

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.55,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = requests.post(url, headers=self._headers(), json=payload, timeout=self.timeout)
        if resp.status_code == 400:
            payload.pop("response_format", None)
            resp = requests.post(url, headers=self._headers(), json=payload, timeout=self.timeout)
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return parse_json_payload(text)

    def chat_with_tools(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.4,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        resp = requests.post(url, headers=self._headers(), json=payload, timeout=self.timeout)
        if resp.status_code == 400 and tools:
            # Fallback if a free router model does not support OpenAI tool-calling parameter
            payload.pop("tools", None)
            payload.pop("tool_choice", None)
            resp = requests.post(url, headers=self._headers(), json=payload, timeout=self.timeout)
        resp.raise_for_status()

        msg = resp.json()["choices"][0]["message"]
        parsed_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (ValueError, TypeError):
                args = {}
            parsed_calls.append(
                {
                    "id": tc.get("id") or f"call_{len(parsed_calls) + 1}",
                    "name": fn.get("name", ""),
                    "arguments": args,
                }
            )
        return {"content": msg.get("content") or "", "tool_calls": parsed_calls}


class GeminiLLMProvider(BaseLLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: int = 45):
        self.api_key = api_key
        self.model = model or "gemini-2.5-flash"
        self.timeout = timeout

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.55, "responseMimeType": "application/json"},
        }
        resp = requests.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return parse_json_payload(text)

    def chat_with_tools(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        system_parts = [m["content"] for m in messages if m.get("role") == "system"]
        user_turns = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": str(m.get("content") or "")}]} for m in messages if m.get("role") != "system"]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": "\n".join(system_parts)}]},
            "contents": user_turns,
            "generationConfig": {"temperature": 0.4},
        }
        resp = requests.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return {"content": text, "tool_calls": []}


def get_llm_provider() -> tuple[BaseLLMProvider | None, str, str]:
    provider = current_app.config.get("AI_PROVIDER", "openrouter")
    model = current_app.config.get("AI_MODEL", "openrouter/free")
    api_key = current_app.config.get("AI_API_KEY", "")
    base_url = current_app.config.get("AI_BASE_URL", "")
    timeout = current_app.config.get("AI_TIMEOUT_SECONDS", 45)

    try:
        db_provider = AppSetting.query.filter_by(key="ai_provider").first()
        db_model = AppSetting.query.filter_by(key="ai_model").first()
        if db_provider and db_provider.value.strip():
            provider = db_provider.value.strip().lower()
        if db_model and db_model.value.strip():
            model = db_model.value.strip()
    except Exception:
        pass

    if not api_key or provider == "fallback":
        return None, "fallback", "database-fallback"
    if provider == "gemini":
        return GeminiLLMProvider(api_key=api_key, model=model, timeout=timeout), "gemini", model
    if provider == "openrouter":
        return (
            OpenAICompatibleLLMProvider(
                api_key=api_key,
                model=model,
                base_url=base_url or "https://openrouter.ai/api/v1",
                timeout=timeout,
                is_openrouter=True,
            ),
            "openrouter",
            model,
        )
    if provider in ("openai", "openai_compatible"):
        return (
            OpenAICompatibleLLMProvider(api_key=api_key, model=model, base_url=base_url, timeout=timeout),
            provider,
            model,
        )
    return None, "fallback", "database-fallback"
