import json
from app.extensions import db
from app.models.base import TimestampMixin, utcnow


class Conversation(TimestampMixin, db.Model):
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(180), nullable=False, default="Percakapan Baru")
    status = db.Column(db.String(20), nullable=False, default="active", index=True)  # active | archived
    last_message_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    messages = db.relationship(
        "ChatMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at.asc(), ChatMessage.id.asc()",
    )
    recipes = db.relationship(
        "ChatRecipe",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatRecipe.created_at.asc(), ChatRecipe.id.asc()",
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "last_message_at": self.last_message_at.isoformat() if self.last_message_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "recipe_count": len(self.recipes),
        }


class ChatMessage(TimestampMixin, db.Model):
    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = db.Column(db.String(20), nullable=False, index=True)  # user | assistant | system | tool
    content = db.Column(db.Text, nullable=False)
    content_format = db.Column(db.String(20), nullable=False, default="text")
    metadata_json = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="completed")

    conversation = db.relationship("Conversation", back_populates="messages")

    @property
    def metadata_dict(self) -> dict:
        if not self.metadata_json:
            return {}
        try:
            data = json.loads(self.metadata_json)
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    @metadata_dict.setter
    def metadata_dict(self, value: dict | None) -> None:
        self.metadata_json = json.dumps(value or {}, ensure_ascii=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "role": self.role,
            "content": self.content,
            "content_format": self.content_format,
            "metadata": self.metadata_dict,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ChatRecipe(TimestampMixin, db.Model):
    __tablename__ = "chat_recipes"

    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(
        db.Integer,
        db.ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipe_name = db.Column(db.String(180), nullable=False, index=True)
    servings = db.Column(db.Integer, nullable=False, default=2)
    total_estimated_cost = db.Column(db.Integer, nullable=False, default=0)
    missing_ingredients_cost = db.Column(db.Integer, nullable=False, default=0)
    cost_per_serving = db.Column(db.Integer, nullable=False, default=0)
    missing_cost_per_serving = db.Column(db.Integer, nullable=False, default=0)
    recipe_snapshot_json = db.Column(db.Text, nullable=False, default="{}")

    conversation = db.relationship("Conversation", back_populates="recipes")
    images = db.relationship(
        "ChatRecipeImage",
        back_populates="chat_recipe",
        cascade="all, delete-orphan",
        order_by="ChatRecipeImage.created_at.desc(), ChatRecipeImage.id.desc()",
    )
    ingredients = db.relationship(
        "ChatRecipeIngredient",
        back_populates="chat_recipe",
        cascade="all, delete-orphan",
        order_by="ChatRecipeIngredient.id.asc()",
    )
    steps = db.relationship(
        "ChatRecipeStep",
        back_populates="chat_recipe",
        cascade="all, delete-orphan",
        order_by="ChatRecipeStep.step_number.asc()",
    )
    tips = db.relationship(
        "ChatRecipeTip",
        back_populates="chat_recipe",
        cascade="all, delete-orphan",
        order_by="ChatRecipeTip.id.asc()",
    )

    @property
    def snapshot(self) -> dict:
        try:
            data = json.loads(self.recipe_snapshot_json or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    @snapshot.setter
    def snapshot(self, value: dict) -> None:
        self.recipe_snapshot_json = json.dumps(value or {}, ensure_ascii=False)

    def to_dict(self) -> dict:
        latest_img = self.images[0] if self.images else None
        serv = max(1, int(self.servings or 1))
        per_serving = self.cost_per_serving if self.cost_per_serving else int(round((self.total_estimated_cost or 0) / serv))
        missing_per_serving = self.missing_cost_per_serving if self.missing_cost_per_serving else int(round((self.missing_ingredients_cost or 0) / serv))
        return {
            "id": self.id,
            "conversation_id": self.conversation_id,
            "recipe_id": self.recipe_id,
            "recipe_name": self.recipe_name,
            "servings": self.servings,
            "total_estimated_cost": self.total_estimated_cost,
            "missing_ingredients_cost": self.missing_ingredients_cost,
            "cost_per_serving": per_serving,
            "missing_cost_per_serving": missing_per_serving,
            "snapshot": self.snapshot,
            "image": latest_img.to_dict() if latest_img else None,
            "images": [img.to_dict() for img in self.images],
            "ingredients": [ing.to_dict() for ing in self.ingredients],
            "steps": [st.to_dict() for st in self.steps],
            "tips": [t.tip_content for t in self.tips],
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ChatRecipeImage(TimestampMixin, db.Model):
    __tablename__ = "chat_recipe_images"

    id = db.Column(db.Integer, primary_key=True)
    chat_recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("chat_recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    image_url = db.Column(db.String(500), nullable=False)
    storage_key = db.Column(db.String(255), nullable=False)
    provider = db.Column(db.String(60), nullable=False, default="placeholder")
    prompt = db.Column(db.Text, nullable=True)
    generation_status = db.Column(db.String(30), nullable=False, default="completed", index=True)

    chat_recipe = db.relationship("ChatRecipe", back_populates="images")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "chat_recipe_id": self.chat_recipe_id,
            "image_url": self.image_url,
            "storage_key": self.storage_key,
            "provider": self.provider,
            "prompt": self.prompt or "",
            "generation_status": self.generation_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ChatRecipeIngredient(TimestampMixin, db.Model):
    __tablename__ = "chat_recipe_ingredients"

    id = db.Column(db.Integer, primary_key=True)
    chat_recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("chat_recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Float, nullable=False, default=1.0)
    unit = db.Column(db.String(30), nullable=False, default="pcs")
    estimated_price = db.Column(db.Integer, nullable=False, default=0)
    pantry_status = db.Column(db.String(20), nullable=False, default="missing")  # available | partial | missing
    pantry_stock_qty = db.Column(db.Float, nullable=False, default=0.0)
    pantry_unit = db.Column(db.String(30), nullable=True)
    need_to_buy_qty = db.Column(db.Float, nullable=False, default=0.0)
    buy_estimated_price = db.Column(db.Integer, nullable=False, default=0)
    notes = db.Column(db.String(200), nullable=True)

    chat_recipe = db.relationship("ChatRecipe", back_populates="ingredients")

    def to_dict(self) -> dict:
        status_label = "Tersedia"
        if self.pantry_status == "partial":
            status_label = f"Kurang {self.need_to_buy_qty:g} {self.unit}"
        elif self.pantry_status == "missing":
            status_label = "Perlu dibeli"
        return {
            "id": self.id,
            "name": self.ingredient_name,
            "quantity": self.quantity,
            "unit": self.unit,
            "estimated_price_idr": self.estimated_price,
            "in_pantry": self.pantry_status == "available",
            "pantry_status": self.pantry_status,
            "status_label": status_label,
            "pantry_stock_qty": self.pantry_stock_qty,
            "pantry_unit": self.pantry_unit or self.unit,
            "need_to_buy_qty": self.need_to_buy_qty,
            "buy_estimated_price_idr": self.buy_estimated_price,
            "notes": self.notes or "",
        }


class ChatRecipeStep(TimestampMixin, db.Model):
    __tablename__ = "chat_recipe_steps"

    id = db.Column(db.Integer, primary_key=True)
    chat_recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("chat_recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_number = db.Column(db.Integer, nullable=False)
    instruction = db.Column(db.Text, nullable=False)

    chat_recipe = db.relationship("ChatRecipe", back_populates="steps")

    def to_dict(self) -> dict:
        return {
            "step_number": self.step_number,
            "instruction": self.instruction,
        }


class ChatRecipeTip(TimestampMixin, db.Model):
    __tablename__ = "chat_recipe_tips"

    id = db.Column(db.Integer, primary_key=True)
    chat_recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("chat_recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tip_content = db.Column(db.Text, nullable=False)

    chat_recipe = db.relationship("ChatRecipe", back_populates="tips")
