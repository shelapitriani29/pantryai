import pytest
from app import create_app
from app.extensions import db
from app.models import PantryItem, Recipe, User, UserPreference
from app.services.ai_service import AIService
from app.services.seed_service import seed_all


@pytest.fixture()
def app():
    application = create_app("testing")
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


def register_and_login(client, name="Test User", email="user@example.com", password="Password123!"):
    resp = client.post(
        "/auth/register",
        data={
            "name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    return resp


def test_auth_register_login_password_hashing_and_reset(app, client):
    register_and_login(client, name="Sari", email="sari@test.com", password="SecretPassword1!")
    with app.app_context():
        user = User.query.filter_by(email="sari@test.com").first()
        assert user is not None
        assert user.password_hash != "SecretPassword1!"
        assert user.check_password("SecretPassword1!") is True

    # Logout
    client.post("/auth/logout", follow_redirects=True)
    # Forgot password generates reset link cleanly
    resp = client.post("/auth/forgot-password", data={"email": "sari@test.com"}, follow_redirects=True)
    assert resp.status_code == 200
    assert b"/auth/reset-password/" in resp.data


def test_pantry_crud_autocomplete_and_user_isolation(app, client):
    register_and_login(client, name="User One", email="u1@test.com")
    # Create pantry item
    res = client.post(
        "/api/pantry",
        json={
            "name": "Telur ayam",
            "quantity": 6,
            "unit": "pcs",
            "category": "Lainnya",
            "is_low_stock": False,
        },
    )
    assert res.status_code == 201
    item_id = res.get_json()["item"]["id"]

    # Autocomplete
    ac = client.get("/api/ingredients/autocomplete?q=telur")
    assert ac.status_code == 200
    assert any("Telur" in s["name"] for s in ac.get_json()["suggestions"])

    # Update pantry item
    upd = client.patch(f"/api/pantry/{item_id}", json={"is_low_stock": True, "quantity": 2})
    assert upd.status_code == 200
    assert upd.get_json()["item"]["is_low_stock"] is True

    # Register second user and confirm isolation
    client.post("/auth/logout")
    register_and_login(client, name="User Two", email="u2@test.com")
    list_u2 = client.get("/api/pantry").get_json()["items"]
    assert len(list_u2) == 0

    del_attempt = client.delete(f"/api/pantry/{item_id}")
    assert del_attempt.status_code == 404


def test_ai_recipe_generator_match_and_allergy_safety(app, client):
    register_and_login(client, name="Allergy User", email="allergy@test.com")
    # Set allergy to udang
    client.post(
        "/preferences",
        data={
            "is_halal": "1",
            "allergies": "udang",
            "default_servings": "2",
        },
        follow_redirects=True,
    )
    client.post("/api/pantry", json={"name": "Telur ayam", "quantity": 4, "unit": "pcs", "category": "Lainnya"})
    client.post("/api/pantry", json={"name": "Bawang putih", "quantity": 5, "unit": "siung", "category": "Bumbu dan rempah"})

    gen = client.post(
        "/api/recipes/generate",
        json={
            "pantry_ingredients": ["Telur ayam", "Bawang putih"],
            "manual_ingredients": ["Beras putih"],
            "servings": 2,
            "meal_type": "Sarapan",
            "cook_time": "15_30",
            "difficulty": "Mudah",
        },
    )
    assert gen.status_code == 200
    data = gen.get_json()
    assert data["ok"] is True
    assert len(data["recipes"]) >= 1

    # Ensure no recipe contains allergen "udang" and missing items are never marked available
    for r in data["recipes"]:
        assert "udang" not in r["title"].lower()
        avail_names = [x["name"].lower() for x in r["available_ingredients"]]
        miss_names = [x["name"].lower() for x in r["missing_ingredients"]]
        assert not set(avail_names).intersection(set(miss_names))


def test_recipe_detail_substitution_shopping_and_cooked(app, client):
    register_and_login(client, name="Cook User", email="cook@test.com")
    with app.app_context():
        recipe = Recipe.query.filter_by(is_curated=True).first()
        rid = recipe.id
        rtitle = recipe.title

    detail = client.get(f"/recipes/{rid}")
    assert detail.status_code == 200

    # Favorite toggle
    fav = client.post(f"/api/recipes/{rid}/favorite")
    assert fav.status_code == 200
    assert fav.get_json()["is_favorite"] is True

    # Smart substitution
    sub = client.post("/api/ai/substitute", json={"recipe_title": rtitle, "ingredient_name": "Susu cair UHT"})
    assert sub.status_code == 200
    assert len(sub.get_json()["substitutions"]) >= 1

    # Add missing ingredients to shopping list
    add_shop = client.post(f"/api/recipes/{rid}/add-to-shopping-list")
    assert add_shop.status_code == 200
    assert add_shop.get_json()["added_count"] >= 1

    # Mark cooked
    cooked = client.post(f"/api/recipes/{rid}/cooked", json={"deduct_pantry": False})
    assert cooked.status_code == 200
    assert cooked.get_json()["cooked"] is True


def test_shopping_list_pantry_match_and_meal_planner(app, client):
    register_and_login(client, name="Plan User", email="plan@test.com")
    # Add item to shopping list then also add to pantry
    client.post("/api/shopping-list", json={"name": "Wortel", "quantity": 200, "unit": "gram", "category": "Sayuran"})
    client.post("/api/pantry", json={"name": "Wortel", "quantity": 200, "unit": "gram", "category": "Sayuran"})

    shop = client.get("/api/shopping-list").get_json()
    assert len(shop["in_pantry_matches"]) == 1

    marked = client.post("/api/shopping-list/mark-pantry-matches").get_json()
    assert marked["marked_count"] == 1

    # Meal planner 3 days
    mp = client.post(
        "/api/meal-plans/generate",
        json={"title": "Plan 3 Hari", "duration_days": 3, "servings": 2, "include_snack": True},
    )
    assert mp.status_code == 201
    plan_id = mp.get_json()["plan_id"]

    page = client.get(f"/meal-planner?plan_id={plan_id}")
    assert page.status_code == 200
    assert b"Hari ke-3" in page.data

    # Plan to shopping list, swap, regenerate, and delete
    mp_shop = client.post(f"/api/meal-plans/{plan_id}/shopping-list")
    assert mp_shop.status_code == 200

    regen = client.post(f"/api/meal-plans/{plan_id}/regenerate")
    assert regen.status_code == 200
    new_plan_id = regen.get_json()["plan_id"]

    del_mp = client.delete(f"/api/meal-plans/{new_plan_id}")
    assert del_mp.status_code == 200


def test_dashboard_collection_and_admin_pages(app, client):
    register_and_login(client, name="Full Check", email="full@test.com")
    assert client.get("/dashboard").status_code == 200
    assert client.get("/pantry").status_code == 200
    assert client.get("/generator").status_code == 200
    assert client.get("/shopping-list").status_code == 200
    assert client.get("/meal-planner").status_code == 200
    assert client.get("/preferences").status_code == 200
    assert client.get("/auth/profile").status_code == 200
    assert client.get("/recipes/collection?tab=favorites").status_code == 200
    assert client.get("/recipes/collection?tab=history").status_code == 200
    assert client.get("/recipes/collection?tab=cooked").status_code == 200

    # Normal user blocked from admin
    assert client.get("/admin/").status_code == 403

    # Elevate user to admin in DB and test access + no password hash exposure
    with app.app_context():
        u = User.query.filter_by(email="full@test.com").first()
        u.role = "admin"
        db.session.commit()

    assert client.get("/admin/").status_code == 200
    users_page = client.get("/admin/users")
    assert users_page.status_code == 200
    assert b"pbkdf2" not in users_page.data
    assert b"scrypt" not in users_page.data
    assert client.get("/admin/categories").status_code == 200
    assert client.get("/admin/recipes").status_code == 200
    assert client.get("/admin/settings").status_code == 200

    # PWA manifest and service worker
    assert client.get("/manifest.json").status_code == 200
    assert client.get("/sw.js").status_code == 200


def test_ai_chef_chat_and_price_estimation(app, client):
    register_and_login(client, name="Chat User", email="chat@test.com")
    client.post("/api/pantry", json={"name": "Telur ayam", "quantity": 4, "unit": "pcs", "category": "Lainnya"})

    assert client.get("/ai-chat").status_code == 200

    res = client.post("/api/ai/chat", json={"message": "Saya ingin membuat Nasi Goreng Kampung Telur"})
    assert res.status_code == 200
    data = res.get_json()
    assert data["ok"] is True
    assert len(data["ingredients"]) >= 1
    assert data["estimated_total_price_idr"] > 0
    assert any(i["in_pantry"] is True for i in data["ingredients"])

    missing = [i for i in data["ingredients"] if not i["in_pantry"]]
    if missing:
        bulk = client.post("/api/shopping-list/bulk-add", json={"items": missing})
        assert bulk.status_code == 201
        assert bulk.get_json()["added_count"] == len(missing)


def test_persistent_chat_history_restore_and_isolation(app, client):
    register_and_login(client, name="Persist User", email="persist@test.com")
    # Create conversation via /api/v1
    c_res = client.post("/api/v1/chat/conversations", json={"title": "Rencana Masak"})
    assert c_res.status_code == 201
    conv_id = c_res.get_json()["conversation"]["id"]

    # Send recipe request -> generates & persists recipe snapshot + steps + tips + image record
    msg_res = client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        json={"message": "Saya ingin membuat cheesecake untuk 4 orang"},
    )
    assert msg_res.status_code == 201
    msg_data = msg_res.get_json()
    assert msg_data["ok"] is True
    assert msg_data["chat_recipe"] is not None
    assert msg_data["chat_recipe"]["servings"] == 4
    assert len(msg_data["chat_recipe"]["ingredients"]) >= 1
    assert len(msg_data["chat_recipe"]["steps"]) >= 1

    # Restore conversation state cleanly (simulating refresh / re-login)
    restored = client.get(f"/api/v1/chat/conversations/{conv_id}")
    assert restored.status_code == 200
    r_data = restored.get_json()
    assert len(r_data["messages"]) >= 2
    assert r_data["latest_recipe"]["recipe_name"] == msg_data["chat_recipe"]["recipe_name"]
    assert r_data["latest_recipe"]["image"] is not None

    # Rename & archive
    upd = client.patch(f"/api/v1/chat/conversations/{conv_id}", json={"title": "Cheesecake 4 Porsi"})
    assert upd.status_code == 200
    assert upd.get_json()["conversation"]["title"] == "Cheesecake 4 Porsi"

    # Isolation: another user cannot access conv_id
    client.post("/auth/logout")
    register_and_login(client, name="Other User", email="other@test.com")
    assert client.get(f"/api/v1/chat/conversations/{conv_id}").status_code == 404
    assert client.delete(f"/api/v1/chat/conversations/{conv_id}").status_code == 404


def test_ai_agent_confirmation_auto_action_and_image_generation(app, client, monkeypatch, tmp_path):
    from io import BytesIO
    from PIL import Image
    from app.ai.image_providers import providers as img_providers

    register_and_login(client, name="Agent User", email="agent@test.com")
    conv_id = client.post("/api/v1/chat/conversations", json={}).get_json()["conversation"]["id"]

    # 1. Conservative default: adding pantry items via natural language requires confirmation
    act_res = client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        json={"message": "Tambahkan telur 2 kg dan beras 5 kg"},
    )
    assert act_res.status_code == 201
    pending = act_res.get_json()["pending_action"]
    assert pending is not None
    action_id = pending["id"]

    # Before confirmation, pantry is still empty
    assert len(client.get("/api/v1/pantry").get_json()["items"]) == 0

    # Confirm action -> executes both additions
    conf = client.post(f"/api/v1/chat/actions/{action_id}/confirm")
    assert conf.status_code == 200
    assert conf.get_json()["ok"] is True
    pantry_items = client.get("/api/v1/pantry").get_json()["items"]
    assert len(pantry_items) == 2

    # Idempotency: confirming again must NOT duplicate items
    conf_again = client.post(f"/api/v1/chat/actions/{action_id}/confirm")
    assert conf_again.get_json()["already_processed"] is True
    assert len(client.get("/api/v1/pantry").get_json()["items"]) == 2

    # 2. Enable auto_execute for pantry & shopping -> low-risk auto-executes, high-risk delete still asks confirmation
    client.patch("/api/v1/ai/settings", json={"pantry": True, "shopping": True, "meal_planner": True})
    auto_res = client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        json={"message": "Tambahkan susu cair 1 liter"},
    )
    assert auto_res.get_json()["pending_action"] is None
    assert len(client.get("/api/v1/pantry").get_json()["items"]) == 3

    del_res = client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        json={"message": "Hapus telur dari pantry"},
    )
    assert del_res.get_json()["pending_action"] is not None

    # 3. Multi-step Meal Plan + Shopping List
    mp_res = client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages",
        json={"message": "Buatkan menu 7 hari sesuai stok saya, lalu masukkan bahan yang kurang ke shopping list"},
    )
    assert mp_res.status_code == 201
    assert len(client.get("/api/v1/meal-plans").get_json()["meal_plans"]) >= 1
    assert client.get("/api/v1/shopping-lists").get_json()["total_count"] >= 1

    # 4. Food image generation & regeneration with mocked provider returning real PNG bytes
    buf = BytesIO()
    Image.new("RGB", (64, 64), (16, 185, 129)).save(buf, format="PNG")
    fake_png = buf.getvalue()

    class FakeImgProvider:
        def generate(self, **kwargs):
            return fake_png

    app.config["GENERATED_IMAGE_FOLDER"] = str(tmp_path)
    monkeypatch.setattr(img_providers, "get_image_provider", lambda: (FakeImgProvider(), "fake", "fake-img-1"))
    # Also patch in service module namespace
    from app.ai.image_providers import service as img_service
    monkeypatch.setattr(img_service, "get_image_provider", lambda: (FakeImgProvider(), "fake", "fake-img-1"))

    with app.app_context():
        rid = Recipe.query.filter_by(is_curated=True).first().id

    g1 = client.post(f"/api/v1/recipes/{rid}/generate-image")
    assert g1.status_code == 200
    assert g1.get_json()["ok"] is True
    url1 = g1.get_json()["image"]["image_url"]

    g2 = client.post(f"/api/v1/recipes/{rid}/regenerate-image")
    assert g2.status_code == 200
    assert g2.get_json()["ok"] is True
    url2 = g2.get_json()["image"]["image_url"]
    assert url1 != url2

    # 5. Image failure preserves recipe & reports failed status honestly
    monkeypatch.setattr(img_service, "get_image_provider", lambda: (None, "disabled", "none"))
    g3 = client.post(f"/api/v1/recipes/{rid}/regenerate-image")
    assert g3.get_json()["ok"] is False
    assert g3.get_json()["image"]["generation_status"] == "failed"


