import os
import re
import uuid
from PIL import Image
from werkzeug.utils import secure_filename

ALLOWED_UNITS = [
    "gram",
    "kg",
    "ml",
    "liter",
    "pcs",
    "sendok makan",
    "sendok teh",
    "ikat",
    "siung",
    "bungkus",
]

PANTRY_CATEGORIES = [
    "Sayuran",
    "Buah-buahan",
    "Daging",
    "Ikan",
    "Seafood",
    "Bumbu dan rempah",
    "Produk susu",
    "Karbohidrat",
    "Bahan kering",
    "Minuman",
    "Lainnya",
]

MEAL_TYPES = [
    "Sarapan",
    "Makan siang",
    "Makan malam",
    "Camilan",
    "Dessert",
    "Minuman",
]

DIFFICULTY_LEVELS = ["Mudah", "Menengah", "Sulit"]

COOK_TIME_OPTIONS = [
    ("under_15", "Di bawah 15 menit", 15),
    ("15_30", "15–30 menit", 30),
    ("30_60", "30–60 menit", 60),
    ("over_60", "Di atas 60 menit", 180),
]


def clean_text(value: str | None, max_len: int = 255) -> str:
    """Strip HTML tags/control chars and trim to max_len."""
    if not value:
        return ""
    text = re.sub(r"<[^>]*?>", "", str(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def normalize_ingredient_name(name: str) -> str:
    text = clean_text(name, 120).lower()
    text = re.sub(r"[^a-z0-9\s\-]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_positive_float(val, default: float = 1.0, max_val: float = 100000.0) -> float:
    try:
        num = float(val)
        if num <= 0 or num > max_val:
            return default
        return round(num, 2)
    except (TypeError, ValueError):
        return default


def parse_positive_int(val, default: int = 1, min_val: int = 1, max_val: int = 100) -> int:
    try:
        num = int(val)
        return max(min_val, min(max_val, num))
    except (TypeError, ValueError):
        return default


def save_validated_image(file_storage, upload_folder: str, allowed_exts: set[str]) -> str | None:
    """Validate uploaded image using Pillow and save with a random UUID filename."""
    if not file_storage or not getattr(file_storage, "filename", ""):
        return None
    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        raise ValueError("Format file gambar tidak valid.")
    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in allowed_exts:
        raise ValueError("Ekstensi gambar harus PNG, JPG, JPEG, atau WEBP.")

    file_storage.stream.seek(0)
    try:
        img = Image.open(file_storage.stream)
        img.verify()
        file_storage.stream.seek(0)
        img = Image.open(file_storage.stream).convert("RGB")
        img.thumbnail((800, 800))
    except Exception as exc:
        raise ValueError("File bukan gambar valid.") from exc

    os.makedirs(upload_folder, exist_ok=True)
    out_name = f"{uuid.uuid4().hex}.jpg"
    out_path = os.path.join(upload_folder, out_name)
    img.save(out_path, format="JPEG", quality=85, optimize=True)
    return f"/static/uploads/{out_name}"
