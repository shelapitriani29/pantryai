from collections import defaultdict
from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required
from app.extensions import limiter
from app.models import MealPlan
from app.services.meal_plan_service import MealPlanService
from app.utils.helpers import resolve_recipe_image
from app.utils.validators import clean_text, parse_positive_int

meal_plan_bp = Blueprint("meal_plan", __name__)


@meal_plan_bp.route("/meal-planner")
@login_required
def meal_planner_page():
    plans = MealPlan.query.filter_by(user_id=current_user.id).order_by(MealPlan.created_at.desc()).all()
    active_plan_id = request.args.get("plan_id", type=int)
    active_plan = None
    if active_plan_id:
        active_plan = MealPlan.query.filter_by(id=active_plan_id, user_id=current_user.id).first()
    if not active_plan and plans:
        active_plan = plans[0]

    grouped_days = defaultdict(list)
    if active_plan:
        for item in active_plan.items:
            grouped_days[item.day_number].append(item)

    return render_template(
        "meal_planner/index.html",
        plans=plans,
        active_plan=active_plan,
        grouped_days=dict(sorted(grouped_days.items())),
        resolve_recipe_image=resolve_recipe_image,
    )


@meal_plan_bp.route("/api/meal-plans/generate", methods=["POST"])
@login_required
@limiter.limit("20 per hour")
def api_generate_meal_plan():
    payload = request.get_json(silent=True) or {}
    duration = parse_positive_int(payload.get("duration_days"), default=7, min_val=3, max_val=30)
    if duration not in (3, 7, 14, 30):
        duration = 7
    servings = parse_positive_int(payload.get("servings"), default=2, min_val=1, max_val=16)
    max_cook = parse_positive_int(payload.get("max_cook_time"), default=45, min_val=15, max_val=180)
    budget_raw = payload.get("budget_idr")
    budget_idr = int(budget_raw) if str(budget_raw or "").isdigit() and int(budget_raw) > 0 else None
    include_snack = bool(payload.get("include_snack", True))
    title = clean_text(payload.get("title"), 160) or f"Rencana Makan {duration} Hari"

    plan = MealPlanService.create_ai_meal_plan(
        user_id=current_user.id,
        title=title,
        duration_days=duration,
        servings=servings,
        budget_idr=budget_idr,
        max_cook_time=max_cook,
        include_snack=include_snack,
    )
    return jsonify({"ok": True, "plan_id": plan.id, "message": f"{plan.title} berhasil dibuat!"}), 201


@meal_plan_bp.route("/api/meal-plans/<int:plan_id>/regenerate", methods=["POST"])
@login_required
def api_regenerate_plan(plan_id: int):
    try:
        new_plan = MealPlanService.regenerate_plan(current_user.id, plan_id)
        return jsonify({"ok": True, "plan_id": new_plan.id, "message": "Meal plan berhasil dibuat ulang!"})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@meal_plan_bp.route("/api/meal-plans/<int:plan_id>/items/<int:item_id>/swap", methods=["POST"])
@login_required
def api_swap_meal_item(plan_id: int, item_id: int):
    try:
        item = MealPlanService.swap_single_meal(current_user.id, plan_id, item_id)
        return jsonify(
            {
                "ok": True,
                "recipe_id": item.recipe_id,
                "recipe_title": item.recipe.title,
                "message": f"Menu diganti ke {item.recipe.title}.",
            }
        )
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@meal_plan_bp.route("/api/meal-plans/<int:plan_id>/shopping-list", methods=["POST"])
@login_required
def api_plan_to_shopping_list(plan_id: int):
    try:
        added = MealPlanService.generate_shopping_list_from_plan(current_user.id, plan_id)
        return jsonify(
            {
                "ok": True,
                "added_count": added,
                "message": f"{added} bahan dari meal plan ditambahkan ke Daftar Belanja.",
            }
        )
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@meal_plan_bp.route("/api/meal-plans/<int:plan_id>", methods=["DELETE"])
@login_required
def api_delete_plan(plan_id: int):
    try:
        MealPlanService.delete_plan(current_user.id, plan_id)
        return jsonify({"ok": True, "message": "Meal plan berhasil dihapus."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
