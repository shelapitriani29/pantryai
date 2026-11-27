from collections import defaultdict
from app.extensions import db
from app.models import PantryItem, ShoppingList, ShoppingListItem
from app.services.ai_service import AIService
from app.services.pantry_service import PantryService
from app.utils.validators import ALLOWED_UNITS, PANTRY_CATEGORIES, clean_text, normalize_ingredient_name, parse_positive_float


class ShoppingService:
    @staticmethod
    def get_or_create_active_list(user_id: int, title: str = "Daftar Belanja Utama") -> ShoppingList:
        active = ShoppingList.query.filter_by(user_id=user_id, is_active=True).order_by(ShoppingList.id.desc()).first()
        if active:
            return active
        new_list = ShoppingList(user_id=user_id, title=title, is_active=True)
        db.session.add(new_list)
        db.session.commit()
        return new_list

    @staticmethod
    def get_grouped_items(user_id: int) -> dict:
        slist = ShoppingService.get_or_create_active_list(user_id)
        pantry_norms = {
            normalize_ingredient_name(p.name)
            for p in PantryItem.query.filter_by(user_id=user_id).all()
        }
        grouped: dict[str, list[dict]] = defaultdict(list)
        in_pantry_matches = []

        for item in slist.items:
            d = item.to_dict()
            norm = normalize_ingredient_name(item.name)
            already_in_pantry = bool(
                not item.is_purchased and any(norm == p or (len(p) >= 3 and (p in norm or norm in p)) for p in pantry_norms if p)
            )
            d["already_in_pantry"] = already_in_pantry
            if already_in_pantry:
                in_pantry_matches.append(d)
            grouped[item.category or "Lainnya"].append(d)

        return {
            "shopping_list": slist,
            "grouped_items": dict(grouped),
            "in_pantry_matches": in_pantry_matches,
            "total_count": len(slist.items),
            "purchased_count": sum(1 for i in slist.items if i.is_purchased),
        }

    @staticmethod
    def add_item(user_id: int, payload: dict) -> ShoppingListItem:
        slist = ShoppingService.get_or_create_active_list(user_id)
        name = clean_text(payload.get("name"), 120)
        if not name:
            raise ValueError("Nama bahan wajib diisi.")

        category = clean_text(payload.get("category"), 80) or "Lainnya"
        if category not in PANTRY_CATEGORIES:
            category = "Lainnya"

        unit = clean_text(payload.get("unit"), 30) or "pcs"
        if unit not in ALLOWED_UNITS:
            unit = "pcs"

        quantity = parse_positive_float(payload.get("quantity"), default=1.0)
        recipe_id = payload.get("recipe_id")

        norm_name = normalize_ingredient_name(name)
        for existing in slist.items:
            if not existing.is_purchased and normalize_ingredient_name(existing.name) == norm_name and existing.unit == unit:
                existing.quantity = round(existing.quantity + quantity, 2)
                db.session.commit()
                return existing

        ing = PantryService.resolve_or_create_ingredient(name, category, unit)
        item = ShoppingListItem(
            shopping_list_id=slist.id,
            ingredient_id=ing.id,
            recipe_id=int(recipe_id) if recipe_id else None,
            name=name,
            category=ing.category_name or category,
            quantity=quantity,
            unit=unit,
            is_purchased=False,
        )
        db.session.add(item)
        db.session.commit()
        return item

    @staticmethod
    def add_missing_from_recipes(user_id: int, recipe_ingredients: list[dict], recipe_id: int | None = None) -> int:
        pantry_items = PantryItem.query.filter_by(user_id=user_id).all()
        owned = [p.name for p in pantry_items]
        to_add = AIService.generate_shopping_list(recipe_ingredients, owned)
        count = 0
        for item_data in to_add:
            ShoppingService.add_item(
                user_id,
                {
                    "name": item_data["name"],
                    "category": item_data.get("category", "Lainnya"),
                    "quantity": item_data["quantity"],
                    "unit": item_data["unit"],
                    "recipe_id": recipe_id or item_data.get("recipe_id"),
                },
            )
            count += 1
        return count

    @staticmethod
    def update_item(user_id: int, item_id: int, payload: dict) -> ShoppingListItem:
        item = (
            ShoppingListItem.query.join(ShoppingList)
            .filter(ShoppingListItem.id == item_id, ShoppingList.user_id == user_id)
            .first()
        )
        if not item:
            raise LookupError("Item daftar belanja tidak ditemukan.")

        if "quantity" in payload:
            item.quantity = parse_positive_float(payload.get("quantity"), default=item.quantity)
        if "unit" in payload:
            u = clean_text(payload.get("unit"), 30)
            if u in ALLOWED_UNITS:
                item.unit = u
        if "is_purchased" in payload:
            item.is_purchased = bool(payload.get("is_purchased"))
        if "name" in payload:
            n = clean_text(payload.get("name"), 120)
            if n:
                item.name = n
        db.session.commit()
        return item

    @staticmethod
    def delete_item(user_id: int, item_id: int) -> None:
        item = (
            ShoppingListItem.query.join(ShoppingList)
            .filter(ShoppingListItem.id == item_id, ShoppingList.user_id == user_id)
            .first()
        )
        if not item:
            raise LookupError("Item daftar belanja tidak ditemukan.")
        db.session.delete(item)
        db.session.commit()

    @staticmethod
    def mark_pantry_matches_purchased(user_id: int) -> int:
        data = ShoppingService.get_grouped_items(user_id)
        matches = data["in_pantry_matches"]
        ids = [m["id"] for m in matches]
        if not ids:
            return 0
        items = ShoppingListItem.query.filter(ShoppingListItem.id.in_(ids)).all()
        for item in items:
            item.is_purchased = True
        db.session.commit()
        return len(items)

    @staticmethod
    def move_purchased_to_pantry(user_id: int) -> int:
        slist = ShoppingService.get_or_create_active_list(user_id)
        purchased = [i for i in slist.items if i.is_purchased]
        added = 0
        for item in purchased:
            PantryService.add_item(
                user_id,
                {
                    "name": item.name,
                    "category": item.category,
                    "quantity": item.quantity,
                    "unit": item.unit,
                },
            )
            db.session.delete(item)
            added += 1
        db.session.commit()
        return added
