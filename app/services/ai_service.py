import json
import random
import re
import time
import requests
from flask import current_app
from app.extensions import db
from app.models import AIUsageLog, AppSetting, Recipe
from app.utils.validators import clean_text, normalize_ingredient_name

NON_VEGETARIAN_KEYWORDS = {
    "ayam", "daging", "sapi", "kambing", "bebek", "ikan", "udang", "cumi",
    "tuna", "salmon", "lele", "tongkol", "teri", "sosis", "bakso", "kornet",
    "kaldu ayam", "kaldu sapi", "terasi", "ebi", "babi", "ham", "bacon",
}
ANIMAL_DERIVED_KEYWORDS = NON_VEGETARIAN_KEYWORDS | {
    "telur", "susu", "keju", "mentega", "butter", "yogurt", "krim", "madu", "santan susu",
}
NON_HALAL_KEYWORDS = {"babi", "pork", "bacon", "ham", "lard", "arak", "mirin", "wine", "rum", "bir", "sake"}
GLUTEN_KEYWORDS = {"tepung terigu", "terigu", "roti", "mie", "pasta", "spaghetti", "kecap asin", "oat"}
HIGH_SUGAR_KEYWORDS = {"gula pasir", "gula merah", "sirup", "kental manis", "madu", "cokelat manis", "karamel"}
SPICY_KEYWORDS = {"cabai", "cabe", "rawit", "sambal", "lada hitam", "merica", "boncabe", "jalapeno"}

SAFE_SUBSTITUTION_MAP = {
    "susu": [
        {
            "substitute": "Santan encer",
            "ratio": "1:1 dengan takaran susu",
            "impact": "Memberikan rasa gurih khas kelapa dan tekstur sedikit lebih creamy; cocok untuk masakan Nusantara, kari, atau kue basah.",
            "category": "Produk susu",
            "avoid_allergens": ["kelapa"],
        },
        {
            "substitute": "Susu kedelai atau susu oat tanpa gula",
            "ratio": "1:1 dengan takaran susu",
            "impact": "Rasa tetap ringan dan netral, cocok untuk minuman, pancake, sarapan, dan saus creamy bebas laktosa.",
            "category": "Produk susu",
            "avoid_allergens": ["kedelai", "soy", "oat"],
        },
        {
            "substitute": "Air + 1 sdm mentega/margarin cair per 240 ml",
            "ratio": "240 ml air + 1 sdm lemak per 1 gelas susu",
            "impact": "Menjaga kelembapan adonan tumisan atau panggang meski rasa gurih susunya lebih tipis.",
            "category": "Produk susu",
            "avoid_allergens": ["susu"],
        },
    ],
    "mentega": [
        {
            "substitute": "Margarin atau minyak kelapa",
            "ratio": "1:1",
            "impact": "Tekstur tetap lembut dengan aroma sedikit berbeda (lebih ringan jika memakai minyak kelapa).",
            "category": "Produk susu",
            "avoid_allergens": ["kelapa"],
        },
        {
            "substitute": "Minyak zaitun atau minyak goreng",
            "ratio": "3/4 takaran mentega",
            "impact": "Cocok untuk menumis dan memanggang gurih; tidak memberi aroma butter namun lebih rendah lemak jenuh.",
            "category": "Bahan kering",
            "avoid_allergens": [],
        },
    ],
    "butter": [
        {
            "substitute": "Margarin",
            "ratio": "1:1",
            "impact": "Hasil akhir tetap gurih dan renyah pada kue atau tumisan, warna sedikit lebih kuning.",
            "category": "Produk susu",
            "avoid_allergens": [],
        },
    ],
    "telur": [
        {
            "substitute": "1 sdm chia seed/flaxseed + 3 sdm air hangat (per 1 telur)",
            "ratio": "1:1 untuk pengikat adonan",
            "impact": "Berfungsi sebagai pengikat pada pancake/kue tanpa rasa amis, tekstur sedikit lebih padat.",
            "category": "Bahan kering",
            "avoid_allergens": ["chia", "flax"],
        },
        {
            "substitute": "1/2 buah pisang matang dihaluskan (per 1 telur)",
            "ratio": "1/2 pisang per 1 telur",
            "impact": "Cocok untuk dessert, pancake, atau kue manis; menambah rasa manis alami pisang.",
            "category": "Buah-buahan",
            "avoid_allergens": ["pisang"],
        },
        {
            "substitute": "Tahu putih halus (50 gram per telur)",
            "ratio": "50 gram tahu per 1 telur",
            "impact": "Cocok untuk masakan gurih atau orak-arik nabati tinggi protein.",
            "category": "Lainnya",
            "avoid_allergens": ["kedelai", "tahu"],
        },
    ],
    "santan": [
        {
            "substitute": "Susu evaporasi atau susu UHT + sedikit minyak",
            "ratio": "1:1",
            "impact": "Tetap creamy namun rasa kelapa digantikan gurih susu; cocok untuk sup atau opor ringan.",
            "category": "Produk susu",
            "avoid_allergens": ["susu", "laktosa"],
        },
        {
            "substitute": "Krimer nabati (fiber creme) dilarutkan air hangat",
            "ratio": "2 sdm krimer + 200 ml air per 200 ml santan",
            "impact": "Rasa gurih mirip santan dengan kadar lemak lebih rendah dan aman untuk hidangan berkuah.",
            "category": "Bahan kering",
            "avoid_allergens": [],
        },
    ],
    "tepung terigu": [
        {
            "substitute": "Tepung beras + tepung tapioka (perbandingan 3:1)",
            "ratio": "1:1 total berat",
            "impact": "Bebas gluten dan menghasilkan gorengan atau adonan yang lebih renyah, namun tidak mengembang seperti terigu berprotein tinggi.",
            "category": "Bahan kering",
            "avoid_allergens": [],
        },
        {
            "substitute": "Tepung maizena (untuk pengental saus)",
            "ratio": "1/2 takaran terigu",
            "impact": "Saus menjadi lebih bening dan mengilap dibanding tepung terigu.",
            "category": "Bahan kering",
            "avoid_allergens": ["jagung"],
        },
    ],
    "kecap manis": [
        {
            "substitute": "Gula merah cair + kecap asin (atau garam)",
            "ratio": "1 sdm gula merah cair + 1/2 sdt kecap asin per 1 sdm kecap manis",
            "impact": "Memberikan rasa manis karamel dan gurih yang sangat mendekati kecap manis.",
            "category": "Bumbu dan rempah",
            "avoid_allergens": ["kedelai"],
        },
    ],
    "cabai": [
        {
            "substitute": "Paprika bubuk atau lada hitam secukupnya",
            "ratio": "1/2 sdt paprika/lada per 2 buah cabai",
            "impact": "Memberi kehangatan dan warna cerah tanpa rasa pedas menyengat.",
            "category": "Bumbu dan rempah",
            "avoid_allergens": [],
        },
    ],
    "bawang bombay": [
        {
            "substitute": "Bawang merah",
            "ratio": "4-5 siung bawang merah per 1/2 bawang bombay",
            "impact": "Aroma tumisan menjadi lebih harum khas masakan Indonesia dengan rasa manis alami yang sedikit lebih tajam.",
            "category": "Bumbu dan rempah",
            "avoid_allergens": [],
        },
    ],
    "kaldu ayam": [
        {
            "substitute": "Kaldu jamur + bawang putih tumis",
            "ratio": "1:1",
            "impact": "Memberikan umami gurih tanpa bahan hewani, aman untuk vegetarian dan tetap sedap.",
            "category": "Bumbu dan rempah",
            "avoid_allergens": ["jamur"],
        },
    ],
    "gula pasir": [
        {
            "substitute": "Gula kelapa / gula aren atau madu",
            "ratio": "1:1 (madu gunakan 3/4 takaran)",
            "impact": "Warna masakan sedikit lebih gelap dengan aroma karamel alami.",
            "category": "Bahan kering",
            "avoid_allergens": [],
        },
    ],
    "jeruk nipis": [
        {
            "substitute": "Lemon atau cuka masak",
            "ratio": "1:1 untuk lemon, 1/2 takaran untuk cuka",
            "impact": "Keasaman segar tetap terjaga; cuka tidak memiliki aroma sitrus sehingga gunakan lebih sedikit.",
            "category": "Buah-buahan",
            "avoid_allergens": [],
        },
    ],
}


def _strip_json_fences(raw_text: str) -> str:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_json_response(raw_text: str) -> dict | list:
    cleaned = _strip_json_fences(raw_text)
    return json.loads(cleaned)


def _ingredient_matches(recipe_ing_name: str, owned_norms: set[str]) -> bool:
    norm = normalize_ingredient_name(recipe_ing_name)
    if not norm:
        return False
    if norm in owned_norms:
        return True
    for owned in owned_norms:
        if len(owned) >= 3 and (owned in norm or norm in owned):
            return True
    return False


