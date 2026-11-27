from datetime import date, timedelta
from app.extensions import db
from app.models import Ingredient, IngredientCategory, PantryItem
from app.utils.validators import (
    ALLOWED_UNITS,
    PANTRY_CATEGORIES,
    clean_text,
    normalize_ingredient_name,
    parse_positive_float,
)
from app.utils.helpers import parse_iso_date


class PantryService:
    @staticmethod
    def get_user_pantry(
        user_id: int,
        search: str = "",
        category: str = "",
        status_filter: str = "",
    ) -> list[PantryItem]:
        query = PantryItem.query.filter_by(user_id=user_id)

        if category and category != "Semua":
            query = query.filter(PantryItem.category == category)

        if search:
            like_pattern = f"%{clean_text(search, 80)}%"
            query = query.filter(PantryItem.name.ilike(like_pattern))

        items = query.order_by(PantryItem.is_low_stock.desc(), PantryItem.name.asc()).all()

        if status_filter == "low_stock":
            items = [i for i in items if i.is_low_stock]
        elif status_filter == "expiring_soon":
            items = [i for i in items if i.expiry_status in ("expiring_soon", "expired")]
        elif status_filter == "expired":
            items = [i for i in items if i.expiry_status == "expired"]

        return items

    @staticmethod
    def get_pantry_summary(user_id: int) -> dict:
        items = PantryItem.query.filter_by(user_id=user_id).all()
        today = date.today()
        soon_cutoff = today + timedelta(days=5)
        expiring_soon = [
            i for i in items if i.expiry_date and today <= i.expiry_date <= soon_cutoff
        ]
        expired = [i for i in items if i.expiry_date and i.expiry_date < today]
        low_stock = [i for i in items if i.is_low_stock]
        return {
            "total_count": len(items),
            "expiring_soon": expiring_soon,
            "expiring_soon_count": len(expiring_soon),
            "expired": expired,
            "expired_count": len(expired),
            "low_stock": low_stock,
            "low_stock_count": len(low_stock),
        }

    @staticmethod
    def resolve_or_create_ingredient(name: str, category: str, unit: str) -> Ingredient:
        cleaned_name = clean_text(name, 120)
        norm = normalize_ingredient_name(cleaned_name)
        ingredient = Ingredient.query.filter_by(normalized_name=norm).first()
        if ingredient:
            return ingredient

        cat_obj = IngredientCategory.query.filter_by(name=category).first()
        ingredient = Ingredient(
            name=cleaned_name,
            normalized_name=norm or cleaned_name.lower(),
            category_id=cat_obj.id if cat_obj else None,
            category_name=category,
            default_unit=unit,
            is_common=False,
        )
        db.session.add(ingredient)
        db.session.flush()
        return ingredient

    @staticmethod
    def add_item(user_id: int, payload: dict) -> PantryItem:
        name = clean_text(payload.get("name"), 120)
        if not name:
            raise ValueError("Nama bahan makanan wajib diisi.")

        category = clean_text(payload.get("category"), 80) or "Lainnya"
        if category not in PANTRY_CATEGORIES:
            cat_exists = IngredientCategory.query.filter_by(name=category).first()
            if not cat_exists:
                category = "Lainnya"

        unit = clean_text(payload.get("unit"), 30) or "pcs"
        if unit not in ALLOWED_UNITS:
            unit = "pcs"

        quantity = parse_positive_float(payload.get("quantity"), default=1.0)
        expiry_date = parse_iso_date(payload.get("expiry_date"))
        is_low_stock = bool(payload.get("is_low_stock", False))
        notes = clean_text(payload.get("notes"), 255) or None

        ingredient = PantryService.resolve_or_create_ingredient(name, category, unit)

        item = PantryItem(
            user_id=user_id,
            ingredient_id=ingredient.id,
            name=name,
            category=category,
            quantity=quantity,
            unit=unit,
            expiry_date=expiry_date,
            is_low_stock=is_low_stock,
            notes=notes,
        )
        db.session.add(item)
        db.session.commit()
        return item

    @staticmethod
    def update_item(user_id: int, item_id: int, payload: dict) -> PantryItem:
        item = PantryItem.query.filter_by(id=item_id, user_id=user_id).first()
        if not item:
            raise LookupError("Bahan pantry tidak ditemukan.")

        if "name" in payload:
            name = clean_text(payload.get("name"), 120)
            if not name:
                raise ValueError("Nama bahan tidak boleh kosong.")
            item.name = name

        if "category" in payload:
            category = clean_text(payload.get("category"), 80) or "Lainnya"
            if category in PANTRY_CATEGORIES or IngredientCategory.query.filter_by(name=category).first():
                item.category = category

        if "unit" in payload:
            unit = clean_text(payload.get("unit"), 30)
            if unit in ALLOWED_UNITS:
                item.unit = unit

        if "quantity" in payload:
            item.quantity = parse_positive_float(payload.get("quantity"), default=item.quantity)

        if "expiry_date" in payload:
            item.expiry_date = parse_iso_date(payload.get("expiry_date"))

        if "is_low_stock" in payload:
            item.is_low_stock = bool(payload.get("is_low_stock"))

        if "notes" in payload:
            item.notes = clean_text(payload.get("notes"), 255) or None

        db.session.commit()
        return item

    @staticmethod
    def delete_item(user_id: int, item_id: int) -> None:
        item = PantryItem.query.filter_by(id=item_id, user_id=user_id).first()
        if not item:
            raise LookupError("Bahan pantry tidak ditemukan.")
        db.session.delete(item)
        db.session.commit()

    @staticmethod
    def autocomplete(query_text: str, user_id: int | None = None, limit: int = 12) -> list[dict]:
        q = clean_text(query_text, 60)
        results: dict[str, dict] = {}

        if user_id:
            user_items = (
                PantryItem.query.filter(
                    PantryItem.user_id == user_id,
                    PantryItem.name.ilike(f"%{q}%"),
                )
                .limit(limit)
                .all()
            )
            for item in user_items:
                key = normalize_ingredient_name(item.name)
                results[key] = {
                    "name": item.name,
                    "category": item.category,
                    "default_unit": item.unit,
                    "in_pantry": True,
                }

        master_query = Ingredient.query
        if q:
            master_query = master_query.filter(Ingredient.name.ilike(f"%{q}%"))
        master_items = master_query.order_by(Ingredient.is_common.desc(), Ingredient.name.asc()).limit(limit).all()

        for ing in master_items:
            key = ing.normalized_name
            if key not in results:
                results[key] = {
                    "name": ing.name,
                    "category": ing.category_name,
                    "default_unit": ing.default_unit,
                    "in_pantry": False,
                }

        return list(results.values())[:limit]
