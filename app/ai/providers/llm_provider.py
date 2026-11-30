import base64
import json
import logging
import re
import requests
from flask import current_app
from app.models import AppSetting

logger = logging.getLogger(__name__)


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

    def analyze_image(self, image_bytes: bytes, mime_type: str, prompt: str) -> dict | list:
        """Analyze an image with a vision-capable model and return parsed JSON."""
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

    def analyze_image(self, image_bytes: bytes, mime_type: str, prompt: str) -> dict | list:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                    ],
                }
            ],
        }
        resp = requests.post(url, headers=self._headers(), json=payload, timeout=self.timeout)
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return parse_json_payload(text)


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


class CloudflareWorkersAIProvider(BaseLLMProvider):
    name = "cloudflare"

    def __init__(
        self,
        account_id: str,
        api_token: str,
        model: str = "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        vision_model: str = "@cf/meta/llama-3.2-11b-vision-instruct",
        timeout: int = 45,
    ):
        self.account_id = account_id.strip()
        self.api_token = api_token.strip()
        self.model = model or "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
        self.vision_model = vision_model or "@cf/meta/llama-3.2-11b-vision-instruct"
        self.timeout = timeout

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }

    def _run_url(self, model_id: str) -> str:
        return f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/run/{model_id}"

    @staticmethod
    def _extract_response_text(data: dict) -> str:
        if not isinstance(data, dict):
            raise RuntimeError("Respons Cloudflare Workers AI tidak valid.")
        if data.get("success") is False:
            errors = data.get("errors") or []
            raise RuntimeError(f"Cloudflare Workers AI error: {errors}")
        result = data.get("result")
        if isinstance(result, dict):
            if "response" in result and result["response"] is not None:
                val = result["response"]
                return json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
            choices = result.get("choices") or []
            if choices:
                return str((choices[0].get("message") or {}).get("content") or "")
        if isinstance(result, str):
            return result
        raise RuntimeError("Respons Cloudflare Workers AI tidak memiliki konten teks.")

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        payload = {
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.45,
            "max_tokens": 2500,
        }
        resp = requests.post(
            self._run_url(self.model),
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        text = self._extract_response_text(resp.json())
        return parse_json_payload(text)

    def chat_with_tools(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload: dict = {
            "messages": messages,
            "temperature": 0.4,
            "max_tokens": 1600,
        }
        if tools:
            payload["tools"] = tools

        resp = requests.post(
            self._run_url(self.model),
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        if resp.status_code == 400 and tools:
            payload.pop("tools", None)
            resp = requests.post(
                self._run_url(self.model),
                headers=self._headers(),
                json=payload,
                timeout=self.timeout,
            )
        resp.raise_for_status()
        data = resp.json()
        result = data.get("result") if isinstance(data, dict) else {}
        parsed_calls = []
        if isinstance(result, dict):
            for tc in result.get("tool_calls") or []:
                fn = tc.get("function") or tc
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except (ValueError, TypeError):
                    args = {}
                parsed_calls.append(
                    {
                        "id": tc.get("id") or f"cf_call_{len(parsed_calls) + 1}",
                        "name": fn.get("name", ""),
                        "arguments": args,
                    }
                )
        text = self._extract_response_text(data) if not parsed_calls else str((result or {}).get("response") or "")
        return {"content": text, "tool_calls": parsed_calls}

    def analyze_image(self, image_bytes: bytes, mime_type: str, prompt: str) -> dict | list:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
                    ],
                }
            ],
            "temperature": 0.2,
            "max_tokens": 1200,
        }
        resp = requests.post(
            self._run_url(self.vision_model),
            headers=self._headers(),
            json=payload,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        text = self._extract_response_text(resp.json())
        return parse_json_payload(text)


class DualLLMProvider(BaseLLMProvider):
    """Structured dual-provider orchestrator: tries primary once, falls back to secondary once on error."""

    def __init__(self, providers: list[tuple[BaseLLMProvider, str, str]]):
        self.providers = providers
        self.name = providers[0][1] if providers else "fallback"
        self.model = providers[0][2] if providers else "database-fallback"
        self.last_provider_used = self.name
        self.last_model_used = self.model
        self.used_fallback = False
        self.last_error: str | None = None

    def _run_with_fallback(self, method_name: str, *args, **kwargs):
        last_exc = None
        for idx, (prov, pname, mname) in enumerate(self.providers):
            try:
                fn = getattr(prov, method_name)
                result = fn(*args, **kwargs)
                self.last_provider_used = pname
                self.last_model_used = mname
                self.used_fallback = idx > 0
                return result
            except Exception as exc:
                last_exc = exc
                self.last_error = str(exc)
                logger.warning(
                    "AI provider %s (%s) failed on %s: %s",
                    pname,
                    mname,
                    method_name,
                    exc,
                )
        raise last_exc or RuntimeError("Semua provider AI gagal.")

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        return self._run_with_fallback("complete_json", system_prompt, user_prompt)

    def chat_with_tools(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        return self._run_with_fallback("chat_with_tools", messages, tools=tools)

    def analyze_image(self, image_bytes: bytes, mime_type: str, prompt: str) -> dict | list:
        return self._run_with_fallback("analyze_image", image_bytes, mime_type, prompt)


def _build_cloudflare_provider(timeout: int) -> tuple[CloudflareWorkersAIProvider, str, str] | None:
    account_id = current_app.config.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    api_token = current_app.config.get("CLOUDFLARE_API_TOKEN", "").strip()
    if not account_id or not api_token:
        return None
    model = current_app.config.get("CLOUDFLARE_AI_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast").strip()
    vision_model = current_app.config.get("CLOUDFLARE_VISION_MODEL", "@cf/meta/llama-3.2-11b-vision-instruct").strip()
    return (
        CloudflareWorkersAIProvider(
            account_id=account_id,
            api_token=api_token,
            model=model,
            vision_model=vision_model,
            timeout=timeout,
        ),
        "cloudflare",
        model,
    )


def _build_openrouter_provider(timeout: int, model_override: str | None = None) -> tuple[OpenAICompatibleLLMProvider, str, str] | None:
    api_key = (
        current_app.config.get("OPENROUTER_API_KEY", "").strip()
        or current_app.config.get("AI_API_KEY", "").strip()
    )
    if not api_key:
        return None
    model = (model_override or current_app.config.get("OPENROUTER_MODEL", "openrouter/free")).strip()
    base_url = current_app.config.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()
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


def get_llm_provider() -> tuple[BaseLLMProvider | None, str, str]:
    provider = current_app.config.get("AI_PROVIDER", "cloudflare").strip().lower()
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

    if provider == "fallback":
        return None, "fallback", "database-fallback"

    if provider == "gemini" and api_key:
        return GeminiLLMProvider(api_key=api_key, model=model, timeout=timeout), "gemini", model
    if provider in ("openai", "openai_compatible") and api_key:
        return (
            OpenAICompatibleLLMProvider(api_key=api_key, model=model, base_url=base_url, timeout=timeout),
            provider,
            model,
        )

    # Dual AI chain: Cloudflare Workers AI (primary) -> OpenRouter (secondary)
    chain: list[tuple[BaseLLMProvider, str, str]] = []
    cf = _build_cloudflare_provider(timeout)
    or_prov = _build_openrouter_provider(timeout)

    if provider == "openrouter":
        if or_prov:
            chain.append(or_prov)
        if cf:
            chain.append(cf)
    else:
        if cf:
            chain.append(cf)
        if or_prov:
            chain.append(or_prov)

    if not chain:
        return None, "fallback", "database-fallback"
    if len(chain) == 1:
        return chain[0]
    dual = DualLLMProvider(chain)
    return dual, dual.name, dual.model


def get_vision_provider() -> tuple[BaseLLMProvider | None, str, str]:
    """Return a DualLLMProvider configured specifically for Vision AI tasks."""
    if current_app.config.get("AI_PROVIDER", "").strip().lower() == "fallback":
        return None, "fallback", "disabled"

    timeout = current_app.config.get("AI_TIMEOUT_SECONDS", 45)
    chain: list[tuple[BaseLLMProvider, str, str]] = []

    cf = _build_cloudflare_provider(timeout)
    if cf:
        cf_prov, _, _ = cf
        chain.append((cf_prov, "cloudflare", cf_prov.vision_model))

    or_vision_model = current_app.config.get("OPENROUTER_VISION_MODEL", "openrouter/free").strip()
    or_prov = _build_openrouter_provider(timeout, model_override=or_vision_model)
    if or_prov:
        chain.append(or_prov)

    if not chain:
        return None, "fallback", "disabled"
    if len(chain) == 1:
        return chain[0]
    dual = DualLLMProvider(chain)
    return dual, chain[0][1], chain[0][2]