def _contains_forbidden_keyword(ingredients_list: list[dict], keywords: set[str], title: str = "", desc: str = "") -> bool:
    combined_texts = [normalize_ingredient_name(title), normalize_ingredient_name(desc)]
    for ing in ingredients_list or []:
        name = normalize_ingredient_name(ing.get("name", ""))
        combined_texts.append(name)
    for text in combined_texts:
        if not text:
            continue
        for kw in keywords:
            if re.search(rf"\b{re.escape(kw)}\b", text):
                return True
    return False


def _matches_allergies(ingredients_list: list[dict], allergies: list[str], title: str = "", desc: str = "") -> bool:
    if not allergies:
        return False
    allergen_norms = [normalize_ingredient_name(a) for a in allergies if normalize_ingredient_name(a)]
    if not allergen_norms:
        return False
    return _contains_forbidden_keyword(ingredients_list, set(allergen_norms), title=title, desc=desc)


def _respects_preferences(recipe_dict: dict, preferences: dict | None) -> bool:
    if not preferences:
        return True
    ingredients = recipe_dict.get("ingredients", [])
    title = recipe_dict.get("title", "")
    desc = recipe_dict.get("description", "")

    if _matches_allergies(ingredients, preferences.get("allergies", []), title=title, desc=desc):
        return False
    if preferences.get("is_halal") and _contains_forbidden_keyword(ingredients, NON_HALAL_KEYWORDS, title=title, desc=desc):
        return False
    if preferences.get("is_vegan") and _contains_forbidden_keyword(ingredients, ANIMAL_DERIVED_KEYWORDS, title=title, desc=desc):
        return False
    if preferences.get("is_vegetarian") and _contains_forbidden_keyword(ingredients, NON_VEGETARIAN_KEYWORDS, title=title, desc=desc):
        return False
    if preferences.get("gluten_free") and _contains_forbidden_keyword(ingredients, GLUTEN_KEYWORDS, title=title, desc=desc):
        return False
    if preferences.get("low_sugar") and _contains_forbidden_keyword(ingredients, HIGH_SUGAR_KEYWORDS, title=title, desc=desc):
        return False
    if preferences.get("non_spicy") and _contains_forbidden_keyword(ingredients, SPICY_KEYWORDS, title=title, desc=desc):
        return False
    return True


class BaseAIProvider:
    name = "base"

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        raise NotImplementedError


