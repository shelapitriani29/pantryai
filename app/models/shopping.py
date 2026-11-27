from app.extensions import db
from app.models.base import TimestampMixin


class ShoppingList(TimestampMixin, db.Model):
    __tablename__ = "shopping_lists"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(160), nullable=False, default="Daftar Belanja Utama")
    meal_plan_id = db.Column(
        db.Integer,
        db.ForeignKey("meal_plans.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)

    user = db.relationship("User", back_populates="shopping_lists")
    meal_plan = db.relationship("MealPlan", back_populates="shopping_lists")
    items = db.relationship(
        "ShoppingListItem",
        back_populates="shopping_list",
        cascade="all, delete-orphan",
        order_by="ShoppingListItem.is_purchased, ShoppingListItem.category, ShoppingListItem.name",
    )


class ShoppingListItem(TimestampMixin, db.Model):
    __tablename__ = "shopping_list_items"

    id = db.Column(db.Integer, primary_key=True)
    shopping_list_id = db.Column(
        db.Integer,
        db.ForeignKey("shopping_lists.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_id = db.Column(
        db.Integer,
        db.ForeignKey("ingredients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name = db.Column(db.String(120), nullable=False, index=True)
    category = db.Column(db.String(80), nullable=False, default="Lainnya", index=True)
    quantity = db.Column(db.Float, nullable=False, default=1.0)
    unit = db.Column(db.String(30), nullable=False, default="pcs")
    is_purchased = db.Column(db.Boolean, nullable=False, default=False, index=True)

    shopping_list = db.relationship("ShoppingList", back_populates="items")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "quantity": self.quantity,
            "unit": self.unit,
            "is_purchased": self.is_purchased,
            "recipe_id": self.recipe_id,
        }
