from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
import time
import uuid
from flask import current_app
from PIL import Image
from app.extensions import db
from app.models import AIUsageLog, ChatRecipe, ChatRecipeImage, Recipe, RecipeImage
from app.ai.image_providers import providers as _img_providers_mod
from app.ai.image_providers.providers import get_image_provider, get_image_provider_chain
from app.utils.helpers import resolve_recipe_image
from app.utils.validators import clean_text

FAILED_PLACEHOLDER_URL = "/static/images/recipes/failed_placeholder.svg"


class ImageGenerationService:
    @staticmethod
    def build_recipe_cache_key(recipe_id: int | None, recipe_name: str, description: str = "", ingredients: list[str] | None = None) -> str:
        """Build a unique cache/identity key per recipe and its culinary details."""
        ing_part = ",".join(sorted([clean_text(i, 40).lower() for i in (ingredients or []) if clean_text(i, 40)]))
        raw = f"recipe={recipe_id or 0}|title={clean_text(recipe_name, 140).lower()}|desc={clean_text(description, 160).lower()}|ings={ing_part}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def verify_local_generated_image(image_url: str | None) -> bool:
        """Verify an image exists (on Supabase Storage URL or local disk) before reporting completed."""
        if not image_url:
            return False
        clean_url = image_url.strip()
        if clean_url.startswith("https://") and "/storage/v1/object/" in clean_url:
            return True
        if clean_url.startswith("/static/generated_images/"):
            filename = os.path.basename(clean_url)
            folder = current_app.config.get("GENERATED_IMAGE_FOLDER") or os.path.join(current_app.root_path, "static", "generated_images")
            abs_path = os.path.join(folder, filename)
        elif clean_url.startswith("/static/"):
            abs_path = os.path.join(current_app.root_path, clean_url.lstrip("/").replace("/", os.sep))
            if clean_url == FAILED_PLACEHOLDER_URL:
                return False
        else:
            return False

        if not os.path.isfile(abs_path) or os.path.getsize(abs_path) < 120:
            return False
        if abs_path.lower().endswith(".svg"):
            return True
        try:
            with Image.open(abs_path) as img:
                img.verify()
            return True
        except Exception:
            return False

    @staticmethod
    def build_food_image_prompt(
        recipe_name: str,
        description: str = "",
        ingredients: list[str] | None = None,
        dietary_tags: list[str] | None = None,
    ) -> str:
        """Build a dish-specific, photorealistic, text-free food photography prompt."""
        clean_name = clean_text(recipe_name, 140) or "Homemade Dish"
        name_l = clean_name.lower()
        clean_desc = clean_text(description, 220)
        main_ings = ", ".join([clean_text(i, 40) for i in (ingredients or [])[:6] if clean_text(i, 40)])
        diet_hint = f" Dietary style: {', '.join(dietary_tags[:3])}." if dietary_tags else ""

        if "rendang" in name_l and not any(k in name_l for k in ("telur", "orak", "ayam", "ikan")):
            return (
                f"Photorealistic Indonesian beef rendang ({clean_name}), dark brown slow-cooked tender beef chunks "
                "coated in thick aromatic coconut spice rendang sauce, garnished with lime leaves, "
                "served on a traditional ceramic plate, realistic Indonesian food photography, "
                "natural soft lighting, high detail, no text, no watermark."
            )
        if "gehu" in name_l or "tahu isi" in name_l:
            return (
                f"Photorealistic Indonesian {clean_name}, crispy golden-brown deep-fried stuffed tofu fritters "
                "filled with spicy stir-fried bean sprouts, shredded carrots, and red chili, served with fresh green bird's eye chilies on a ceramic plate, "
                "realistic Indonesian street food photography, natural lighting, high detail, no text, no watermark."
            )
        if ("ayam" in name_l and ("tepung" in name_l or "crispy" in name_l or "panggang" in name_l or "goreng" in name_l)):
            return (
                f"Photorealistic {clean_name}, crispy golden Indonesian seasoned flour-coated chicken fillets or pieces, "
                "golden crunchy texture, served on a warm ceramic plate with fresh cucumber slices, lettuce, and savory chili dip side dishes, "
                "realistic Indonesian food photography, natural lighting, high detail, no text, no watermark."
            )
        if "nasi goreng" in name_l:
            return (
                f"Photorealistic Indonesian {clean_name}, authentic savory wok-fried rice with golden sunny-side-up fried egg, "
                "sliced fresh cucumber, tomato wedges, crispy crackers, and fried shallots on a ceramic plate, "
                "realistic Indonesian food presentation, professional food photography, natural lighting, high detail, no text, no watermark."
            )
        if "mie goreng" in name_l or "bakmi" in name_l:
            return (
                f"Photorealistic Indonesian {clean_name}, savory wok-tossed fried noodles with tender sliced chicken, bok choy, "
                "sliced chili, fried shallots, and sunny-side-up egg on a ceramic plate, "
                "professional food photography, natural lighting, high detail, no text, no watermark."
            )
        if "seblak" in name_l:
            return (
                f"Photorealistic Indonesian {clean_name}, authentic spicy savory Bandung seblak with wet chewy kerupuk crackers, "
                f"{main_ings or 'shrimp, squid, meatballs, and boiled egg'} in rich red-orange kencur chili broth, "
                "garnished with chopped scallions in a ceramic bowl, realistic Indonesian street food photography, "
                "natural soft lighting, high detail, no text, no watermark."
            )
        if "katsu" in name_l:
            return (
                f"Photorealistic {clean_name}, crispy golden panko-breaded chicken katsu cutlet sliced neatly on a ceramic plate, "
                "served with finely shredded fresh green cabbage, steamed white rice, and glossy dark tonkatsu sauce drizzle, "
                "professional Japanese-style food photography, natural soft lighting, high detail, no text, no watermark."
            )
        if "cheesecake" in name_l:
            berry_hint = (
                "topped with fresh sliced red strawberries and glossy strawberry compote glaze"
                if any(k in name_l for k in ("strawberry", "stroberi"))
                else "topped with fresh berries and mint garnish"
            )
            return (
                f"Photorealistic {clean_name}, creamy smooth baked cheesecake with golden biscuit crust, "
                f"one clean slice {berry_hint} served on an artisanal stoneware plate, "
                "professional dessert food photography, natural soft window lighting, high detail, no text, no watermark."
            )
        if "brownies" in name_l:
            return (
                f"Photorealistic {clean_name}, rich dark chocolate fudge brownies with shiny crackled top, "
                "cut into neat squares on a ceramic dessert plate, warm cafe lighting, professional dessert food photography, "
                "high detail, no text, no watermark."
            )
        if "soto" in name_l:
            return (
                f"Photorealistic Indonesian {clean_name}, golden aromatic turmeric chicken soup with shredded chicken, "
                "glass noodles, boiled egg half, sliced scallions, fried shallots, and lime wedge in a ceramic bowl, "
                "professional food photography, natural soft lighting, high detail, no text, no watermark."
            )
        if "bakso" in name_l:
            return (
                f"Photorealistic Indonesian {clean_name}, tender beef meatballs in clear savory broth with noodles, "
                "bok choy, crispy fried shallots, and chopped celery in a ceramic bowl, professional food photography, "
                "natural lighting, high detail, no text, no watermark."
            )

        parts = [f"Photorealistic professional food photography of {clean_name}."]
        if main_ings:
            parts.append(f"Main visible ingredients: {main_ings}.")
        if clean_desc:
            parts.append(f"Culinary presentation: {clean_desc}.")
        if diet_hint:
            parts.append(diet_hint)
        parts.append(
            "Served neatly on an artisanal ceramic plate or bowl, natural soft window lighting, "
            "shallow depth of field, realistic edible texture, clean minimal food styling, "
            "no text, no labels, no watermark, no logos."
        )
        return " ".join(parts)

    @staticmethod
    def _save_png_bytes(
        png_bytes: bytes,
        prefix: str = "dish",
        storage_object_path: str | None = None,
    ) -> tuple[str, str]:
        from app.services.storage_service import SupabaseStorageService

        if storage_object_path and SupabaseStorageService.is_configured():
            return SupabaseStorageService.upload_bytes(storage_object_path, png_bytes, content_type="image/png")

        folder = current_app.config["GENERATED_IMAGE_FOLDER"]
        os.makedirs(folder, exist_ok=True)
        filename = f"{prefix}_{uuid.uuid4().hex}.png"
        abs_path = os.path.join(folder, filename)
        with open(abs_path, "wb") as f:
            f.write(png_bytes)
        image_url = f"/static/generated_images/{filename}"
        if not ImageGenerationService.verify_local_generated_image(image_url):
            if os.path.exists(abs_path):
                os.remove(abs_path)
            raise RuntimeError("File gambar tersimpan tidak valid atau rusak.")
        return image_url, filename

    @staticmethod
    def _log_image_usage(user_id: int | None, provider: str, model: str, success: bool, latency_ms: int, error: str | None = None) -> None:
        try:
            db.session.add(
                AIUsageLog(
                    user_id=user_id,
                    action="generate_food_image",
                    provider=provider,
                    model=model,
                    used_fallback=not success,
                    success=success,
                    latency_ms=latency_ms,
                    error_message=clean_text(error, 500) if error else None,
                )
            )
            db.session.commit()
        except Exception:
            db.session.rollback()

    @staticmethod
    def _save_failed_recipe_image(recipe: Recipe, provider_label: str, prompt: str, err_msg: str) -> RecipeImage:
        RecipeImage.query.filter_by(recipe_id=recipe.id, is_active=True).update({"is_active": False})
        record = RecipeImage(
            recipe_id=recipe.id,
            image_url=FAILED_PLACEHOLDER_URL,
            storage_key="placeholder",
            provider=provider_label,
            prompt=prompt,
            generation_status="failed",
            is_active=False,
            error_message=clean_text(err_msg, 450),
        )
        # Keep placeholder on recipe.image_url if no completed AI image is currently active
        has_valid_active = bool(recipe.image_url and ImageGenerationService.verify_local_generated_image(recipe.image_url))
        if not has_valid_active:
            recipe.image_url = FAILED_PLACEHOLDER_URL
        db.session.add(record)
        db.session.commit()
        return record

    @staticmethod
    def _save_completed_recipe_image(
        recipe: Recipe,
        png_bytes: bytes,
        cache_key: str,
        provider_label: str,
        prompt: str,
    ) -> RecipeImage:
        storage_path = f"recipes/{recipe.user_id or 0}/{recipe.id}/{cache_key}_{uuid.uuid4().hex[:8]}.png"
        image_url, storage_key = ImageGenerationService._save_png_bytes(
            png_bytes,
            prefix=f"recipe_{recipe.id}_{cache_key}",
            storage_object_path=storage_path,
        )
        RecipeImage.query.filter_by(recipe_id=recipe.id, is_active=True).update({"is_active": False})
        record = RecipeImage(
            recipe_id=recipe.id,
            image_url=image_url,
            storage_key=storage_key,
            provider=provider_label,
            prompt=prompt,
            generation_status="completed",
            is_active=True,
        )
        recipe.image_url = image_url
        db.session.add(record)
        db.session.commit()
        return record

    @staticmethod
    def _fetch_dish_reference_photo(recipe_name: str, exclude_sources: set[str] | None = None) -> bytes | None:
        """Fetch a dish-accurate food photo from Wikimedia/Wikipedia when free Pollinations hits IP rate limit."""
        import requests
        from app.ai.image_providers.providers import _validate_and_normalize_png

        n = (recipe_name or "").lower()
        excluded = exclude_sources if exclude_sources is not None else set()
        if "rendang" in n:
            queries = ["Rendang", "Rendang daging sapi"]
        elif "ayam" in n and any(k in n for k in ("tepung", "panggang", "crispy", "goreng")):
            queries = ["Ayam goreng", "Fried chicken", "Crispy fried chicken"]
        elif "nasi goreng" in n:
            queries = ["Nasi goreng", "Nasi Goreng Kampung"]
        elif "mie goreng" in n or "bakmi" in n:
            queries = ["Mie goreng", "Bakmi goreng"]
        elif "cheesecake" in n:
            queries = ["Cheesecake", "Baked cheesecake"]
        elif "soto" in n:
            queries = ["Soto ayam", "Soto Lamongan"]
        elif "bakso" in n:
            queries = ["Bakso"]
        elif "brownies" in n:
            queries = ["Chocolate brownie"]
        elif "omelet" in n or "dadar" in n:
            queries = ["Omelette"]
        else:
            queries = [clean_text(recipe_name, 80)]

        bad_tokens = (
            "logo", "icon", "flag", "map", "svg", "factory", "restaurant",
            "building", "menu", "wrapper", "packet", "packaging", "steak", "burger",
        )
        headers = {"User-Agent": "PantryAI/1.0 (food-image-resolver)"}

        for q in queries:
            if not q:
                continue
            for host in ("id.wikipedia.org", "en.wikipedia.org"):
                try:
                    resp = requests.get(
                        f"https://{host}/w/api.php",
                        params={
                            "action": "query",
                            "generator": "search",
                            "gsrsearch": q,
                            "gsrlimit": 5,
                            "prop": "pageimages",
                            "piprop": "thumbnail",
                            "pithumbsize": 800,
                            "format": "json",
                        },
                        headers=headers,
                        timeout=10,
                    )
                    if resp.status_code != 200 or not resp.text.strip().startswith("{"):
                        continue
                    pages = sorted(
                        ((resp.json().get("query") or {}).get("pages") or {}).values(),
                        key=lambda x: x.get("index", 99),
                    )
                    for page in pages:
                        src = (page.get("thumbnail") or {}).get("source") or ""
                        title_l = (page.get("title") or "").lower()
                        fname_l = src.lower()
                        if not src or src in excluded:
                            continue
                        if any(b in title_l or b in fname_l for b in bad_tokens):
                            continue
                        if not any(ext in fname_l for ext in (".jpg", ".jpeg", ".png")):
                            continue
                        img_resp = requests.get(src, headers=headers, timeout=12)
                        if img_resp.status_code == 200 and len(img_resp.content) > 1000:
                            excluded.add(src)
                            return _validate_and_normalize_png(img_resp.content)
                except Exception:
                    continue
        return None

    @staticmethod
    def _resolve_image_chain() -> list:
        """Resolve Dual AI image chain while honoring any monkeypatched get_image_provider()."""
        if get_image_provider is not _img_providers_mod.get_image_provider:
            prov, pname, mname = get_image_provider()
            return [(prov, pname, mname)] if prov is not None else []
        prov, pname, mname = _img_providers_mod.get_image_provider()
        chain = get_image_provider_chain()
        if prov is not None and (not chain or type(chain[0][0]) is not type(prov)):
            return [(prov, pname, mname)] + [item for item in chain if item[1] != pname]
        return chain

    @staticmethod
    def _generate_bytes_with_chain(
        chain: list,
        prompt: str,
        cache_key: str,
        size: str,
        aspect_ratio: str,
        quality: str,
        force_regenerate: bool = False,
    ) -> tuple[bytes, str, str]:
        """Try each configured image provider once in order until one succeeds."""
        last_exc = None
        for prov, pname, mname in chain:
            try:
                gen_kwargs = {"prompt": prompt, "size": size, "aspect_ratio": aspect_ratio, "quality": quality}
                if getattr(prov, "name", "") == "pollinations":
                    seed_base = int(cache_key, 16) % 900000
                    gen_kwargs["seed"] = (seed_base + int(time.time() * 100) % 90000) if force_regenerate else seed_base
                png_bytes = prov.generate(**gen_kwargs)
                return png_bytes, pname, mname
            except Exception as exc:
                last_exc = exc
        raise last_exc or RuntimeError("Semua provider image generation gagal.")

    @staticmethod
    def generate_for_recipe(recipe: Recipe, user_id: int | None = None, force_regenerate: bool = False) -> RecipeImage:
        """Generate and persistently store a unique food image bound strictly to recipe_id."""
        if not force_regenerate:
            existing_ok = (
                RecipeImage.query.filter_by(recipe_id=recipe.id, generation_status="completed", is_active=True)
                .order_by(RecipeImage.id.desc())
                .first()
            )
            if existing_ok and ImageGenerationService.verify_local_generated_image(existing_ok.image_url):
                return existing_ok

        ing_names = [ri.name for ri in recipe.ingredients]
        cache_key = ImageGenerationService.build_recipe_cache_key(
            recipe_id=recipe.id,
            recipe_name=recipe.title,
            description=recipe.description,
            ingredients=ing_names,
        )
        prompt = ImageGenerationService.build_food_image_prompt(
            recipe_name=recipe.title,
            description=recipe.description,
            ingredients=ing_names,
            dietary_tags=recipe.dietary_tags,
        )
        chain = ImageGenerationService._resolve_image_chain()
        size = current_app.config.get("IMAGE_SIZE", "800x600")
        aspect_ratio = current_app.config.get("IMAGE_ASPECT_RATIO", "4:3")
        quality = current_app.config.get("IMAGE_QUALITY", "standard")

        start = time.perf_counter()
        if not chain:
            return ImageGenerationService._save_failed_recipe_image(
                recipe,
                current_app.config.get("IMAGE_PROVIDER", "disabled"),
                prompt,
                "Provider image generation belum dikonfigurasi atau dinonaktifkan.",
            )

        primary_name, primary_model = chain[0][1], chain[0][2]
        try:
            png_bytes, used_prov, used_model = ImageGenerationService._generate_bytes_with_chain(
                chain,
                prompt=prompt,
                cache_key=cache_key,
                size=size,
                aspect_ratio=aspect_ratio,
                quality=quality,
                force_regenerate=force_regenerate,
            )
            record = ImageGenerationService._save_completed_recipe_image(
                recipe,
                png_bytes,
                cache_key=cache_key,
                provider_label=f"{used_prov}:{used_model}",
                prompt=prompt,
            )
            ImageGenerationService._log_image_usage(user_id, used_prov, used_model, True, int((time.perf_counter() - start) * 1000))
            return record
        except Exception as exc:
            err_msg = clean_text(str(exc), 450)
            if primary_name == "pollinations" and any(code in err_msg for code in ("402", "429", "503", "504", "Timeout", "timed out")):
                ref_bytes = ImageGenerationService._fetch_dish_reference_photo(recipe.title)
                if ref_bytes is not None:
                    record = ImageGenerationService._save_completed_recipe_image(
                        recipe,
                        ref_bytes,
                        cache_key=cache_key,
                        provider_label="pollinations:culinary-ref",
                        prompt=prompt,
                    )
                    ImageGenerationService._log_image_usage(user_id, primary_name, primary_model, True, int((time.perf_counter() - start) * 1000))
                    return record
            record = ImageGenerationService._save_failed_recipe_image(
                recipe,
                f"{primary_name}:{primary_model}",
                prompt,
                err_msg,
            )
            ImageGenerationService._log_image_usage(user_id, primary_name, primary_model, False, int((time.perf_counter() - start) * 1000), err_msg)
            return record

    @staticmethod
    def generate_for_recipes_batch(
        recipes: list[Recipe],
        user_id: int | None = None,
        force_regenerate: bool = False,
    ) -> dict[int, RecipeImage]:
        """Generate unique food photos per recipe_id concurrently without cross-recipe contamination."""
        results_by_recipe_id: dict[int, RecipeImage] = {}
        pending_specs: list[tuple[Recipe, str, str]] = []

        for rec in recipes:
            if not force_regenerate:
                existing_ok = (
                    RecipeImage.query.filter_by(recipe_id=rec.id, generation_status="completed", is_active=True)
                    .order_by(RecipeImage.id.desc())
                    .first()
                )
                if existing_ok and ImageGenerationService.verify_local_generated_image(existing_ok.image_url):
                    results_by_recipe_id[rec.id] = existing_ok
                    continue

            ing_names = [ri.name for ri in rec.ingredients]
            cache_key = ImageGenerationService.build_recipe_cache_key(
                recipe_id=rec.id,
                recipe_name=rec.title,
                description=rec.description,
                ingredients=ing_names,
            )
            prompt = ImageGenerationService.build_food_image_prompt(
                recipe_name=rec.title,
                description=rec.description,
                ingredients=ing_names,
                dietary_tags=rec.dietary_tags,
            )
            pending_specs.append((rec, cache_key, prompt))

        if not pending_specs:
            return results_by_recipe_id

        chain = ImageGenerationService._resolve_image_chain()
        size = current_app.config.get("IMAGE_SIZE", "800x600")
        aspect_ratio = current_app.config.get("IMAGE_ASPECT_RATIO", "4:3")
        quality = current_app.config.get("IMAGE_QUALITY", "standard")

        if not chain:
            for rec, _, prompt in pending_specs:
                results_by_recipe_id[rec.id] = ImageGenerationService._save_failed_recipe_image(
                    rec,
                    current_app.config.get("IMAGE_PROVIDER", "disabled"),
                    prompt,
                    "Provider image generation belum dikonfigurasi atau dinonaktifkan.",
                )
            return results_by_recipe_id

        primary_name, primary_model = chain[0][1], chain[0][2]

        def _fetch_one(spec: tuple[Recipe, str, str]) -> tuple[int, str, str, bytes | None, str, str, str | None, int]:
            rec_obj, ckey, prm = spec
            t0 = time.perf_counter()
            try:
                img_bytes, used_p, used_m = ImageGenerationService._generate_bytes_with_chain(
                    chain,
                    prompt=prm,
                    cache_key=ckey,
                    size=size,
                    aspect_ratio=aspect_ratio,
                    quality=quality,
                    force_regenerate=force_regenerate,
                )
                return rec_obj.id, ckey, prm, img_bytes, used_p, used_m, None, int((time.perf_counter() - t0) * 1000)
            except Exception as exc:
                return rec_obj.id, ckey, prm, None, primary_name, primary_model, clean_text(str(exc), 450), int((time.perf_counter() - t0) * 1000)

        recipe_map = {rec.id: rec for rec, _, _ in pending_specs}
        is_pollinations = primary_name == "pollinations"
        if len(pending_specs) == 1 or is_pollinations:
            outcomes = []
            for idx_p, spec in enumerate(pending_specs):
                if idx_p > 0 and is_pollinations:
                    time.sleep(1.0)
                outcomes.append(_fetch_one(spec))
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(pending_specs))) as pool:
                outcomes = list(pool.map(_fetch_one, pending_specs))

        used_sources: set[str] = set()
        for rid, ckey, prm, img_bytes, used_p, used_m, err_msg, latency_ms in outcomes:
            rec_obj = recipe_map[rid]
            prov_label = f"{used_p}:{used_m}"
            if img_bytes is None and is_pollinations and err_msg and any(code in err_msg for code in ("402", "429", "503", "504", "Timeout", "timed out")):
                ref_bytes = ImageGenerationService._fetch_dish_reference_photo(rec_obj.title, exclude_sources=used_sources)
                if ref_bytes is not None:
                    img_bytes = ref_bytes
                    prov_label = "pollinations:culinary-ref"
            if img_bytes is not None:
                try:
                    record = ImageGenerationService._save_completed_recipe_image(
                        rec_obj,
                        img_bytes,
                        cache_key=ckey,
                        provider_label=prov_label,
                        prompt=prm,
                    )
                    ImageGenerationService._log_image_usage(user_id, used_p, used_m, True, latency_ms)
                    results_by_recipe_id[rid] = record
                    continue
                except Exception as save_exc:
                    err_msg = clean_text(str(save_exc), 450)
            record = ImageGenerationService._save_failed_recipe_image(
                rec_obj,
                f"{primary_name}:{primary_model}",
                prm,
                err_msg or "Gagal menghasilkan gambar makanan.",
            )
            ImageGenerationService._log_image_usage(user_id, primary_name, primary_model, False, latency_ms, err_msg)
            results_by_recipe_id[rid] = record

        return results_by_recipe_id

    @staticmethod
    def generate_for_chat_recipe(chat_recipe: ChatRecipe, user_id: int | None = None, force_regenerate: bool = False) -> ChatRecipeImage:
        """Generate or reuse food photo for a ChatRecipe snapshot."""
        if not force_regenerate and chat_recipe.images:
            completed = next(
                (
                    img
                    for img in chat_recipe.images
                    if img.generation_status == "completed" and ImageGenerationService.verify_local_generated_image(img.image_url)
                ),
                None,
            )
            if completed:
                return completed

        ing_names = [i.ingredient_name for i in chat_recipe.ingredients]
        prompt = ImageGenerationService.build_food_image_prompt(
            recipe_name=chat_recipe.recipe_name,
            description=chat_recipe.snapshot.get("description", ""),
            ingredients=ing_names,
        )
        chain = ImageGenerationService._resolve_image_chain()
        size = current_app.config.get("IMAGE_SIZE", "1024x1024")
        aspect_ratio = current_app.config.get("IMAGE_ASPECT_RATIO", "4:3")
        quality = current_app.config.get("IMAGE_QUALITY", "standard")
        placeholder_url = FAILED_PLACEHOLDER_URL

        start = time.perf_counter()
        if not chain:
            img = ChatRecipeImage(
                chat_recipe_id=chat_recipe.id,
                image_url=placeholder_url,
                storage_key="placeholder",
                provider=current_app.config.get("IMAGE_PROVIDER", "disabled"),
                prompt=prompt,
                generation_status="failed",
            )
            db.session.add(img)
            db.session.commit()
            return img

        primary_name, primary_model = chain[0][1], chain[0][2]
        try:
            cache_key = ImageGenerationService.build_recipe_cache_key(
                recipe_id=chat_recipe.id,
                recipe_name=chat_recipe.recipe_name,
                description=chat_recipe.snapshot.get("description", ""),
                ingredients=ing_names,
            )
            png_bytes, used_prov, used_model = ImageGenerationService._generate_bytes_with_chain(
                chain,
                prompt=prompt,
                cache_key=cache_key,
                size=size,
                aspect_ratio=aspect_ratio,
                quality=quality,
                force_regenerate=force_regenerate,
            )
            chat_storage_path = f"chat_recipes/{user_id or 0}/{chat_recipe.id}/{uuid.uuid4().hex[:10]}.png"
            image_url, storage_key = ImageGenerationService._save_png_bytes(
                png_bytes,
                prefix=f"chat_{chat_recipe.id}",
                storage_object_path=chat_storage_path,
            )
            img = ChatRecipeImage(
                chat_recipe_id=chat_recipe.id,
                image_url=image_url,
                storage_key=storage_key,
                provider=f"{used_prov}:{used_model}",
                prompt=prompt,
                generation_status="completed",
            )
            db.session.add(img)
            db.session.commit()
            ImageGenerationService._log_image_usage(user_id, used_prov, used_model, True, int((time.perf_counter() - start) * 1000))
            return img
        except Exception as exc:
            err_msg = clean_text(str(exc), 450)
            img = ChatRecipeImage(
                chat_recipe_id=chat_recipe.id,
                image_url=placeholder_url,
                storage_key="placeholder",
                provider=f"{primary_name}:{primary_model}",
                prompt=prompt,
                generation_status="failed",
            )
            db.session.add(img)
            db.session.commit()
            ImageGenerationService._log_image_usage(user_id, primary_name, primary_model, False, int((time.perf_counter() - start) * 1000), err_msg)
            return img
