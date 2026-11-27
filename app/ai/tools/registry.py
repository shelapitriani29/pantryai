from datetime import date
from sqlalchemy import or_
from app.extensions import db
from app.models import (
    FavoriteRecipe,
    MealPlan,
    MealPlanItem,
    PantryItem,
    Recipe,
    RecipeHistory,
    ShoppingList,
    ShoppingListItem,
    UserPreference,
)
from app.ai.image_providers import ImageGenerationService
from app.services.ai_service import AIService
from app.services.meal_plan_service import MealPlanService
from app.services.pantry_service import PantryService
from app.services.recipe_service import RecipeService
from app.services.shopping_service import ShoppingService
from app.utils.validators import ALLOWED_UNITS, PANTRY_CATEGORIES, clean_text, normalize_ingredient_name, parse_positive_float, parse_positive_int


class ToolSpec:
    def __init__(self, name: str, module: str, risk: str, description: str, parameters: dict, handler):
        self.name = name
        self.module = module
        self.risk = risk  # "read" | "low_write" | "high_risk" | "chat_output"
        self.description = description
        self.parameters = parameters
        self.handler = handler

    def openai_schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


def _find_pantry_item(user_id: int, item_id: int | None = None, name: str | None = None) -> PantryItem | None:
    if item_id:
        return PantryItem.query.filter_by(id=int(item_id), user_id=user_id).first()
    if name:
        norm = normalize_ingredient_name(name)
        items = PantryItem.query.filter_by(user_id=user_id).all()
        for it in items:
            if normalize_ingredient_name(it.name) == norm:
                return it
        for it in items:
            p_norm = normalize_ingredient_name(it.name)
            if norm and (norm in p_norm or p_norm in norm):
                return it
    return None


def _tool_get_pantry_items(user_id: int, args: dict, **_kw) -> dict:
    items = PantryService.get_user_pantry(
        user_id,
        search=args.get("search", ""),
        category=args.get("category", ""),
        status_filter=args.get("status", ""),
    )
    return {"ok": True, "count": len(items), "items": [i.to_dict() for i in items]}


def _tool_search_ingredient(user_id: int, args: dict, **_kw) -> dict:
    q = clean_text(args.get("query"), 60)
    matches = PantryService.autocomplete(q, user_id=user_id, limit=10)
    return {"ok": True, "suggestions": matches}


def _tool_add_pantry_item(user_id: int, args: dict, **_kw) -> dict:
    item = PantryService.add_item(user_id, args)
    return {
        "ok": True,
        "target_type": "pantry_item",
        "target_id": str(item.id),
        "item": item.to_dict(),
        "message": f"Berhasil menambahkan {item.name} ({item.quantity} {item.unit}) ke pantry.",
    }


def _tool_update_pantry_item(user_id: int, args: dict, **_kw) -> dict:
    item = _find_pantry_item(user_id, item_id=args.get("item_id"), name=args.get("name"))
    if not item:
        return {"ok": False, "error": f"Bahan '{args.get('name') or args.get('item_id')}' tidak ditemukan di pantry."}
    payload = {}
    for k in ("quantity", "unit", "category", "expiry_date", "is_low_stock", "notes"):
        if k in args and args[k] is not None:
            payload[k] = args[k]
    updated = PantryService.update_item(user_id, item.id, payload)
    return {
        "ok": True,
        "target_type": "pantry_item",
        "target_id": str(updated.id),
        "item": updated.to_dict(),
        "message": f"Stok {updated.name} diperbarui menjadi {updated.quantity} {updated.unit}.",
    }


def _tool_delete_pantry_item(user_id: int, args: dict, **_kw) -> dict:
    item = _find_pantry_item(user_id, item_id=args.get("item_id"), name=args.get("name"))
    if not item:
        return {"ok": False, "error": f"Bahan '{args.get('name') or args.get('item_id')}' tidak ditemukan di pantry."}
    deleted_name = item.name
    deleted_id = item.id
    PantryService.delete_item(user_id, item.id)
    return {
        "ok": True,
        "target_type": "pantry_item",
        "target_id": str(deleted_id),
        "message": f"Bahan {deleted_name} telah dihapus dari pantry.",
    }


def _tool_generate_and_save_chat_recipe(user_id: int, args: dict, conversation=None, **_kw) -> dict:
    from app.services.chat_service import ChatService

    dish_query = clean_text(args.get("dish_request"), 400) or "Masakan spesial sesuai stok pantry"
    servings = parse_positive_int(args.get("servings"), default=2, min_val=1, max_val=20)
    generate_image = bool(args.get("generate_image", True))

    pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
    owned_names = [p.name for p in pantry_items]
    prefs = RecipeService.get_user_preferences_dict(user_id)

    chat_res = AIService.chat_cooking_assistant(
        user_id=user_id,
        message=f"{dish_query} untuk {servings} porsi",
        owned_ingredients=pantry_items,
        preferences=prefs,
    )
    ings = chat_res.get("ingredients") or []
    steps = chat_res.get("steps") or AIService.generate_cooking_instructions(chat_res.get("dish_name", dish_query), ings)
    tips = chat_res.get("cooking_tips") or []

    # Persist primary Recipe record too so it appears in Recipe Detail & History
    recipe_data = {
        "title": chat_res.get("dish_name") or dish_query,
        "description": chat_res.get("description") or chat_res.get("reply") or f"Resep {dish_query} untuk {servings} porsi.",
        "meal_type": args.get("meal_type") or "Makan siang",
        "prep_time_minutes": 15,
        "cook_time_minutes": 30,
        "difficulty": "Menengah",
        "servings": chat_res.get("servings") or servings,
        "dietary_tags": ["Halal"] if prefs.get("is_halal") else [],
        "ingredients": ings,
        "steps": steps,
    }
    match = AIService.calculate_ingredient_match(ings, owned_names)
    saved_recipe = RecipeService.save_generated_recipe(user_id, recipe_data, match_percentage=match["match_percentage"])

    image_meta = None
    if generate_image:
        rec_img = ImageGenerationService.generate_for_recipe(saved_recipe, user_id=user_id, force_regenerate=False)
        image_meta = rec_img.to_dict()

    chat_recipe_dict = None
    if conversation is not None:
        snapshot_payload = {
            "recipe_name": saved_recipe.title,
            "description": saved_recipe.description,
            "servings": saved_recipe.servings,
            "prep_time_minutes": saved_recipe.prep_time_minutes,
            "cook_time_minutes": saved_recipe.cook_time_minutes,
            "difficulty": saved_recipe.difficulty,
            "meal_type": saved_recipe.meal_type,
            "ingredients": ings,
            "steps": steps,
            "cooking_tips": tips,
            "cost_per_serving": chat_res.get("cost_per_serving", 0),
            "missing_cost_per_serving": chat_res.get("missing_cost_per_serving", 0),
            "price_note": chat_res.get("price_note"),
        }
        cr = ChatService.save_chat_recipe_snapshot(
            conversation=conversation,
            recipe_payload=snapshot_payload,
            linked_recipe_id=saved_recipe.id,
            image_record_data=image_meta,
        )
        chat_recipe_dict = cr.to_dict()

    return {
        "ok": True,
        "target_type": "recipe",
        "target_id": str(saved_recipe.id),
        "recipe_id": saved_recipe.id,
        "recipe_name": saved_recipe.title,
        "servings": saved_recipe.servings,
        "total_estimated_cost": chat_res.get("estimated_total_price_idr", 0),
        "missing_ingredients_cost": chat_res.get("estimated_missing_price_idr", 0),
        "cost_per_serving": chat_res.get("cost_per_serving", 0),
        "missing_cost_per_serving": chat_res.get("missing_cost_per_serving", 0),
        "image_status": image_meta["generation_status"] if image_meta else "skipped",
        "image_url": image_meta["image_url"] if image_meta else saved_recipe.image_url,
        "chat_recipe": chat_recipe_dict,
        "missing_ingredients": [i for i in ings if i.get("pantry_status") in ("partial", "missing")],
        "message": f"Resep {saved_recipe.title} ({saved_recipe.servings} porsi) berhasil dibuat.",
    }


def _tool_search_recipes(user_id: int, args: dict, **_kw) -> dict:
    q = clean_text(args.get("query"), 80)
    query = Recipe.query.filter(or_(Recipe.is_curated.is_(True), Recipe.user_id == user_id))
    if q:
        query = query.filter(or_(Recipe.title.ilike(f"%{q}%"), Recipe.description.ilike(f"%{q}%")))
    recipes = query.order_by(Recipe.created_at.desc()).limit(10).all()
    return {
        "ok": True,
        "count": len(recipes),
        "recipes": [
            {"id": r.id, "title": r.title, "meal_type": r.meal_type, "servings": r.servings, "time_minutes": r.total_time_minutes}
            for r in recipes
        ],
    }


def _tool_get_recipe_detail(user_id: int, args: dict, **_kw) -> dict:
    rid = parse_positive_int(args.get("recipe_id"), 0, 0, 10000000)
    if not rid:
        return {"ok": False, "error": "ID resep tidak valid."}
    try:
        r = RecipeService.get_recipe_for_user(user_id, rid)
        status = RecipeService.compute_recipe_pantry_status(user_id, r)
        return {"ok": True, "id": r.id, "title": r.title, "servings": r.servings, **status}
    except (LookupError, PermissionError) as exc:
        return {"ok": False, "error": str(exc)}


def _tool_add_favorite(user_id: int, args: dict, **_kw) -> dict:
    rid = parse_positive_int(args.get("recipe_id"), 0, 0, 10000000)
    try:
        RecipeService.get_recipe_for_user(user_id, rid)
        if not RecipeService.is_favorite(user_id, rid):
            RecipeService.toggle_favorite(user_id, rid)
        return {"ok": True, "target_type": "favorite_recipe", "target_id": str(rid), "message": "Resep disimpan ke Favorit."}
    except (LookupError, PermissionError) as exc:
        return {"ok": False, "error": str(exc)}


def _tool_generate_recipe_image(user_id: int, args: dict, force: bool = False, **_kw) -> dict:
    rid = parse_positive_int(args.get("recipe_id"), 0, 0, 10000000)
    try:
        recipe = RecipeService.get_recipe_for_user(user_id, rid)
    except (LookupError, PermissionError) as exc:
        return {"ok": False, "error": str(exc)}
    img = ImageGenerationService.generate_for_recipe(recipe, user_id=user_id, force_regenerate=force)
    return {
        "ok": img.generation_status == "completed",
        "target_type": "recipe_image",
        "target_id": str(img.id),
        "generation_status": img.generation_status,
        "image_url": img.image_url,
        "error": img.error_message,
        "message": "Foto makanan berhasil dibuat." if img.generation_status == "completed" else f"Pembuatan foto AI gagal ({img.error_message}); placeholder tetap ditampilkan.",
    }


def _tool_get_shopping_list(user_id: int, args: dict, **_kw) -> dict:
    data = ShoppingService.get_grouped_items(user_id)
    return {
        "ok": True,
        "total_count": data["total_count"],
        "purchased_count": data["purchased_count"],
        "grouped_items": data["grouped_items"],
    }


def _tool_add_shopping_item(user_id: int, args: dict, **_kw) -> dict:
    item = ShoppingService.add_item(user_id, args)
    return {
        "ok": True,
        "target_type": "shopping_list_item",
        "target_id": str(item.id),
        "item": item.to_dict(),
        "message": f"{item.name} ({item.quantity} {item.unit}) ditambahkan ke daftar belanja.",
    }


def _tool_add_missing_from_chat_or_recipe(user_id: int, args: dict, conversation=None, **_kw) -> dict:
    recipe_id = args.get("recipe_id")
    if recipe_id:
        try:
            recipe = RecipeService.get_recipe_for_user(user_id, int(recipe_id))
            ings = [
                {
                    "name": ri.name,
                    "quantity": ri.quantity,
                    "unit": ri.unit,
                    "category": ri.ingredient.category_name if ri.ingredient else "Lainnya",
                    "recipe_id": recipe.id,
                }
                for ri in recipe.ingredients
            ]
            added = ShoppingService.add_missing_from_recipes(user_id, ings, recipe_id=recipe.id)
            return {
                "ok": True,
                "target_type": "shopping_list",
                "added_count": added,
                "message": f"{added} bahan kurang dari '{recipe.title}' ditambahkan ke daftar belanja.",
            }
        except (LookupError, PermissionError) as exc:
            return {"ok": False, "error": str(exc)}

    if conversation is not None and conversation.recipes:
        latest = conversation.recipes[-1]
        missing = [i for i in latest.ingredients if i.pantry_status in ("partial", "missing")]
        added = 0
        for m in missing:
            qty_to_buy = m.need_to_buy_qty if (m.need_to_buy_qty and m.need_to_buy_qty > 0) else m.quantity
            ShoppingService.add_item(
                user_id,
                {
                    "name": m.ingredient_name,
                    "quantity": qty_to_buy,
                    "unit": m.unit,
                    "category": "Lainnya",
                    "recipe_id": latest.recipe_id,
                },
            )
            added += 1
        return {
            "ok": True,
            "target_type": "shopping_list",
            "added_count": added,
            "message": f"{added} bahan yang kurang dari '{latest.recipe_name}' berhasil dimasukkan ke daftar belanja.",
        }

    return {"ok": False, "error": "Belum ada resep di percakapan ini untuk diambil bahan kekurangannya."}