def test_full_brown_theme_and_ai_generator_permanent_history(app, client):
    from pathlib import Path
    import re

    # 1. Verify no green hex colors remain in CSS, manifest, or templates
    green_pat = re.compile(r"(#059669|#10b981|#34d399|#047857|#6b8e7b|#426352|#547864|#f3f7f4|#e5eee8|#c7dbd0|#f8faf8|#ecfdf5)", re.I)
    for p in Path("app").rglob("*"):
        if p.suffix in (".html", ".css", ".json"):
            assert not green_pat.findall(p.read_text(encoding="utf-8")), f"Green hex found in {p}"

    style_css = Path("app/static/css/style.css").read_text(encoding="utf-8")
    assert "#F8F3EC" in style_css
    assert "#A47551" in style_css
    assert "#5C4033" in style_css

    # 2. AI Generator permanent history: generate, logout, re-login, restore without re-generating
    register_and_login(client, name="Gen History", email="genhist@test.com", password="Password123!")
    gen = client.post(
        "/api/recipes/generate",
        json={
            "pantry_ingredients": [],
            "manual_ingredients": ["Telur ayam", "Bawang putih"],
            "servings": 3,
            "meal_type": "Sarapan",
            "cook_time": "15_30",
            "difficulty": "Mudah",
            "extra_instruction": "Menu sarapan cepat",
        },
    )
    assert gen.status_code == 200
    gen_data = gen.get_json()
    assert gen_data["ok"] is True
    hist_id = gen_data["history_id"]
    orig_count = len(gen_data["recipes"])
    assert orig_count >= 1

    # Logout & re-login -> history must still persist and restore exact parameters & results
    client.post("/auth/logout")
    client.post("/auth/login", data={"email": "genhist@test.com", "password": "Password123!"})

    hist_list = client.get("/api/v1/generator/history?q=sarapan").get_json()["history"]
    assert any(h["id"] == hist_id for h in hist_list)

    restored = client.get(f"/api/v1/generator/history/{hist_id}").get_json()["history"]
    assert restored["parameters"]["servings"] == 3
    assert restored["parameters"]["meal_type"] == "Sarapan"
    assert restored["parameters"]["extra_instruction"] == "Menu sarapan cepat"
    assert len(restored["results"]) == orig_count

    # Rename history
    ren = client.patch(f"/api/v1/generator/history/{hist_id}", json={"title": "Sarapan Telur Spesial"})
    assert ren.status_code == 200
    assert ren.get_json()["history"]["title"] == "Sarapan Telur Spesial"

    # Chat AI request_id deduplication + logout/re-login persistence
    conv_id = client.post("/api/v1/chat/conversations", json={}).get_json()["conversation"]["id"]
    m1 = client.post(f"/api/v1/chat/conversations/{conv_id}/messages", json={"message": "Mau bikin omelet 2 orang", "request_id": "req-dup-1"})
    m2 = client.post(f"/api/v1/chat/conversations/{conv_id}/messages", json={"message": "Mau bikin omelet 2 orang", "request_id": "req-dup-1"})
    assert m1.status_code == 201
    assert m2.get_json().get("deduplicated") is True
    assert len(client.get(f"/api/v1/chat/conversations/{conv_id}").get_json()["messages"]) == 2

    # Isolation check: another user cannot read or delete genhist's generator history
    client.post("/auth/logout")
    register_and_login(client, name="Other Gen", email="othergen@test.com", password="Password123!")
    assert client.get(f"/api/v1/generator/history/{hist_id}").status_code == 404
    assert client.delete(f"/api/v1/generator/history/{hist_id}").status_code == 404


