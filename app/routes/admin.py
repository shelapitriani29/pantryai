from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func
from app.extensions import db
from app.models import (
    AIActionLog,
    AIUsageLog,
    AppSetting,
    ChatRecipeImage,
    Conversation,
    CookingStep,
    IngredientCategory,
    MealPlan,
    PantryItem,
    Recipe,
    RecipeCategory,
    RecipeImage,
    RecipeIngredient,
    User,
)
from app.utils.decorators import admin_required
from app.utils.helpers import resolve_recipe_image, slugify
from app.utils.validators import DIFFICULTY_LEVELS, MEAL_TYPES, clean_text, parse_positive_int

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/")
@login_required
@admin_required
def dashboard():
    stats = {
        "total_users": User.query.count(),
        "total_pantry_items": PantryItem.query.count(),
        "total_recipes": Recipe.query.count(),
        "curated_recipes": Recipe.query.filter_by(is_curated=True).count(),
        "total_meal_plans": MealPlan.query.count(),
        "total_conversations": Conversation.query.count(),
        "total_ai_calls": AIUsageLog.query.count(),
        "ai_fallback_calls": AIUsageLog.query.filter_by(used_fallback=True).count(),
        "images_completed": RecipeImage.query.filter_by(generation_status="completed").count() + ChatRecipeImage.query.filter_by(generation_status="completed").count(),
        "images_failed": RecipeImage.query.filter_by(generation_status="failed").count() + ChatRecipeImage.query.filter_by(generation_status="failed").count(),
    }
    ai_by_action = (
        db.session.query(AIUsageLog.action, func.count(AIUsageLog.id))
        .group_by(AIUsageLog.action)
        .all()
    )
    recent_logs = AIUsageLog.query.order_by(AIUsageLog.created_at.desc()).limit(12).all()
    recent_agent_actions = AIActionLog.query.order_by(AIActionLog.created_at.desc()).limit(12).all()
    error_logs = AIUsageLog.query.filter_by(success=False).order_by(AIUsageLog.created_at.desc()).limit(8).all()
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        ai_by_action=ai_by_action,
        recent_logs=recent_logs,
        recent_agent_actions=recent_agent_actions,
        error_logs=error_logs,
    )


@admin_bp.route("/users", methods=["GET", "POST"])
@login_required
@admin_required
def users():
    if request.method == "POST":
        uid = request.form.get("user_id", type=int)
        action = request.form.get("action")
        user = db.session.get(User, uid) if uid else None
        if not user:
            flash("Pengguna tidak ditemukan.", "danger")
        elif user.id == current_user.id:
            flash("Anda tidak dapat mengubah status atau role akun Anda sendiri di sini.", "warning")
        elif action == "toggle_active":
            user.is_active_account = not user.is_active_account
            db.session.commit()
            flash(f"Status akun {user.email} diperbarui.", "success")
        elif action == "toggle_role":
            user.role = "admin" if user.role == "user" else "user"
            db.session.commit()
            flash(f"Role {user.email} diubah menjadi {user.role}.", "success")
        return redirect(url_for("admin.users"))

    # Explicitly select/render safe user fields only (never expose password_hash)
    all_users = User.query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=all_users)


@admin_bp.route("/categories", methods=["GET", "POST"])
@login_required
@admin_required
def categories():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add_ingredient_cat":
            name = clean_text(request.form.get("name"), 80)
            icon = clean_text(request.form.get("icon"), 60) or "fa-basket-shopping"
            if name and not IngredientCategory.query.filter_by(name=name).first():
                db.session.add(IngredientCategory(name=name, slug=slugify(name), icon=icon, sort_order=99))
                db.session.commit()
                flash(f"Kategori bahan '{name}' ditambahkan.", "success")
        elif action == "delete_ingredient_cat":
            cid = request.form.get("cat_id", type=int)
            cat = db.session.get(IngredientCategory, cid) if cid else None
            if cat:
                db.session.delete(cat)
                db.session.commit()
                flash("Kategori bahan dihapus.", "info")
        elif action == "add_recipe_cat":
            name = clean_text(request.form.get("name"), 80)
            desc = clean_text(request.form.get("description"), 255)
            icon = clean_text(request.form.get("icon"), 60) or "fa-utensils"
            if name and not RecipeCategory.query.filter_by(name=name).first():
                db.session.add(RecipeCategory(name=name, slug=slugify(name), description=desc, icon=icon, sort_order=99))
                db.session.commit()
                flash(f"Kategori resep '{name}' ditambahkan.", "success")
        elif action == "delete_recipe_cat":
            cid = request.form.get("cat_id", type=int)
            cat = db.session.get(RecipeCategory, cid) if cid else None
            if cat:
                db.session.delete(cat)
                db.session.commit()
                flash("Kategori resep dihapus.", "info")
        return redirect(url_for("admin.categories"))

    ing_cats = IngredientCategory.query.order_by(IngredientCategory.sort_order.asc(), IngredientCategory.name.asc()).all()
    rec_cats = RecipeCategory.query.order_by(RecipeCategory.sort_order.asc(), RecipeCategory.name.asc()).all()
    return render_template("admin/categories.html", ing_cats=ing_cats, rec_cats=rec_cats)