def _tool_update_shopping_item(user_id: int, args: dict, **_kw) -> dict:
    item_id = args.get("item_id")
    if not item_id and args.get("name"):
        slist = ShoppingService.get_or_create_active_list(user_id)
        norm = normalize_ingredient_name(args["name"])
        for it in slist.items:
            if norm in normalize_ingredient_name(it.name):
                item_id = it.id
                break
    if not item_id:
        return {"ok": False, "error": "Item belanja tidak ditemukan."}
    updated = ShoppingService.update_item(user_id, int(item_id), args)
    return {
        "ok": True,
        "target_type": "shopping_list_item",
        "target_id": str(updated.id),
        "item": updated.to_dict(),
        "message": f"Item belanja {updated.name} diperbarui.",
    }


def _tool_delete_shopping_item(user_id: int, args: dict, **_kw) -> dict:
    item_id = args.get("item_id")
    if not item_id and args.get("name"):
        slist = ShoppingService.get_or_create_active_list(user_id)
        norm = normalize_ingredient_name(args["name"])
        for it in slist.items:
            if norm in normalize_ingredient_name(it.name):
                item_id = it.id
                break
    if not item_id:
        return {"ok": False, "error": "Item belanja tidak ditemukan."}
    ShoppingService.delete_item(user_id, int(item_id))
    return {"ok": True, "target_type": "shopping_list_item", "target_id": str(item_id), "message": "Item dihapus dari daftar belanja."}


def _tool_create_meal_plan(user_id: int, args: dict, **_kw) -> dict:
    duration = parse_positive_int(args.get("duration_days"), 7, 3, 30)
    if duration not in (3, 7, 14, 30):
        duration = 7
    servings = parse_positive_int(args.get("servings"), 2, 1, 16)
    budget = parse_positive_int(args.get("budget_idr"), 0, 0, 100000000) or None
    max_time = parse_positive_int(args.get("max_cook_time"), 45, 15, 180)
    title = clean_text(args.get("title"), 160) or f"Meal Plan AI {duration} Hari"
    plan = MealPlanService.create_ai_meal_plan(
        user_id=user_id,
        title=title,
        duration_days=duration,
        servings=servings,
        budget_idr=budget,
        max_cook_time=max_time,
        include_snack=bool(args.get("include_snack", True)),
    )
    return {
        "ok": True,
        "target_type": "meal_plan",
        "target_id": str(plan.id),
        "plan_id": plan.id,
        "title": plan.title,
        "duration_days": plan.duration_days,
        "items_count": len(plan.items),
        "recipe_ids": list({i.recipe_id for i in plan.items}),
        "message": f"Meal plan '{plan.title}' ({plan.duration_days} hari, {len(plan.items)} menu) berhasil dibuat.",
    }


def _tool_get_meal_plan(user_id: int, args: dict, **_kw) -> dict:
    plan_id = args.get("plan_id")
    if plan_id:
        try:
            plan = MealPlanService.get_user_plan(user_id, int(plan_id))
        except LookupError as exc:
            return {"ok": False, "error": str(exc)}
    else:
        plan = MealPlan.query.filter_by(user_id=user_id).order_by(MealPlan.created_at.desc()).first()
        if not plan:
            return {"ok": True, "plan": None, "message": "Belum ada meal plan."}
    return {
        "ok": True,
        "plan": {
            "id": plan.id,
            "title": plan.title,
            "duration_days": plan.duration_days,
            "items": [
                {"id": i.id, "day": i.day_number, "slot": i.meal_slot, "recipe_id": i.recipe_id, "recipe": i.recipe.title}
                for i in plan.items
            ],
        },
    }


