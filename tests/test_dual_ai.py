import base64
from io import BytesIO
from unittest.mock import patch
from PIL import Image
import pytest

from app import create_app
from app.extensions import db
from app.models import Recipe, RecipeImage, User
from app.ai.image_providers import ImageGenerationService
from app.ai.providers import CloudflareWorkersAIProvider, DualLLMProvider, OpenAICompatibleLLMProvider
from app.services.ai_service import AIService
from app.services.recipe_service import RecipeService
from app.services.seed_service import seed_all


def _make_tiny_png_bytes(color=(200, 80, 50)) -> bytes:
    img = Image.new("RGB", (64, 64), color=color)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def app(tmp_path):
    application = create_app("testing")
    application.config["GENERATED_IMAGE_FOLDER"] = str(tmp_path / "gen_imgs")
    with application.app_context():
        db.create_all()
        seed_all(create_default_admin=False)
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _register(client, email="dual@test.com"):
    resp = client.post(
        "/auth/register",
        data={
            "name": "Dual Tester",
            "email": email,
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200


def test_dual_llm_cloudflare_primary_and_openrouter_fallback(app):
    cf = CloudflareWorkersAIProvider(account_id="acc123", api_token="tok123")
    or_prov = OpenAICompatibleLLMProvider(api_key="or123", model="openrouter/free", is_openrouter=True)
    dual = DualLLMProvider([(cf, "cloudflare", cf.model), (or_prov, "openrouter", or_prov.model)])

    # 1. Primary succeeds -> secondary is NOT called
    with patch.object(cf, "complete_json", return_value={"recipes": [{"title": "Rendang Daging"}]}) as cf_mock, \
         patch.object(or_prov, "complete_json") as or_mock:
        res = dual.complete_json("sys", "usr")
        assert res["recipes"][0]["title"] == "Rendang Daging"
        assert dual.last_provider_used == "cloudflare"
        assert dual.used_fallback is False
        cf_mock.assert_called_once()
        or_mock.assert_not_called()

    # 2. Primary fails -> secondary OpenRouter fallback succeeds
    with patch.object(cf, "complete_json", side_effect=RuntimeError("Cloudflare timeout")), \
         patch.object(or_prov, "complete_json", return_value={"recipes": [{"title": "Nasi Goreng Ayam"}]}) as or_mock:
        res2 = dual.complete_json("sys", "usr")
        assert res2["recipes"][0]["title"] == "Nasi Goreng Ayam"
        assert dual.last_provider_used == "openrouter"
        assert dual.used_fallback is True
        or_mock.assert_called_once()


def test_five_menus_prompts_images_persistence_and_nutrition(app, client):
    _register(client, email="menus@test.com")
    menus = [
        ("Rendang Daging", [{"name": "Daging sapi", "quantity": 500, "unit": "gram"}, {"name": "Santan", "quantity": 200, "unit": "ml"}], "Makan malam"),
        ("Nasi Goreng Ayam", [{"name": "Nasi", "quantity": 300, "unit": "gram"}, {"name": "Dada ayam", "quantity": 150, "unit": "gram"}, {"name": "Telur", "quantity": 2, "unit": "butir"}], "Makan siang"),
        ("Seblak Seafood", [{"name": "Kerupuk", "quantity": 100, "unit": "gram"}, {"name": "Udang", "quantity": 150, "unit": "gram"}, {"name": "Cumi", "quantity": 100, "unit": "gram"}], "Makan siang"),
        ("Chicken Katsu", [{"name": "Dada ayam", "quantity": 250, "unit": "gram"}, {"name": "Tepung roti", "quantity": 80, "unit": "gram"}, {"name": "Kol", "quantity": 60, "unit": "gram"}], "Makan siang"),
        ("Cheesecake Strawberry", [{"name": "Cream cheese", "quantity": 250, "unit": "gram"}, {"name": "Stroberi", "quantity": 120, "unit": "gram"}, {"name": "Biskuit", "quantity": 100, "unit": "gram"}], "Dessert"),
    ]

    with app.app_context():
        from app.models import AppSetting

        app.config["CLOUDFLARE_ACCOUNT_ID"] = "acc-test"
        app.config["CLOUDFLARE_API_TOKEN"] = "tok-test"
        app.config["IMAGE_PROVIDER"] = "cloudflare"
        img_setting = AppSetting.query.filter_by(key="image_provider").first()
        if img_setting:
            img_setting.value = "cloudflare"
            db.session.commit()
        user = User.query.filter_by(email="menus@test.com").first()

        prompts = set()
        saved_recipes = []
        for idx, (title, ings, meal_type) in enumerate(menus):
            nut = AIService.estimate_nutrition_per_serving(ings, meal_type=meal_type, servings=2)
            for key in ("calories", "protein", "carbs", "fat", "saturated_fat", "fiber", "sugar", "sodium"):
                assert key in nut and nut[key]

            rec = RecipeService.save_generated_recipe(
                user.id,
                {
                    "title": title,
                    "description": f"Resep lezat {title}",
                    "meal_type": meal_type,
                    "prep_time_minutes": 15,
                    "cook_time_minutes": 25,
                    "difficulty": "Mudah",
                    "servings": 2,
                    "nutrition_info": nut,
                    "ingredients": ings,
                    "steps": [{"step_number": 1, "instruction": f"Masak {title} hingga matang.", "estimated_minutes": 15}],
                },
            )
            saved_recipes.append(rec)
            prompt = ImageGenerationService.build_food_image_prompt(title, rec.description, [i["name"] for i in ings])
            prompts.add(prompt)

        # Every menu must have a distinct dish-specific prompt
        assert len(prompts) == 5
        assert any("rendang" in p.lower() for p in prompts)
        assert any("nasi goreng" in p.lower() for p in prompts)
        assert any("seblak" in p.lower() for p in prompts)
        assert any("katsu" in p.lower() for p in prompts)
        assert any("strawberry" in p.lower() and "cheesecake" in p.lower() for p in prompts)

        # Generate images via mocked CloudflareImageProvider
        png_bytes = _make_tiny_png_bytes()
        with patch("app.ai.image_providers.providers.CloudflareImageProvider.generate", return_value=png_bytes) as gen_mock:
            for rec in saved_recipes:
                img_rec = ImageGenerationService.generate_for_recipe(rec, user_id=user.id, force_regenerate=False)
                assert img_rec.generation_status == "completed"
                assert img_rec.provider.startswith("cloudflare:")
                assert img_rec.image_url.startswith("/static/generated_images/")
            assert gen_mock.call_count == 5

            # Re-opening without force_regenerate must NOT call AI again!
            for rec in saved_recipes:
                reused = ImageGenerationService.generate_for_recipe(rec, user_id=user.id, force_regenerate=False)
                assert reused.generation_status == "completed"
            assert gen_mock.call_count == 5

        # Test recipe detail page, servings scaling, and favorites
        first_id = saved_recipes[0].id

    detail_resp = client.get(f"/recipes/{first_id}")
    assert detail_resp.status_code == 200
    assert b"Informasi Gizi per Porsi" in detail_resp.data
    assert b"Lemak Jenuh" in detail_resp.data
    assert b"Natrium" in detail_resp.data
    assert b"Estimasi Biaya Resep" in detail_resp.data

    scale_resp = client.post(f"/api/recipes/{first_id}/scale", json={"servings": 4})
    assert scale_resp.status_code == 200
    scale_data = scale_resp.get_json()
    assert scale_data["servings"] == 4
    assert scale_data["ingredients"][0]["quantity"] == 1000.0

    fav_resp = client.post(f"/api/recipes/{first_id}/favorite")
    assert fav_resp.status_code == 200
    assert fav_resp.get_json()["is_favorite"] is True
    col_resp = client.get("/recipes/collection?tab=favorites")
    assert col_resp.status_code == 200
    assert b"Rendang Daging" in col_resp.data


def test_vision_scanner_endpoint_with_dual_ai(app, client):
    _register(client, email="vision@test.com")
    app.config["AI_PROVIDER"] = "cloudflare"
    app.config["CLOUDFLARE_ACCOUNT_ID"] = "acc-test"
    app.config["CLOUDFLARE_API_TOKEN"] = "tok-test"

    png_bytes = _make_tiny_png_bytes((60, 180, 90))
    mock_result = {"items": [{"name": "Tomat merah", "quantity": 3, "unit": "pcs", "category": "Sayuran"}]}

    with patch("app.ai.providers.CloudflareWorkersAIProvider.analyze_image", return_value=mock_result):
        resp = client.post(
            "/api/pantry/scan-image",
            data={"image": (BytesIO(png_bytes), "fridge.png")},
            content_type="multipart/form-data",
        )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert data["provider"] == "cloudflare"
    assert data["items"][0]["name"] == "Tomat merah"
