from datetime import date, timedelta
from sqlalchemy import or_
from app.extensions import db
from app.models import (
    AIActionLog,
    AIActionSetting,
    ChatMessage,
    ChatRecipe,
    ChatRecipeImage,
    ChatRecipeIngredient,
    ChatRecipeStep,
    ChatRecipeTip,
    Conversation,
    PendingAIAction,
)
from app.models.base import utcnow
from app.utils.helpers import resolve_recipe_image
from app.utils.validators import clean_text


DEFAULT_MODULES = ["pantry", "recipe", "shopping", "meal_planner", "preferences"]


class ChatService:
    @staticmethod
    def ensure_user_ai_settings(user_id: int) -> list[AIActionSetting]:
        existing = {
            s.module_name: s
            for s in AIActionSetting.query.filter_by(user_id=user_id).all()
        }
        created = False
        for mod in DEFAULT_MODULES:
            if mod not in existing:
                setting = AIActionSetting(user_id=user_id, module_name=mod, auto_execute_enabled=False)
                db.session.add(setting)
                existing[mod] = setting
                created = True
        if created:
            db.session.commit()
        return [existing[m] for m in DEFAULT_MODULES]

    @staticmethod
    def is_auto_execute_enabled(user_id: int, module_name: str) -> bool:
        ChatService.ensure_user_ai_settings(user_id)
        s = AIActionSetting.query.filter_by(user_id=user_id, module_name=module_name).first()
        return bool(s and s.auto_execute_enabled)

    @staticmethod
    def update_ai_settings(user_id: int, updates: dict) -> list[dict]:
        settings = ChatService.ensure_user_ai_settings(user_id)
        for s in settings:
            if s.module_name in updates:
                s.auto_execute_enabled = bool(updates[s.module_name])
        db.session.commit()
        return [s.to_dict() for s in settings]

    @staticmethod
    def create_conversation(user_id: int, title: str = "Percakapan Baru") -> Conversation:
        conv = Conversation(
            user_id=user_id,
            title=clean_text(title, 180) or "Percakapan Baru",
            status="active",
            last_message_at=utcnow(),
        )
        db.session.add(conv)
        db.session.commit()
        return conv

    @staticmethod
    def list_conversations(user_id: int, search: str = "", include_archived: bool = False) -> list[dict]:
        query = Conversation.query.filter_by(user_id=user_id)
        if not include_archived:
            query = query.filter(Conversation.status == "active")
        if search:
            like = f"%{clean_text(search, 80)}%"
            query = query.filter(Conversation.title.ilike(like))
        convs = query.order_by(Conversation.last_message_at.desc(), Conversation.id.desc()).all()

        today = date.today()
        yesterday = today - timedelta(days=1)
        week_ago = today - timedelta(days=7)

        results = []
        for c in convs:
            d = c.to_dict()
            ref_date = c.last_message_at.date() if c.last_message_at else today
            if ref_date >= today:
                group = "Hari Ini"
            elif ref_date >= yesterday:
                group = "Kemarin"
            elif ref_date >= week_ago:
                group = "7 Hari Terakhir"
            else:
                group = "Lebih Lama"
            d["date_group"] = group
            results.append(d)
        return results

    @staticmethod
    def get_user_conversation(user_id: int, conversation_id: int) -> Conversation:
        conv = Conversation.query.filter_by(id=conversation_id, user_id=user_id).first()
        if not conv:
            raise LookupError("Percakapan tidak ditemukan.")
        return conv

    @staticmethod
    def get_conversation_full_state(user_id: int, conversation_id: int) -> dict:
        conv = ChatService.get_user_conversation(user_id, conversation_id)
        pending = (
            PendingAIAction.query.filter_by(user_id=user_id, conversation_id=conv.id, status="pending")
            .order_by(PendingAIAction.created_at.desc())
            .all()
        )
        action_logs = (
            AIActionLog.query.filter_by(user_id=user_id, conversation_id=conv.id)
            .order_by(AIActionLog.created_at.desc())
            .limit(15)
            .all()
        )
        recipes_list = [r.to_dict() for r in conv.recipes]
        return {
            "conversation": conv.to_dict(),
            "messages": [m.to_dict() for m in conv.messages],
            "recipes": recipes_list,
            "latest_recipe": recipes_list[-1] if recipes_list else None,
            "pending_actions": [p.to_dict() for p in pending],
            "action_logs": [a.to_dict() for a in action_logs],
        }

    @staticmethod
    def update_conversation(user_id: int, conversation_id: int, payload: dict) -> Conversation:
        conv = ChatService.get_user_conversation(user_id, conversation_id)
        if "title" in payload:
            t = clean_text(payload.get("title"), 180)
            if t:
                conv.title = t
        if "status" in payload and payload["status"] in ("active", "archived"):
            conv.status = payload["status"]
        db.session.commit()
        return conv

    @staticmethod
    def delete_conversation(user_id: int, conversation_id: int) -> None:
        conv = ChatService.get_user_conversation(user_id, conversation_id)
        db.session.delete(conv)
        db.session.commit()

    @staticmethod
    def append_message(
        conversation: Conversation,
        role: str,
        content: str,
        metadata: dict | None = None,
        status: str = "completed",
        content_format: str = "text",
    ) -> ChatMessage:
        msg = ChatMessage(
            conversation_id=conversation.id,
            role=role,
            content=content,
            content_format=content_format,
            status=status,
        )
        msg.metadata_dict = metadata or {}
        conversation.last_message_at = utcnow()
        if conversation.title == "Percakapan Baru" and role == "user":
            conversation.title = clean_text(content, 70) or "Percakapan Baru"
        db.session.add(msg)
        db.session.commit()
        return msg

    @staticmethod
    def save_chat_recipe_snapshot(
        conversation: Conversation,
        recipe_payload: dict,
        linked_recipe_id: int | None = None,
        image_record_data: dict | None = None,
    ) -> ChatRecipe:
        ings = recipe_payload.get("ingredients") or []
        servings = max(1, int(recipe_payload.get("servings") or 2))
        total_cost = sum(int(i.get("estimated_price_idr") or 0) for i in ings)
        missing_cost = sum(
            int(i.get("buy_estimated_price_idr") if i.get("buy_estimated_price_idr") is not None else (0 if i.get("in_pantry") else (i.get("estimated_price_idr") or 0)))
            for i in ings
        )
        cost_per_serving = int(recipe_payload.get("cost_per_serving") or round(total_cost / servings))
        missing_per_serving = int(recipe_payload.get("missing_cost_per_serving") or round(missing_cost / servings))

        chat_recipe = ChatRecipe(
            conversation_id=conversation.id,
            recipe_id=linked_recipe_id,
            recipe_name=clean_text(recipe_payload.get("recipe_name") or recipe_payload.get("dish_name"), 180) or "Resep AI",
            servings=servings,
            total_estimated_cost=total_cost,
            missing_ingredients_cost=missing_cost,
            cost_per_serving=cost_per_serving,
            missing_cost_per_serving=missing_per_serving,
        )
        chat_recipe.snapshot = {
            "description": clean_text(recipe_payload.get("description"), 1200),
            "prep_time_minutes": int(recipe_payload.get("prep_time_minutes") or 10),
            "cook_time_minutes": int(recipe_payload.get("cook_time_minutes") or 20),
            "difficulty": recipe_payload.get("difficulty") or "Mudah",
            "meal_type": recipe_payload.get("meal_type") or "Makan siang",
            "price_note": recipe_payload.get("price_note") or "Estimasi perkiraan harga bahan lokal (bukan harga pasar real-time).",
            "nutrition_info": recipe_payload.get("nutrition_info"),
        }
        db.session.add(chat_recipe)
        db.session.flush()

        for ing in ings:
            qty = float(ing.get("quantity") or 1.0)
            est_price = int(ing.get("estimated_price_idr") or 0)
            p_status = ing.get("pantry_status") or ("available" if ing.get("in_pantry") else "missing")
            need_buy = float(ing.get("need_to_buy_qty") if ing.get("need_to_buy_qty") is not None else (0.0 if p_status == "available" else qty))
            buy_price = int(ing.get("buy_estimated_price_idr") if ing.get("buy_estimated_price_idr") is not None else (0 if p_status == "available" else est_price))
            db.session.add(
                ChatRecipeIngredient(
                    chat_recipe_id=chat_recipe.id,
                    ingredient_name=clean_text(ing.get("name"), 120),
                    quantity=qty,
                    unit=clean_text(ing.get("unit"), 30) or "pcs",
                    estimated_price=est_price,
                    pantry_status=p_status,
                    pantry_stock_qty=float(ing.get("pantry_stock_qty") or 0.0),
                    pantry_unit=clean_text(ing.get("pantry_unit") or ing.get("unit"), 30) or "pcs",
                    need_to_buy_qty=need_buy,
                    buy_estimated_price=buy_price,
                    notes=clean_text(ing.get("notes"), 200) or None,
                )
            )

        for idx, st in enumerate(recipe_payload.get("steps") or []):
            instr = st.get("instruction") if isinstance(st, dict) else str(st)
            if clean_text(instr, 1200):
                db.session.add(
                    ChatRecipeStep(
                        chat_recipe_id=chat_recipe.id,
                        step_number=int(st.get("step_number") if isinstance(st, dict) else idx + 1),
                        instruction=clean_text(instr, 1200),
                    )
                )

        for tip in (recipe_payload.get("cooking_tips") or recipe_payload.get("tips") or []):
            if clean_text(tip, 500):
                db.session.add(ChatRecipeTip(chat_recipe_id=chat_recipe.id, tip_content=clean_text(tip, 500)))

        if image_record_data:
            db.session.add(
                ChatRecipeImage(
                    chat_recipe_id=chat_recipe.id,
                    image_url=image_record_data.get("image_url") or resolve_recipe_image(None, "", chat_recipe.recipe_name),
                    storage_key=image_record_data.get("storage_key") or "placeholder",
                    provider=image_record_data.get("provider") or "placeholder",
                    prompt=image_record_data.get("prompt") or "",
                    generation_status=image_record_data.get("generation_status") or "failed",
                )
            )

        db.session.commit()
        return chat_recipe

    @staticmethod
    def recalculate_chat_recipe_servings(user_id: int, chat_recipe_id: int, new_servings: int) -> dict:
        from app.models import PantryItem
        from app.services.ai_service import AIService

        cr = (
            ChatRecipe.query.join(Conversation)
            .filter(ChatRecipe.id == chat_recipe_id, Conversation.user_id == user_id)
            .first()
        )
        if not cr:
            raise LookupError("Resep percakapan tidak ditemukan.")

        new_serv = max(1, min(24, int(new_servings)))
        old_serv = max(1, int(cr.servings or 1))
        scale = new_serv / old_serv

        raw_ings = []
        for row in cr.ingredients:
            new_qty = round(max(0.1, (row.quantity or 1.0) * scale), 2)
            scaled_price = int(round((row.estimated_price or 0) * scale, -2)) if (row.estimated_price or 0) >= 200 else int(round((row.estimated_price or 0) * scale))
            raw_ings.append(
                {
                    "row": row,
                    "name": row.ingredient_name,
                    "quantity": new_qty,
                    "unit": row.unit,
                    "estimated_price_idr": max(500, scaled_price) if row.estimated_price else 0,
                    "notes": row.notes or "",
                }
            )

        pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
        eval_res = AIService.evaluate_ingredients_with_pantry(raw_ings, pantry_items, servings=new_serv)

        for item_pair, ev in zip(raw_ings, eval_res["ingredients"]):
            row = item_pair["row"]
            row.quantity = ev["quantity"]
            row.estimated_price = ev["estimated_price_idr"]
            row.pantry_status = ev["pantry_status"]
            row.pantry_stock_qty = ev["pantry_stock_qty"]
            row.pantry_unit = ev["pantry_unit"]
            row.need_to_buy_qty = ev["need_to_buy_qty"]
            row.buy_estimated_price = ev["buy_estimated_price_idr"]

        cr.servings = new_serv
        cr.total_estimated_cost = eval_res["estimated_total_price_idr"]
        cr.missing_ingredients_cost = eval_res["estimated_missing_price_idr"]
        cr.cost_per_serving = eval_res["cost_per_serving"]
        cr.missing_cost_per_serving = eval_res["missing_cost_per_serving"]
        db.session.commit()
        return cr.to_dict()