@admin_bp.route("/recipes", methods=["GET", "POST"])
@login_required
@admin_required
def recipes():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            title = clean_text(request.form.get("title"), 180)
            desc = clean_text(request.form.get("description"), 1000)
            meal_type = clean_text(request.form.get("meal_type"), 40) or "Makan siang"
            difficulty = clean_text(request.form.get("difficulty"), 30) or "Mudah"
            cook_time = parse_positive_int(request.form.get("cook_time_minutes"), 20, 1, 300)
            servings = parse_positive_int(request.form.get("servings"), 2, 1, 20)
            raw_ings = request.form.get("ingredients_text", "")
            raw_steps = request.form.get("steps_text", "")

            if title and desc:
                r = Recipe(
                    user_id=None,
                    title=title,
                    slug=slugify(title),
                    description=desc,
                    meal_type=meal_type if meal_type in MEAL_TYPES else "Makan siang",
                    prep_time_minutes=10,
                    cook_time_minutes=cook_time,
                    difficulty=difficulty if difficulty in DIFFICULTY_LEVELS else "Mudah",
                    servings=servings,
                    image_url=resolve_recipe_image(None, meal_type, title),
                    source="curated",
                    is_curated=True,
                )
                r.dietary_tags = ["Halal"]
                db.session.add(r)
                db.session.flush()

                for idx, line in enumerate(raw_ings.splitlines()):
                    parts = [p.strip() for p in line.split("|")]
                    if parts and parts[0]:
                        qty = float(parts[1]) if len(parts) > 1 and parts[1].replace(".", "", 1).isdigit() else 1.0
                        unit = parts[2] if len(parts) > 2 and parts[2] else "pcs"
                        db.session.add(
                            RecipeIngredient(
                                recipe_id=r.id,
                                name=clean_text(parts[0], 120),
                                quantity=qty,
                                unit=clean_text(unit, 30),
                                sort_order=idx + 1,
                            )
                        )

                for idx, line in enumerate(raw_steps.splitlines()):
                    text = clean_text(line, 1000)
                    if text:
                        db.session.add(CookingStep(recipe_id=r.id, step_number=idx + 1, instruction=text, estimated_minutes=5))

                db.session.commit()
                flash(f"Resep bawaan '{title}' berhasil ditambahkan.", "success")
        elif action == "delete":
            rid = request.form.get("recipe_id", type=int)
            rec = db.session.get(Recipe, rid) if rid else None
            if rec:
                db.session.delete(rec)
                db.session.commit()
                flash("Resep bawaan dihapus.", "info")
        return redirect(url_for("admin.recipes"))

    curated = Recipe.query.filter_by(is_curated=True).order_by(Recipe.id.desc()).all()
    return render_template(
        "admin/recipes.html",
        recipes=curated,
        meal_types=MEAL_TYPES,
        difficulties=DIFFICULTY_LEVELS,
        resolve_recipe_image=resolve_recipe_image,
    )


@admin_bp.route("/settings", methods=["GET", "POST"])
@login_required
@admin_required
def settings():
    if request.method == "POST":
        for setting in AppSetting.query.all():
            new_val = request.form.get(f"setting_{setting.key}")
            if new_val is not None:
                setting.value = clean_text(new_val, 500)
        db.session.commit()
        flash("Konfigurasi aplikasi berhasil disimpan.", "success")
        return redirect(url_for("admin.settings"))

    all_settings = AppSetting.query.order_by(AppSetting.key.asc()).all()
    return render_template("admin/settings.html", settings=all_settings)
