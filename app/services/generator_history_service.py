from datetime import date, timedelta
from sqlalchemy import or_
from app.extensions import db
from app.models import AIGeneratorHistory, AIGeneratorResult
from app.utils.validators import clean_text


class GeneratorHistoryService:
    @staticmethod
    def _build_title_and_prompt(parameters: dict) -> tuple[str, str]:
        pantry = parameters.get("pantry_ingredients") or []
        manual = parameters.get("manual_ingredients") or []
        meal_type = parameters.get("meal_type") or "Makan siang"
        servings = parameters.get("servings") or 2
        extra = clean_text(parameters.get("extra_instruction"), 300)

        all_ings = [clean_text(x, 60) for x in (pantry + manual) if clean_text(x, 60)]
        ing_preview = ", ".join(all_ings[:4]) if all_ings else "Bahan Dapur"
        if len(all_ings) > 4:
            ing_preview += f" +{len(all_ings) - 4}"

        title = f"{meal_type}: {ing_preview}"
        if extra:
            title = f"{meal_type} ({extra[:40]})"

        prompt_parts = [f"Kategori: {meal_type}, Porsi: {servings}"]
        if all_ings:
            prompt_parts.append(f"Bahan: {', '.join(all_ings)}")
        if extra:
            prompt_parts.append(f"Catatan: {extra}")
        return clean_text(title, 200), " | ".join(prompt_parts)

    @staticmethod
    def save_generation(
        user_id: int,
        parameters: dict,
        saved_cards: list[dict],
        generator_type: str = "recipe",
        status: str = "completed",
        provider: str = "fallback",
        used_fallback: bool = True,
        metadata: dict | None = None,
    ) -> AIGeneratorHistory:
        title, prompt = GeneratorHistoryService._build_title_and_prompt(parameters)
        history = AIGeneratorHistory(
            user_id=user_id,
            title=title,
            prompt=prompt,
            generator_type=generator_type,
            status=status,
            provider=clean_text(provider, 40) or "fallback",
            used_fallback=bool(used_fallback),
        )
        history.parameters = parameters
        history.metadata_dict = metadata or {}
        db.session.add(history)
        db.session.flush()

        for card in saved_cards or []:
            res = AIGeneratorResult(
                history_id=history.id,
                recipe_id=card.get("id"),
                recipe_title=clean_text(card.get("title"), 180) or "Resep AI",
                image_url=clean_text(card.get("image_url"), 500) or "/static/images/recipes/default_dish.png",
            )
            res.snapshot = card
            db.session.add(res)

        db.session.commit()
        return history

    @staticmethod
    def list_history(user_id: int, search: str = "", limit: int = 40) -> list[dict]:
        query = AIGeneratorHistory.query.filter_by(user_id=user_id)
        if search:
            like = f"%{clean_text(search, 80)}%"
            query = query.filter(
                or_(AIGeneratorHistory.title.ilike(like), AIGeneratorHistory.prompt.ilike(like))
            )
        rows = query.order_by(AIGeneratorHistory.created_at.desc(), AIGeneratorHistory.id.desc()).limit(limit).all()

        today = date.today()
        yesterday = today - timedelta(days=1)
        week_ago = today - timedelta(days=7)

        out = []
        for h in rows:
            d = h.to_summary_dict()
            ref_date = h.created_at.date() if h.created_at else today
            if ref_date >= today:
                group = "Hari Ini"
            elif ref_date >= yesterday:
                group = "Kemarin"
            elif ref_date >= week_ago:
                group = "7 Hari Terakhir"
            else:
                group = "Lebih Lama"
            d["date_group"] = group
            out.append(d)
        return out

    @staticmethod
    def get_history_detail(user_id: int, history_id: int) -> dict:
        from app.models import Recipe, RecipeImage
        from app.ai.image_providers.service import FAILED_PLACEHOLDER_URL, ImageGenerationService
        from app.services.ai_service import AIService

        row = AIGeneratorHistory.query.filter_by(id=history_id, user_id=user_id).first()
        if not row:
            raise LookupError("Riwayat generator tidak ditemukan.")
        detail = row.to_detail_dict()

        # Rehydrate image mapping strictly by recipe_id without triggering any new generation
        recipe_ids = [r.get("recipe_id") or r.get("id") for r in detail.get("results", []) if (r.get("recipe_id") or r.get("id"))]
        recipes_by_rid = {}
        active_imgs_by_rid = {}
        latest_imgs_by_rid = {}
        if recipe_ids:
            for rec in Recipe.query.filter(Recipe.id.in_(recipe_ids)).all():
                recipes_by_rid[rec.id] = rec
            all_imgs = (
                RecipeImage.query.filter(RecipeImage.recipe_id.in_(recipe_ids))
                .order_by(RecipeImage.id.desc())
                .all()
            )
            for img in all_imgs:
                if img.recipe_id not in latest_imgs_by_rid:
                    latest_imgs_by_rid[img.recipe_id] = img
                if img.generation_status == "completed" and img.is_active and img.recipe_id not in active_imgs_by_rid:
                    active_imgs_by_rid[img.recipe_id] = img

        for card in detail.get("results", []):
            rid = card.get("recipe_id") or card.get("id")
            if not rid:
                continue
            card["recipe_id"] = rid
            rec_obj = recipes_by_rid.get(rid)
            if not card.get("nutrition_info"):
                card["nutrition_info"] = (rec_obj.nutrition_info if rec_obj and rec_obj.nutrition_info else AIService.estimate_nutrition_per_serving(
                    [{"name": i.get("name", "")} for i in (card.get("available_ingredients", []) + card.get("missing_ingredients", []))],
                    card.get("meal_type", ""),
                ))
            active_img = active_imgs_by_rid.get(rid)
            latest_img = latest_imgs_by_rid.get(rid)
            if active_img and ImageGenerationService.verify_local_generated_image(active_img.image_url):
                card["image_id"] = active_img.id
                card["image_url"] = active_img.image_url
                card["image_status"] = "completed"
                card["image_provider"] = active_img.provider
                card["image_prompt"] = active_img.prompt or ""
                card["image_error"] = None
            elif latest_img and latest_img.generation_status == "failed":
                card["image_id"] = latest_img.id
                card["image_url"] = FAILED_PLACEHOLDER_URL
                card["image_status"] = "failed"
                card["image_provider"] = latest_img.provider
                card["image_prompt"] = latest_img.prompt or ""
                card["image_error"] = latest_img.error_message
            else:
                # Verify existing snapshot url if it is a generated image
                snap_url = card.get("image_url") or ""
                if snap_url.startswith("/static/generated_images/") and ImageGenerationService.verify_local_generated_image(snap_url):
                    card["image_status"] = "completed"
                elif snap_url == FAILED_PLACEHOLDER_URL:
                    card["image_status"] = "failed"
                else:
                    card["image_status"] = card.get("image_status") or "failed"
                    if card["image_status"] == "failed":
                        card["image_url"] = FAILED_PLACEHOLDER_URL
        return detail

    @staticmethod
    def sync_recipe_image_in_history(recipe_id: int, img_record) -> None:
        """Persist updated image_id/image_url/status into linked AIGeneratorResult snapshots."""
        rows = AIGeneratorResult.query.filter_by(recipe_id=recipe_id).all()
        if not rows:
            return
        for res in rows:
            res.image_url = img_record.image_url
            snap = res.snapshot
            snap["image_id"] = img_record.id
            snap["image_url"] = img_record.image_url
            snap["image_status"] = img_record.generation_status
            snap["image_provider"] = img_record.provider
            snap["image_prompt"] = img_record.prompt or ""
            snap["image_error"] = img_record.error_message
            res.snapshot = snap
        db.session.commit()

    @staticmethod
    def rename_history(user_id: int, history_id: int, title: str) -> dict:
        row = AIGeneratorHistory.query.filter_by(id=history_id, user_id=user_id).first()
        if not row:
            raise LookupError("Riwayat generator tidak ditemukan.")
        cleaned = clean_text(title, 200)
        if not cleaned:
            raise ValueError("Judul tidak boleh kosong.")
        row.title = cleaned
        db.session.commit()
        return row.to_summary_dict()

    @staticmethod
    def delete_history(user_id: int, history_id: int) -> None:
        row = AIGeneratorHistory.query.filter_by(id=history_id, user_id=user_id).first()
        if not row:
            raise LookupError("Riwayat generator tidak ditemukan.")
        db.session.delete(row)
        db.session.commit()
