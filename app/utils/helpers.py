import re
from datetime import date, datetime


def slugify(text: str) -> str:
    text = (text or "").lower().strip()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s-]+", "-", text)
    return text.strip("-") or "resep"


def parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def resolve_recipe_image(image_url: str | None, meal_type: str = "", title: str = "") -> str:
    """Return local realistic food photo PNG so visuals always render crisply and offline."""
    if image_url and image_url.strip() and not image_url.strip().endswith(".svg"):
        return image_url.strip()

    t = (title or "").lower()
    m = (meal_type or "").lower()

    if any(k in t for k in ("jus", "smoothie", "teh", "kopi", "wedang", "es ")) or m == "minuman":
        return "/static/images/recipes/fresh_drink.png"
    if any(k in t for k in ("pisang", "kue", "puding", "cake", "dessert", "brownies", "pancake")) or m == "dessert":
        return "/static/images/recipes/sweet_dessert.png"
    if any(k in t for k in ("omelet", "dadar", "oat", "roti", "sandwich")):
        return "/static/images/recipes/breakfast_plate.png"
    if any(k in t for k in ("nasi", "fried rice", "bubur", "risotto", "lontong")):
        return "/static/images/recipes/rice_bowl.png"
    if any(k in t for k in ("soto", "sup", "sop", "kuah", "bakso", "ramen", "tom yum")):
        return "/static/images/recipes/warm_soup.png"
    if any(k in t for k in ("ikan", "udang", "salmon", "tuna", "cumi", "seafood", "lele")):
        return "/static/images/recipes/seafood_plate.png"
    if any(k in t for k in ("ayam", "sapi", "daging", "rendang", "semur", "steak", "telur")):
        return "/static/images/recipes/protein_dish.png"
    if any(k in t for k in ("salad", "gado", "pecel", "kangkung", "capcay", "brokoli", "sayur", "tumis")):
        return "/static/images/recipes/green_salad.png"
    if m == "sarapan":
        return "/static/images/recipes/breakfast_plate.png"
    return "/static/images/recipes/default_dish.png"