def _tool_update_meal_plan_item(user_id: int, args: dict, **_kw) -> dict:
    plan_id = parse_positive_int(args.get("plan_id"), 0, 0, 10000000)
    item_id = parse_positive_int(args.get("item_id"), 0, 0, 10000000)
    try:
        item = MealPlanService.swap_single_meal(user_id, plan_id, item_id)
        return {
            "ok": True,
            "target_type": "meal_plan_item",
            "target_id": str(item.id),
            "recipe_title": item.recipe.title,
            "message": f"Slot menu diganti ke {item.recipe.title}.",
        }
    except LookupError as exc:
        return {"ok": False, "error": str(exc)}


def _tool_delete_meal_plan(user_id: int, args: dict, **_kw) -> dict:
    plan_id = parse_positive_int(args.get("plan_id"), 0, 0, 10000000)
    try:
        MealPlanService.delete_plan(user_id, plan_id)
        return {"ok": True, "target_type": "meal_plan", "target_id": str(plan_id), "message": "Meal plan berhasil dihapus."}
    except LookupError as exc:
        return {"ok": False, "error": str(exc)}


def _tool_plan_to_shopping_list(user_id: int, args: dict, **_kw) -> dict:
    plan_id = args.get("plan_id")
    if not plan_id:
        latest = MealPlan.query.filter_by(user_id=user_id).order_by(MealPlan.created_at.desc()).first()
        if not latest:
            return {"ok": False, "error": "Belum ada meal plan."}
        plan_id = latest.id
    try:
        added = MealPlanService.generate_shopping_list_from_plan(user_id, int(plan_id))
        return {"ok": True, "target_type": "shopping_list", "added_count": added, "message": f"{added} bahan dari meal plan ditambahkan ke shopping list."}
    except LookupError as exc:
        return {"ok": False, "error": str(exc)}


def _tool_get_user_preferences(user_id: int, args: dict, **_kw) -> dict:
    return {"ok": True, "preferences": RecipeService.get_user_preferences_dict(user_id)}


def _tool_update_user_preferences(user_id: int, args: dict, **_kw) -> dict:
    pref = UserPreference.query.filter_by(user_id=user_id).first()
    if not pref:
        pref = UserPreference(user_id=user_id)
        db.session.add(pref)
    for field in ("is_vegetarian", "is_vegan", "is_halal", "gluten_free", "low_sugar", "non_spicy"):
        if field in args and args[field] is not None:
            setattr(pref, field, bool(args[field]))
    if "default_servings" in args and args["default_servings"] is not None:
        pref.default_servings = parse_positive_int(args["default_servings"], 2, 1, 16)
    if "allergies" in args and isinstance(args["allergies"], list):
        pref.allergies = args["allergies"]
    if "dietary_notes" in args:
        pref.dietary_notes = clean_text(args["dietary_notes"], 500)
    db.session.commit()
    return {"ok": True, "target_type": "user_preferences", "target_id": str(pref.id), "preferences": pref.to_dict(), "message": "Preferensi diet diperbarui."}


def _tool_get_dashboard_summary(user_id: int, args: dict, **_kw) -> dict:
    summary = PantryService.get_pantry_summary(user_id)
    favs = FavoriteRecipe.query.filter_by(user_id=user_id).count()
    plans = MealPlan.query.filter_by(user_id=user_id).count()
    shop = ShoppingService.get_grouped_items(user_id)
    return {
        "ok": True,
        "pantry_total": summary["total_count"],
        "low_stock_count": summary["low_stock_count"],
        "expiring_soon_count": summary["expiring_soon_count"],
        "expired_count": summary["expired_count"],
        "favorites_count": favs,
        "meal_plans_count": plans,
        "shopping_pending_count": shop["total_count"] - shop["purchased_count"],
    }


def _tool_get_expiring_ingredients(user_id: int, args: dict, **_kw) -> dict:
    summary = PantryService.get_pantry_summary(user_id)
    return {
        "ok": True,
        "expiring_soon": [i.to_dict() for i in summary["expiring_soon"]],
        "expired": [i.to_dict() for i in summary["expired"]],
        "low_stock": [i.to_dict() for i in summary["low_stock"]],
    }


