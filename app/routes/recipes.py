from flask import Blueprint, abort, jsonify, render_template, request
from flask_login import current_user, login_required
from app.extensions import limiter
from app.models import FavoriteRecipe, PantryItem, RecipeCategory, RecipeHistory
from app.services.ai_service import AIService
from app.services.recipe_service import RecipeService
from app.services.shopping_service import ShoppingService
from app.utils.helpers import resolve_recipe_image
from app.utils.validators import COOK_TIME_OPTIONS, DIFFICULTY_LEVELS, MEAL_TYPES, clean_text, parse_positive_int

recipes_bp = Blueprint("recipes", __name__)


@recipes_bp.route("/generator")
@login_required
def generator_page():
    from app.services.generator_history_service import GeneratorHistoryService

    pantry_items = PantryItem.query.filter_by(user_id=current_user.id).order_by(PantryItem.name.asc()).all()
    prefs = RecipeService.get_user_preferences_dict(current_user.id)
    req_history_id = request.args.get("history_id", type=int)
    is_new = request.args.get("new") == "1"
    active_history_id = req_history_id
    if not active_history_id and not is_new:
        latest = GeneratorHistoryService.list_history(current_user.id, limit=1)
        if latest:
            active_history_id = latest[0]["id"]

    return render_template(
        "recipes/generator.html",
        pantry_items=pantry_items,
        prefs=prefs,
        meal_types=MEAL_TYPES,
        cook_times=COOK_TIME_OPTIONS,
        difficulties=DIFFICULTY_LEVELS,
        active_history_id=active_history_id or "",
    )


@recipes_bp.route("/api/recipes/generate", methods=["POST"])
@login_required
@limiter.limit("30 per hour")
def api_generate_recipes():
    payload = request.get_json(silent=True) or {}
    selected_pantry = payload.get("pantry_ingredients") or []
    manual_ingredients = payload.get("manual_ingredients") or []

    # Verify pantry ingredients belong to current_user or are explicit manual items
    user_pantry_names = {
        p.name for p in PantryItem.query.filter_by(user_id=current_user.id).all()
    }
    owned_ingredients = []
    for name in selected_pantry:
        cleaned = clean_text(name, 100)
        if cleaned and cleaned in user_pantry_names:
            owned_ingredients.append(cleaned)
    for name in manual_ingredients:
        cleaned = clean_text(name, 100)
        if cleaned and cleaned not in owned_ingredients:
            owned_ingredients.append(cleaned)

    if not owned_ingredients:
        return jsonify(
            {
                "ok": False,
                "error": "Pilih minimal satu bahan dari pantry atau masukkan bahan secara manual.",
            }
        ), 400

    meal_type = clean_text(payload.get("meal_type"), 40) or "Makan siang"
    if meal_type not in MEAL_TYPES:
        meal_type = "Makan siang"

    cook_time_key = clean_text(payload.get("cook_time"), 30) or "15_30"
    difficulty = clean_text(payload.get("difficulty"), 30) or "Mudah"
    if difficulty not in DIFFICULTY_LEVELS:
        difficulty = "Mudah"

    servings = parse_positive_int(payload.get("servings"), default=2, min_val=1, max_val=16)
    req_count = parse_positive_int(payload.get("count"), default=3, min_val=1, max_val=6)
    extra = clean_text(payload.get("extra_instruction"), 200)
    prefs = RecipeService.get_user_preferences_dict(current_user.id)

    result = AIService.generate_recipes(
        user_id=current_user.id,
        owned_ingredients=owned_ingredients,
        meal_type=meal_type,
        cook_time_key=cook_time_key,
        difficulty=difficulty,
        servings=servings,
        preferences=prefs,
        extra_instruction=extra,
        count=req_count,
    )

    from app.ai.image_providers import ImageGenerationService

    saved_objs = []
    rec_meta_by_idx = []
    for rec in result["recipes"]:
        recipe_obj = RecipeService.save_generated_recipe(
            current_user.id,
            rec,
            match_percentage=rec.get("match_percentage"),
        )
        saved_objs.append(recipe_obj)
        rec_meta_by_idx.append(rec)

    images_by_recipe_id = ImageGenerationService.generate_for_recipes_batch(
        saved_objs,
        user_id=current_user.id,
        force_regenerate=False,
    )

    saved_cards = []
    for recipe_obj, rec in zip(saved_objs, rec_meta_by_idx):
        img_rec = images_by_recipe_id.get(recipe_obj.id)
        if img_rec and img_rec.generation_status == "completed" and ImageGenerationService.verify_local_generated_image(img_rec.image_url):
            img_url = img_rec.image_url
            img_status = "completed"
        else:
            img_url = img_rec.image_url if img_rec else "/static/images/recipes/failed_placeholder.svg"
            img_status = img_rec.generation_status if img_rec else "failed"

        saved_cards.append(
            {
                "id": recipe_obj.id,
                "recipe_id": recipe_obj.id,
                "title": recipe_obj.title,
                "description": recipe_obj.description,
                "image_id": img_rec.id if img_rec else None,
                "image_url": img_url,
                "image_status": img_status,
                "image_provider": img_rec.provider if img_rec else "placeholder",
                "image_prompt": img_rec.prompt if img_rec else "",
                "image_error": img_rec.error_message if img_rec else None,
                "meal_type": recipe_obj.meal_type,
                "total_time_minutes": recipe_obj.total_time_minutes,
                "difficulty": recipe_obj.difficulty,
                "servings": rec.get("servings", recipe_obj.servings),
                "nutrition_info": recipe_obj.nutrition_info or rec.get("nutrition_info"),
                "estimated_cost_idr": rec.get("estimated_cost_idr") or (recipe_obj.nutrition_info or {}).get("estimated_cost_idr"),
                "cost_per_serving_idr": rec.get("cost_per_serving_idr") or (recipe_obj.nutrition_info or {}).get("cost_per_serving_idr"),
                "match_percentage": rec.get("match_percentage", 0),
                "available_ingredients": rec.get("available_ingredients", []),
                "missing_ingredients": rec.get("missing_ingredients", []),
                "dietary_tags": recipe_obj.dietary_tags,
            }
        )

    from app.services.generator_history_service import GeneratorHistoryService

    gen_params = {
        "pantry_ingredients": [x for x in owned_ingredients if x in user_pantry_names],
        "manual_ingredients": [clean_text(x, 100) for x in manual_ingredients if clean_text(x, 100)],
        "servings": servings,
        "meal_type": meal_type,
        "cook_time": cook_time_key,
        "difficulty": difficulty,
        "extra_instruction": extra,
    }
    history_rec = GeneratorHistoryService.save_generation(
        user_id=current_user.id,
        parameters=gen_params,
        saved_cards=saved_cards,
        generator_type="recipe",
        status="completed",
        provider=result["provider"],
        used_fallback=result["used_fallback"],
        metadata={"owned_count": len(owned_ingredients), "result_count": len(saved_cards)},
    )

    return jsonify(
        {
            "ok": True,
            "history_id": history_rec.id,
            "history": history_rec.to_summary_dict(),
            "recipes": saved_cards,
            "used_fallback": result["used_fallback"],
            "provider": result["provider"],
        }
    )


