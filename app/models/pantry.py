from datetime import date
from app.extensions import db
from app.models.base import TimestampMixin


class IngredientCategory(TimestampMixin, db.Model):
    __tablename__ = "ingredient_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False, index=True)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    icon = db.Column(db.String(60), nullable=False, default="fa-basket-shopping")
    sort_order = db.Column(db.Integer, nullable=False, default=0)

    ingredients = db.relationship(
        "Ingredient",
        back_populates="category_ref",
        cascade="all, delete-orphan",
    )


class Ingredient(TimestampMixin, db.Model):
    __tablename__ = "ingredients"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    normalized_name = db.Column(db.String(120), unique=True, nullable=False, index=True)
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("ingredient_categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    category_name = db.Column(db.String(80), nullable=False, default="Lainnya", index=True)
    default_unit = db.Column(db.String(30), nullable=False, default="gram")
    is_common = db.Column(db.Boolean, nullable=False, default=True)

    category_ref = db.relationship("IngredientCategory", back_populates="ingredients")
    pantry_items = db.relationship("PantryItem", back_populates="ingredient")
    recipe_ingredients = db.relationship("RecipeIngredient", back_populates="ingredient")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category_name,
            "default_unit": self.default_unit,
        }


class PantryItem(TimestampMixin, db.Model):
    __tablename__ = "pantry_items"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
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
    category = db.Column(db.String(80), nullable=False, default="Lainnya", index=True)
    quantity = db.Column(db.Float, nullable=False, default=1.0)
    unit = db.Column(db.String(30), nullable=False, default="pcs")
    expiry_date = db.Column(db.Date, nullable=True, index=True)
    is_low_stock = db.Column(db.Boolean, nullable=False, default=False, index=True)
    notes = db.Column(db.String(255), nullable=True)

    user = db.relationship("User", back_populates="pantry_items")
    ingredient = db.relationship("Ingredient", back_populates="pantry_items")

    @property
    def days_until_expiry(self) -> int | None:
        if not self.expiry_date:
            return None
        return (self.expiry_date - date.today()).days

    @property
    def expiry_status(self) -> str:
        days = self.days_until_expiry
        if days is None:
            return "none"
        if days < 0:
            return "expired"
        if days <= 5:
            return "expiring_soon"
        return "fresh"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "quantity": self.quantity,
            "unit": self.unit,
            "expiry_date": self.expiry_date.isoformat() if self.expiry_date else None,
            "days_until_expiry": self.days_until_expiry,
            "expiry_status": self.expiry_status,
            "is_low_stock": self.is_low_stock,
            "notes": self.notes or "",
        }
