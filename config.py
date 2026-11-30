import os
from datetime import timedelta
from urllib.parse import quote_plus
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _normalize_postgres_uri(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    if url.startswith("postgresql+psycopg2://") and "sslmode=" not in url and ".supabase." in url:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}sslmode=require"
    return url


def _build_database_uri() -> str:
    """Build SQLAlchemy URI: prioritize SUPABASE_DB_URL / DATABASE_URL, fallback to MySQL env vars."""
    for env_key in ("SUPABASE_DB_URL", "DATABASE_URL"):
        direct_url = os.environ.get(env_key, "").strip()
        if direct_url:
            return _normalize_postgres_uri(direct_url)

    user = os.environ.get("DB_USER", "root")
    password = quote_plus(os.environ.get("DB_PASSWORD", ""))
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = os.environ.get("DB_PORT", "3306")
    db_name = os.environ.get("DB_NAME", "pantry_ai_db")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_name}?charset=utf8mb4"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or os.urandom(32).hex()
    WTF_CSRF_ENABLED = os.environ.get("WTF_CSRF_ENABLED", "True").lower() == "true"
    WTF_CSRF_TIME_LIMIT = 3600

    SQLALCHEMY_DATABASE_URI = _build_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # Supabase Configuration (PostgreSQL + Storage)
    SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
    SUPABASE_PUBLISHABLE_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    SUPABASE_STORAGE_BUCKET = os.environ.get("SUPABASE_STORAGE_BUCKET", "pantryai-recipes").strip()
    SUPABASE_STORAGE_PRIVATE = os.environ.get("SUPABASE_STORAGE_PRIVATE", "False").lower() == "true"

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "False").lower() == "true"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_DURATION = timedelta(days=14)
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # AI Provider Config (never exposed to frontend)
    CLOUDFLARE_ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    CLOUDFLARE_API_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
    CLOUDFLARE_AI_MODEL = os.environ.get("CLOUDFLARE_AI_MODEL", "@cf/meta/llama-3.3-70b-instruct-fp8-fast").strip()
    CLOUDFLARE_VISION_MODEL = os.environ.get("CLOUDFLARE_VISION_MODEL", "@cf/meta/llama-3.2-11b-vision-instruct").strip()
    CLOUDFLARE_IMAGE_MODEL = os.environ.get("CLOUDFLARE_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell").strip()

    OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
    OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "openrouter/free").strip()
    OPENROUTER_VISION_MODEL = os.environ.get("OPENROUTER_VISION_MODEL", "openrouter/free").strip()
    OPENROUTER_IMAGE_MODEL = os.environ.get("OPENROUTER_IMAGE_MODEL", "google/gemini-2.5-flash-image").strip()
    OPENROUTER_BASE_URL = os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()

    AI_PROVIDER = os.environ.get("AI_PROVIDER", "cloudflare").strip().lower()
    AI_API_KEY = os.environ.get("AI_API_KEY", "").strip()
    AI_MODEL = os.environ.get("AI_MODEL", "openrouter/free").strip()
    AI_BASE_URL = os.environ.get("AI_BASE_URL", "").strip()
    AI_TIMEOUT_SECONDS = int(os.environ.get("AI_TIMEOUT_SECONDS", "45"))

    # AI Food Image Generation Config
    IMAGE_PROVIDER = os.environ.get("IMAGE_PROVIDER", "cloudflare").strip().lower()
    IMAGE_API_KEY = os.environ.get("IMAGE_API_KEY", "").strip()
    IMAGE_MODEL = os.environ.get("IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell").strip()
    IMAGE_SIZE = os.environ.get("IMAGE_SIZE", "800x600").strip()
    IMAGE_ASPECT_RATIO = os.environ.get("IMAGE_ASPECT_RATIO", "4:3").strip()
    IMAGE_QUALITY = os.environ.get("IMAGE_QUALITY", "standard").strip()
    IS_VERCEL = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
    GENERATED_IMAGE_FOLDER = (
        "/tmp/pantryai_generated_images"
        if IS_VERCEL
        else os.path.join(BASE_DIR, "app", "static", "generated_images")
    )

    # Rate Limiting
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Uploads
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH_MB", "5")) * 1024 * 1024
    UPLOAD_FOLDER = "/tmp/pantryai_uploads" if IS_VERCEL else os.path.join(BASE_DIR, "app", "static", "uploads")
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Seed defaults (read from env during CLI seed only)
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@pantryai.com")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
    DEMO_USER_EMAIL = os.environ.get("DEMO_USER_EMAIL", "user@pantryai.com")
    DEMO_USER_PASSWORD = os.environ.get("DEMO_USER_PASSWORD", "")


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    CLOUDFLARE_ACCOUNT_ID = ""
    CLOUDFLARE_API_TOKEN = ""
    OPENROUTER_API_KEY = ""
    AI_PROVIDER = "fallback"
    AI_API_KEY = ""
    IMAGE_PROVIDER = "disabled"
    IMAGE_API_KEY = ""
    SUPABASE_SERVICE_ROLE_KEY = ""
    SQLALCHEMY_DATABASE_URI = os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:")
    SQLALCHEMY_ENGINE_OPTIONS = {}


config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
