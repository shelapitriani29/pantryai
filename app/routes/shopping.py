from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required
from app.services.shopping_service import ShoppingService
from app.utils.validators import ALLOWED_UNITS, PANTRY_CATEGORIES

shopping_bp = Blueprint("shopping", __name__)


@shopping_bp.route("/shopping-list")
@login_required
def shopping_page():
    data = ShoppingService.get_grouped_items(current_user.id)
    return render_template(
        "shopping/index.html",
        **data,
        categories=PANTRY_CATEGORIES,
        units=ALLOWED_UNITS,
    )


@shopping_bp.route("/api/shopping-list", methods=["GET"])
@login_required
def api_get_shopping_list():
    data = ShoppingService.get_grouped_items(current_user.id)
    return jsonify(
        {
            "ok": True,
            "grouped_items": data["grouped_items"],
            "in_pantry_matches": data["in_pantry_matches"],
            "total_count": data["total_count"],
            "purchased_count": data["purchased_count"],
        }
    )


@shopping_bp.route("/api/shopping-list", methods=["POST"])
@login_required
def api_add_shopping_item():
    payload = request.get_json(silent=True) or {}
    try:
        item = ShoppingService.add_item(current_user.id, payload)
        return jsonify({"ok": True, "item": item.to_dict(), "message": f"{item.name} ditambahkan ke daftar belanja."}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@shopping_bp.route("/api/shopping-list/<int:item_id>", methods=["PUT", "PATCH"])
@login_required
def api_update_shopping_item(item_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        item = ShoppingService.update_item(current_user.id, item_id, payload)
        return jsonify({"ok": True, "item": item.to_dict()})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@shopping_bp.route("/api/shopping-list/<int:item_id>", methods=["DELETE"])
@login_required
def api_delete_shopping_item(item_id: int):
    try:
        ShoppingService.delete_item(current_user.id, item_id)
        return jsonify({"ok": True, "message": "Item dihapus dari daftar belanja."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@shopping_bp.route("/api/shopping-list/mark-pantry-matches", methods=["POST"])
@login_required
def api_mark_pantry_matches():
    count = ShoppingService.mark_pantry_matches_purchased(current_user.id)
    return jsonify({"ok": True, "marked_count": count, "message": f"{count} item yang sudah ada di pantry ditandai sudah dibeli."})


@shopping_bp.route("/api/shopping-list/move-purchased-to-pantry", methods=["POST"])
@login_required
def api_move_purchased():
    count = ShoppingService.move_purchased_to_pantry(current_user.id)
    return jsonify({"ok": True, "moved_count": count, "message": f"{count} bahan yang dibeli dipindahkan ke Pantry."})


@shopping_bp.route("/api/shopping-list/bulk-add", methods=["POST"])
@login_required
def api_bulk_add_shopping():
    payload = request.get_json(silent=True) or {}
    items = payload.get("items") or []
    if not isinstance(items, list) or not items:
        return jsonify({"ok": False, "error": "Tidak ada bahan untuk ditambahkan."}), 400
    added = 0
    for item in items[:50]:
        if isinstance(item, dict) and item.get("name"):
            ShoppingService.add_item(current_user.id, item)
            added += 1
    return jsonify({"ok": True, "added_count": added, "message": f"{added} bahan ditambahkan ke Daftar Belanja."}), 201
