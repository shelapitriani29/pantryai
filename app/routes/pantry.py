import base64
from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required
from app.extensions import limiter
from app.models import IngredientCategory
from app.services.ai_service import AIService
from app.services.pantry_service import PantryService
from app.utils.validators import ALLOWED_UNITS, PANTRY_CATEGORIES

pantry_bp = Blueprint("pantry", __name__)


@pantry_bp.route("/pantry")
@login_required
def pantry_page():
    categories = [c.name for c in IngredientCategory.query.order_by(IngredientCategory.sort_order.asc()).all()]
    if not categories:
        categories = PANTRY_CATEGORIES
    items = PantryService.get_user_pantry(current_user.id)
    summary = PantryService.get_pantry_summary(current_user.id)
    return render_template(
        "pantry/index.html",
        items=items,
        summary=summary,
        categories=categories,
        units=ALLOWED_UNITS,
    )


@pantry_bp.route("/api/pantry", methods=["GET"])
@login_required
def api_list_pantry():
    search = request.args.get("search", "")
    category = request.args.get("category", "")
    status = request.args.get("status", "")
    items = PantryService.get_user_pantry(current_user.id, search=search, category=category, status_filter=status)
    summary = PantryService.get_pantry_summary(current_user.id)
    return jsonify(
        {
            "ok": True,
            "items": [i.to_dict() for i in items],
            "summary": {
                "total_count": summary["total_count"],
                "expiring_soon_count": summary["expiring_soon_count"],
                "expired_count": summary["expired_count"],
                "low_stock_count": summary["low_stock_count"],
            },
        }
    )


@pantry_bp.route("/api/pantry", methods=["POST"])
@login_required
def api_create_pantry_item():
    payload = request.get_json(silent=True) or {}
    try:
        item = PantryService.add_item(current_user.id, payload)
        return jsonify({"ok": True, "item": item.to_dict(), "message": f"{item.name} ditambahkan ke pantry."}), 201
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@pantry_bp.route("/api/pantry/<int:item_id>", methods=["PUT", "PATCH"])
@login_required
def api_update_pantry_item(item_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        item = PantryService.update_item(current_user.id, item_id, payload)
        return jsonify({"ok": True, "item": item.to_dict(), "message": f"{item.name} berhasil diperbarui."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@pantry_bp.route("/api/pantry/<int:item_id>", methods=["DELETE"])
@login_required
def api_delete_pantry_item(item_id: int):
    try:
        PantryService.delete_item(current_user.id, item_id)
        return jsonify({"ok": True, "message": "Bahan berhasil dihapus dari pantry."})
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@pantry_bp.route("/api/ingredients/autocomplete", methods=["GET"])
@login_required
def api_autocomplete():
    q = request.args.get("q", "")
    suggestions = PantryService.autocomplete(q, user_id=current_user.id, limit=12)
    return jsonify({"ok": True, "suggestions": suggestions})


@pantry_bp.route("/api/pantry/scan-image", methods=["POST"])
@login_required
@limiter.limit("20 per hour")
def api_scan_pantry_image():
    image_bytes = None
    mime_type = "image/jpeg"

    if "image" in request.files:
        file_obj = request.files["image"]
        if not file_obj or not file_obj.filename:
            return jsonify({"ok": False, "error": "Pilih file foto bahan makanan terlebih dahulu."}), 400
        image_bytes = file_obj.read()
        mime_type = file_obj.mimetype or "image/jpeg"
    else:
        payload = request.get_json(silent=True) or {}
        b64_data = (payload.get("image_base64") or "").strip()
        if b64_data:
            if "," in b64_data and b64_data.startswith("data:"):
                header, b64_data = b64_data.split(",", 1)
                if ";" in header:
                    mime_type = header.split(":", 1)[1].split(";", 1)[0] or "image/jpeg"
            try:
                image_bytes = base64.b64decode(b64_data)
            except Exception:
                return jsonify({"ok": False, "error": "Format gambar base64 tidak valid."}), 400

    if not image_bytes:
        return jsonify({"ok": False, "error": "Foto bahan makanan wajib diunggah atau diambil dari kamera."}), 400
    if len(image_bytes) > 5 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Ukuran foto maksimal 5 MB."}), 400

    try:
        result = AIService.analyze_pantry_image(current_user.id, image_bytes, mime_type=mime_type)
        status_code = 200 if result.get("ok") else 422
        return jsonify(result), status_code
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Gagal memproses gambar: {exc}"}), 400