@recipes_bp.route("/recipes/<int:recipe_id>")
@login_required
def recipe_detail(recipe_id: int):
    try:
        recipe = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError:
        abort(404)
    except PermissionError:
        abort(403)

    pantry_status = RecipeService.compute_recipe_pantry_status(current_user.id, recipe)
    is_fav = RecipeService.is_favorite(current_user.id, recipe.id)
    latest_image = recipe.images[0] if recipe.images else None
    image_url = (latest_image.image_url if latest_image else None) or resolve_recipe_image(recipe.image_url, recipe.meal_type, recipe.title)
    prefs = RecipeService.get_user_preferences_dict(current_user.id)

    ing_dicts = [{"name": ri.name, "quantity": ri.quantity, "unit": ri.unit} for ri in recipe.ingredients]
    computed_nut = AIService.estimate_nutrition_per_serving(ing_dicts, meal_type=recipe.meal_type, servings=recipe.servings)
    cost_info = AIService.estimate_recipe_cost(ing_dicts, servings=recipe.servings)
    raw_nut = recipe.nutrition_info or {}
    nutrition_display = {
        "calories": raw_nut.get("calories") or computed_nut["calories"],
        "protein": raw_nut.get("protein") or computed_nut["protein"],
        "carbs": raw_nut.get("carbs") or computed_nut["carbs"],
        "fat": raw_nut.get("fat") or computed_nut["fat"],
        "saturated_fat": raw_nut.get("saturated_fat") or computed_nut["saturated_fat"],
        "fiber": raw_nut.get("fiber") or computed_nut["fiber"],
        "sugar": raw_nut.get("sugar") or computed_nut["sugar"],
        "sodium": raw_nut.get("sodium") or computed_nut["sodium"],
        "unknown_ingredients": raw_nut.get("unknown_ingredients") or computed_nut.get("unknown_ingredients", []),
        "note": raw_nut.get("note") or computed_nut["note"],
    }
    if not raw_nut.get("estimated_cost_idr"):
        cost_display = cost_info
    else:
        cost_display = {
            "estimated_cost_idr": raw_nut.get("estimated_cost_idr", cost_info["estimated_cost_idr"]),
            "cost_per_serving_idr": raw_nut.get("cost_per_serving_idr", cost_info["cost_per_serving_idr"]),
            "cost_note": cost_info["cost_note"],
        }

    return render_template(
        "recipes/detail.html",
        recipe=recipe,
        image_url=image_url,
        latest_image=latest_image,
        image_versions=recipe.images,
        pantry_status=pantry_status,
        nutrition_display=nutrition_display,
        cost_display=cost_display,
        is_fav=is_fav,
        prefs=prefs,
    )


