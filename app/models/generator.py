import json
from app.extensions import db
from app.models.base import TimestampMixin


class AIGeneratorHistory(TimestampMixin, db.Model):
    __tablename__ = "ai_generator_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(200), nullable=False, index=True)
    prompt = db.Column(db.Text, nullable=False)
    generator_type = db.Column(db.String(40), nullable=False, default="recipe", index=True)
    parameters_json = db.Column(db.Text, nullable=False, default="{}")
    status = db.Column(db.String(30), nullable=False, default="completed", index=True)
    provider = db.Column(db.String(40), nullable=False, default="fallback")
    used_fallback = db.Column(db.Boolean, nullable=False, default=False)
    metadata_json = db.Column(db.Text, nullable=True)

    results = db.relationship(
        "AIGeneratorResult",
        back_populates="history",
        cascade="all, delete-orphan",
        order_by="AIGeneratorResult.id.asc()",
    )

    @property
    def parameters(self) -> dict:
        try:
            data = json.loads(self.parameters_json or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    @parameters.setter
    def parameters(self, value: dict) -> None:
        self.parameters_json = json.dumps(value or {}, ensure_ascii=False)

    @property
    def metadata_dict(self) -> dict:
        try:
            data = json.loads(self.metadata_json or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    @metadata_dict.setter
    def metadata_dict(self, value: dict) -> None:
        self.metadata_json = json.dumps(value or {}, ensure_ascii=False)

    def to_summary_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "prompt": self.prompt,
            "generator_type": self.generator_type,
            "status": self.status,
            "provider": self.provider,
            "used_fallback": self.used_fallback,
            "result_count": len(self.results),
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def to_detail_dict(self) -> dict:
        data = self.to_summary_dict()
        data["parameters"] = self.parameters
        data["metadata"] = self.metadata_dict
        data["results"] = [r.to_dict() for r in self.results]
        return data


class AIGeneratorResult(TimestampMixin, db.Model):
    __tablename__ = "ai_generator_results"

    id = db.Column(db.Integer, primary_key=True)
    history_id = db.Column(
        db.Integer,
        db.ForeignKey("ai_generator_history.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipe_title = db.Column(db.String(180), nullable=False)
    image_url = db.Column(db.String(500), nullable=True)
    result_snapshot_json = db.Column(db.Text, nullable=False, default="{}")

    history = db.relationship("AIGeneratorHistory", back_populates="results")

    @property
    def snapshot(self) -> dict:
        try:
            data = json.loads(self.result_snapshot_json or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    @snapshot.setter
    def snapshot(self, value: dict) -> None:
        self.result_snapshot_json = json.dumps(value or {}, ensure_ascii=False)

    def to_dict(self) -> dict:
        snap = self.snapshot
        snap.setdefault("id", self.recipe_id)
        snap.setdefault("title", self.recipe_title)
        snap.setdefault("image_url", self.image_url or "/static/images/recipes/default_dish.png")
        snap["generator_result_id"] = self.id
        return snap
