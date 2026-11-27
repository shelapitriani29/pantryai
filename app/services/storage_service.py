import os
import requests
from flask import current_app


class SupabaseStorageService:
    """Persistent object storage adapter for Supabase Storage (bucket: pantryai-recipes)."""

    @staticmethod
    def is_configured() -> bool:
        url = (current_app.config.get("SUPABASE_URL") or "").strip()
        key = (current_app.config.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        return bool(url and key)

    @staticmethod
    def _headers(content_type: str = "image/png") -> dict[str, str]:
        key = (current_app.config.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
        return {
            "Authorization": f"Bearer {key}",
            "apikey": key,
            "Content-Type": content_type,
            "x-upsert": "true",
        }

    @staticmethod
    def ensure_bucket_exists(bucket: str | None = None, public: bool = True) -> None:
        base_url = (current_app.config.get("SUPABASE_URL") or "").rstrip("/")
        bname = bucket or current_app.config.get("SUPABASE_STORAGE_BUCKET", "pantryai-recipes")
        if not base_url or not SupabaseStorageService.is_configured():
            return
        resp = requests.get(
            f"{base_url}/storage/v1/bucket/{bname}",
            headers=SupabaseStorageService._headers("application/json"),
            timeout=10,
        )
        if resp.status_code in (400, 404):
            requests.post(
                f"{base_url}/storage/v1/bucket",
                headers=SupabaseStorageService._headers("application/json"),
                json={"id": bname, "name": bname, "public": public},
                timeout=10,
            )

    @staticmethod
    def upload_bytes(object_path: str, data: bytes, content_type: str = "image/png") -> tuple[str, str]:
        """Upload PNG bytes to Supabase Storage and return (accessible_url, storage_key)."""
        base_url = (current_app.config.get("SUPABASE_URL") or "").rstrip("/")
        bucket = current_app.config.get("SUPABASE_STORAGE_BUCKET", "pantryai-recipes")
        clean_path = object_path.lstrip("/")

        SupabaseStorageService.ensure_bucket_exists(bucket=bucket, public=True)
        upload_url = f"{base_url}/storage/v1/object/{bucket}/{clean_path}"
        resp = requests.post(
            upload_url,
            headers=SupabaseStorageService._headers(content_type),
            data=data,
            timeout=25,
        )
        resp.raise_for_status()

        is_private = bool(current_app.config.get("SUPABASE_STORAGE_PRIVATE", False))
        if is_private:
            signed_url = SupabaseStorageService.create_signed_url(clean_path, expires_in=86400 * 7)
            return signed_url, clean_path

        public_url = f"{base_url}/storage/v1/object/public/{bucket}/{clean_path}"
        return public_url, clean_path

    @staticmethod
    def create_signed_url(object_path: str, expires_in: int = 3600) -> str:
        base_url = (current_app.config.get("SUPABASE_URL") or "").rstrip("/")
        bucket = current_app.config.get("SUPABASE_STORAGE_BUCKET", "pantryai-recipes")
        clean_path = object_path.lstrip("/")
        resp = requests.post(
            f"{base_url}/storage/v1/object/sign/{bucket}/{clean_path}",
            headers=SupabaseStorageService._headers("application/json"),
            json={"expiresIn": int(expires_in)},
            timeout=10,
        )
        resp.raise_for_status()
        signed_rel = resp.json().get("signedURL") or ""
        if signed_rel.startswith("http"):
            return signed_rel
        return f"{base_url}/storage/v1{signed_rel}" if signed_rel.startswith("/") else f"{base_url}/storage/v1/{signed_rel}"
