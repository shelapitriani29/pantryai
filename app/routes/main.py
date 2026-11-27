from collections import Counter
from datetime import date, datetime
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from app.extensions import db
from app.models import FavoriteRecipe, MealPlan, MealPlanItem, PantryItem, Recipe, RecipeHistory, ShoppingList, ShoppingListItem, UserPreference
from app.services.pantry_service import PantryService
from app.services.recipe_service import RecipeService
from app.utils.helpers import resolve_recipe_image
from app.utils.validators import clean_text, parse_positive_int

main_bp = Blueprint("main", __name__)


def _greeting_text() -> str:
    hour = datetime.now().hour
    if hour < 11:
        return "Selamat Pagi"
    if hour < 15:
        return "Selamat Siang"
    if hour < 18:
        return "Selamat Sore"
    return "Selamat Malam"


@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@main_bp.route("/dashboard")
@login_required
def dashboard():
    pantry_summary = PantryService.get_pantry_summary(current_user.id)
    favorites_count = FavoriteRecipe.query.filter_by(user_id=current_user.id).count()
    total_recipes_count = Recipe.query.filter(
        or_(Recipe.is_curated.is_(True), Recipe.user_id == current_user.id)
    ).count()
    recommendations = RecipeService.get_dashboard_recommendations(current_user.id, limit=4)

    user_pantry_all = PantryItem.query.filter_by(user_id=current_user.id).all()
    cat_counter = Counter(p.category or "Lainnya" for p in user_pantry_all)
    pantry_chart_labels = list(cat_counter.keys())
    pantry_chart_values = list(cat_counter.values())

    active_slist = ShoppingList.query.filter_by(user_id=current_user.id, is_active=True).order_by(ShoppingList.id.desc()).first()
    shopping_pending_items = []
    if active_slist:
        shopping_pending_items = [i for i in active_slist.items if not i.is_purchased]

    recent_history = (
        RecipeHistory.query.filter_by(user_id=current_user.id)
        .order_by(RecipeHistory.created_at.desc())
        .limit(5)
        .all()
    )

    today = date.today()
    latest_plan = (
        MealPlan.query.filter_by(user_id=current_user.id)
        .order_by(MealPlan.created_at.desc())
        .first()
    )
    planned_today = []
    if latest_plan:
        planned_today = (
            MealPlanItem.query.filter_by(meal_plan_id=latest_plan.id, plan_date=today)
            .order_by(MealPlanItem.id.asc())
            .all()
        )
        if not planned_today:
            planned_today = (
                MealPlanItem.query.filter_by(meal_plan_id=latest_plan.id, day_number=1)
                .order_by(MealPlanItem.id.asc())
                .all()
            )

    inspirations = (
        Recipe.query.filter_by(is_curated=True)
        .order_by(Recipe.id.desc())
        .limit(6)
        .all()
    )

    return render_template(
        "main/dashboard.html",
        greeting=_greeting_text(),
        pantry_summary=pantry_summary,
        favorites_count=favorites_count,
        total_recipes_count=total_recipes_count,
        pantry_chart_labels=pantry_chart_labels,
        pantry_chart_values=pantry_chart_values,
        shopping_pending_items=shopping_pending_items,
        recommendations=recommendations,
        recent_history=recent_history,
        latest_plan=latest_plan,
        planned_today=planned_today,
        inspirations=inspirations,
        resolve_recipe_image=resolve_recipe_image,
    )


@main_bp.route("/preferences", methods=["GET", "POST"])
@login_required
def preferences():
    pref = UserPreference.query.filter_by(user_id=current_user.id).first()
    if not pref:
        pref = UserPreference(user_id=current_user.id, is_halal=True, default_servings=2)
        db.session.add(pref)
        db.session.commit()

    if request.method == "POST":
        pref.is_vegetarian = bool(request.form.get("is_vegetarian"))
        pref.is_vegan = bool(request.form.get("is_vegan"))
        pref.is_halal = bool(request.form.get("is_halal"))
        pref.gluten_free = bool(request.form.get("gluten_free"))
        pref.low_sugar = bool(request.form.get("low_sugar"))
        pref.non_spicy = bool(request.form.get("non_spicy"))
        pref.default_servings = parse_positive_int(request.form.get("default_servings"), default=2, min_val=1, max_val=16)
        pref.dietary_notes = clean_text(request.form.get("dietary_notes"), 500) or None

        raw_allergies = request.form.get("allergies", "")
        pref.allergies = [a.strip() for a in raw_allergies.split(",") if a.strip()]
        db.session.commit()
        flash("Preferensi makanan & alergi berhasil disimpan. AI akan mematuhinya di setiap rekomendasi.", "success")
        return redirect(url_for("main.preferences"))

    return render_template("main/preferences.html", pref=pref)


@main_bp.route("/api/preferences", methods=["GET"])
@login_required
def api_get_preferences():
    return jsonify({"ok": True, "preferences": RecipeService.get_user_preferences_dict(current_user.id)})


@main_bp.route("/manifest.json")
def manifest():
    return send_from_directory(current_app.static_folder, "manifest.json", mimetype="application/manifest+json")


@main_bp.route("/sw.js")
def service_worker():
    resp = send_from_directory(current_app.static_folder + "/js", "sw.js", mimetype="application/javascript")
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp
