from app.routes.auth import auth_bp
from app.routes.main import main_bp
from app.routes.pantry import pantry_bp
from app.routes.recipes import recipes_bp
from app.routes.shopping import shopping_bp
from app.routes.meal_plan import meal_plan_bp
from app.routes.admin import admin_bp
from app.routes.api_v1 import api_v1_bp

__all__ = [
    "auth_bp",
    "main_bp",
    "pantry_bp",
    "recipes_bp",
    "shopping_bp",
    "meal_plan_bp",
    "admin_bp",
    "api_v1_bp",
]