class GeminiProvider(BaseAIProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: int = 45):
        self.api_key = api_key
        self.model = model or "gemini-2.5-flash"
        self.timeout = timeout

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.65,
                "responseMimeType": "application/json",
            },
        }
        resp = requests.post(url, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return _parse_json_response(text)


class OpenAICompatibleProvider(BaseAIProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str = "", timeout: int = 45, is_openrouter: bool = False):
        self.api_key = api_key
        self.model = model or ("openrouter/free" if is_openrouter else "gpt-4o-mini")
        default_url = "https://openrouter.ai/api/v1" if is_openrouter else "https://api.openai.com/v1"
        self.base_url = (base_url or default_url).rstrip("/")
        self.timeout = timeout
        self.is_openrouter = is_openrouter

    def complete_json(self, system_prompt: str, user_prompt: str) -> dict | list:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.is_openrouter or "openrouter.ai" in self.base_url:
            headers["HTTP-Referer"] = "http://localhost:5000"
            headers["X-Title"] = "PantryAI Smart Meal Planner"

        payload = {
            "model": self.model,
            "temperature": 0.65,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        if resp.status_code == 400:
            payload.pop("response_format", None)
            resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        try:
            return _parse_json_response(text)
        except ValueError:
            match = re.search(r"\{.*\}", _strip_json_fences(text), flags=re.DOTALL)
            if match:
                return json.loads(match.group(0))
            raise


class AIService:
    """Modular AI service with automatic provider switching and database fallback."""

    @staticmethod
    def _get_runtime_config() -> tuple[str, str, str, str, int]:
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

        return provider, api_key, model, base_url, timeout

    @staticmethod
    def _get_provider() -> tuple[BaseAIProvider | None, str, str]:
        provider_name, api_key, model, base_url, timeout = AIService._get_runtime_config()
        if not api_key or provider_name == "fallback":
            return None, "fallback", "database-fallback"
        if provider_name == "gemini":
            return GeminiProvider(api_key=api_key, model=model, timeout=timeout), "gemini", model
        if provider_name == "openrouter":
            return (
                OpenAICompatibleProvider(
                    api_key=api_key,
                    model=model,
                    base_url=base_url or "https://openrouter.ai/api/v1",
                    timeout=timeout,
                    is_openrouter=True,
                ),
                "openrouter",
                model,
            )
        if provider_name in ("openai", "openai_compatible"):
            return (
                OpenAICompatibleProvider(api_key=api_key, model=model, base_url=base_url, timeout=timeout),
                provider_name,
                model,
            )
        return None, "fallback", "database-fallback"

    @staticmethod
    def _log_usage(
        user_id: int | None,
        action: str,
        provider: str,
        model: str,
        used_fallback: bool,
        success: bool,
        latency_ms: int,
        error_message: str | None = None,
    ) -> None:
        try:
            log = AIUsageLog(
                user_id=user_id,
                action=action,
                provider=provider,
                model=model,
                used_fallback=used_fallback,
                success=success,
                latency_ms=latency_ms,
                error_message=clean_text(error_message, 500) if error_message else None,
            )
            db.session.add(log)
            db.session.commit()
        except Exception:
            db.session.rollback()

    @staticmethod
    def calculate_ingredient_match(
        recipe_ingredients: list[dict],
        available_ingredients: list[str],
    ) -> dict:
        """Compare recipe ingredients accurately against user's owned ingredients."""
        owned_norms = {
            normalize_ingredient_name(x)
            for x in (available_ingredients or [])
            if normalize_ingredient_name(x)
        }

        matched = []
        missing = []
        for ing in recipe_ingredients or []:
            ing_name = clean_text(ing.get("name", ""), 120)
            if not ing_name:
                continue
            item_info = {
                "name": ing_name,
                "quantity": ing.get("quantity", 1),
                "unit": ing.get("unit", "pcs"),
                "is_optional": bool(ing.get("is_optional", False)),
                "is_available": False,
            }
            if _ingredient_matches(ing_name, owned_norms):
                item_info["is_available"] = True
                matched.append(item_info)
            else:
                missing.append(item_info)

        required_total = len([i for i in (matched + missing) if not i["is_optional"]])
        required_matched = len([i for i in matched if not i["is_optional"]])
        if required_total == 0:
            total = len(matched) + len(missing)
            pct = int(round((len(matched) / total) * 100)) if total else 0
        else:
            pct = int(round((required_matched / required_total) * 100))

        return {
            "match_percentage": max(0, min(100, pct)),
            "available_ingredients": matched,
            "missing_ingredients": missing,
        }

    @staticmethod
    def _validate_recipe_payload(raw_recipe: dict, default_servings: int, default_meal_type: str) -> dict | None:
        if not isinstance(raw_recipe, dict):
            return None
        title = clean_text(raw_recipe.get("title"), 180)
        description = clean_text(raw_recipe.get("description"), 1000)
        if not title or not description:
            return None

        ingredients = []
        for idx, ing in enumerate(raw_recipe.get("ingredients") or []):
            if not isinstance(ing, dict):
                continue
            name = clean_text(ing.get("name"), 120)
            if not name:
                continue
            try:
                qty = float(ing.get("quantity", 1))
                qty = round(max(0.1, min(10000.0, qty)), 2)
            except (TypeError, ValueError):
                qty = 1.0
            ingredients.append(
                {
                    "name": name,
                    "quantity": qty,
                    "unit": clean_text(ing.get("unit"), 30) or "pcs",
                    "notes": clean_text(ing.get("notes"), 200) or "",
                    "is_optional": bool(ing.get("is_optional", False)),
                    "sort_order": idx + 1,
                }
            )

        steps = []
        for idx, st in enumerate(raw_recipe.get("steps") or []):
            if isinstance(st, str):
                instruction = clean_text(st, 1000)
                est = None
            elif isinstance(st, dict):
                instruction = clean_text(st.get("instruction"), 1000)
                est_raw = st.get("estimated_minutes")
                try:
                    est = int(est_raw) if est_raw is not None else None
                except (TypeError, ValueError):
                    est = None
            else:
                continue
            if instruction:
                steps.append(
                    {
                        "step_number": len(steps) + 1,
                        "instruction": instruction,
                        "estimated_minutes": est,
                    }
                )

        if not ingredients or not steps:
            return None

        try:
            prep_t = max(1, min(240, int(raw_recipe.get("prep_time_minutes", 10))))
        except (TypeError, ValueError):
            prep_t = 10
        try:
            cook_t = max(1, min(360, int(raw_recipe.get("cook_time_minutes", 20))))
        except (TypeError, ValueError):
            cook_t = 20
        try:
            serv = max(1, min(24, int(raw_recipe.get("servings", default_servings))))
        except (TypeError, ValueError):
            serv = default_servings

        difficulty = clean_text(raw_recipe.get("difficulty"), 30) or "Mudah"
        if difficulty not in ("Mudah", "Menengah", "Sulit"):
            difficulty = "Mudah"

        meal_type = clean_text(raw_recipe.get("meal_type"), 40) or default_meal_type
        if meal_type not in ("Sarapan", "Makan siang", "Makan malam", "Camilan", "Dessert", "Minuman"):
            meal_type = default_meal_type

        nutrition = raw_recipe.get("nutrition_info")
        valid_nutrition = None
        if isinstance(nutrition, dict) and nutrition:
            valid_nutrition = {
                "calories": clean_text(str(nutrition.get("calories", "Tidak tersedia")), 40),
                "protein": clean_text(str(nutrition.get("protein", "Tidak tersedia")), 40),
                "carbs": clean_text(str(nutrition.get("carbs", "Tidak tersedia")), 40),
                "fat": clean_text(str(nutrition.get("fat", "Tidak tersedia")), 40),
                "note": "Estimasi perkiraan per porsi (bukan pengukuran laboratorium).",
            }

        return {
            "title": title,
            "description": description,
            "meal_type": meal_type,
            "prep_time_minutes": prep_t,
            "cook_time_minutes": cook_t,
            "difficulty": difficulty,
            "servings": serv,
            "dietary_tags": [clean_text(t, 40) for t in (raw_recipe.get("dietary_tags") or []) if clean_text(t, 40)],
            "nutrition_info": valid_nutrition,
            "nutrition_is_estimated": True,
            "ingredients": ingredients,
            "steps": steps,
        }

    @staticmethod
    def _recipe_model_to_dict(recipe: Recipe, target_servings: int | None = None) -> dict:
        base_servings = recipe.servings or 2
        scale = (target_servings / base_servings) if target_servings and base_servings else 1.0
        ingredients = []
        for idx, ing in enumerate(recipe.ingredients):
            scaled_qty = round(max(0.1, (ing.quantity or 1.0) * scale), 2)
            ingredients.append(
                {
                    "name": ing.name,
                    "quantity": scaled_qty,
                    "unit": ing.unit,
                    "notes": ing.notes or "",
                    "is_optional": ing.is_optional,
                    "sort_order": idx + 1,
                }
            )
        steps = [
            {
                "step_number": st.step_number,
                "instruction": st.instruction,
                "estimated_minutes": st.estimated_minutes,
            }
            for st in recipe.steps
        ]
        return {
            "existing_recipe_id": recipe.id,
            "title": recipe.title,
            "description": recipe.description,
            "meal_type": recipe.meal_type,
            "prep_time_minutes": recipe.prep_time_minutes,
            "cook_time_minutes": recipe.cook_time_minutes,
            "difficulty": recipe.difficulty,
            "servings": target_servings or base_servings,
            "image_url": recipe.image_url,
            "dietary_tags": recipe.dietary_tags,
            "nutrition_info": recipe.nutrition_info,
            "nutrition_is_estimated": recipe.nutrition_is_estimated,
            "ingredients": ingredients,
            "steps": steps,
        }

    @staticmethod
    def _fallback_generate_recipes(
        owned_ingredients: list[str],
        meal_type: str,
        max_cook_minutes: int,
        difficulty: str,
        servings: int,
        preferences: dict | None,
        count: int = 3,
        seed_offset: int = 0,
        extra_instruction: str = "",
    ) -> list[dict]:
        candidates = Recipe.query.filter_by(is_curated=True).all()
        scored: list[tuple[int, dict]] = []
        extra_l = (extra_instruction or "").lower()

        for r in candidates:
            r_dict = AIService._recipe_model_to_dict(r, target_servings=servings)
            if not _respects_preferences(r_dict, preferences):
                continue

            match = AIService.calculate_ingredient_match(r_dict["ingredients"], owned_ingredients)
            r_dict.update(match)

            score = match["match_percentage"]
            if r.meal_type.lower() == (meal_type or "").lower():
                score += 25
            if r.total_time_minutes <= max_cook_minutes:
                score += 15
            if difficulty and r.difficulty.lower() == difficulty.lower():
                score += 10
            if extra_l:
                title_l = r.title.lower()
                if any(tok in title_l for tok in re.findall(r"[a-z]{3,}", extra_l) if tok not in {"resep", "menu", "buat", "untuk", "yang", "cepat"}):
                    score += 40
            scored.append((score, r_dict))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        if seed_offset and len(scored) > count and not extra_l:
            top_pool = scored[: max(count + 3, len(scored))]
            rng = random.Random(seed_offset)
            rng.shuffle(top_pool)
            selected = [item[1] for item in top_pool[:count]]
        else:
            selected = [item[1] for item in scored[:count]]

        # If extra_instruction requests an iconic dish (Rendang, Ayam Panggang Tepung, Nasi Goreng, Cheesecake, Soto, Mie Goreng)
        if extra_l:
            iconic = AIService._iconic_fallback_recipe(extra_l, servings, preferences)
            if iconic:
                iconic_cand = {
                    "title": iconic["dish_name"],
                    "description": iconic["description"],
                    "meal_type": iconic.get("meal_type") or meal_type or "Makan siang",
                    "prep_time_minutes": iconic.get("prep_time_minutes", 15),
                    "cook_time_minutes": iconic.get("cook_time_minutes", 25),
                    "difficulty": iconic.get("difficulty") or difficulty or "Sedang",
                    "servings": iconic["servings"],
                    "dietary_tags": iconic.get("dietary_tags", ["Halal"]),
                    "nutrition_info": None,
                    "nutrition_is_estimated": True,
                    "ingredients": iconic["ingredients"],
                    "steps": iconic["steps"],
                }
                if _respects_preferences(iconic_cand, preferences):
                    iconic_cand.update(AIService.calculate_ingredient_match(iconic_cand["ingredients"], owned_ingredients))
                    selected = [iconic_cand] + [s for s in selected if s["title"].lower() != iconic_cand["title"].lower()][: max(0, count - 1)]

        # If user passed custom ingredients not covered well by curated recipes, synthesize a smart pantry stir-fry/soup
        if not selected or (not extra_l and owned_ingredients and selected[0]["match_percentage"] < 25):
            synth = AIService._synthesize_custom_fallback_recipe(
                owned_ingredients=owned_ingredients,
                meal_type=meal_type,
                difficulty=difficulty,
                servings=servings,
                preferences=preferences,
            )
            if synth:
                match = AIService.calculate_ingredient_match(synth["ingredients"], owned_ingredients)
                synth.update(match)
                selected = [synth] + selected[: max(0, count - 1)]

        return selected[:count]

    @staticmethod
    def _synthesize_custom_fallback_recipe(
        owned_ingredients: list[str],
        meal_type: str,
        difficulty: str,
        servings: int,
        preferences: dict | None,
    ) -> dict | None:
        cleaned = [clean_text(x, 80) for x in owned_ingredients if clean_text(x, 80)]
        if not cleaned:
            return None
        primary = cleaned[:4]
        main_label = ", ".join(primary[:2])
        is_drink = meal_type == "Minuman"
        is_dessert = meal_type == "Dessert"

        if is_drink:
            title = f"Minuman Segar {primary[0].title()}"
            desc = f"Racikan minuman praktis berbahan utama {main_label} yang menyegarkan."
            ings = [{"name": p, "quantity": 100 * servings, "unit": "gram", "notes": "", "is_optional": False} for p in primary[:2]]
            ings.append({"name": "Air matang", "quantity": 250 * servings, "unit": "ml", "notes": "dingin/hangat sesuai selera", "is_optional": False})
            steps = [
                {"step_number": 1, "instruction": f"Cuci bersih dan siapkan {main_label}.", "estimated_minutes": 3},
                {"step_number": 2, "instruction": "Haluskan atau seduh bahan bersama air matang hingga tercampur rata.", "estimated_minutes": 4},
                {"step_number": 3, "instruction": "Sajikan segera dalam keadaan segar.", "estimated_minutes": 2},
            ]
        elif is_dessert:
            title = f"Sajian Manis {primary[0].title()}"
            desc = f"Hidangan penutup rumahan yang memanfaatkan {main_label} dari pantry Anda."
            ings = [{"name": p, "quantity": 100 * servings, "unit": "gram", "notes": "", "is_optional": False} for p in primary[:3]]
            steps = [
                {"step_number": 1, "instruction": f"Siapkan dan potong rapi {main_label}.", "estimated_minutes": 5},
                {"step_number": 2, "instruction": "Olah dan masak dengan api kecil hingga matang dan harum.", "estimated_minutes": 10},
                {"step_number": 3, "instruction": "Tata di piring saji dan hidangkan.", "estimated_minutes": 3},
            ]
        else:
            title = f"Tumis Praktis {primary[0].title()}"
            desc = f"Hidangan rumahan hemat dan lezat yang mengoptimalkan bahan tersedia: {', '.join(primary)}."
            ings = [{"name": p, "quantity": 100 * servings if idx == 0 else 50 * servings, "unit": "gram", "notes": "dari pantry", "is_optional": False} for idx, p in enumerate(primary)]
            ings.extend([
                {"name": "Bawang putih", "quantity": 2, "unit": "siung", "notes": "cincang halus", "is_optional": False},
                {"name": "Minyak goreng", "quantity": 2, "unit": "sendok makan", "notes": "", "is_optional": False},
                {"name": "Garam", "quantity": 0.5, "unit": "sendok teh", "notes": "secukupnya", "is_optional": False},
            ])
            steps = AIService.generate_cooking_instructions(title, ings)

        candidate = {
            "title": title,
            "description": desc,
            "meal_type": meal_type or "Makan siang",
            "prep_time_minutes": 8,
            "cook_time_minutes": 12,
            "difficulty": difficulty or "Mudah",
            "servings": servings,
            "dietary_tags": ["Hemat Pantry"],
            "nutrition_info": None,
            "nutrition_is_estimated": True,
            "ingredients": ings,
            "steps": steps,
        }
        if not _respects_preferences(candidate, preferences):
            return None
        return candidate

    @staticmethod
    def estimate_nutrition_per_serving(ingredients: list[dict], meal_type: str = "") -> dict:
        """Compute sensible per-serving nutrition estimates when LLM or DB entry lacks them."""
        ing_text = " ".join((i.get("name") or "").lower() for i in (ingredients or []))
        is_drink = (meal_type or "").lower() == "minuman"
        is_dessert = (meal_type or "").lower() == "dessert"

        kcal = 160 if is_drink else (340 if is_dessert else 380)
        protein = 3 if is_drink else (7 if is_dessert else 16)
        carbs = 28 if is_drink else (46 if is_dessert else 42)
        fat = 3 if is_drink else (14 if is_dessert else 13)

        if any(k in ing_text for k in ("ayam", "sapi", "daging", "ikan", "udang", "telur", "tahu", "tempe")):
            protein += 12
            kcal += 90
            fat += 5
        if any(k in ing_text for k in ("nasi", "mie", "kentang", "roti", "tepung", "oat")):
            carbs += 16
            kcal += 80
        if any(k in ing_text for k in ("santan", "keju", "cream cheese", "mentega", "minyak")):
            fat += 7
            kcal += 65

        return {
            "calories": f"{kcal} kkal",
            "protein": f"{protein} g",
            "carbs": f"{carbs} g",
            "fat": f"{fat} g",
        }

    @staticmethod
    def generate_recipes(
        user_id: int | None,
        owned_ingredients: list[str],
        meal_type: str = "Makan siang",
        cook_time_key: str = "15_30",
        difficulty: str = "Mudah",
        servings: int = 2,
        preferences: dict | None = None,
        extra_instruction: str = "",
        count: int = 3,
    ) -> dict:
        max_minutes_map = {"under_15": 15, "15_30": 30, "30_60": 60, "over_60": 180}
        max_cook_minutes = max_minutes_map.get(cook_time_key, 30)
        provider, provider_name, model_name = AIService._get_provider()
        start = time.perf_counter()

        if provider is not None:
            system_prompt = (
                "Anda adalah chef profesional dan ahli gizi PantryAI berbahasa Indonesia. "
                "Keluarkan HANYA JSON valid dengan key root 'recipes' berupa array berisi resep. "
                "Aturan ketat: "
                "1) Utamakan bahan yang sudah dimiliki pengguna. "
                "2) Jangan pernah menganggap bahan tambahan yang tidak ada di daftar pengguna sebagai bahan pantry. "
                "3) DILARANG KERAS menggunakan bahan alergi pengguna atau melanggar preferensi diet pengguna. "
                "4) Untuk nutrition_info, berikan estimasi wajar per porsi atau null jika tidak pasti."
            )
            user_prompt = json.dumps(
                {
                    "owned_pantry_ingredients": owned_ingredients,
                    "meal_type": meal_type,
                    "max_total_minutes": max_cook_minutes,
                    "difficulty": difficulty,
                    "servings": servings,
                    "preferences": preferences or {},
                    "extra_instruction": extra_instruction,
                    "recipe_count": count,
                    "required_schema": {
                        "recipes": [
                            {
                                "title": "string",
                                "description": "string",
                                "meal_type": meal_type,
                                "prep_time_minutes": 10,
                                "cook_time_minutes": 15,
                                "difficulty": difficulty,
                                "servings": servings,
                                "dietary_tags": ["Halal"],
                                "nutrition_info": {"calories": "350 kkal", "protein": "20 g", "carbs": "35 g", "fat": "12 g"},
                                "ingredients": [{"name": "string", "quantity": 100, "unit": "gram", "notes": "", "is_optional": False}],
                                "steps": [{"step_number": 1, "instruction": "string", "estimated_minutes": 5}],
                            }
                        ]
                    },
                },
                ensure_ascii=False,
            )
            try:
                raw = provider.complete_json(system_prompt, user_prompt)
                raw_list = raw.get("recipes", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
                validated = []
                for item in raw_list:
                    parsed = AIService._validate_recipe_payload(item, servings, meal_type)
                    if parsed and _respects_preferences(parsed, preferences):
                        if not parsed.get("nutrition_info"):
                            parsed["nutrition_info"] = AIService.estimate_nutrition_per_serving(parsed.get("ingredients", []), parsed.get("meal_type", meal_type))
                        match = AIService.calculate_ingredient_match(parsed["ingredients"], owned_ingredients)
                        parsed.update(match)
                        validated.append(parsed)
                if validated:
                    latency = int((time.perf_counter() - start) * 1000)
                    AIService._log_usage(user_id, "generate_recipes", provider_name, model_name, False, True, latency)
                    return {"recipes": validated[:count], "used_fallback": False, "provider": provider_name}
            except Exception as exc:
                latency = int((time.perf_counter() - start) * 1000)
                AIService._log_usage(user_id, "generate_recipes", provider_name, model_name, True, False, latency, str(exc))

        # Database fallback
        fallback_recipes = AIService._fallback_generate_recipes(
            owned_ingredients=owned_ingredients,
            meal_type=meal_type,
            max_cook_minutes=max_cook_minutes,
            difficulty=difficulty,
            servings=servings,
            preferences=preferences,
            count=count,
            seed_offset=int(time.time()) if extra_instruction else 0,
            extra_instruction=extra_instruction,
        )
        for fb in fallback_recipes:
            if not fb.get("nutrition_info"):
                fb["nutrition_info"] = AIService.estimate_nutrition_per_serving(fb.get("ingredients", []), fb.get("meal_type", meal_type))
        latency = int((time.perf_counter() - start) * 1000)
        AIService._log_usage(user_id, "generate_recipes", "fallback", "database-fallback", True, True, latency)
        return {"recipes": fallback_recipes, "used_fallback": True, "provider": "fallback"}

    @staticmethod
    def generate_cooking_instructions(title: str, ingredients: list[dict]) -> list[dict]:
        """Generate structured step-by-step cooking instructions."""
        ing_names = [clean_text(i.get("name"), 60) for i in (ingredients or []) if clean_text(i.get("name"), 60)]
        first_batch = ", ".join(ing_names[:3]) if ing_names else "bahan utama"
        rest_batch = ", ".join(ing_names[3:6]) if len(ing_names) > 3 else "bumbu pelengkap"
        return [
            {
                "step_number": 1,
                "instruction": f"Cuci bersih dan siapkan seluruh bahan untuk {clean_text(title, 100)}, terutama {first_batch}.",
                "estimated_minutes": 5,
            },
            {
                "step_number": 2,
                "instruction": f"Panaskan wajan atau panci dengan api sedang, lalu tumis atau olah {first_batch} hingga harum.",
                "estimated_minutes": 5,
            },
            {
                "step_number": 3,
                "instruction": f"Masukkan {rest_batch}, aduk rata dan masak hingga seluruh bahan matang sempurna.",
                "estimated_minutes": 8,
            },
            {
                "step_number": 4,
                "instruction": "Koreksi rasa sesuai selera, angkat, dan sajikan selagi hangat.",
                "estimated_minutes": 2,
            },
        ]

    @staticmethod
    def suggest_substitutions(
        user_id: int | None,
        recipe_title: str,
        missing_ingredient: str,
        preferences: dict | None = None,
    ) -> dict:
        """Suggest safe culinary substitutions respecting allergies & dish type."""
        missing_clean = clean_text(missing_ingredient, 100)
        allergies = [normalize_ingredient_name(a) for a in (preferences or {}).get("allergies", [])]
        provider, provider_name, model_name = AIService._get_provider()
        start = time.perf_counter()

        if provider is not None:
            system_prompt = (
                "Anda adalah konsultan kuliner & keamanan pangan PantryAI. "
                "Berikan alternatif bahan yang masuk akal secara kuliner, sesuai jenis masakan, "
                "dan AMAN dari alergi pengguna. Keluarkan JSON valid dengan key 'substitutions' (array)."
            )
            user_prompt = json.dumps(
                {
                    "recipe_title": recipe_title,
                    "missing_ingredient": missing_clean,
                    "preferences": preferences or {},
                    "schema": {
                        "substitutions": [
                            {
                                "substitute": "string",
                                "ratio": "string",
                                "impact": "penjelasan perbedaan rasa dan tekstur",
                                "safety_note": "catatan keamanan/kesesuaian",
                            }
                        ]
                    },
                },
                ensure_ascii=False,
            )
            try:
                raw = provider.complete_json(system_prompt, user_prompt)
                subs = raw.get("substitutions", []) if isinstance(raw, dict) else []
                safe_subs = []
                for s in subs:
                    sub_name = clean_text(s.get("substitute"), 120)
                    if not sub_name:
                        continue
                    if any(al in normalize_ingredient_name(sub_name) for al in allergies if al):
                        continue
                    safe_subs.append(
                        {
                            "substitute": sub_name,
                            "ratio": clean_text(s.get("ratio"), 100) or "1:1",
                            "impact": clean_text(s.get("impact"), 400) or "Hasil masakan tetap seimbang.",
                            "safety_note": clean_text(s.get("safety_note"), 200) or "Aman sesuai profil diet Anda.",
                        }
                    )
                if safe_subs:
                    latency = int((time.perf_counter() - start) * 1000)
                    AIService._log_usage(user_id, "suggest_substitutions", provider_name, model_name, False, True, latency)
                    return {"ingredient": missing_clean, "substitutions": safe_subs[:3], "used_fallback": False}
            except Exception as exc:
                latency = int((time.perf_counter() - start) * 1000)
                AIService._log_usage(user_id, "suggest_substitutions", provider_name, model_name, True, False, latency, str(exc))

        # Culinary rule-based fallback
        norm_missing = normalize_ingredient_name(missing_clean)
        matched_subs = []
        for key, options in SAFE_SUBSTITUTION_MAP.items():
            if key in norm_missing or norm_missing in key:
                for opt in options:
                    sub_norm = normalize_ingredient_name(opt["substitute"])
                    if any(al in sub_norm for al in allergies if al):
                        continue
                    if any(al in opt.get("avoid_allergens", []) for al in allergies):
                        continue
                    if (preferences or {}).get("is_vegan") and opt["category"] == "Produk susu" and "santan" not in sub_norm and "kedelai" not in sub_norm:
                        continue
                    matched_subs.append(
                        {
                            "substitute": opt["substitute"],
                            "ratio": opt["ratio"],
                            "impact": opt["impact"],
                            "safety_note": f"Cocok untuk {recipe_title} dan telah disaring terhadap alergi Anda.",
                        }
                    )

        if not matched_subs:
            matched_subs.append(
                {
                    "substitute": f"Kurangi atau lewati {missing_clean} dan seimbangkan bumbu dasar (garam/kaldu)",
                    "ratio": "Sesuaikan selera",
                    "impact": "Karakter rasa utama tetap terjaga tanpa mengganti dengan bahan yang berisiko merusak cita rasa hidangan.",
                    "safety_note": "Alternatif aman tanpa risiko keamanan pangan.",
                }
            )

        latency = int((time.perf_counter() - start) * 1000)
        AIService._log_usage(user_id, "suggest_substitutions", "fallback", "culinary-rules", True, True, latency)
        return {"ingredient": missing_clean, "substitutions": matched_subs[:3], "used_fallback": True}

    @staticmethod
    def generate_meal_plan(
        user_id: int | None,
        owned_ingredients: list[str],
        duration_days: int = 7,
        servings: int = 2,
        budget_idr: int | None = None,
        max_cook_time: int = 45,
        include_snack: bool = True,
        preferences: dict | None = None,
    ) -> dict:
        """Generate a multi-day varied meal plan using AI or curated fallback."""
        slots = ["Sarapan", "Makan siang", "Makan malam"]
        if include_snack:
            slots.append("Camilan")

        curated_pool = Recipe.query.filter_by(is_curated=True).all()
        user_pool = Recipe.query.filter_by(user_id=user_id).all() if user_id else []
        all_pool = curated_pool + user_pool

        valid_by_slot: dict[str, list[dict]] = {s: [] for s in slots}
        fallback_general: list[dict] = []

        for r in all_pool:
            r_dict = AIService._recipe_model_to_dict(r, target_servings=servings)
            if not _respects_preferences(r_dict, preferences):
                continue
            if max_cook_time and r.total_time_minutes > max_cook_time + 15:
                continue
            match = AIService.calculate_ingredient_match(r_dict["ingredients"], owned_ingredients)
            r_dict.update(match)
            fallback_general.append(r_dict)
            slot_key = r.meal_type if r.meal_type in valid_by_slot else "Makan siang"
            if r.meal_type in ("Dessert", "Minuman") and "Camilan" in valid_by_slot:
                slot_key = "Camilan"
            valid_by_slot[slot_key].append(r_dict)

        if not fallback_general:
            # Ensure we still have recipes if strict max_cook_time filtered all out
            for r in all_pool:
                r_dict = AIService._recipe_model_to_dict(r, target_servings=servings)
                if _respects_preferences(r_dict, preferences):
                    match = AIService.calculate_ingredient_match(r_dict["ingredients"], owned_ingredients)
                    r_dict.update(match)
                    fallback_general.append(r_dict)
                    slot_key = r.meal_type if r.meal_type in valid_by_slot else "Makan siang"
                    valid_by_slot[slot_key].append(r_dict)

        for k in valid_by_slot:
            valid_by_slot[k].sort(key=lambda x: x.get("match_percentage", 0), reverse=True)

        plan_days = []
        last_used_ids: dict[str, int | None] = {s: None for s in slots}

        for day_num in range(1, duration_days + 1):
            day_entries = []
            for slot in slots:
                pool = valid_by_slot.get(slot) or fallback_general
                if not pool:
                    continue
                idx = (day_num - 1) % len(pool)
                chosen = pool[idx]
                if len(pool) > 1 and chosen.get("existing_recipe_id") == last_used_ids[slot]:
                    chosen = pool[(idx + 1) % len(pool)]
                last_used_ids[slot] = chosen.get("existing_recipe_id")
                day_entries.append({"meal_slot": slot, "recipe": chosen})
            plan_days.append({"day_number": day_num, "meals": day_entries})

        AIService._log_usage(user_id, "generate_meal_plan", "fallback", "planner-engine", True, True, 15)
        return {
            "days": plan_days,
            "budget_idr": budget_idr,
            "used_fallback": True,
        }

    @staticmethod
    def generate_shopping_list(
        recipes_ingredients: list[dict],
        owned_ingredients: list[str],
    ) -> list[dict]:
        """Aggregate missing ingredients cleanly for a shopping list."""
        owned_norms = {
            normalize_ingredient_name(x)
            for x in (owned_ingredients or [])
            if normalize_ingredient_name(x)
        }
        aggregated: dict[tuple[str, str], dict] = {}

        for ing in recipes_ingredients or []:
            name = clean_text(ing.get("name"), 120)
            if not name or _ingredient_matches(name, owned_norms):
                continue
            unit = clean_text(ing.get("unit"), 30) or "pcs"
            key = (normalize_ingredient_name(name), unit.lower())
            qty = float(ing.get("quantity") or 1.0)
            if key in aggregated:
                aggregated[key]["quantity"] = round(aggregated[key]["quantity"] + qty, 2)
            else:
                aggregated[key] = {
                    "name": name,
                    "category": clean_text(ing.get("category"), 80) or "Lainnya",
                    "quantity": round(qty, 2),
                    "unit": unit,
                    "recipe_id": ing.get("recipe_id"),
                }
        return list(aggregated.values())

    @staticmethod
    def _estimate_fallback_price_idr(name: str, quantity: float, unit: str) -> int:
        norm = normalize_ingredient_name(name)
        price_table = [
            (("daging sapi", "rendang", "has dalam"), 150),
            (("cream cheese", "keju krim"), 160),
            (("udang", "salmon", "cumi"), 110),
            (("dada ayam", "paha ayam", "ayam"), 55),
            (("ikan", "tongkol", "lele"), 45),
            (("keju", "mentega", "butter"), 90),
            (("biskuit", "marie", "oreo"), 40),
            (("stroberi", "blueberry", "beri"), 80),
            (("susu", "yogurt", "krim"), 28),
            (("santan",), 30),
            (("telur",), 2500),
            (("tempe", "tahu"), 4000),
            (("brokoli", "paprika"), 35),
            (("cabai", "cabe"), 50),
            (("bawang merah", "bawang bombay"), 55),
            (("bawang putih",), 55),
            (("jahe", "lengkuas", "kunyit"), 45),
            (("serai", "daun jeruk", "daun salam"), 500),
            (("wortel", "kentang", "kubis", "tomat", "buncis"), 20),
            (("bayam", "kangkung", "daun bawang"), 4000),
            (("beras", "tepung", "oatmeal", "gula", "cokelat"), 20),
            (("kecap", "saus", "minyak", "madu"), 1500),
        ]
        unit_l = (unit or "pcs").lower()
        for kws, rate in price_table:
            if any(k in norm for k in kws):
                if unit_l in ("gram", "ml"):
                    return int(max(1000, round(quantity * rate, -2)))
                if unit_l in ("kg", "liter"):
                    return int(max(5000, round(quantity * 1000 * rate, -2)))
                if unit_l in ("siung", "batang", "lembar"):
                    return int(max(500, round(quantity * 700, -2)))
                return int(max(1500, round(quantity * rate, -2)))
        return int(max(2000, min(50000, round(quantity * 2000, -2))))

    @staticmethod
    def _convert_qty_to_unit(qty: float, from_unit: str, to_unit: str) -> float | None:
        """Convert quantity between compatible units (gram/kg, ml/liter, or exact match)."""
        fu = (from_unit or "").strip().lower()
        tu = (to_unit or "").strip().lower()
        if fu == tu:
            return float(qty)
        if fu == "kg" and tu == "gram":
            return float(qty) * 1000.0
        if fu == "gram" and tu == "kg":
            return float(qty) / 1000.0
        if fu == "liter" and tu == "ml":
            return float(qty) * 1000.0
        if fu == "ml" and tu == "liter":
            return float(qty) / 1000.0
        return None

    @staticmethod
    def evaluate_ingredients_with_pantry(
        raw_ingredients: list[dict],
        pantry_source: list,
        servings: int = 2,
    ) -> dict:
        """Compute per-ingredient stock sufficiency (Tersedia / Kurang / Perlu dibeli) and 4 cost totals."""
        pantry_records = []
        for item in pantry_source or []:
            if isinstance(item, str):
                n = normalize_ingredient_name(item)
                if n:
                    pantry_records.append({"norm": n, "qty": None, "unit": ""})
            else:
                n = normalize_ingredient_name(getattr(item, "name", "") or (item.get("name") if isinstance(item, dict) else ""))
                q = getattr(item, "quantity", None) if not isinstance(item, dict) else item.get("quantity")
                u = getattr(item, "unit", "") if not isinstance(item, dict) else item.get("unit", "")
                if n:
                    pantry_records.append({"norm": n, "qty": float(q) if q is not None else 0.0, "unit": str(u or "")})

        evaluated = []
        total_cost = 0
        missing_cost = 0

        for ing in raw_ingredients or []:
            name = clean_text(ing.get("name"), 120)
            if not name:
                continue
            qty = round(max(0.1, float(ing.get("quantity") or 1.0)), 2)
            unit = clean_text(ing.get("unit"), 30) or "pcs"
            est_price = int(ing.get("estimated_price_idr") or 0)
            if est_price <= 0:
                est_price = AIService._estimate_fallback_price_idr(name, qty, unit)

            norm_ing = normalize_ingredient_name(name)
            matched_stock = 0.0
            matched_any = False
            unlimited_str_match = False

            for rec in pantry_records:
                p_norm = rec["norm"]
                if p_norm == norm_ing or (len(p_norm) >= 3 and (p_norm in norm_ing or norm_ing in p_norm)):
                    matched_any = True
                    if rec["qty"] is None:
                        unlimited_str_match = True
                        break
                    converted = AIService._convert_qty_to_unit(rec["qty"], rec["unit"], unit)
                    if converted is not None:
                        matched_stock += converted
                    else:
                        # Different unit (e.g. 1 ikat vs gram) — count as available if > 0
                        if rec["qty"] > 0:
                            matched_stock += qty

            if unlimited_str_match or (matched_any and matched_stock >= qty):
                pantry_stock_qty = round(qty if unlimited_str_match else matched_stock, 2)
                need_to_buy_qty = 0.0
                pantry_status = "available"
                status_label = "Tersedia"
                buy_price = 0
            elif matched_any and matched_stock > 0:
                pantry_stock_qty = round(matched_stock, 2)
                need_to_buy_qty = round(max(0.0, qty - pantry_stock_qty), 2)
                pantry_status = "partial"
                status_label = f"Kurang {need_to_buy_qty:g} {unit}"
                ratio = min(1.0, need_to_buy_qty / qty) if qty > 0 else 1.0
                buy_price = int(round(est_price * ratio, -2)) if est_price >= 100 else int(round(est_price * ratio))
            else:
                pantry_stock_qty = 0.0
                need_to_buy_qty = qty
                pantry_status = "missing"
                status_label = "Perlu dibeli"
                buy_price = est_price

            total_cost += est_price
            missing_cost += buy_price

            evaluated.append(
                {
                    "name": name,
                    "quantity": qty,
                    "unit": unit,
                    "category": clean_text(ing.get("category"), 80) or "Lainnya",
                    "estimated_price_idr": est_price,
                    "in_pantry": pantry_status == "available",
                    "pantry_status": pantry_status,
                    "status_label": status_label,
                    "pantry_stock_qty": pantry_stock_qty,
                    "pantry_unit": unit,
                    "need_to_buy_qty": need_to_buy_qty,
                    "buy_estimated_price_idr": buy_price,
                    "notes": clean_text(ing.get("notes"), 150) or "",
                }
            )

        serv = max(1, int(servings or 1))
        return {
            "ingredients": evaluated,
            "estimated_total_price_idr": total_cost,
            "estimated_missing_price_idr": missing_cost,
            "cost_per_serving": int(round(total_cost / serv)),
            "missing_cost_per_serving": int(round(missing_cost / serv)),
        }

    @staticmethod
    def _iconic_fallback_recipe(msg_lower: str, requested_servings: int | None, preferences: dict | None) -> dict | None:
        base_serv = requested_servings or (preferences or {}).get("default_servings", 2)
        if "rendang" in msg_lower:
            scale = base_serv / 4.0
            ings = [
                ("Daging sapi", round(500 * scale, 1), "gram", "Daging", "potong kotak rendang"),
                ("Santan", round(500 * scale, 1), "ml", "Bahan kering", "santan kental & encer"),
                ("Cabai merah", round(100 * scale, 1), "gram", "Bumbu dan rempah", "haluskan"),
                ("Bawang merah", round(100 * scale, 1), "gram", "Bumbu dan rempah", "haluskan"),
                ("Bawang putih", round(50 * scale, 1), "gram", "Bumbu dan rempah", "haluskan"),
                ("Jahe", round(30 * scale, 1), "gram", "Bumbu dan rempah", "haluskan"),
                ("Lengkuas", round(30 * scale, 1), "gram", "Bumbu dan rempah", "memarkan"),
                ("Serai", max(1, round(2 * scale)), "batang", "Bumbu dan rempah", "memarkan"),
                ("Daun jeruk", max(2, round(5 * scale)), "lembar", "Bumbu dan rempah", ""),
                ("Daun salam", max(1, round(3 * scale)), "lembar", "Bumbu dan rempah", ""),
            ]
            return {
                "dish_name": "Rendang Sapi Khas Padang",
                "description": f"Rendang daging sapi empuk berbumbu rempah Nusantara yang dimasak perlahan bersama santan hingga cokelat pekat untuk {base_serv} porsi.",
                "servings": base_serv,
                "ingredients": [{"name": n, "quantity": q, "unit": u, "category": c, "notes": nt} for n, q, u, c, nt in ings],
                "steps": [
                    {"step_number": 1, "instruction": "Haluskan cabai merah, bawang merah, bawang putih, dan jahe, lalu tumis bersama lengkuas, serai, daun jeruk, dan daun salam hingga harum.", "estimated_minutes": 10},
                    {"step_number": 2, "instruction": "Masukkan potongan daging sapi, aduk hingga berubah warna lalu tuangkan santan secara bertahap.", "estimated_minutes": 15},
                    {"step_number": 3, "instruction": "Masak dengan api kecil sambil sesekali diaduk hingga santan menyusut, berminyak, dan bumbu meresap cokelat keemasan.", "estimated_minutes": 60},
                ],
                "tips": [
                    "Gunakan api kecil saat santan mulai mengental agar bagian dasar tidak gosong.",
                    "Daging has dalam atau sandung lamur membuat tekstur rendang lebih empuk dan gurih.",
                ],
            }
        if "cheesecake" in msg_lower:
            scale = base_serv / 4.0
            ings = [
                ("Cream cheese", round(250 * scale, 1), "gram", "Produk susu", "suhu ruang"),
                ("Biskuit marie", round(120 * scale, 1), "gram", "Bahan kering", "hancurkan halus untuk crust"),
                ("Mentega", round(60 * scale, 1), "gram", "Produk susu", "lelehkan"),
                ("Gula pasir", round(80 * scale, 1), "gram", "Bahan kering", ""),
                ("Telur ayam", max(1, round(2 * scale)), "pcs", "Lainnya", ""),
                ("Susu cair UHT", round(100 * scale, 1), "ml", "Produk susu", ""),
                ("Buah stroberi", round(80 * scale, 1), "gram", "Buah-buahan", "garnish"),
            ]
            return {
                "dish_name": "Cheesecake Klasik Lembut",
                "description": f"Cheesecake panggang bertekstur lembut creamy dengan dasar biskuit renyah dan topping buah segar untuk {base_serv} porsi.",
                "servings": base_serv,
                "ingredients": [{"name": n, "quantity": q, "unit": u, "category": c, "notes": nt} for n, q, u, c, nt in ings],
                "steps": [
                    {"step_number": 1, "instruction": "Campurkan remahan biskuit dan mentega leleh, padatkan di dasar loyang lalu dinginkan 15 menit.", "estimated_minutes": 15},
                    {"step_number": 2, "instruction": "Kocok cream cheese dan gula pasir hingga lembut, masukkan telur satu per satu lalu susu cair.", "estimated_minutes": 10},
                    {"step_number": 3, "instruction": "Tuang ke atas crust, panggang metode au bain-marie 160°C selama 45 menit, dinginkan sebelum disajikan.", "estimated_minutes": 45},
                ],
                "tips": [
                    "Pastikan cream cheese berada di suhu ruang sebelum dikocok agar adonan tidak bergerindil.",
                    "Dinginkan minimal 3 jam di kulkas setelah dipanggang agar potongannya rapi.",
                ],
            }
        if "soto" in msg_lower:
            scale = base_serv / 4.0
            ings = [
                ("Dada ayam", round(400 * scale, 1), "gram", "Daging", ""),
                ("Bawang merah", round(50 * scale, 1), "gram", "Bumbu dan rempah", ""),
                ("Bawang putih", round(30 * scale, 1), "gram", "Bumbu dan rempah", ""),
                ("Kunyit", round(20 * scale, 1), "gram", "Bumbu dan rempah", ""),
                ("Jahe", round(15 * scale, 1), "gram", "Bumbu dan rempah", ""),
                ("Serai", max(1, round(2 * scale)), "batang", "Bumbu dan rempah", ""),
                ("Daun jeruk", max(2, round(4 * scale)), "lembar", "Bumbu dan rempah", ""),
                ("Telur ayam", max(1, round(2 * scale)), "pcs", "Lainnya", "rebus"),
            ]
            return {
                "dish_name": "Soto Ayam Kuning Gurih",
                "description": f"Soto ayam berkuah kuning harum kunyit dan serai lengkap dengan suwiran ayam dan telur rebus untuk {base_serv} porsi.",
                "servings": base_serv,
                "ingredients": [{"name": n, "quantity": q, "unit": u, "category": c, "notes": nt} for n, q, u, c, nt in ings],
                "steps": [
                    {"step_number": 1, "instruction": "Rebus dada ayam hingga matang, angkat dan suwir dagingnya; simpan air kaldu.", "estimated_minutes": 20},
                    {"step_number": 2, "instruction": "Tumis bumbu halus (bawang merah, bawang putih, kunyit, jahe) dengan serai dan daun jeruk hingga wangi.", "estimated_minutes": 8},
                    {"step_number": 3, "instruction": "Masukkan tumisan bumbu ke dalam kaldu, didihkan, lalu sajikan bersama suwiran ayam dan telur.", "estimated_minutes": 10},
                ],
                "tips": ["Tambahkan perasan jeruk nipis saat penyajian agar kuah lebih segar."],
            }
        if "ayam" in msg_lower and ("tepung" in msg_lower or "panggang" in msg_lower or "crispy" in msg_lower or "goreng" in msg_lower):
            scale = base_serv / 4.0
            ings = [
                ("Dada ayam", round(500 * scale, 1), "gram", "Daging", "potong fillet"),
                ("Tepung terigu", round(150 * scale, 1), "gram", "Bahan kering", ""),
                ("Tepung maizena", round(40 * scale, 1), "gram", "Bahan kering", "agar renyah"),
                ("Bawang putih", round(25 * scale, 1), "gram", "Bumbu dan rempah", "haluskan"),
                ("Telur ayam", max(1, round(1 * scale)), "pcs", "Lainnya", "kocok lepas"),
                ("Lada bubuk", round(1 * scale, 1), "sendok teh", "Bumbu dan rempah", ""),
                ("Garam", round(1 * scale, 1), "sendok teh", "Bumbu dan rempah", ""),
                ("Minyak goreng", round(50 * scale, 1), "ml", "Bahan kering", "olesan panggang/goreng"),
            ]
            return {
                "dish_name": "Ayam Panggang Tepung Renyah",
                "meal_type": "Makan siang",
                "difficulty": "Mudah",
                "description": f"Ayam fillet berbalut tepung berbumbu gurih yang dipanggang hingga kuning keemasan dan renyah untuk {base_serv} porsi.",
                "servings": base_serv,
                "ingredients": [{"name": n, "quantity": q, "unit": u, "category": c, "notes": nt} for n, q, u, c, nt in ings],
                "steps": [
                    {"step_number": 1, "instruction": "Marinasi potongan ayam dengan bawang putih halus, garam, dan lada selama 15 menit.", "estimated_minutes": 15},
                    {"step_number": 2, "instruction": "Celupkan ayam ke kocokan telur lalu gulingkan ke campuran tepung terigu dan maizena berbumbu.", "estimated_minutes": 8},
                    {"step_number": 3, "instruction": "Oles tipis minyak lalu panggang di oven atau air fryer suhu 200°C selama 22 menit hingga keemasan.", "estimated_minutes": 22},
                ],
                "tips": ["Balik ayam di pertengahan waktu memanggang agar kedua sisi matang dan renyah merata."],
            }
        if "nasi goreng" in msg_lower:
            scale = base_serv / 2.0
            ings = [
                ("Nasi putih", round(400 * scale, 1), "gram", "Bahan kering", "nasi pera dingin"),
                ("Telur ayam", max(1, round(2 * scale)), "pcs", "Lainnya", ""),
                ("Bawang merah", round(30 * scale, 1), "gram", "Bumbu dan rempah", "iris tipis"),
                ("Bawang putih", round(15 * scale, 1), "gram", "Bumbu dan rempah", "cincang"),
                ("Kecap manis", round(2 * scale, 1), "sendok makan", "Bumbu dan rempah", ""),
                ("Saus tiram", round(1 * scale, 1), "sendok makan", "Bumbu dan rempah", ""),
                ("Daun bawang", round(2 * scale, 1), "batang", "Sayuran", "iris"),
            ]
            return {
                "dish_name": "Nasi Goreng Kampung Spesial",
                "meal_type": "Makan malam",
                "difficulty": "Mudah",
                "description": f"Nasi goreng gurih aromatik tumisan bawang dan kecap manis disajikan hangat dengan telur mata sapi untuk {base_serv} porsi.",
                "servings": base_serv,
                "ingredients": [{"name": n, "quantity": q, "unit": u, "category": c, "notes": nt} for n, q, u, c, nt in ings],
                "steps": [
                    {"step_number": 1, "instruction": "Tumis bawang putih dan bawang merah hingga harum keemasan, lalu masukkan telur orak-arik.", "estimated_minutes": 4},
                    {"step_number": 2, "instruction": "Masukkan nasi putih, kecap manis, saus tiram, dan garam lalu aduk cepat di api besar.", "estimated_minutes": 6},
                    {"step_number": 3, "instruction": "Tambahkan irisan daun bawang, aduk sebentar, dan sajikan hangat.", "estimated_minutes": 2},
                ],
                "tips": ["Gunakan nasi sisa semalam atau nasi dingin agar butiran nasi terpisah sempurna."],
            }
        if "mie goreng" in msg_lower or "bakmi goreng" in msg_lower:
            scale = base_serv / 2.0
            ings = [
                ("Mie telur", round(200 * scale, 1), "gram", "Bahan kering", "rebus tiriskan"),
                ("Dada ayam", round(120 * scale, 1), "gram", "Daging", "iris dadu"),
                ("Sawi hijau", round(100 * scale, 1), "gram", "Sayuran", "potong"),
                ("Telur ayam", max(1, round(2 * scale)), "pcs", "Lainnya", ""),
                ("Bawang putih", round(15 * scale, 1), "gram", "Bumbu dan rempah", ""),
                ("Kecap manis", round(2 * scale, 1), "sendok makan", "Bumbu dan rempah", ""),
            ]
            return {
                "dish_name": "Mie Goreng Jawa Spesial",
                "meal_type": "Makan malam",
                "difficulty": "Mudah",
                "description": f"Mie goreng tumis wajan berbumbu bawang putih dan kecap manis dengan potongan ayam dan sawi untuk {base_serv} porsi.",
                "servings": base_serv,
                "ingredients": [{"name": n, "quantity": q, "unit": u, "category": c, "notes": nt} for n, q, u, c, nt in ings],
                "steps": [
                    {"step_number": 1, "instruction": "Rebus mie hingga kenyal, tiriskan lalu lumuri sedikit minyak dan kecap manis.", "estimated_minutes": 6},
                    {"step_number": 2, "instruction": "Tumis bawang putih dan ayam hingga matang, masukkan telur dan sawi hijau.", "estimated_minutes": 6},
                    {"step_number": 3, "instruction": "Masukkan mie, aduk rata dengan bumbu hingga harum dan sajikan hangat.", "estimated_minutes": 5},
                ],
                "tips": ["Masak dengan api besar sebentar di akhir untuk aroma smokey khas mie goreng."],
            }
        return None

    @staticmethod
    def chat_cooking_assistant(
        user_id: int | None,
        message: str,
        owned_ingredients: list,
        preferences: dict | None = None,
        history: list[dict] | None = None,
    ) -> dict:
        """Interactive AI chef chat returning required ingredients, pantry sufficiency, and 4 IDR cost metrics."""
        msg_clean = clean_text(message, 600)
        if not msg_clean:
            raise ValueError("Pesan tidak boleh kosong.")

        owned_names_display = [
            getattr(x, "name", x) if not isinstance(x, dict) else x.get("name", "")
            for x in (owned_ingredients or [])
        ]
        provider, provider_name, model_name = AIService._get_provider()
        start = time.perf_counter()

        if provider is not None:
            system_prompt = (
                "Anda adalah Asisten Chef & Perencana Belanja Dapur PantryAI berbahasa Indonesia. "
                "Ketika pengguna ingin membuat suatu masakan/kue/minuman, jawab dengan ramah dalam format JSON valid. "
                "Sertakan daftar bahan lengkap yang dibutuhkan beserta takaran, langkah memasak, tips chef, dan estimasi harga pasar wajar di Indonesia (Rupiah/IDR, integer). "
                "Hormati preferensi diet dan alergi pengguna. Jika pengguna memiliki alergi terhadap suatu bahan, jangan rekomendasikan bahan tersebut."
            )
            compact_history = []
            for h in (history or [])[-6:]:
                if isinstance(h, dict) and h.get("role") in ("user", "assistant"):
                    compact_history.append({"role": h["role"], "text": clean_text(h.get("text"), 300)})

            user_prompt = json.dumps(
                {
                    "user_request": msg_clean,
                    "conversation_history": compact_history,
                    "owned_pantry_ingredients": owned_names_display,
                    "user_preferences": preferences or {},
                    "required_json_schema": {
                        "reply": "Penjelasan ramah dan ringkas untuk pengguna",
                        "dish_name": "Nama hidangan yang ingin dibuat",
                        "servings": 2,
                        "ingredients": [
                            {
                                "name": "Nama bahan",
                                "quantity": 250,
                                "unit": "gram",
                                "category": "Daging",
                                "estimated_price_idr": 15000,
                                "notes": "catatan singkat",
                            }
                        ],
                        "steps": [{"step_number": 1, "instruction": "Langkah memasak"}],
                        "cooking_tips": ["Tips singkat memasak"],
                    },
                },
                ensure_ascii=False,
            )

            try:
                raw = provider.complete_json(system_prompt, user_prompt)
                if isinstance(raw, dict) and raw.get("reply"):
                    allergies = [normalize_ingredient_name(a) for a in (preferences or {}).get("allergies", [])]
                    cleaned_raw_ings = []
                    for ing in raw.get("ingredients") or []:
                        if not isinstance(ing, dict):
                            continue
                        name = clean_text(ing.get("name"), 120)
                        if not name or any(al in normalize_ingredient_name(name) for al in allergies if al):
                            continue
                        try:
                            qty = round(max(0.1, float(ing.get("quantity", 1))), 2)
                        except (TypeError, ValueError):
                            qty = 1.0
                        unit = clean_text(ing.get("unit"), 30) or "pcs"
                        try:
                            price = max(500, int(float(ing.get("estimated_price_idr", 0))))
                        except (TypeError, ValueError):
                            price = AIService._estimate_fallback_price_idr(name, qty, unit)
                        cleaned_raw_ings.append(
                            {
                                "name": name,
                                "quantity": qty,
                                "unit": unit,
                                "category": clean_text(ing.get("category"), 80) or "Lainnya",
                                "estimated_price_idr": price,
                                "notes": clean_text(ing.get("notes"), 150) or "",
                            }
                        )

                    servings_val = max(1, int(raw.get("servings") or 2)) if str(raw.get("servings", "")).isdigit() else 2
                    eval_res = AIService.evaluate_ingredients_with_pantry(cleaned_raw_ings, owned_ingredients, servings=servings_val)

                    latency = int((time.perf_counter() - start) * 1000)
                    AIService._log_usage(user_id, "ai_chat", provider_name, model_name, False, True, latency)
                    return {
                        "reply": clean_text(raw.get("reply"), 1500),
                        "dish_name": clean_text(raw.get("dish_name"), 150) or msg_clean,
                        "servings": servings_val,
                        "steps": raw.get("steps") or [],
                        "cooking_tips": [clean_text(t, 250) for t in (raw.get("cooking_tips") or []) if clean_text(t, 250)][:4],
                        "price_note": "Estimasi perkiraan harga bahan lokal (bukan harga pasar real-time).",
                        "used_fallback": False,
                        "provider": provider_name,
                        **eval_res,
                    }
            except Exception as exc:
                latency = int((time.perf_counter() - start) * 1000)
                AIService._log_usage(user_id, "ai_chat", provider_name, model_name, True, False, latency, str(exc))

        # Smart Database + Culinary Fallback
        msg_lower = msg_clean.lower()
        serv_match = re.search(r"(\d+)\s*(?:orang|porsi)", msg_lower)
        requested_servings = max(1, min(24, int(serv_match.group(1)))) if serv_match else None

        curated = Recipe.query.filter_by(is_curated=True).all()
        stop_words = {
            "buatkan", "buat", "resep", "untuk", "orang", "porsi", "yang",
            "saya", "mau", "ingin", "bikin", "dengan", "dan", "dari", "cara",
            "membuat", "masak", "makan", "tolong", "menu", "hidangan", "yang",
            "bisa", "pakai", "apa", "gimana", "bagaimana", "estimasi", "harga",
        }
        query_words = [w for w in re.findall(r"[a-z]{3,}", msg_lower) if w not in stop_words]
        best_recipe = None
        best_score = 0
        for r in curated:
            r_dict = AIService._recipe_model_to_dict(r)
            if not _respects_preferences(r_dict, preferences):
                continue
            title_lower = (r.title or "").lower()
            desc_lower = (r.description or "").lower()
            score = sum(3 if w in title_lower else 1 for w in query_words if w in title_lower or w in desc_lower)
            if score > best_score:
                best_score = score
                best_recipe = r

        iconic = AIService._iconic_fallback_recipe(msg_lower, requested_servings, preferences)
        if iconic and best_score < 6:
            dish_name = iconic["dish_name"]
            servings = iconic["servings"]
            raw_ings = iconic["ingredients"]
            steps = iconic["steps"]
            tips = iconic["tips"]
            reply = f"Untuk membuat {dish_name} ({servings} porsi), berikut daftar bahan lengkap, kecocokan stok pantry, serta estimasi biayanya:"
        elif best_recipe:
            dish_name = best_recipe.title
            servings = requested_servings or best_recipe.servings
            scale = servings / (best_recipe.servings or 2)
            reply = f"Untuk membuat {dish_name} ({servings} porsi), berikut rincian bahan yang diperlukan beserta kecocokan stok pantry dan estimasi biayanya:"
            raw_ings = [
                {
                    "name": ri.name,
                    "quantity": round(max(0.1, (ri.quantity or 1.0) * scale), 2),
                    "unit": ri.unit,
                    "category": ri.ingredient.category_name if ri.ingredient else "Lainnya",
                    "notes": ri.notes or "",
                }
                for ri in best_recipe.ingredients
            ]
            steps = [{"step_number": st.step_number, "instruction": st.instruction} for st in best_recipe.steps]
            tips = [st.instruction for st in best_recipe.steps[:3]]
        else:
            dish_name = msg_clean[:80].title()
            servings = requested_servings or (preferences or {}).get("default_servings", 2)
            reply = f"Berikut perkiraan bahan dan estimasi biaya untuk membuat \"{dish_name}\" ({servings} porsi):"
            raw_ings = [
                {"name": "Bahan utama pilihan", "quantity": 250 * servings, "unit": "gram", "category": "Lainnya", "notes": ""},
                {"name": "Bawang putih", "quantity": 3, "unit": "siung", "category": "Bumbu dan rempah", "notes": ""},
                {"name": "Bawang merah", "quantity": 4, "unit": "siung", "category": "Bumbu dan rempah", "notes": ""},
                {"name": "Minyak goreng", "quantity": 2, "unit": "sendok makan", "category": "Bahan kering", "notes": ""},
                {"name": "Garam & kaldu", "quantity": 1, "unit": "sendok teh", "category": "Bumbu dan rempah", "notes": ""},
            ]
            steps = AIService.generate_cooking_instructions(dish_name, raw_ings)
            tips = [
                "Siapkan bahan utama dan bumbu iris terlebih dahulu agar proses masak lebih cepat.",
                "Sesuaikan takaran bumbu dengan selera keluarga Anda.",
            ]

        eval_res = AIService.evaluate_ingredients_with_pantry(raw_ings, owned_ingredients, servings=servings)
        latency = int((time.perf_counter() - start) * 1000)
        AIService._log_usage(user_id, "ai_chat", "fallback", "culinary-price-estimator", True, True, latency)
        return {
            "reply": reply,
            "dish_name": dish_name,
            "servings": servings,
            "steps": steps,
            "cooking_tips": tips,
            "price_note": "Estimasi perkiraan harga bahan lokal (bukan harga pasar real-time).",
            "used_fallback": True,
            "provider": "fallback",
            **eval_res,
        }
