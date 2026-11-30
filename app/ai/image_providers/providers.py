import base64
from io import BytesIO
import re
import requests
from PIL import Image
from flask import current_app
from app.models import AppSetting


def _validate_and_normalize_png(raw_bytes: bytes) -> bytes:
    img = Image.open(BytesIO(raw_bytes))
    img.verify()
    img = Image.open(BytesIO(raw_bytes)).convert("RGB")
    img.thumbnail((1024, 1024))
    out = BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _extract_data_uri_bytes(text_or_url: str) -> bytes | None:
    match = re.search(r"data:image/[a-zA-Z0-9+.-]+;base64,([A-Za-z0-9+/=\s]+)", text_or_url or "")
    if match:
        return base64.b64decode(match.group(1))
    return None


class BaseImageProvider:
    name = "base"
    model = "base"

    def generate(self, prompt: str, size: str = "1024x1024", aspect_ratio: str = "4:3", quality: str = "standard") -> bytes:
        raise NotImplementedError


class OpenRouterImageProvider(BaseImageProvider):
    name = "openrouter"

    def __init__(self, api_key: str, model: str, base_url: str = "https://openrouter.ai/api/v1", timeout: int = 60):
        self.api_key = api_key
        self.model = model or "google/gemini-2.5-flash-image"
        self.base_url = (base_url or "https://openrouter.ai/api/v1").rstrip("/")
        self.timeout = timeout

    def generate(self, prompt: str, size: str = "1024x1024", aspect_ratio: str = "4:3", quality: str = "standard") -> bytes:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5000",
            "X-Title": "PantryAI Food Image Generator",
        }
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "modalities": ["image", "text"],
            "image_config": {"aspect_ratio": aspect_ratio or "4:3"},
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        msg = data["choices"][0]["message"]

        # OpenRouter returns images in message.images or message.content parts
        for img_item in msg.get("images") or []:
            url_val = (img_item.get("image_url") or {}).get("url") or img_item.get("url") or ""
            raw = _extract_data_uri_bytes(url_val)
            if raw:
                return _validate_and_normalize_png(raw)
            if url_val.startswith("http"):
                img_resp = requests.get(url_val, timeout=30)
                img_resp.raise_for_status()
                return _validate_and_normalize_png(img_resp.content)

        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                url_val = (part.get("image_url") or {}).get("url") or part.get("text") or ""
                raw = _extract_data_uri_bytes(url_val)
                if raw:
                    return _validate_and_normalize_png(raw)
        elif isinstance(content, str):
            raw = _extract_data_uri_bytes(content)
            if raw:
                return _validate_and_normalize_png(raw)

        raise RuntimeError("Respons OpenRouter tidak menyertakan data gambar.")


class OpenAIImageProvider(BaseImageProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str = "gpt-image-1", base_url: str = "https://api.openai.com/v1", timeout: int = 60):
        self.api_key = api_key
        self.model = model or "gpt-image-1"
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.timeout = timeout

    def generate(self, prompt: str, size: str = "1024x1024", aspect_ratio: str = "4:3", quality: str = "standard") -> bytes:
        url = f"{self.base_url}/images/generations"
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        payload = {"model": self.model, "prompt": prompt, "size": size, "quality": quality, "n": 1}
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        item = resp.json()["data"][0]
        if item.get("b64_json"):
            return _validate_and_normalize_png(base64.b64decode(item["b64_json"]))
        if item.get("url"):
            img_resp = requests.get(item["url"], timeout=30)
            img_resp.raise_for_status()
            return _validate_and_normalize_png(img_resp.content)
        raise RuntimeError("Respons OpenAI Images tidak valid.")


class GeminiImageProvider(BaseImageProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "imagen-3.0-generate-002", timeout: int = 60):
        self.api_key = api_key
        self.model = model or "imagen-3.0-generate-002"
        self.timeout = timeout

    def generate(self, prompt: str, size: str = "1024x1024", aspect_ratio: str = "4:3", quality: str = "standard") -> bytes:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:predict?key={self.api_key}"
        payload = {
            "instances": [{"prompt": prompt}],
            "parameters": {"sampleCount": 1, "aspectRatio": aspect_ratio or "4:3"},
        }
        resp = requests.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        b64 = resp.json()["predictions"][0]["bytesBase64Encoded"]
        return _validate_and_normalize_png(base64.b64decode(b64))


class PollinationsImageProvider(BaseImageProvider):
    name = "pollinations"

    def __init__(self, model: str = "flux", timeout: int = 45):
        self.model = model or "flux"
        self.timeout = timeout

    def generate(self, prompt: str, size: str = "800x600", aspect_ratio: str = "4:3", quality: str = "standard", seed: int | None = None) -> bytes:
        import time
        from urllib.parse import quote
        width, height = 800, 600
        if "x" in (size or "").lower():
            try:
                w_s, h_s = size.lower().split("x", 1)
                width = max(320, min(1280, int(w_s)))
                height = max(320, min(1280, int(h_s)))
            except ValueError:
                width, height = 800, 600
        encoded = quote(prompt[:900])
        seed_q = f"&seed={seed}" if seed is not None else ""
        url = f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&model={quote(self.model)}&nologo=true{seed_q}"
        last_exc = None
        for attempt in range(2):
            try:
                resp = requests.get(url, timeout=self.timeout)
                if resp.status_code == 402:
                    # Pollinations FREE_LIMIT enforces 45s per IP; fail fast so batch fallback can handle it
                    resp.raise_for_status()
                if resp.status_code in (429, 502, 503, 504) and attempt == 0:
                    time.sleep(1.5)
                    continue
                resp.raise_for_status()
                return _validate_and_normalize_png(resp.content)
            except Exception as exc:
                last_exc = exc
                if "402" in str(exc) or attempt >= 1:
                    raise
                time.sleep(1.0)
        raise last_exc or RuntimeError("Pollinations gagal menghasilkan gambar.")


