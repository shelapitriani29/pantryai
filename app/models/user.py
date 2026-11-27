import json
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db, login_manager
from app.models.base import TimestampMixin


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user", index=True)
    avatar_path = db.Column(db.String(255), nullable=True)
    is_active_account = db.Column(db.Boolean, nullable=False, default=True)
    reset_token_used_at = db.Column(db.DateTime, nullable=True)

    preferences = db.relationship(
        "UserPreference",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    pantry_items = db.relationship(
        "PantryItem",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    recipes = db.relationship(
        "Recipe",
        back_populates="owner",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    favorites = db.relationship(
        "FavoriteRecipe",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    recipe_history = db.relationship(
        "RecipeHistory",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    meal_plans = db.relationship(
        "MealPlan",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    shopping_lists = db.relationship(
        "ShoppingList",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def is_active(self) -> bool:
        return bool(self.is_active_account)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"


class UserPreference(TimestampMixin, db.Model):
    __tablename__ = "user_preferences"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    is_vegetarian = db.Column(db.Boolean, nullable=False, default=False)
    is_vegan = db.Column(db.Boolean, nullable=False, default=False)
    is_halal = db.Column(db.Boolean, nullable=False, default=True)
    gluten_free = db.Column(db.Boolean, nullable=False, default=False)
    low_sugar = db.Column(db.Boolean, nullable=False, default=False)
    non_spicy = db.Column(db.Boolean, nullable=False, default=False)
    allergies_json = db.Column(db.Text, nullable=False, default="[]")
    dietary_notes = db.Column(db.String(500), nullable=True)
    default_servings = db.Column(db.Integer, nullable=False, default=2)

    user = db.relationship("User", back_populates="preferences")

    @property
    def allergies(self) -> list[str]:
        try:
            data = json.loads(self.allergies_json or "[]")
            return [str(x).strip() for x in data if str(x).strip()]
        except (ValueError, TypeError):
            return []

    @allergies.setter
    def allergies(self, values: list[str]) -> None:
        cleaned = []
        seen = set()
        for val in values or []:
            item = str(val).strip()
            if item and item.lower() not in seen:
                seen.add(item.lower())
                cleaned.append(item)
        self.allergies_json = json.dumps(cleaned, ensure_ascii=False)

    def to_dict(self) -> dict:
        return {
            "is_vegetarian": self.is_vegetarian,
            "is_vegan": self.is_vegan,
            "is_halal": self.is_halal,
            "gluten_free": self.gluten_free,
            "low_sugar": self.low_sugar,
            "non_spicy": self.non_spicy,
            "allergies": self.allergies,
            "dietary_notes": self.dietary_notes or "",
            "default_servings": self.default_servings,
        }


@login_manager.user_loader
def load_user(user_id: str):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
