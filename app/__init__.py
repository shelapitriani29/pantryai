import os
from flask import Flask, jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from config import config_map
from app.extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    cfg_class = config_map.get(env_name, config_map["development"])

    flask_app = Flask(__name__)
    flask_app.config.from_object(cfg_class)

    try:
        os.makedirs(flask_app.config["UPLOAD_FOLDER"], exist_ok=True)
    except OSError:
        pass

    # Extensions
    db.init_app(flask_app)
    migrate.init_app(flask_app, db)
    login_manager.init_app(flask_app)
    csrf.init_app(flask_app)
    limiter.init_app(flask_app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Silakan masuk terlebih dahulu untuk melanjutkan."
    login_manager.login_message_category = "info"

    # Import models so Alembic / Flask-Migrate detects all tables
    import app.models  # noqa: F401

    # Register blueprints
    from app.routes import (
        admin_bp,
        api_v1_bp,
        auth_bp,
        main_bp,
        meal_plan_bp,
        pantry_bp,
        recipes_bp,
        shopping_bp,
    )

    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(main_bp)
    flask_app.register_blueprint(pantry_bp)
    flask_app.register_blueprint(recipes_bp)
    flask_app.register_blueprint(shopping_bp)
    flask_app.register_blueprint(meal_plan_bp)
    flask_app.register_blueprint(admin_bp)
    flask_app.register_blueprint(api_v1_bp)

    # Security Headers
    @flask_app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    # Error handlers
    @flask_app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Sesi keamanan CSRF kedaluwarsa. Muat ulang halaman."}), 400
        return render_template("errors/403.html", message="Token keamanan tidak valid atau kedaluwarsa."), 400

    @flask_app.errorhandler(403)
    def forbidden(_err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Akses ditolak."}), 403
        return render_template("errors/403.html"), 403

    @flask_app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Data tidak ditemukan."}), 404
        return render_template("errors/404.html"), 404

    @flask_app.errorhandler(429)
    def too_many_requests(_err):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Terlalu banyak permintaan. Coba beberapa saat lagi."}), 429
        return render_template("errors/429.html"), 429

    @flask_app.errorhandler(500)
    def internal_error(_err):
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "Terjadi kesalahan server."}), 500
        return render_template("errors/500.html"), 500

    # CLI commands
    @flask_app.cli.command("seed-db")
    def seed_db_command():
        from app.services.seed_service import seed_all
        counts = seed_all(create_default_admin=True)
        print("Database seeded:", counts)

    return flask_app