def test_rincian_kebutuhan_rendang_nasi_goreng_cheesecake_and_dynamic_servings(app, client, monkeypatch, tmp_path):
    from io import BytesIO
    from PIL import Image
    from app.ai.image_providers import service as img_service

    # Track generated prompts per dish so we assert every dish gets a distinct, relevant visual prompt
    prompts_seen = []
    buf = BytesIO()
    Image.new("RGB", (64, 64), (164, 117, 81)).save(buf, format="PNG")
    fake_png = buf.getvalue()

    class PromptCapturingImageProvider:
        name = "fake"

        def generate(self, prompt, **kwargs):
            prompts_seen.append(prompt)
            return fake_png

    app.config["GENERATED_IMAGE_FOLDER"] = str(tmp_path)
    monkeypatch.setattr(img_service, "get_image_provider", lambda: (PromptCapturingImageProvider(), "fake", "fake-flux"))

    register_and_login(client, name="Chef Tester", email="cheftest@test.com", password="Password123!")

    # Add partial pantry stock: 300g Daging sapi (need 500g for 4 porsi rendang -> Kurang 200g) & 500ml Santan (Tersedia)
    client.post("/api/v1/pantry", json={"name": "Daging sapi", "quantity": 300, "unit": "gram", "category": "Daging"})
    client.post("/api/v1/pantry", json={"name": "Santan", "quantity": 500, "unit": "ml", "category": "Bahan kering"})

    conv_id = client.post("/api/v1/chat/conversations", json={"title": "Uji Rincian"}).get_json()["conversation"]["id"]

    # TEST 1: Rendang Sapi 4 porsi
    r1 = client.post(f"/api/v1/chat/conversations/{conv_id}/messages", json={"message": "Buatkan resep rendang sapi untuk 4 orang"})
    assert r1.status_code == 201
    cr1 = r1.get_json()["chat_recipe"]
    assert "rendang" in cr1["recipe_name"].lower()
    assert cr1["servings"] == 4
    assert cr1["total_estimated_cost"] > 0
    assert cr1["missing_ingredients_cost"] < cr1["total_estimated_cost"]
    assert cr1["cost_per_serving"] == round(cr1["total_estimated_cost"] / 4)
    assert cr1["missing_cost_per_serving"] == round(cr1["missing_ingredients_cost"] / 4)

    beef = next(i for i in cr1["ingredients"] if "daging sapi" in i["name"].lower())
    assert beef["pantry_status"] == "partial"
    assert beef["need_to_buy_qty"] == 200.0
    assert "Kurang 200" in beef["status_label"]
    santan = next(i for i in cr1["ingredients"] if "santan" in i["name"].lower())
    assert santan["pantry_status"] == "available"
    assert santan["status_label"] == "Tersedia"
    assert cr1["image"]["generation_status"] == "completed"
    assert any("rendang" in p.lower() for p in prompts_seen)

    # Dynamic servings recalculation: 4 -> 8 porsi doubles ingredients & costs
    upd_serv = client.patch(f"/api/v1/chat/recipes/{cr1['id']}/servings", json={"servings": 8})
    assert upd_serv.status_code == 200
    cr1_scaled = upd_serv.get_json()["chat_recipe"]
    assert cr1_scaled["servings"] == 8
    assert cr1_scaled["total_estimated_cost"] > cr1["total_estimated_cost"]
    beef_scaled = next(i for i in cr1_scaled["ingredients"] if "daging sapi" in i["name"].lower())
    assert beef_scaled["quantity"] == 1000.0
    assert beef_scaled["need_to_buy_qty"] == 700.0

    # TEST 2: Nasi Goreng 2 porsi
    r2 = client.post(f"/api/v1/chat/conversations/{conv_id}/messages", json={"message": "Buatkan resep nasi goreng untuk 2 orang"})
    cr2 = r2.get_json()["chat_recipe"]
    assert "nasi goreng" in cr2["recipe_name"].lower()
    assert cr2["servings"] == 2
    assert any("nasi goreng" in p.lower() for p in prompts_seen)

    # TEST 3: Cheesecake 4 porsi
    r3 = client.post(f"/api/v1/chat/conversations/{conv_id}/messages", json={"message": "Buatkan resep cheesecake untuk 4 orang"})
    cr3 = r3.get_json()["chat_recipe"]
    assert "cheesecake" in cr3["recipe_name"].lower()
    assert cr3["servings"] == 4
    assert any("cheesecake" in p.lower() for p in prompts_seen)

    # TEST 4: Reopen old conversation -> restores all 3 recipes, ingredients, prices, and images WITHOUT re-generating
    calls_before_restore = len(prompts_seen)
    restored = client.get(f"/api/v1/chat/conversations/{conv_id}").get_json()
    assert len(restored["recipes"]) == 3
    assert len(prompts_seen) == calls_before_restore
    assert restored["recipes"][0]["image"]["image_url"] == cr1["image"]["image_url"]


