import json
from app.extensions import db
from app.models.base import TimestampMixin, utcnow


class RecipeCategory(TimestampMixin, db.Model):
    __tablename__ = "recipe_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False, index=True)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(60), nullable=False, default="fa-utensils")
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    recipes = db.relationship("Recipe", back_populates="category_ref")


class Recipe(TimestampMixin, db.Model):
    __tablename__ = "recipes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("recipe_categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    title = db.Column(db.String(180), nullable=False, index=True)
    slug = db.Column(db.String(200), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    meal_type = db.Column(db.String(40), nullable=False, default="Makan siang", index=True)
    prep_time_minutes = db.Column(db.Integer, nullable=False, default=10)
    cook_time_minutes = db.Column(db.Integer, nullable=False, default=20)
    difficulty = db.Column(db.String(30), nullable=False, default="Mudah", index=True)
    servings = db.Column(db.Integer, nullable=False, default=2)
    image_url = db.Column(db.String(500), nullable=True)
    nutrition_info_json = db.Column(db.Text, nullable=True)
    nutrition_is_estimated = db.Column(db.Boolean, nullable=False, default=True)
    dietary_tags_json = db.Column(db.Text, nullable=False, default="[]")
    source = db.Column(db.String(30), nullable=False, default="ai", index=True)  # ai | curated | user
    is_curated = db.Column(db.Boolean, nullable=False, default=False, index=True)

    owner = db.relationship("User", back_populates="recipes")
    category_ref = db.relationship("RecipeCategory", back_populates="recipes")
    ingredients = db.relationship(
        "RecipeIngredient",
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeIngredient.sort_order",
    )
    steps = db.relationship(
        "CookingStep",
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="CookingStep.step_number",
    )
    favorites = db.relationship(
        "FavoriteRecipe",
        back_populates="recipe",
        cascade="all, delete-orphan",
    )
    history_entries = db.relationship(
        "RecipeHistory",
        back_populates="recipe",
        cascade="all, delete-orphan",
    )
    meal_plan_items = db.relationship(
        "MealPlanItem",
        back_populates="recipe",
        cascade="all, delete-orphan",
    )
    images = db.relationship(
        "RecipeImage",
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeImage.created_at.desc()",
    )

    @property
    def total_time_minutes(self) -> int:
        return (self.prep_time_minutes or 0) + (self.cook_time_minutes or 0)

    @property
    def nutrition_info(self) -> dict | None:
        if not self.nutrition_info_json:
            return None
        try:
            data = json.loads(self.nutrition_info_json)
            return data if isinstance(data, dict) and data else None
        except (ValueError, TypeError):
            return None

    @nutrition_info.setter
    def nutrition_info(self, value: dict | None) -> None:
        self.nutrition_info_json = json.dumps(value, ensure_ascii=False) if value else None

    @property
    def dietary_tags(self) -> list[str]:
        try:
            return json.loads(self.dietary_tags_json or "[]")
        except (ValueError, TypeError):
            return []

    @dietary_tags.setter
    def dietary_tags(self, tags: list[str]) -> None:
        self.dietary_tags_json = json.dumps([str(t).strip() for t in (tags or []) if str(t).strip()], ensure_ascii=False)


class RecipeIngredient(TimestampMixin, db.Model):
    __tablename__ = "recipe_ingredients"

    id = db.Column(db.Integer, primary_key=True)
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_id = db.Column(
        db.Integer,
        db.ForeignKey("ingredients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False, index=True)
    quantity = db.Column(db.Float, nullable=False, default=1.0)
    unit = db.Column(db.String(30), nullable=False, default="pcs")
    notes = db.Column(db.String(200), nullable=True)
    is_optional = db.Column(db.Boolean, nullable=False, default=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    recipe = db.relationship("Recipe", back_populates="ingredients")
    ingredient = db.relationship("Ingredient", back_populates="recipe_ingredients")


class CookingStep(TimestampMixin, db.Model):
    __tablename__ = "cooking_steps"

    id = db.Column(db.Integer, primary_key=True)
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    step_number = db.Column(db.Integer, nullable=False)
    instruction = db.Column(db.Text, nullable=False)
    estimated_minutes = db.Column(db.Integer, nullable=True)

    recipe = db.relationship("Recipe", back_populates="steps")


class FavoriteRecipe(TimestampMixin, db.Model):
    __tablename__ = "favorite_recipes"
    __table_args__ = (
        db.UniqueConstraint("user_id", "recipe_id", name="uq_favorite_user_recipe"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user = db.relationship("User", back_populates="favorites")
    recipe = db.relationship("Recipe", back_populates="favorites")


class RecipeHistory(TimestampMixin, db.Model):
    __tablename__ = "recipe_history"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_type = db.Column(db.String(30), nullable=False, default="generated", index=True)  # generated | viewed | cooked
    match_percentage = db.Column(db.Integer, nullable=True)
    cooked_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.String(255), nullable=True)

    user = db.relationship("User", back_populates="recipe_history")
    recipe = db.relationship("Recipe", back_populates="history_entries")

    def mark_cooked(self) -> None:
        self.action_type = "cooked"
        self.cooked_at = utcnow()


class RecipeImage(TimestampMixin, db.Model):
    __tablename__ = "recipe_images"

    id = db.Column(db.Integer, primary_key=True)
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    image_url = db.Column(db.String(500), nullable=False)
    storage_key = db.Column(db.String(255), nullable=False)
    provider = db.Column(db.String(60), nullable=False, default="placeholder")
    prompt = db.Column(db.Text, nullable=True)
    generation_status = db.Column(db.String(30), nullable=False, default="completed", index=True)  # completed | failed | pending
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    error_message = db.Column(db.String(500), nullable=True)

    recipe = db.relationship("Recipe", back_populates="images")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "recipe_id": self.recipe_id,
            "image_url": self.image_url,
            "storage_key": self.storage_key,
            "provider": self.provider,
            "prompt": self.prompt or "",
            "generation_status": self.generation_status,
            "is_active": self.is_active,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