@recipes_bp.route("/api/recipes/<int:recipe_id>/scale", methods=["POST"])
@login_required
def api_scale_recipe(recipe_id: int):
    try:
        recipe = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403

    payload = request.get_json(silent=True) or {}
    target_servings = parse_positive_int(payload.get("servings"), default=recipe.servings or 2, min_val=1, max_val=24)
    base_servings = max(1, recipe.servings or 2)
    scale = target_servings / base_servings

    scaled_ingredients = []
    for ri in recipe.ingredients:
        scaled_qty = round(max(0.1, (ri.quantity or 1.0) * scale), 2)
        scaled_ingredients.append(
            {
                "name": ri.name,
                "quantity": scaled_qty,
                "unit": ri.unit,
            }
        )

    nutrition_info = AIService.estimate_nutrition_per_serving(
        scaled_ingredients,
        meal_type=recipe.meal_type,
        servings=target_servings,
    )
    cost_info = AIService.estimate_recipe_cost(scaled_ingredients, servings=target_servings)
    return jsonify(
        {
            "ok": True,
            "servings": target_servings,
            "ingredients": scaled_ingredients,
            "nutrition_info": nutrition_info,
            "cost_info": cost_info,
        }
    )


@recipes_bp.route("/api/recipes/<int:recipe_id>/favorite", methods=["POST"])
@login_required
def api_toggle_favorite(recipe_id: int):
    try:
        is_fav = RecipeService.toggle_favorite(current_user.id, recipe_id)
        msg = "Resep disimpan ke Favorit." if is_fav else "Resep dihapus dari Favorit."
        return jsonify({"ok": True, "is_favorite": is_fav, "message": msg})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403


@recipes_bp.route("/api/recipes/<int:recipe_id>/cooked", methods=["POST"])
@login_required
def api_mark_cooked(recipe_id: int):
    payload = request.get_json(silent=True) or {}
    deduct = bool(payload.get("deduct_pantry", False))
    try:
        res = RecipeService.mark_as_cooked(current_user.id, recipe_id, deduct_pantry=deduct)
        msg = "Ditandai sudah dimasak!"
        if res["deducted_count"] > 0:
            msg += f" ({res['deducted_count']} stok pantry diperbarui)"
        return jsonify({"ok": True, "message": msg, **res})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403


@recipes_bp.route("/api/recipes/<int:recipe_id>/add-to-shopping-list", methods=["POST"])
@login_required
def api_add_recipe_to_shopping_list(recipe_id: int):
    try:
        recipe = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403

    recipe_ings = [
        {
            "name": ri.name,
            "quantity": ri.quantity,
            "unit": ri.unit,
            "category": ri.ingredient.category_name if ri.ingredient else "Lainnya",
            "recipe_id": recipe.id,
        }
        for ri in recipe.ingredients
    ]
    added = ShoppingService.add_missing_from_recipes(current_user.id, recipe_ings, recipe_id=recipe.id)
    if added == 0:
        return jsonify({"ok": True, "added_count": 0, "message": "Semua bahan sudah tersedia di pantry Anda!"})
    return jsonify({"ok": True, "added_count": added, "message": f"{added} bahan yang belum tersedia ditambahkan ke Daftar Belanja."})


@recipes_bp.route("/api/recipes/<int:recipe_id>/similar", methods=["POST"])
@login_required
@limiter.limit("20 per hour")
def api_generate_similar(recipe_id: int):
    try:
        recipe = RecipeService.get_recipe_for_user(current_user.id, recipe_id)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403

    pantry_names = [p.name for p in PantryItem.query.filter_by(user_id=current_user.id).all()]
    seed_ingredients = pantry_names or [ri.name for ri in recipe.ingredients[:4]]
    prefs = RecipeService.get_user_preferences_dict(current_user.id)

    result = AIService.generate_recipes(
        user_id=current_user.id,
        owned_ingredients=seed_ingredients,
        meal_type=recipe.meal_type,
        cook_time_key="30_60",
        difficulty=recipe.difficulty,
        servings=recipe.servings,
        preferences=prefs,
        extra_instruction=f"Buat variasi hidangan yang mirip dengan '{recipe.title}' namun unik dan tidak sama persis.",
        count=1,
    )
    if not result["recipes"]:
        return jsonify({"ok": False, "error": "Belum ditemukan resep serupa yang sesuai preferensi Anda."}), 404

    new_recipe = RecipeService.save_generated_recipe(
        current_user.id,
        result["recipes"][0],
        match_percentage=result["recipes"][0].get("match_percentage"),
    )
    return jsonify({"ok": True, "recipe_id": new_recipe.id, "title": new_recipe.title})


