from datetime import date, timedelta
from app.extensions import db
from app.models import MealPlan, MealPlanItem, PantryItem, Recipe
from app.services.ai_service import AIService
from app.services.recipe_service import RecipeService
from app.services.shopping_service import ShoppingService
from app.utils.validators import clean_text, parse_positive_int


class MealPlanService:
    @staticmethod
    def create_ai_meal_plan(
        user_id: int,
        title: str,
        duration_days: int,
        servings: int,
        budget_idr: int | None,
        max_cook_time: int,
        include_snack: bool = True,
    ) -> MealPlan:
        if duration_days not in (3, 7, 14, 30):
            duration_days = 7

        pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
        owned = [p.name for p in pantry_items]
        prefs = RecipeService.get_user_preferences_dict(user_id)

        ai_result = AIService.generate_meal_plan(
            user_id=user_id,
            owned_ingredients=owned,
            duration_days=duration_days,
            servings=servings,
            budget_idr=budget_idr,
            max_cook_time=max_cook_time,
            include_snack=include_snack,
            preferences=prefs,
        )

        start = date.today()
        plan = MealPlan(
            user_id=user_id,
            title=clean_text(title, 160) or f"Meal Plan {duration_days} Hari",
            duration_days=duration_days,
            start_date=start,
            servings=parse_positive_int(servings, default=2, min_val=1, max_val=20),
            budget_idr=budget_idr,
            max_cook_time=max_cook_time,
        )
        plan.dietary_snapshot = prefs
        db.session.add(plan)
        db.session.flush()

        for day in ai_result.get("days", []):
            day_num = int(day["day_number"])
            plan_date = start + timedelta(days=day_num - 1)
            for entry in day.get("meals", []):
                recipe_dict = entry["recipe"]
                recipe_obj = RecipeService.save_generated_recipe(user_id, recipe_dict)
                item = MealPlanItem(
                    meal_plan_id=plan.id,
                    recipe_id=recipe_obj.id,
                    day_number=day_num,
                    plan_date=plan_date,
                    meal_slot=entry["meal_slot"],
                    servings=plan.servings,
                )
                db.session.add(item)

        db.session.commit()
        return plan

    @staticmethod
    def get_user_plan(user_id: int, plan_id: int) -> MealPlan:
        plan = MealPlan.query.filter_by(id=plan_id, user_id=user_id).first()
        if not plan:
            raise LookupError("Meal plan tidak ditemukan.")
        return plan

    @staticmethod
    def swap_single_meal(user_id: int, plan_id: int, item_id: int) -> MealPlanItem:
        plan = MealPlanService.get_user_plan(user_id, plan_id)
        item = MealPlanItem.query.filter_by(id=item_id, meal_plan_id=plan.id).first()
        if not item:
            raise LookupError("Slot menu tidak ditemukan.")

        pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
        owned = [p.name for p in pantry_items]
        prefs = RecipeService.get_user_preferences_dict(user_id)

        candidates = Recipe.query.filter_by(is_curated=True).all()
        from app.services.ai_service import _respects_preferences
        valid = []
        for r in candidates:
            if r.id == item.recipe_id:
                continue
            r_dict = AIService._recipe_model_to_dict(r, target_servings=plan.servings)
            if not _respects_preferences(r_dict, prefs):
                continue
            slot_match = 1 if r.meal_type == item.meal_slot else 0
            ing_match = AIService.calculate_ingredient_match(r_dict["ingredients"], owned)["match_percentage"]
            valid.append((slot_match * 50 + ing_match, r))

        if valid:
            valid.sort(key=lambda x: x[0], reverse=True)
            item.recipe_id = valid[0][1].id
            db.session.commit()
        return item

    @staticmethod
    def regenerate_plan(user_id: int, plan_id: int) -> MealPlan:
        old_plan = MealPlanService.get_user_plan(user_id, plan_id)
        title = old_plan.title
        duration = old_plan.duration_days
        servings = old_plan.servings
        budget = old_plan.budget_idr
        max_cook = old_plan.max_cook_time or 45
        has_snack = any(i.meal_slot == "Camilan" for i in old_plan.items)

        db.session.delete(old_plan)
        db.session.commit()

        return MealPlanService.create_ai_meal_plan(
            user_id=user_id,
            title=title,
            duration_days=duration,
            servings=servings,
            budget_idr=budget,
            max_cook_time=max_cook,
            include_snack=has_snack,
        )

    @staticmethod
    def delete_plan(user_id: int, plan_id: int) -> None:
        plan = MealPlanService.get_user_plan(user_id, plan_id)
        db.session.delete(plan)
        db.session.commit()

    @staticmethod
    def generate_shopping_list_from_plan(user_id: int, plan_id: int) -> int:
        plan = MealPlanService.get_user_plan(user_id, plan_id)
        all_ingredients = []
        for item in plan.items:
            scale = (item.servings or plan.servings or 2) / (item.recipe.servings or 2)
            for ri in item.recipe.ingredients:
                all_ingredients.append(
                    {
                        "name": ri.name,
                        "quantity": round((ri.quantity or 1.0) * scale, 2),
                        "unit": ri.unit,
                        "category": ri.ingredient.category_name if ri.ingredient else "Lainnya",
                        "recipe_id": item.recipe_id,
                    }
                )
        return ShoppingService.add_missing_from_recipes(user_id, all_ingredients)