def test_generator_unique_images_layout_persistence_and_failed_regenerate(app, client, monkeypatch, tmp_path):
    from io import BytesIO
    from pathlib import Path
    from PIL import Image
    from app.ai.image_providers import service as img_service

    # Verify CSS layout containment & Full Brown Theme rules
    style_css = Path("app/static/css/style.css").read_text(encoding="utf-8")
    assert "recipe-gen-card" in style_css
    assert "box-sizing: border-box" in style_css
    assert "object-fit: cover" in style_css
    assert "object-position: center" in style_css

    gen_html = Path("app/templates/recipes/generator.html").read_text(encoding="utf-8")
    assert "generator-results-grid" in gen_html
    assert "min-w-0" in gen_html
    assert 'id="manual-ing-input" type="text"' in gen_html

    gen_js = Path("app/static/js/generator.js").read_text(encoding="utf-8")
    assert "btn-regen-card-img" in gen_js
    assert "failed_placeholder.svg" in gen_js
    assert "Estimasi Nilai Gizi per Porsi" in gen_js

    # Prepare per-prompt distinct PNG generator
    app.config["GENERATED_IMAGE_FOLDER"] = str(tmp_path)
    seen_prompts = []

    class UniqueDishImgProvider:
        name = "fake-unique"

        def generate(self, prompt, **kwargs):
            seen_prompts.append(prompt)
            idx = len(seen_prompts)
            buf = BytesIO()
            Image.new("RGB", (120, 90), ((40 * idx) % 255, (70 * idx) % 255, (90 * idx) % 255)).save(buf, format="PNG")
            return buf.getvalue()

    monkeypatch.setattr(img_service, "get_image_provider", lambda: (UniqueDishImgProvider(), "fake-unique", "dish-v1"))

    register_and_login(client, name="Gen Unique Img", email="genunique@test.com", password="Password123!")

    # TEST A & B: Generate 5 distinct dishes and verify unique recipe_id, image_id, image_url, prompt, and completed status
    dishes = [
        ("Rendang Sapi", ["Daging sapi", "Santan"], "rendang"),
        ("Ayam Panggang Tepung", ["Dada ayam", "Tepung terigu"], "chicken"),
        ("Nasi Goreng", ["Nasi putih", "Telur ayam"], "fried rice"),
        ("Cheesecake", ["Cream cheese", "Biskuit"], "cheesecake"),
        ("Soto Ayam", ["Dada ayam", "Kunyit"], "soto"),
    ]
    cards = []
    history_ids = []
    for dish_req, ings, expected_kw in dishes:
        resp = client.post(
            "/api/recipes/generate",
            json={
                "pantry_ingredients": [],
                "manual_ingredients": ings,
                "servings": 2,
                "meal_type": "Dessert" if dish_req == "Cheesecake" else "Makan siang",
                "cook_time": "30_60",
                "difficulty": "Sedang",
                "extra_instruction": dish_req,
                "count": 1,
            },
        )
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["ok"] is True
        card = payload["recipes"][0]
        assert card["image_status"] == "completed"
        assert card["image_id"] is not None
        assert card["nutrition_info"] and card["nutrition_info"].get("protein") and card["nutrition_info"].get("calories")
        assert card["image_url"].startswith("/static/generated_images/")
        assert expected_kw in card["image_prompt"].lower()
        assert Path(tmp_path, Path(card["image_url"]).name).is_file()
        cards.append(card)
        history_ids.append(payload["history_id"])

    # Strictly unique recipe_id, image_id, image_url, and image_prompt across all 5 dishes
    assert len({c["recipe_id"] for c in cards}) == 5
    assert len({c["image_id"] for c in cards}) == 5
    assert len({c["image_url"] for c in cards}) == 5
    assert len({c["image_prompt"] for c in cards}) == 5

    # TEST C: Reopen history WITHOUT calling image generator -> images persist strictly per recipe_id
    calls_before = len(seen_prompts)
    monkeypatch.setattr(img_service, "get_image_provider", lambda: (_ for _ in ()).throw(AssertionError("Must not regenerate on history reopen")))
    for idx, hid in enumerate(history_ids):
        hist_detail = client.get(f"/api/v1/generator/history/{hid}").get_json()["history"]
        restored_card = hist_detail["results"][0]
        assert restored_card["recipe_id"] == cards[idx]["recipe_id"]
        assert restored_card["image_id"] == cards[idx]["image_id"]
        assert restored_card["image_url"] == cards[idx]["image_url"]
        assert restored_card["image_status"] == "completed"
    assert len(seen_prompts) == calls_before

    # Failure & "Generate Image Again" flow uses dedicated failed placeholder, then recovers cleanly
    monkeypatch.setattr(img_service, "get_image_provider", lambda: (None, "disabled", "none"))
    fail_resp = client.post(
        "/api/recipes/generate",
        json={
            "pantry_ingredients": [],
            "manual_ingredients": ["Mie telur", "Kecap manis"],
            "servings": 2,
            "meal_type": "Makan malam",
            "extra_instruction": "Mie Goreng",
            "count": 1,
        },
    )
    fail_data = fail_resp.get_json()
    fail_card = fail_data["recipes"][0]
    assert fail_card["image_status"] == "failed"
    assert fail_card["image_url"] == "/static/images/recipes/failed_placeholder.svg"

    # Regenerate failed card image -> completed and synced in generator history
    monkeypatch.setattr(img_service, "get_image_provider", lambda: (UniqueDishImgProvider(), "fake-unique", "dish-v1"))
    regen = client.post(f"/api/v1/recipes/{fail_card['recipe_id']}/regenerate-image")
    assert regen.status_code == 200
    assert regen.get_json()["ok"] is True
    regen_img = regen.get_json()["image"]
    assert regen_img["generation_status"] == "completed"
    assert regen_img["image_url"].startswith("/static/generated_images/")

    synced_hist = client.get(f"/api/v1/generator/history/{fail_data['history_id']}").get_json()["history"]
    assert synced_hist["results"][0]["image_url"] == regen_img["image_url"]
    assert synced_hist["results"][0]["image_status"] == "completed"