@recipes_bp.route("/api/ai/substitute", methods=["POST"])
@login_required
@limiter.limit("40 per hour")
def api_substitute_ingredient():
    payload = request.get_json(silent=True) or {}
    recipe_title = clean_text(payload.get("recipe_title"), 150) or "Masakan"
    ingredient_name = clean_text(payload.get("ingredient_name"), 100)
    if not ingredient_name:
        return jsonify({"ok": False, "error": "Nama bahan wajib diisi."}), 400

    prefs = RecipeService.get_user_preferences_dict(current_user.id)
    result = AIService.suggest_substitutions(
        user_id=current_user.id,
        recipe_title=recipe_title,
        missing_ingredient=ingredient_name,
        preferences=prefs,
    )
    return jsonify({"ok": True, **result})


@recipes_bp.route("/ai-chat")
@login_required
def ai_chat_page():
    from app.services.chat_service import ChatService

    pantry_count = PantryItem.query.filter_by(user_id=current_user.id).count()
    prefs = RecipeService.get_user_preferences_dict(current_user.id)
    ai_settings = ChatService.ensure_user_ai_settings(current_user.id)
    conversations = ChatService.list_conversations(current_user.id)

    req_conv_id = request.args.get("conversation_id", type=int)
    active_conv_id = req_conv_id
    if not active_conv_id and conversations:
        active_conv_id = conversations[0]["id"]
    if not active_conv_id:
        conv = ChatService.create_conversation(current_user.id)
        active_conv_id = conv.id

    initial_query = clean_text(request.args.get("q", ""), 300)
    return render_template(
        "recipes/ai_chat.html",
        pantry_count=pantry_count,
        prefs=prefs,
        ai_settings=ai_settings,
        active_conv_id=active_conv_id,
        initial_query=initial_query,
    )


@recipes_bp.route("/api/ai/chat", methods=["POST"])
@login_required
@limiter.limit("40 per hour")
def api_ai_chat():
    payload = request.get_json(silent=True) or {}
    message = clean_text(payload.get("message"), 600)
    if not message:
        return jsonify({"ok": False, "error": "Tuliskan masakan atau hidangan yang ingin Anda buat."}), 400

    history = payload.get("history") if isinstance(payload.get("history"), list) else []
    owned_pantry = PantryItem.query.filter_by(user_id=current_user.id).all()
    prefs = RecipeService.get_user_preferences_dict(current_user.id)

    try:
        result = AIService.chat_cooking_assistant(
            user_id=current_user.id,
            message=message,
            owned_ingredients=owned_pantry,
            preferences=prefs,
            history=history,
        )
        return jsonify({"ok": True, **result})
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@recipes_bp.route("/recipes/collection")
@login_required
def collection_page():
    tab = request.args.get("tab", "favorites")
    search = clean_text(request.args.get("q", ""), 80)
    category = clean_text(request.args.get("category", ""), 40)

    fav_records = (
        FavoriteRecipe.query.filter_by(user_id=current_user.id)
        .order_by(FavoriteRecipe.created_at.desc())
        .all()
    )
    history_records = (
        RecipeHistory.query.filter_by(user_id=current_user.id)
        .order_by(RecipeHistory.created_at.desc())
        .all()
    )
    cooked_records = [h for h in history_records if h.action_type == "cooked"]

    def _filter_list(items, get_recipe):
        filtered = []
        for item in items:
            rec = get_recipe(item)
            if not rec:
                continue
            if search and search.lower() not in rec.title.lower() and search.lower() not in rec.description.lower():
                continue
            if category and category != "Semua" and rec.meal_type != category:
                continue
            filtered.append(item)
        return filtered

    favorites = _filter_list(fav_records, lambda x: x.recipe)
    history = _filter_list(history_records, lambda x: x.recipe)
    cooked = _filter_list(cooked_records, lambda x: x.recipe)

    categories = [c.name for c in RecipeCategory.query.order_by(RecipeCategory.sort_order.asc()).all()] or MEAL_TYPES
    return render_template(
        "recipes/collection.html",
        tab=tab,
        search=search,
        selected_category=category,
        categories=categories,
        favorites=favorites,
        history=history,
        cooked=cooked,
        resolve_recipe_image=resolve_recipe_image,
    )
