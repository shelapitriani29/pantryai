from functools import wraps
from flask import abort, jsonify, request
from flask_login import current_user


def admin_required(func):
    """Ensure authenticated user has admin role."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Autentikasi diperlukan."}), 401
            abort(401)
        if not getattr(current_user, "is_admin", False):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Akses admin diperlukan."}), 403
            abort(403)
        return func(*args, **kwargs)
    return wrapper
