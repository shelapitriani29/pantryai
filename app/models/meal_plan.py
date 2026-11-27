import json
from datetime import date
from app.extensions import db
from app.models.base import TimestampMixin


class MealPlan(TimestampMixin, db.Model):
    __tablename__ = "meal_plans"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title = db.Column(db.String(160), nullable=False)
    duration_days = db.Column(db.Integer, nullable=False, default=7)
    start_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    servings = db.Column(db.Integer, nullable=False, default=2)
    budget_idr = db.Column(db.Integer, nullable=True)
    max_cook_time = db.Column(db.Integer, nullable=True)
    dietary_snapshot_json = db.Column(db.Text, nullable=True)

    user = db.relationship("User", back_populates="meal_plans")
    items = db.relationship(
        "MealPlanItem",
        back_populates="meal_plan",
        cascade="all, delete-orphan",
        order_by="MealPlanItem.day_number, MealPlanItem.id",
    )
    shopping_lists = db.relationship(
        "ShoppingList",
        back_populates="meal_plan",
    )

    @property
    def dietary_snapshot(self) -> dict:
        try:
            return json.loads(self.dietary_snapshot_json or "{}")
        except (ValueError, TypeError):
            return {}

    @dietary_snapshot.setter
    def dietary_snapshot(self, value: dict) -> None:
        self.dietary_snapshot_json = json.dumps(value or {}, ensure_ascii=False)


class MealPlanItem(TimestampMixin, db.Model):
    __tablename__ = "meal_plan_items"

    id = db.Column(db.Integer, primary_key=True)
    meal_plan_id = db.Column(
        db.Integer,
        db.ForeignKey("meal_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipe_id = db.Column(
        db.Integer,
        db.ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    day_number = db.Column(db.Integer, nullable=False, index=True)
    plan_date = db.Column(db.Date, nullable=False, index=True)
    meal_slot = db.Column(db.String(40), nullable=False, index=True)  # Sarapan | Makan siang | Makan malam | Camilan
    servings = db.Column(db.Integer, nullable=False, default=2)
    notes = db.Column(db.String(255), nullable=True)

    meal_plan = db.relationship("MealPlan", back_populates="items")
    recipe = db.relationship("Recipe", back_populates="meal_plan_items")