TOOL_REGISTRY: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in [
        ToolSpec(
            "get_pantry_items", "pantry", "read",
            "Ambil daftar bahan makanan di pantry pengguna.",
            {"type": "object", "properties": {"search": {"type": "string"}, "category": {"type": "string"}, "status": {"type": "string"}}},
            _tool_get_pantry_items,
        ),
        ToolSpec(
            "search_ingredient", "pantry", "read",
            "Cari bahan makanan di master katalog & pantry.",
            {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
            _tool_search_ingredient,
        ),
        ToolSpec(
            "add_pantry_item", "pantry", "low_write",
            "Tambahkan bahan makanan ke pantry pengguna.",
            {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit": {"type": "string", "enum": ALLOWED_UNITS},
                    "category": {"type": "string", "enum": PANTRY_CATEGORIES},
                    "expiry_date": {"type": "string"},
                },
                "required": ["name"],
            },
            _tool_add_pantry_item,
        ),
        ToolSpec(
            "update_pantry_item", "pantry", "low_write",
            "Ubah jumlah, satuan, atau tanggal kedaluwarsa bahan pantry.",
            {
                "type": "object",
                "properties": {
                    "item_id": {"type": "integer"},
                    "name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit": {"type": "string"},
                    "is_low_stock": {"type": "boolean"},
                    "expiry_date": {"type": "string"},
                },
            },
            _tool_update_pantry_item,
        ),
        ToolSpec(
            "delete_pantry_item", "pantry", "high_risk",
            "Hapus bahan makanan dari pantry pengguna (memerlukan konfirmasi).",
            {"type": "object", "properties": {"item_id": {"type": "integer"}, "name": {"type": "string"}}},
            _tool_delete_pantry_item,
        ),
        ToolSpec(
            "generate_and_save_chat_recipe", "recipe", "chat_output",
            "Buat resep lengkap sesuai permintaan user & stok pantry, hitung harga IDR, buat foto makanan, dan simpan ke riwayat chat.",
            {
                "type": "object",
                "properties": {
                    "dish_request": {"type": "string"},
                    "servings": {"type": "integer"},
                    "meal_type": {"type": "string"},
                    "generate_image": {"type": "boolean"},
                },
                "required": ["dish_request"],
            },
            _tool_generate_and_save_chat_recipe,
        ),
        ToolSpec(
            "search_recipes", "recipe", "read",
            "Cari resep yang tersimpan di database.",
            {"type": "object", "properties": {"query": {"type": "string"}}},
            _tool_search_recipes,
        ),
        ToolSpec(
            "get_recipe_detail", "recipe", "read",
            "Ambil detail resep dan status kecocokan pantry.",
            {"type": "object", "properties": {"recipe_id": {"type": "integer"}}, "required": ["recipe_id"]},
            _tool_get_recipe_detail,
        ),
        ToolSpec(
            "add_favorite", "recipe", "low_write",
            "Simpan resep ke daftar favorit pengguna.",
            {"type": "object", "properties": {"recipe_id": {"type": "integer"}}, "required": ["recipe_id"]},
            _tool_add_favorite,
        ),
        ToolSpec(
            "generate_recipe_image", "recipe", "low_write",
            "Hasilkan foto makanan AI untuk resep tertentu.",
            {"type": "object", "properties": {"recipe_id": {"type": "integer"}}, "required": ["recipe_id"]},
            lambda user_id, args, **kw: _tool_generate_recipe_image(user_id, args, force=False, **kw),
        ),
        ToolSpec(
            "regenerate_recipe_image", "recipe", "low_write",
            "Buat ulang variasi foto makanan baru untuk resep.",
            {"type": "object", "properties": {"recipe_id": {"type": "integer"}}, "required": ["recipe_id"]},
            lambda user_id, args, **kw: _tool_generate_recipe_image(user_id, args, force=True, **kw),
        ),
        ToolSpec(
            "get_shopping_list", "shopping", "read",
            "Lihat daftar belanja aktif pengguna.",
            {"type": "object", "properties": {}},
            _tool_get_shopping_list,
        ),
        ToolSpec(
            "add_shopping_item", "shopping", "low_write",
            "Tambahkan satu item ke daftar belanja.",
            {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "quantity": {"type": "number"},
                    "unit": {"type": "string"},
                    "category": {"type": "string"},
                },
                "required": ["name"],
            },
            _tool_add_shopping_item,
        ),
        ToolSpec(
            "add_missing_recipe_ingredients_to_shopping", "shopping", "low_write",
            "Masukkan bahan yang belum tersedia di pantry dari resep terakhir atau recipe_id ke daftar belanja.",
            {"type": "object", "properties": {"recipe_id": {"type": "integer"}}},
            _tool_add_missing_from_chat_or_recipe,
        ),
        ToolSpec(
            "update_shopping_item", "shopping", "low_write",
            "Ubah jumlah atau status terbeli pada item daftar belanja.",
            {
                "type": "object",
                "properties": {"item_id": {"type": "integer"}, "name": {"type": "string"}, "quantity": {"type": "number"}, "is_purchased": {"type": "boolean"}},
            },
            _tool_update_shopping_item,
        ),
        ToolSpec(
            "mark_item_purchased", "shopping", "low_write",
            "Tandai item daftar belanja sudah dibeli.",
            {"type": "object", "properties": {"item_id": {"type": "integer"}, "name": {"type": "string"}}},
            lambda user_id, args, **kw: _tool_update_shopping_item(user_id, {**args, "is_purchased": True}, **kw),
        ),
        ToolSpec(
            "delete_shopping_item", "shopping", "high_risk",
            "Hapus item dari daftar belanja (memerlukan konfirmasi).",
            {"type": "object", "properties": {"item_id": {"type": "integer"}, "name": {"type": "string"}}},
            _tool_delete_shopping_item,
        ),
        ToolSpec(
            "create_meal_plan", "meal_planner", "low_write",
            "Buat meal plan (3, 7, 14, atau 30 hari) sesuai stok pantry dan preferensi.",
            {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "duration_days": {"type": "integer"},
                    "servings": {"type": "integer"},
                    "budget_idr": {"type": "integer"},
                    "include_snack": {"type": "boolean"},
                },
            },
            _tool_create_meal_plan,
        ),
        ToolSpec(
            "get_meal_plan", "meal_planner", "read",
            "Ambil rincian meal plan pengguna.",
            {"type": "object", "properties": {"plan_id": {"type": "integer"}}},
            _tool_get_meal_plan,
        ),
        ToolSpec(
            "update_meal_plan_item", "meal_planner", "low_write",
            "Ganti satu slot menu pada meal plan.",
            {"type": "object", "properties": {"plan_id": {"type": "integer"}, "item_id": {"type": "integer"}}, "required": ["plan_id", "item_id"]},
            _tool_update_meal_plan_item,
        ),
        ToolSpec(
            "create_shopping_list_from_meal_plan", "meal_planner", "low_write",
            "Masukkan seluruh bahan kurang dari meal plan ke daftar belanja.",
            {"type": "object", "properties": {"plan_id": {"type": "integer"}}},
            _tool_plan_to_shopping_list,
        ),
        ToolSpec(
            "delete_meal_plan", "meal_planner", "high_risk",
            "Hapus meal plan secara permanen (memerlukan konfirmasi).",
            {"type": "object", "properties": {"plan_id": {"type": "integer"}}, "required": ["plan_id"]},
            _tool_delete_meal_plan,
        ),
        ToolSpec(
            "get_user_preferences", "preferences", "read",
            "Baca preferensi diet dan alergi pengguna.",
            {"type": "object", "properties": {}},
            _tool_get_user_preferences,
        ),
        ToolSpec(
            "update_user_preferences", "preferences", "low_write",
            "Ubah preferensi diet, alergi, atau porsi bawaan.",
            {
                "type": "object",
                "properties": {
                    "is_vegetarian": {"type": "boolean"},
                    "is_vegan": {"type": "boolean"},
                    "is_halal": {"type": "boolean"},
                    "gluten_free": {"type": "boolean"},
                    "low_sugar": {"type": "boolean"},
                    "non_spicy": {"type": "boolean"},
                    "allergies": {"type": "array", "items": {"type": "string"}},
                    "default_servings": {"type": "integer"},
                },
            },
            _tool_update_user_preferences,
        ),
        ToolSpec(
            "get_dashboard_summary", "dashboard", "read",
            "Ambil ringkasan statistik dapur pengguna.",
            {"type": "object", "properties": {}},
            _tool_get_dashboard_summary,
        ),
        ToolSpec(
            "get_expiring_ingredients", "dashboard", "read",
            "Ambil daftar bahan yang hampir kedaluwarsa, sudah kedaluwarsa, dan stok menipis.",
            {"type": "object", "properties": {}},
            _tool_get_expiring_ingredients,
        ),
    ]
}