class CloudflareImageProvider(BaseImageProvider):
    name = "cloudflare"

    def __init__(
        self,
        account_id: str,
        api_token: str,
        model: str = "@cf/black-forest-labs/flux-1-schnell",
        timeout: int = 60,
    ):
        self.account_id = account_id.strip()
        self.api_token = api_token.strip()
        self.model = model or "@cf/black-forest-labs/flux-1-schnell"
        self.timeout = timeout

    def generate(self, prompt: str, size: str = "1024x1024", aspect_ratio: str = "4:3", quality: str = "standard") -> bytes:
        url = f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}/ai/run/{self.model}"
        headers = {
            "Authorization": f"Bearer {self.api_token}",
            "Content-Type": "application/json",
        }
        payload: dict = {"prompt": prompt[:1000]}
        if "flux" in self.model.lower():
            payload["steps"] = 4

        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()

        ctype = (resp.headers.get("Content-Type") or "").lower()
        if ctype.startswith("image/"):
            return _validate_and_normalize_png(resp.content)

        data = resp.json()
        if data.get("success") is False:
            raise RuntimeError(f"Cloudflare Image error: {data.get('errors')}")
        result = data.get("result") or {}
        b64_img = result.get("image") if isinstance(result, dict) else None
        if b64_img:
            return _validate_and_normalize_png(base64.b64decode(b64_img))
        raise RuntimeError("Respons Cloudflare Image tidak menyertakan data gambar.")


def get_image_provider_chain() -> list[tuple[BaseImageProvider, str, str]]:
    """Return ordered list of configured image providers (Cloudflare primary -> OpenRouter secondary)."""
    provider = current_app.config.get("IMAGE_PROVIDER", "cloudflare").lower()
    model = current_app.config.get("IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    api_key = current_app.config.get("IMAGE_API_KEY") or current_app.config.get("AI_API_KEY", "")
    base_url = current_app.config.get("AI_BASE_URL", "")
    timeout = current_app.config.get("AI_TIMEOUT_SECONDS", 45)

    try:
        db_img_prov = AppSetting.query.filter_by(key="image_provider").first()
        db_img_model = AppSetting.query.filter_by(key="image_model").first()
        if db_img_prov and db_img_prov.value.strip():
            provider = db_img_prov.value.strip().lower()
        if db_img_model and db_img_model.value.strip():
            model = db_img_model.value.strip()
    except Exception:
        pass

    if provider in ("disabled", "none", "placeholder"):
        return []

    chain: list[tuple[BaseImageProvider, str, str]] = []
    cf_acc = current_app.config.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    cf_tok = current_app.config.get("CLOUDFLARE_API_TOKEN", "").strip()
    cf_model = current_app.config.get("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell").strip()

    or_key = current_app.config.get("OPENROUTER_API_KEY", "").strip() or (
        api_key if provider == "openrouter" else ""
    )
    or_img_model = current_app.config.get("OPENROUTER_IMAGE_MODEL", "google/gemini-2.5-flash-image").strip()
    or_base = current_app.config.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()

    if provider == "pollinations":
        chain.append((PollinationsImageProvider(model=model, timeout=timeout), "pollinations", model))
        return chain
    if provider == "openai" and api_key:
        chain.append((OpenAIImageProvider(api_key=api_key, model=model, base_url=base_url or "https://api.openai.com/v1", timeout=timeout), "openai", model))
        return chain
    if provider == "gemini" and api_key:
        chain.append((GeminiImageProvider(api_key=api_key, model=model, timeout=timeout), "gemini", model))
        return chain

    if provider == "openrouter":
        if or_key:
            chain.append((OpenRouterImageProvider(api_key=or_key, model=or_img_model, base_url=or_base, timeout=timeout), "openrouter", or_img_model))
        if cf_acc and cf_tok:
            chain.append((CloudflareImageProvider(account_id=cf_acc, api_token=cf_tok, model=cf_model, timeout=timeout), "cloudflare", cf_model))
    else:
        if cf_acc and cf_tok:
            chain.append((CloudflareImageProvider(account_id=cf_acc, api_token=cf_tok, model=cf_model, timeout=timeout), "cloudflare", cf_model))
        if or_key:
            chain.append((OpenRouterImageProvider(api_key=or_key, model=or_img_model, base_url=or_base, timeout=timeout), "openrouter", or_img_model))

    return chain


def get_image_provider() -> tuple[BaseImageProvider | None, str, str]:
    chain = get_image_provider_chain()
    if chain:
        return chain[0]
    provider = current_app.config.get("IMAGE_PROVIDER", "cloudflare").lower()
    model = current_app.config.get("IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    return None, provider, model
