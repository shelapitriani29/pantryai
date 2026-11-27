from sqlalchemy import or_
from app.extensions import db
from app.models import (
    CookingStep,
    FavoriteRecipe,
    PantryItem,
    Recipe,
    RecipeCategory,
    RecipeHistory,
    RecipeIngredient,
    UserPreference,
)
from app.services.ai_service import AIService
from app.services.pantry_service import PantryService
from app.utils.helpers import resolve_recipe_image, slugify
from app.utils.validators import clean_text, normalize_ingredient_name


class RecipeService:
    @staticmethod
    def get_user_preferences_dict(user_id: int) -> dict:
        pref = UserPreference.query.filter_by(user_id=user_id).first()
        if not pref:
            return {
                "is_vegetarian": False,
                "is_vegan": False,
                "is_halal": True,
                "gluten_free": False,
                "low_sugar": False,
                "non_spicy": False,
                "allergies": [],
                "dietary_notes": "",
                "default_servings": 2,
            }
        return pref.to_dict()

    @staticmethod
    def save_generated_recipe(user_id: int, recipe_data: dict, match_percentage: int | None = None) -> Recipe:
        existing_id = recipe_data.get("existing_recipe_id")
        if existing_id:
            existing = db.session.get(Recipe, int(existing_id))
            if existing and (existing.is_curated or existing.user_id == user_id):
                RecipeService.log_history(user_id, existing.id, "generated", match_percentage=match_percentage)
                return existing

        meal_type = recipe_data.get("meal_type") or "Makan siang"
        cat_obj = RecipeCategory.query.filter_by(name=meal_type).first()
        title = clean_text(recipe_data.get("title"), 180)
        recipe = Recipe(
            user_id=user_id,
            category_id=cat_obj.id if cat_obj else None,
            title=title,
            slug=slugify(title),
            description=clean_text(recipe_data.get("description"), 1500),
            meal_type=meal_type,
            prep_time_minutes=int(recipe_data.get("prep_time_minutes") or 10),
            cook_time_minutes=int(recipe_data.get("cook_time_minutes") or 20),
            difficulty=recipe_data.get("difficulty") or "Mudah",
            servings=int(recipe_data.get("servings") or 2),
            image_url=resolve_recipe_image(recipe_data.get("image_url"), meal_type, title),
            nutrition_is_estimated=True,
            source="ai",
            is_curated=False,
        )
        recipe.nutrition_info = recipe_data.get("nutrition_info")
        recipe.dietary_tags = recipe_data.get("dietary_tags") or []
        db.session.add(recipe)
        db.session.flush()

        for idx, ing in enumerate(recipe_data.get("ingredients") or []):
            ing_name = clean_text(ing.get("name"), 120)
            if not ing_name:
                continue
            master = PantryService.resolve_or_create_ingredient(
                ing_name,
                "Lainnya",
                clean_text(ing.get("unit"), 30) or "pcs",
            )
            ri = RecipeIngredient(
                recipe_id=recipe.id,
                ingredient_id=master.id,
                name=ing_name,
                quantity=float(ing.get("quantity") or 1.0),
                unit=clean_text(ing.get("unit"), 30) or "pcs",
                notes=clean_text(ing.get("notes"), 200) or None,
                is_optional=bool(ing.get("is_optional", False)),
                sort_order=idx + 1,
            )
            db.session.add(ri)

        for idx, st in enumerate(recipe_data.get("steps") or []):
            instruction = clean_text(st.get("instruction"), 1200)
            if not instruction:
                continue
            step = CookingStep(
                recipe_id=recipe.id,
                step_number=int(st.get("step_number") or (idx + 1)),
                instruction=instruction,
                estimated_minutes=st.get("estimated_minutes"),
            )
            db.session.add(step)

        db.session.commit()
        RecipeService.log_history(user_id, recipe.id, "generated", match_percentage=match_percentage)
        return recipe

    @staticmethod
    def log_history(user_id: int, recipe_id: int, action_type: str, match_percentage: int | None = None) -> RecipeHistory:
        entry = RecipeHistory(
            user_id=user_id,
            recipe_id=recipe_id,
            action_type=action_type,
            match_percentage=match_percentage,
        )
        if action_type == "cooked":
            entry.mark_cooked()
        db.session.add(entry)
        db.session.commit()
        return entry

    @staticmethod
    def get_recipe_for_user(user_id: int, recipe_id: int) -> Recipe:
        recipe = db.session.get(Recipe, recipe_id)
        if not recipe:
            raise LookupError("Resep tidak ditemukan.")
        if not recipe.is_curated and recipe.user_id != user_id:
            raise PermissionError("Anda tidak memiliki akses ke resep ini.")
        return recipe

    @staticmethod
    def compute_recipe_pantry_status(user_id: int, recipe: Recipe) -> dict:
        pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
        owned_names = [p.name for p in pantry_items]
        recipe_ings = [
            {
                "id": ri.id,
                "name": ri.name,
                "quantity": ri.quantity,
                "unit": ri.unit,
                "notes": ri.notes or "",
                "is_optional": ri.is_optional,
                "category": ri.ingredient.category_name if ri.ingredient else "Lainnya",
            }
            for ri in recipe.ingredients
        ]
        match_data = AIService.calculate_ingredient_match(recipe_ings, owned_names)
        avail_norms = {normalize_ingredient_name(x["name"]) for x in match_data["available_ingredients"]}
        detailed_ings = []
        for ing in recipe_ings:
            ing["is_available"] = normalize_ingredient_name(ing["name"]) in avail_norms
            detailed_ings.append(ing)
        return {
            "match_percentage": match_data["match_percentage"],
            "ingredients": detailed_ings,
            "missing_ingredients": [i for i in detailed_ings if not i["is_available"]],
        }

    @staticmethod
    def toggle_favorite(user_id: int, recipe_id: int) -> bool:
        RecipeService.get_recipe_for_user(user_id, recipe_id)
        fav = FavoriteRecipe.query.filter_by(user_id=user_id, recipe_id=recipe_id).first()
        if fav:
            db.session.delete(fav)
            db.session.commit()
            return False
        db.session.add(FavoriteRecipe(user_id=user_id, recipe_id=recipe_id))
        db.session.commit()
        return True

    @staticmethod
    def is_favorite(user_id: int, recipe_id: int) -> bool:
        return FavoriteRecipe.query.filter_by(user_id=user_id, recipe_id=recipe_id).first() is not None

    @staticmethod
    def mark_as_cooked(user_id: int, recipe_id: int, deduct_pantry: bool = False) -> dict:
        recipe = RecipeService.get_recipe_for_user(user_id, recipe_id)
        RecipeService.log_history(user_id, recipe.id, "cooked")
        deducted = 0
        if deduct_pantry:
            pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
            for ri in recipe.ingredients:
                ri_norm = normalize_ingredient_name(ri.name)
                for p in pantry_items:
                    p_norm = normalize_ingredient_name(p.name)
                    if p_norm == ri_norm or (len(p_norm) >= 3 and p_norm in ri_norm):
                        if p.unit == ri.unit and p.quantity > ri.quantity:
                            p.quantity = round(p.quantity - ri.quantity, 2)
                        elif p.quantity <= ri.quantity:
                            p.is_low_stock = True
                        deducted += 1
                        break
            db.session.commit()
        return {"cooked": True, "deducted_count": deducted}

    @staticmethod
    def get_dashboard_recommendations(user_id: int, limit: int = 4) -> list[dict]:
        pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
        owned = [p.name for p in pantry_items]
        prefs = RecipeService.get_user_preferences_dict(user_id)
        candidates = (
            Recipe.query.filter(or_(Recipe.is_curated.is_(True), Recipe.user_id == user_id))
            .order_by(Recipe.is_curated.desc(), Recipe.created_at.desc())
            .limit(25)
            .all()
        )
        results = []
        for r in candidates:
            r_dict = AIService._recipe_model_to_dict(r)
            match = AIService.calculate_ingredient_match(r_dict["ingredients"], owned)
            from app.services.ai_service import _respects_preferences
            if not _respects_preferences(r_dict, prefs):
                continue
            results.append(
                {
                    "recipe": r,
                    "match_percentage": match["match_percentage"],
                    "image_url": resolve_recipe_image(r.image_url, r.meal_type, r.title),
                }
            )
        results.sort(key=lambda x: x["match_percentage"], reverse=True)
        return results[:limit]
