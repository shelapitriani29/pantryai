from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import or_
from app.ai.agent import PantryAgent
from app.ai.image_providers import ImageGenerationService
from app.extensions import db, limiter
from app.models import MealPlan, PantryItem, Recipe, ShoppingList, User, UserPreference
from app.services.ai_service import AIService
from app.services.chat_service import ChatService
from app.services.meal_plan_service import MealPlanService
from app.services.pantry_service import PantryService
from app.services.recipe_service import RecipeService
from app.services.shopping_service import ShoppingService
from app.utils.helpers import resolve_recipe_image
from app.utils.validators import clean_text, parse_positive_int

api_v1_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")


def _api_auth_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({"ok": False, "error": "Autentikasi diperlukan."}), 401
        return fn(*args, **kwargs)

    return wrapper


# ---------- AUTH ----------
@api_v1_bp.route("/auth/register", methods=["POST"])
@limiter.limit("15 per minute")
def v1_register():
    payload = request.get_json(silent=True) or {}
    name = clean_text(payload.get("name"), 120)
    email = clean_text(payload.get("email"), 180).lower()
    password = payload.get("password") or ""
    if not name or not email or len(password) < 8:
        return jsonify({"ok": False, "error": "Nama, email valid, dan password minimal 8 karakter wajib diisi."}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({"ok": False, "error": "Email sudah terdaftar."}), 409

    user = User(name=name, email=email, role="user")
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    db.session.add(UserPreference(user_id=user.id, is_halal=True, default_servings=2))
    db.session.commit()
    login_user(user)
    return jsonify({"ok": True, "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role}}), 201


@api_v1_bp.route("/auth/login", methods=["POST"])
@limiter.limit("20 per minute")
def v1_login():
    payload = request.get_json(silent=True) or {}
    email = clean_text(payload.get("email"), 180).lower()
    password = payload.get("password") or ""
    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        return jsonify({"ok": False, "error": "Email atau password salah."}), 401
    if not user.is_active:
        return jsonify({"ok": False, "error": "Akun dinonaktifkan."}), 403
    login_user(user)
    return jsonify({"ok": True, "user": {"id": user.id, "name": user.name, "email": user.email, "role": user.role}})


@api_v1_bp.route("/auth/logout", methods=["POST"])
@_api_auth_required
def v1_logout():
    logout_user()
    return jsonify({"ok": True, "message": "Berhasil logout."})


# ---------- PANTRY ----------
@api_v1_bp.route("/pantry", methods=["GET"])
@_api_auth_required
def v1_get_pantry():
    items = PantryService.get_user_pantry(
        current_user.id,
        search=request.args.get("search", ""),
        category=request.args.get("category", ""),
        status_filter=request.args.get("status", ""),
    )
    return jsonify({"ok": True, "items": [i.to_dict() for i in items]})


@api_v1_bp.route("/pantry", methods=["POST"])
@_api_auth_required
def v1_add_pantry():
    payload = request.get_json(silent=True) or {}
    try:
        item = PantryService.add_item(current_user.id, payload)
        return jsonify({"ok": True, "item": item.to_dict()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_v1_bp.route("/pantry/<int:item_id>", methods=["PATCH"])
@_api_auth_required
def v1_patch_pantry(item_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        item = PantryService.update_item(current_user.id, item_id, payload)
        return jsonify({"ok": True, "item": item.to_dict()})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_v1_bp.route("/pantry/<int:item_id>", methods=["DELETE"])
@_api_auth_required
def v1_delete_pantry(item_id: int):
    try:
        PantryService.delete_item(current_user.id, item_id)
        return jsonify({"ok": True, "message": "Bahan dihapus."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


# ---------- RECIPES & FOOD IMAGE GENERATION ----------
@api_v1_bp.route("/recipes", methods=["GET"])
@_api_auth_required
def v1_list_recipes():
    q = clean_text(request.args.get("q", ""), 80)
    query = Recipe.query.filter(or_(Recipe.is_curated.is_(True), Recipe.user_id == current_user.id))
    if q:
        query = query.filter(Recipe.title.ilike(f"%{q}%"))
    rows = query.order_by(Recipe.created_at.desc()).limit(30).all()
    return jsonify(
        {
            "ok": True,
            "recipes": [
                {
                    "id": r.id,
                    "title": r.title,
                    "description": r.description,
                    "meal_type": r.meal_type,
                    "servings": r.servings,
                    "total_time_minutes": r.total_time_minutes,
                    "difficulty": r.difficulty,
                    "image_url": resolve_recipe_image(r.image_url, r.meal_type, r.title),
                }
                for r in rows
            ],
        }
    )


@api_v1_bp.route("/recipes", methods=["POST"])
@_api_auth_required
@limiter.limit("30 per hour")
def v1_create_or_generate_recipe():
    payload = request.get_json(silent=True) or {}
    owned = payload.get("pantry_ingredients") or [p.name for p in PantryItem.query.filter_by(user_id=current_user.id).all()]
    manual = payload.get("manual_ingredients") or []
    combined = list(dict.fromkeys([clean_text(x, 80) for x in (owned + manual) if clean_text(x, 80)]))
    if not combined:
        return jsonify({"ok": False, "error": "Minimal satu bahan harus tersedia atau dimasukkan."}), 400

    prefs = RecipeService.get_user_preferences_dict(current_user.id)
    res = AIService.generate_recipes(
        user_id=current_user.id,
        owned_ingredients=combined,
        meal_type=payload.get("meal_type") or "Makan siang",
        cook_time_key=payload.get("cook_time") or "15_30",
        difficulty=payload.get("difficulty") or "Mudah",
        servings=parse_positive_int(payload.get("servings"), 2, 1, 16),
        preferences=prefs,
        extra_instruction=clean_text(payload.get("extra_instruction"), 200),
        count=1,
    )
    if not res["recipes"]:
        return jsonify({"ok": False, "error": "Gagal menghasilkan resep."}), 500
    saved = RecipeService.save_generated_recipe(current_user.id, res["recipes"][0], match_percentage=res["recipes"][0].get("match_percentage"))
    return jsonify({"ok": True, "recipe_id": saved.id, "title": saved.title}), 201


@api_v1_bp.route("/recipes/<int:recipe_id>", methods=["GET"])
@_api_auth_required
def v1_get_recipe(recipe_id: int):
    try:
        r = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403
    status = RecipeService.compute_recipe_pantry_status(current_user.id, r)
    return jsonify(
        {
            "ok": True,
            "recipe": {
                "id": r.id,
                "title": r.title,
                "description": r.description,
                "meal_type": r.meal_type,
                "servings": r.servings,
                "total_time_minutes": r.total_time_minutes,
                "difficulty": r.difficulty,
                "image_url": resolve_recipe_image(r.image_url, r.meal_type, r.title),
                "images": [img.to_dict() for img in r.images],
                "steps": [{"step_number": s.step_number, "instruction": s.instruction, "estimated_minutes": s.estimated_minutes} for s in r.steps],
                **status,
            },
        }
    )


@api_v1_bp.route("/recipes/<int:recipe_id>/generate-image", methods=["POST"])
@_api_auth_required
@limiter.limit("20 per hour")
def v1_generate_recipe_image(recipe_id: int):
    from app.services.generator_history_service import GeneratorHistoryService

    try:
        r = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403

    img = ImageGenerationService.generate_for_recipe(r, user_id=current_user.id, force_regenerate=False)
    GeneratorHistoryService.sync_recipe_image_in_history(r.id, img)
    return jsonify({"ok": img.generation_status == "completed", "recipe_id": r.id, "image": img.to_dict()})


@api_v1_bp.route("/recipes/<int:recipe_id>/regenerate-image", methods=["POST"])
@_api_auth_required
@limiter.limit("20 per hour")
def v1_regenerate_recipe_image(recipe_id: int):
    from app.services.generator_history_service import GeneratorHistoryService

    try:
        r = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403

    img = ImageGenerationService.generate_for_recipe(r, user_id=current_user.id, force_regenerate=True)
    GeneratorHistoryService.sync_recipe_image_in_history(r.id, img)
    return jsonify({"ok": img.generation_status == "completed", "recipe_id": r.id, "image": img.to_dict()})


# ---------- PERSISTENT CHAT HISTORY & AI AGENT ----------
@api_v1_bp.route("/chat/conversations", methods=["POST"])
@_api_auth_required
def v1_create_conversation():
    payload = request.get_json(silent=True) or {}
    conv = ChatService.create_conversation(current_user.id, title=payload.get("title") or "Percakapan Baru")
    return jsonify({"ok": True, "conversation": conv.to_dict()}), 201


@api_v1_bp.route("/chat/conversations", methods=["GET"])
@_api_auth_required
def v1_list_conversations():
    q = request.args.get("q", "")
    include_archived = request.args.get("archived", "0") == "1"
    convs = ChatService.list_conversations(current_user.id, search=q, include_archived=include_archived)
    return jsonify({"ok": True, "conversations": convs})


@api_v1_bp.route("/chat/conversations/<int:conversation_id>", methods=["GET"])
@_api_auth_required
def v1_get_conversation(conversation_id: int):
    try:
        state = ChatService.get_conversation_full_state(current_user.id, conversation_id)
        return jsonify({"ok": True, **state})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/chat/conversations/<int:conversation_id>", methods=["PATCH"])
@_api_auth_required
def v1_update_conversation(conversation_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        conv = ChatService.update_conversation(current_user.id, conversation_id, payload)
        return jsonify({"ok": True, "conversation": conv.to_dict()})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/chat/conversations/<int:conversation_id>", methods=["DELETE"])
@_api_auth_required
def v1_delete_conversation(conversation_id: int):
    try:
        ChatService.delete_conversation(current_user.id, conversation_id)
        return jsonify({"ok": True, "message": "Percakapan dihapus."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/chat/conversations/<int:conversation_id>/messages", methods=["POST"])
@_api_auth_required
@limiter.limit("45 per hour")
def v1_send_chat_message(conversation_id: int):
    payload = request.get_json(silent=True) or {}
    content = clean_text(payload.get("message") or payload.get("content"), 1200)
    request_id = clean_text(payload.get("request_id"), 80) or None
    if not content:
        return jsonify({"ok": False, "error": "Pesan tidak boleh kosong."}), 400
    try:
        result = PantryAgent.run_turn(current_user.id, conversation_id, content, request_id=request_id)
        return jsonify({"ok": True, **result}), 201
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/chat/conversations/<int:conversation_id>/recipes", methods=["GET"])
@_api_auth_required
def v1_get_conversation_recipes(conversation_id: int):
    try:
        conv = ChatService.get_user_conversation(current_user.id, conversation_id)
        return jsonify({"ok": True, "recipes": [r.to_dict() for r in conv.recipes]})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/chat/recipes/<int:chat_recipe_id>/regenerate-image", methods=["POST"])
@_api_auth_required
@limiter.limit("20 per hour")
def v1_regenerate_chat_recipe_image(chat_recipe_id: int):
    from app.models import ChatRecipe, Conversation

    cr = (
        ChatRecipe.query.join(Conversation)
        .filter(ChatRecipe.id == chat_recipe_id, Conversation.user_id == current_user.id)
        .first()
    )
    if not cr:
        return jsonify({"ok": False, "error": "Resep percakapan tidak ditemukan."}), 404
    img = ImageGenerationService.generate_for_chat_recipe(cr, user_id=current_user.id, force_regenerate=True)
    return jsonify({"ok": img.generation_status == "completed", "image": img.to_dict()})


@api_v1_bp.route("/chat/recipes/<int:chat_recipe_id>/servings", methods=["PATCH"])
@_api_auth_required
def v1_update_chat_recipe_servings(chat_recipe_id: int):
    payload = request.get_json(silent=True) or {}
    servings = parse_positive_int(payload.get("servings"), 2, 1, 24)
    try:
        updated = ChatService.recalculate_chat_recipe_servings(current_user.id, chat_recipe_id, servings)
        return jsonify({"ok": True, "chat_recipe": updated})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


# ---------- AI ACTIONS & SETTINGS ----------
@api_v1_bp.route("/chat/actions/<int:action_id>/confirm", methods=["POST"])
@_api_auth_required
def v1_confirm_action(action_id: int):
    try:
        res = PantryAgent.confirm_pending_action(current_user.id, action_id)
        return jsonify(res)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/chat/actions/<int:action_id>/cancel", methods=["POST"])
@_api_auth_required
def v1_cancel_action(action_id: int):
    try:
        res = PantryAgent.cancel_pending_action(current_user.id, action_id)
        return jsonify(res)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/ai/settings", methods=["GET"])
@_api_auth_required
def v1_get_ai_settings():
    settings = ChatService.ensure_user_ai_settings(current_user.id)
    return jsonify({"ok": True, "settings": [s.to_dict() for s in settings]})


@api_v1_bp.route("/ai/settings", methods=["PATCH"])
@_api_auth_required
def v1_patch_ai_settings():
    payload = request.get_json(silent=True) or {}
    updated = ChatService.update_ai_settings(current_user.id, payload)
    return jsonify({"ok": True, "settings": updated})


# ---------- SHOPPING ----------
@api_v1_bp.route("/shopping-lists", methods=["GET"])
@_api_auth_required
def v1_get_shopping_lists():
    data = ShoppingService.get_grouped_items(current_user.id)
    return jsonify({"ok": True, "shopping_list_id": data["shopping_list"].id, "grouped_items": data["grouped_items"], "total_count": data["total_count"], "purchased_count": data["purchased_count"]})


@api_v1_bp.route("/shopping-lists", methods=["POST"])
@_api_auth_required
def v1_add_shopping_item():
    payload = request.get_json(silent=True) or {}
    try:
        item = ShoppingService.add_item(current_user.id, payload)
        return jsonify({"ok": True, "item": item.to_dict()}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_v1_bp.route("/shopping-items/<int:item_id>", methods=["PATCH"])
@_api_auth_required
def v1_patch_shopping_item(item_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        item = ShoppingService.update_item(current_user.id, item_id, payload)
        return jsonify({"ok": True, "item": item.to_dict()})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/shopping-items/<int:item_id>", methods=["DELETE"])
@_api_auth_required
def v1_delete_shopping_item(item_id: int):
    try:
        ShoppingService.delete_item(current_user.id, item_id)
        return jsonify({"ok": True, "message": "Item dihapus."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


# ---------- MEAL PLANNER ----------
@api_v1_bp.route("/meal-plans", methods=["GET"])
@_api_auth_required
def v1_list_meal_plans():
    plans = MealPlan.query.filter_by(user_id=current_user.id).order_by(MealPlan.created_at.desc()).all()
    return jsonify(
        {
            "ok": True,
            "meal_plans": [
                {"id": p.id, "title": p.title, "duration_days": p.duration_days, "servings": p.servings, "items_count": len(p.items)}
                for p in plans
            ],
        }
    )


@api_v1_bp.route("/meal-plans", methods=["POST"])
@_api_auth_required
@limiter.limit("20 per hour")
def v1_create_meal_plan():
    payload = request.get_json(silent=True) or {}
    duration = parse_positive_int(payload.get("duration_days"), 7, 3, 30)
    servings = parse_positive_int(payload.get("servings"), 2, 1, 16)
    budget = parse_positive_int(payload.get("budget_idr"), 0, 0, 100000000) or None
    plan = MealPlanService.create_ai_meal_plan(
        user_id=current_user.id,
        title=clean_text(payload.get("title"), 160) or f"Meal Plan {duration} Hari",
        duration_days=duration,
        servings=servings,
        budget_idr=budget,
        max_cook_time=parse_positive_int(payload.get("max_cook_time"), 45, 15, 180),
        include_snack=bool(payload.get("include_snack", True)),
    )
    return jsonify({"ok": True, "plan_id": plan.id, "title": plan.title}), 201


@api_v1_bp.route("/meal-plans/<int:plan_id>", methods=["PATCH"])
@_api_auth_required
def v1_patch_meal_plan(plan_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        plan = MealPlanService.get_user_plan(current_user.id, plan_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    if "title" in payload:
        t = clean_text(payload.get("title"), 160)
        if t:
            plan.title = t
            db.session.commit()
    return jsonify({"ok": True, "plan_id": plan.id, "title": plan.title})


# ---------- AI GENERATOR PERMANENT HISTORY ----------
@api_v1_bp.route("/generator/history", methods=["GET"])
@_api_auth_required
def v1_list_generator_history():
    from app.services.generator_history_service import GeneratorHistoryService

    q = request.args.get("q", "")
    items = GeneratorHistoryService.list_history(current_user.id, search=q)
    return jsonify({"ok": True, "history": items})


@api_v1_bp.route("/generator/history/<int:history_id>", methods=["GET"])
@_api_auth_required
def v1_get_generator_history(history_id: int):
    from app.services.generator_history_service import GeneratorHistoryService

    try:
        detail = GeneratorHistoryService.get_history_detail(current_user.id, history_id)
        return jsonify({"ok": True, "history": detail})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@api_v1_bp.route("/generator/history/<int:history_id>", methods=["PATCH"])
@_api_auth_required
def v1_rename_generator_history(history_id: int):
    from app.services.generator_history_service import GeneratorHistoryService

    payload = request.get_json(silent=True) or {}
    try:
        updated = GeneratorHistoryService.rename_history(current_user.id, history_id, payload.get("title") or "")
        return jsonify({"ok": True, "history": updated})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@api_v1_bp.route("/generator/history/<int:history_id>", methods=["DELETE"])
@_api_auth_required
def v1_delete_generator_history(history_id: int):
    from app.services.generator_history_service import GeneratorHistoryService

    try:
        GeneratorHistoryService.delete_history(current_user.id, history_id)
        return jsonify({"ok": True, "message": "Riwayat generator dihapus."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