def test_supabase_storage_postgres_uri_and_vercel_entrypoint(app, monkeypatch):
    from pathlib import Path
    from io import BytesIO
    from PIL import Image
    import json
    from config import _normalize_postgres_uri
    from app.services.storage_service import SupabaseStorageService
    from app.ai.image_providers import service as img_service

    # 1. Verify PostgreSQL URI normalization for Supabase
    uri = _normalize_postgres_uri("postgres://postgres.abc:pass@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres")
    assert uri.startswith("postgresql+psycopg2://")
    assert "sslmode=require" in uri

    # 2. Verify Vercel files & entry point
    assert Path("api/index.py").is_file()
    vjson = json.loads(Path("vercel.json").read_text(encoding="utf-8"))
    assert vjson["builds"][0]["src"] == "api/index.py"
    assert Path("migrations/supabase_rls_policies.sql").is_file()

    # 3. Verify Supabase Storage upload path structure recipes/{user_id}/{recipe_id}/...
    buf = BytesIO()
    Image.new("RGB", (64, 64), (164, 117, 81)).save(buf, format="PNG")
    fake_png = buf.getvalue()

    uploaded = {}
    with app.app_context():
        app.config["SUPABASE_URL"] = "https://hcarldvwpwhewvgdzkvn.supabase.co"
        app.config["SUPABASE_SERVICE_ROLE_KEY"] = "test-service-key"
        app.config["SUPABASE_STORAGE_BUCKET"] = "pantryai-recipes"

        def fake_upload(object_path, data, content_type="image/png"):
            uploaded["path"] = object_path
            uploaded["size"] = len(data)
            return f"https://hcarldvwpwhewvgdzkvn.supabase.co/storage/v1/object/public/pantryai-recipes/{object_path}", object_path

        monkeypatch.setattr(SupabaseStorageService, "upload_bytes", staticmethod(fake_upload))
        url, key = img_service.ImageGenerationService._save_png_bytes(
            fake_png,
            prefix="recipe_99",
            storage_object_path="recipes/7/99/abc.png",
        )
        assert url == "https://hcarldvwpwhewvgdzkvn.supabase.co/storage/v1/object/public/pantryai-recipes/recipes/7/99/abc.png"
        assert key == "recipes/7/99/abc.png"
        assert uploaded["size"] == len(fake_png)


