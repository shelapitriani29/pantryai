import json
from app.extensions import db
from app.models.base import TimestampMixin


class AIActionLog(TimestampMixin, db.Model):
    __tablename__ = "ai_action_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action_name = db.Column(db.String(80), nullable=False, index=True)
    target_type = db.Column(db.String(60), nullable=True)
    target_id = db.Column(db.String(60), nullable=True)
    arguments_summary = db.Column(db.Text, nullable=True)
    result_summary = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="success", index=True)  # success | failed | pending | cancelled
    confirmation_required = db.Column(db.Boolean, nullable=False, default=False)
    confirmed_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "conversation_id": self.conversation_id,
            "action_name": self.action_name,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "arguments_summary": self.arguments_summary,
            "result_summary": self.result_summary,
            "status": self.status,
            "confirmation_required": self.confirmation_required,
            "confirmed_at": self.confirmed_at.isoformat() if self.confirmed_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class AIActionSetting(TimestampMixin, db.Model):
    __tablename__ = "ai_action_settings"
    __table_args__ = (
        db.UniqueConstraint("user_id", "module_name", name="uq_ai_setting_user_module"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    module_name = db.Column(db.String(40), nullable=False, index=True)  # pantry | recipe | shopping | meal_planner | preferences
    auto_execute_enabled = db.Column(db.Boolean, nullable=False, default=False)

    def to_dict(self) -> dict:
        return {
            "module_name": self.module_name,
            "auto_execute_enabled": self.auto_execute_enabled,
        }


class PendingAIAction(TimestampMixin, db.Model):
    __tablename__ = "pending_ai_actions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_payload_json = db.Column(db.Text, nullable=False)
    preview_summary = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)  # pending | confirmed | cancelled | expired
    expires_at = db.Column(db.DateTime, nullable=False, index=True)

    @property
    def action_payload(self) -> dict:
        try:
            data = json.loads(self.action_payload_json or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    @action_payload.setter
    def action_payload(self, value: dict) -> None:
        self.action_payload_json = json.dumps(value or {}, ensure_ascii=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "action_payload": self.action_payload,
            "preview_summary": self.preview_summary,
            "status": self.status,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
