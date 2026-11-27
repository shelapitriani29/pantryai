from app.extensions import db
from app.models.base import TimestampMixin


class AIUsageLog(TimestampMixin, db.Model):
    __tablename__ = "ai_usage_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action = db.Column(db.String(60), nullable=False, index=True)
    provider = db.Column(db.String(40), nullable=False, index=True)
    model = db.Column(db.String(80), nullable=False)
    used_fallback = db.Column(db.Boolean, nullable=False, default=False, index=True)
    success = db.Column(db.Boolean, nullable=False, default=True, index=True)
    latency_ms = db.Column(db.Integer, nullable=False, default=0)
    error_message = db.Column(db.String(500), nullable=True)


class AppSetting(TimestampMixin, db.Model):
    __tablename__ = "app_settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False, index=True)
    value = db.Column(db.String(500), nullable=False, default="")
    description = db.Column(db.String(255), nullable=True)
    is_public = db.Column(db.Boolean, nullable=False, default=False)
