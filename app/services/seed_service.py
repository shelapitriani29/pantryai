from flask import current_app
from app.extensions import db
from app.models import (
    AppSetting,
    CookingStep,
    Ingredient,
    IngredientCategory,
    Recipe,
    RecipeCategory,
    RecipeIngredient,
    User,
    UserPreference,
)
from app.utils.helpers import resolve_recipe_image, slugify
from app.utils.validators import normalize_ingredient_name

INGREDIENT_CATEGORIES_SEED = [
    ("Sayuran", "fa-carrot", 1),
    ("Buah-buahan", "fa-apple-whole", 2),
    ("Daging", "fa-drumstick-bite", 3),
    ("Ikan", "fa-fish-fins", 4),
    ("Seafood", "fa-fish", 5),
    ("Bumbu dan rempah", "fa-pepper-hot", 6),
    ("Produk susu", "fa-cheese", 7),
    ("Karbohidrat", "fa-bowl-rice", 8),
    ("Bahan kering", "fa-wheat-awn", 9),
    ("Minuman", "fa-mug-saucer", 10),
    ("Lainnya", "fa-basket-shopping", 11),
]

RECIPE_CATEGORIES_SEED = [
    ("Sarapan", "Menu pagi praktis penuh energi.", "fa-sun", 1),
    ("Makan siang", "Hidangan utama lezat untuk tengah hari.", "fa-utensils", 2),
    ("Makan malam", "Sajian hangat bersama keluarga.", "fa-moon", 3),
    ("Camilan", "Kudapan ringan yang mudah dibuat.", "fa-cookie-bite", 4),
    ("Dessert", "Hidangan penutup manis dan segar.", "fa-ice-cream", 5),
    ("Minuman", "Minuman sehat dan menyegarkan.", "fa-mug-hot", 6),
]

COMMON_INGREDIENTS_SEED = [
    ("Beras putih", "Karbohidrat", "gram"),
    ("Mie telur", "Karbohidrat", "bungkus"),
    ("Roti tawar", "Karbohidrat", "pcs"),
    ("Kentang", "Karbohidrat", "gram"),
    ("Ubi jalar", "Karbohidrat", "gram"),
    ("Oatmeal", "Karbohidrat", "gram"),
    ("Telur ayam", "Lainnya", "pcs"),
    ("Tahu putih", "Lainnya", "pcs"),
    ("Tempe", "Lainnya", "pcs"),
    ("Dada ayam", "Daging", "gram"),
    ("Paha ayam", "Daging", "gram"),
    ("Daging sapi", "Daging", "gram"),
    ("Sosis sapi", "Daging", "pcs"),
    ("Ikan fillet", "Seafood", "gram"),
    ("Udang kupas", "Seafood", "gram"),
    ("Ikan tongkol", "Seafood", "gram"),
    ("Bayam", "Sayuran", "ikat"),
    ("Kangkung", "Sayuran", "ikat"),
    ("Wortel", "Sayuran", "gram"),
    ("Brokoli", "Sayuran", "gram"),
    ("Tomat", "Sayuran", "pcs"),
    ("Timun", "Sayuran", "pcs"),
    ("Kubis", "Sayuran", "gram"),
    ("Buncis", "Sayuran", "gram"),
    ("Daun bawang", "Sayuran", "ikat"),
    ("Pisang", "Buah-buahan", "pcs"),
    ("Apel", "Buah-buahan", "pcs"),
    ("Jeruk nipis", "Buah-buahan", "pcs"),
    ("Alpukat", "Buah-buahan", "pcs"),
    ("Mangga", "Buah-buahan", "pcs"),
    ("Bawang merah", "Bumbu dan rempah", "siung"),
    ("Bawang putih", "Bumbu dan rempah", "siung"),
    ("Bawang bombay", "Bumbu dan rempah", "pcs"),
    ("Cabai merah", "Bumbu dan rempah", "pcs"),
    ("Cabai rawit", "Bumbu dan rempah", "pcs"),
    ("Jahe", "Bumbu dan rempah", "gram"),
    ("Kunyit", "Bumbu dan rempah", "gram"),
    ("Kecap manis", "Bumbu dan rempah", "sendok makan"),
    ("Saus tiram", "Bumbu dan rempah", "sendok makan"),
    ("Garam", "Bumbu dan rempah", "sendok teh"),
    ("Merica bubuk", "Bumbu dan rempah", "sendok teh"),
    ("Kaldu jamur", "Bumbu dan rempah", "sendok teh"),
    ("Susu cair UHT", "Produk susu", "ml"),
    ("Keju cheddar", "Produk susu", "gram"),
    ("Mentega", "Produk susu", "sendok makan"),
    ("Yogurt plain", "Produk susu", "ml"),
    ("Santan instan", "Bahan kering", "ml"),
    ("Tepung terigu", "Bahan kering", "gram"),
    ("Tepung beras", "Bahan kering", "gram"),
    ("Gula pasir", "Bahan kering", "sendok makan"),
    ("Minyak goreng", "Bahan kering", "sendok makan"),
    ("Madu", "Bahan kering", "sendok makan"),
]

CURATED_RECIPES_SEED = [
    {
        "title": "Nasi Goreng Kampung Telur",
        "description": "Nasi goreng klasik rumahan dengan aroma bawang putih, bawang merah, kecap manis, dan telur orak-arik yang gurih.",
        "meal_type": "Sarapan",
        "prep_time": 8,
        "cook_time": 12,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Praktis"],
        "nutrition": {"calories": "420 kkal", "protein": "14 g", "carbs": "58 g", "fat": "14 g"},
        "ingredients": [
            ("Beras putih", 300, "gram", "dimasak menjadi nasi putih dingin"),
            ("Telur ayam", 2, "pcs", ""),
            ("Bawang putih", 3, "siung", "cincang halus"),
            ("Bawang merah", 4, "siung", "iris tipis"),
            ("Kecap manis", 2, "sendok makan", ""),
            ("Daun bawang", 1, "ikat", "iris tipis"),
            ("Minyak goreng", 2, "sendok makan", ""),
            ("Garam", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Panaskan minyak goreng di wajan, tumis bawang merah dan bawang putih hingga harum keemasan.", 3),
            ("Sisihkan bumbu ke tepi wajan, masukkan telur ayam lalu buat orak-arik hingga setengah matang.", 3),
            ("Masukkan nasi putih, kecap manis, dan garam, lalu aduk cepat dengan api besar hingga tercampur rata.", 4),
            ("Tambahkan irisan daun bawang, aduk sebentar, dan sajikan hangat.", 2),
        ],
    },
    {
        "title": "Omelet Sayur Keju Lembut",
        "description": "Telur dadar lipat kaya protein dengan wortel parut, daun bawang, dan lelehan keju yang cocok untuk sarapan cepat.",
        "meal_type": "Sarapan",
        "prep_time": 5,
        "cook_time": 8,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Vegetarian", "Bebas Gluten", "Tidak Pedas"],
        "nutrition": {"calories": "290 kkal", "protein": "18 g", "carbs": "6 g", "fat": "21 g"},
        "ingredients": [
            ("Telur ayam", 4, "pcs", "kocok lepas"),
            ("Wortel", 50, "gram", "parut halus"),
            ("Daun bawang", 1, "ikat", "iris tipis"),
            ("Keju cheddar", 40, "gram", "parut"),
            ("Susu cair UHT", 30, "ml", ""),
            ("Mentega", 1, "sendok makan", ""),
            ("Garam", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Kocok telur bersama susu cair UHT, garam, wortel parut, dan daun bawang hingga rata.", 3),
            ("Lelehkan mentega di teflon anti lengket dengan api kecil.", 2),
            ("Tuang adonan telur, taburkan keju cheddar parut di bagian tengah, lalu lipat saat bagian bawah mulai set.", 3),
        ],
    },
    {
        "title": "Overnight Oat Pisang Madu",
        "description": "Sarapan sehat tanpa masak berbahan oatmeal, susu, dan potongan pisang matang yang lembut dan rendah gula.",
        "meal_type": "Sarapan",
        "prep_time": 5,
        "cook_time": 5,
        "difficulty": "Mudah",
        "servings": 1,
        "dietary_tags": ["Halal", "Vegetarian", "Tidak Pedas"],
        "nutrition": {"calories": "310 kkal", "protein": "10 g", "carbs": "52 g", "fat": "6 g"},
        "ingredients": [
            ("Oatmeal", 60, "gram", ""),
            ("Susu cair UHT", 150, "ml", ""),
            ("Pisang", 1, "pcs", "iris tipis"),
            ("Madu", 1, "sendok makan", ""),
        ],
        "steps": [
            ("Campurkan oatmeal dan susu cair UHT dalam wadah tertutup.", 2),
            ("Tambahkan potongan pisang dan madu, aduk rata lalu dinginkan minimal 2 jam atau sajikan hangat dengan dimasak sebentar.", 3),
        ],
    },
    {
        "title": "Tumis Ayam Brokoli Saus Tiram",
        "description": "Potongan dada ayam empuk dipadukan dengan brokoli dan wortel renyah dalam balutan saus tiram gurih.",
        "meal_type": "Makan siang",
        "prep_time": 10,
        "cook_time": 15,
        "difficulty": "Mudah",
        "servings": 3,
        "dietary_tags": ["Halal", "Tinggi Protein", "Tidak Pedas"],
        "nutrition": {"calories": "340 kkal", "protein": "29 g", "carbs": "14 g", "fat": "17 g"},
        "ingredients": [
            ("Dada ayam", 300, "gram", "potong dadu"),
            ("Brokoli", 200, "gram", "potong per kuntum"),
            ("Wortel", 100, "gram", "iris serong"),
            ("Bawang putih", 3, "siung", "memarkan dan cincang"),
            ("Bawang bombay", 0.5, "pcs", "iris memanjang"),
            ("Saus tiram", 2, "sendok makan", ""),
            ("Minyak goreng", 2, "sendok makan", ""),
            ("Garam", 0.25, "sendok teh", ""),
        ],
        "steps": [
            ("Tumis bawang putih dan bawang bombay hingga harum, masukkan potongan dada ayam.", 5),
            ("Masak ayam hingga berubah warna, lalu masukkan wortel dan sedikit air agar empuk.", 5),
            ("Masukkan brokoli, saus tiram, dan garam, aduk cepat 3-4 menit agar sayuran tetap renyah dan hijau cerah.", 5),
        ],
    },
    {
        "title": "Sup Tahu Tempe Bening Segar",
        "description": "Sup kuah bening rendah lemak berbahan tahu, tempe, dan bayam yang ringan di perut dan ramah vegan.",
        "meal_type": "Makan siang",
        "prep_time": 8,
        "cook_time": 15,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Vegan", "Vegetarian", "Bebas Gluten", "Rendah Gula", "Tidak Pedas"],
        "nutrition": {"calories": "230 kkal", "protein": "16 g", "carbs": "18 g", "fat": "10 g"},
        "ingredients": [
            ("Tahu putih", 2, "pcs", "potong dadu"),
            ("Tempe", 1, "pcs", "potong dadu"),
            ("Bayam", 1, "ikat", "petik daunnya"),
            ("Wortel", 80, "gram", "iris bulat"),
            ("Bawang merah", 3, "siung", "iris tipis"),
            ("Bawang putih", 2, "siung", "geprek"),
            ("Kaldu jamur", 1, "sendok teh", ""),
            ("Garam", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Didihkan 600 ml air bersama bawang merah, bawang putih, dan wortel hingga wortel mulai lunak.", 7),
            ("Masukkan potongan tahu putih, tempe, kaldu jamur, dan garam, masak 5 menit.", 5),
            ("Masukkan daun bayam sesaat sebelum diangkat agar tetap segar dan tidak layu berlebihan.", 3),
        ],
    },
    {
        "title": "Udang Tumis Bawang Putih Lemon",
        "description": "Udang kupas segar ditumis cepat dengan mentega, bawang putih harum, dan perasan jeruk nipis.",
        "meal_type": "Makan malam",
        "prep_time": 8,
        "cook_time": 10,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Bebas Gluten", "Rendah Gula", "Tidak Pedas"],
        "nutrition": {"calories": "260 kkal", "protein": "26 g", "carbs": "4 g", "fat": "15 g"},
        "ingredients": [
            ("Udang kupas", 250, "gram", "bersihkan punggungnya"),
            ("Bawang putih", 4, "siung", "cincang halus"),
            ("Mentega", 2, "sendok makan", ""),
            ("Jeruk nipis", 1, "pcs", "ambil airnya"),
            ("Daun bawang", 1, "ikat", "iris"),
            ("Garam", 0.5, "sendok teh", ""),
            ("Merica bubuk", 0.25, "sendok teh", ""),
        ],
        "steps": [
            ("Lumuri udang dengan perasan jeruk nipis dan sedikit garam selama 5 menit.", 3),
            ("Lelehkan mentega di wajan, tumis bawang putih hingga wangi.", 3),
            ("Masukkan udang, masak 3-4 menit hingga berubah warna kemerahan, taburi daun bawang dan sajikan.", 4),
        ],
    },
    {
        "title": "Tumis Kangkung Terasi Bawang",
        "description": "Sayur kangkung renyah khas rumah makan Indonesia dengan tumisan bawang merah, bawang putih, dan tomat segar.",
        "meal_type": "Makan malam",
        "prep_time": 7,
        "cook_time": 8,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Vegetarian", "Vegan", "Bebas Gluten", "Rendah Gula"],
        "nutrition": {"calories": "145 kkal", "protein": "4 g", "carbs": "11 g", "fat": "9 g"},
        "ingredients": [
            ("Kangkung", 2, "ikat", "siangi dan cuci bersih"),
            ("Bawang putih", 3, "siung", "iris tipis"),
            ("Bawang merah", 4, "siung", "iris tipis"),
            ("Tomat", 1, "pcs", "potong dadu"),
            ("Minyak goreng", 2, "sendok makan", ""),
            ("Garam", 0.5, "sendok teh", ""),
            ("Kaldu jamur", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Panaskan minyak dengan api besar, tumis bawang merah dan bawang putih hingga harum.", 2),
            ("Masukkan tomat dan kangkung, aduk cepat sambil tambahkan garam dan kaldu jamur.", 4),
            ("Masak singkat selama 2 menit agar kangkung tetap renyah dan berwarna hijau segar.", 2),
        ],
    },
    {
        "title": "Ikan Fillet Panggang Bumbu Kunyit",
        "description": "Fillet ikan lembut dimarinasi dengan kunyit, jahe, bawang putih, dan jeruk nipis lalu dipanggang hingga harum.",
        "meal_type": "Makan malam",
        "prep_time": 12,
        "cook_time": 18,
        "difficulty": "Menengah",
        "servings": 2,
        "dietary_tags": ["Halal", "Bebas Gluten", "Rendah Gula", "Tidak Pedas"],
        "nutrition": {"calories": "295 kkal", "protein": "31 g", "carbs": "5 g", "fat": "16 g"},
        "ingredients": [
            ("Ikan fillet", 300, "gram", ""),
            ("Kunyit", 10, "gram", "haluskan"),
            ("Jahe", 10, "gram", "haluskan"),
            ("Bawang putih", 3, "siung", "haluskan"),
            ("Jeruk nipis", 1, "pcs", "ambil airnya"),
            ("Minyak goreng", 1, "sendok makan", ""),
            ("Garam", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Campurkan kunyit, jahe, bawang putih halus, garam, minyak, dan air jeruk nipis.", 5),
            ("Balurkan bumbu ke seluruh permukaan ikan fillet, diamkan 10 menit.", 5),
            ("Panggang di teflon atau oven selama 8-10 menit sambil dibalik hingga matang merata.", 10),
        ],
    },
    {
        "title": "Tempe Orekan Kecap Manis",
        "description": "Lauk pendamping nasi favorit sepanjang masa berbahan tempe goreng kering yang dimasak dengan kecap manis.",
        "meal_type": "Makan siang",
        "prep_time": 10,
        "cook_time": 15,
        "difficulty": "Mudah",
        "servings": 3,
        "dietary_tags": ["Halal", "Vegan", "Vegetarian", "Tidak Pedas"],
        "nutrition": {"calories": "280 kkal", "protein": "15 g", "carbs": "22 g", "fat": "14 g"},
        "ingredients": [
            ("Tempe", 2, "pcs", "potong korek api"),
            ("Bawang merah", 4, "siung", "iris tipis"),
            ("Bawang putih", 3, "siung", "iris tipis"),
            ("Kecap manis", 3, "sendok makan", ""),
            ("Minyak goreng", 3, "sendok makan", ""),
            ("Garam", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Goreng potongan tempe hingga kuning kecokelatan dan agak kering, tiriskan.", 6),
            ("Tumis bawang merah dan bawang putih hingga wangi dengan sedikit minyak.", 4),
            ("Masukkan tempe goreng, kecap manis, garam, dan 3 sendok makan air, aduk hingga bumbu meresap.", 5),
        ],
    },
    {
        "title": "Perkedel Kentang Gurih",
        "description": "Camilan dan lauk klasik dari kentang tumbuk berbumbu bawang putih dan daun bawang yang lembut di dalam.",
        "meal_type": "Camilan",
        "prep_time": 15,
        "cook_time": 15,
        "difficulty": "Menengah",
        "servings": 4,
        "dietary_tags": ["Halal", "Vegetarian", "Bebas Gluten", "Tidak Pedas"],
        "nutrition": {"calories": "210 kkal", "protein": "6 g", "carbs": "26 g", "fat": "9 g"},
        "ingredients": [
            ("Kentang", 400, "gram", "kupas dan potong"),
            ("Telur ayam", 1, "pcs", "kocok lepas untuk baluran"),
            ("Bawang putih", 3, "siung", "goreng lalu haluskan"),
            ("Daun bawang", 1, "ikat", "iris halus"),
            ("Garam", 0.5, "sendok teh", ""),
            ("Minyak goreng", 4, "sendok makan", ""),
        ],
        "steps": [
            ("Goreng atau kukus kentang hingga empuk, lalu haluskan selagi hangat.", 8),
            ("Campurkan kentang halus dengan bawang putih halus, daun bawang, dan garam, bentuk bulat pipih.", 5),
            ("Celupkan ke kocokan telur lalu goreng hingga kuning keemasan.", 7),
        ],
    },
    {
        "title": "Pisang Panggang Madu Kayu Manis",
        "description": "Dessert hangat berbahan pisang matang yang dipanggang dengan sedikit mentega dan siraman madu.",
        "meal_type": "Dessert",
        "prep_time": 5,
        "cook_time": 8,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Vegetarian", "Bebas Gluten", "Tidak Pedas"],
        "nutrition": {"calories": "185 kkal", "protein": "2 g", "carbs": "36 g", "fat": "4 g"},
        "ingredients": [
            ("Pisang", 3, "pcs", "belah memanjang"),
            ("Mentega", 1, "sendok makan", ""),
            ("Madu", 1.5, "sendok makan", ""),
        ],
        "steps": [
            ("Panaskan mentega di teflon dengan api kecil.", 2),
            ("Panggang irisan pisang hingga kedua sisi kecokelatan dan berkaramel.", 4),
            ("Angkat ke piring saji dan siram dengan madu.", 2),
        ],
    },
    {
        "title": "Smoothie Mangga Yogurt Segar",
        "description": "Minuman creamy menyegarkan dari perpaduan buah mangga manis alami dan yogurt plain dingin.",
        "meal_type": "Minuman",
        "prep_time": 5,
        "cook_time": 3,
        "difficulty": "Mudah",
        "servings": 2,
        "dietary_tags": ["Halal", "Vegetarian", "Bebas Gluten", "Rendah Gula", "Tidak Pedas"],
        "nutrition": {"calories": "160 kkal", "protein": "5 g", "carbs": "30 g", "fat": "2 g"},
        "ingredients": [
            ("Mangga", 2, "pcs", "ambil daging buahnya"),
            ("Yogurt plain", 150, "ml", ""),
            ("Susu cair UHT", 100, "ml", "dingin"),
        ],
        "steps": [
            ("Masukkan daging buah mangga, yogurt plain, dan susu dingin ke dalam blender.", 2),
            ("Haluskan hingga lembut dan creamy, tuang ke gelas saji.", 2),
        ],
    },
    {
        "title": "Semur Daging Sapi Kentang",
        "description": "Hidangan daging sapi empuk berbumbu rempah hangat dan kecap manis bersama potongan kentang.",
        "meal_type": "Makan malam",
        "prep_time": 15,
        "cook_time": 55,
        "difficulty": "Sulit",
        "servings": 4,
        "dietary_tags": ["Halal", "Tidak Pedas"],
        "nutrition": {"calories": "460 kkal", "protein": "32 g", "carbs": "28 g", "fat": "24 g"},
        "ingredients": [
            ("Daging sapi", 400, "gram", "potong dadu"),
            ("Kentang", 250, "gram", "potong sedang"),
            ("Bawang merah", 6, "siung", "haluskan"),
            ("Bawang putih", 4, "siung", "haluskan"),
            ("Jahe", 15, "gram", "memarkan"),
            ("Kecap manis", 4, "sendok makan", ""),
            ("Minyak goreng", 2, "sendok makan", ""),
            ("Garam", 1, "sendok teh", ""),
        ],
        "steps": [
            ("Tumis bumbu halus dan jahe hingga harum, lalu masukkan potongan daging sapi.", 8),
            ("Tuang 500 ml air dan kecap manis, masak dengan api kecil hingga daging setengah empuk.", 30),
            ("Masukkan kentang dan garam, lanjutkan memasak hingga kuah mengental dan daging benar-benar empuk.", 17),
        ],
    },
    {
        "title": "Capcay Sayur Bakso Rumahan",
        "description": "Tumisan beragam sayuran segar penuh warna dengan kuah kental gurih yang cepat dan bergizi.",
        "meal_type": "Makan siang",
        "prep_time": 12,
        "cook_time": 12,
        "difficulty": "Mudah",
        "servings": 3,
        "dietary_tags": ["Halal", "Tidak Pedas"],
        "nutrition": {"calories": "225 kkal", "protein": "12 g", "carbs": "20 g", "fat": "11 g"},
        "ingredients": [
            ("Wortel", 100, "gram", "iris tipis"),
            ("Brokoli", 120, "gram", "potong kecil"),
            ("Kubis", 100, "gram", "potong kotak"),
            ("Sosis sapi", 3, "pcs", "iris serong"),
            ("Bawang putih", 3, "siung", "geprek"),
            ("Saus tiram", 1.5, "sendok makan", ""),
            ("Minyak goreng", 2, "sendok makan", ""),
            ("Garam", 0.5, "sendok teh", ""),
        ],
        "steps": [
            ("Tumis bawang putih hingga harum, masukkan irisan sosis dan wortel.", 4),
            ("Tambahkan 150 ml air, saus tiram, dan garam, masak hingga wortel agak empuk.", 4),
            ("Masukkan brokoli dan kubis, aduk cepat 4 menit dan sajikan selagi hangat.", 4),
        ],
    },
]


def seed_all(create_default_admin: bool = True) -> dict:
    """Idempotent seed for categories, master ingredients, curated recipes, settings, and admin."""
    counts = {"ingredient_categories": 0, "recipe_categories": 0, "ingredients": 0, "recipes": 0}

    cat_map = {}
    for name, icon, order in INGREDIENT_CATEGORIES_SEED:
        slug = slugify(name)
        cat = IngredientCategory.query.filter_by(name=name).first()
        if not cat:
            cat = IngredientCategory(name=name, slug=slug, icon=icon, sort_order=order)
            db.session.add(cat)
            counts["ingredient_categories"] += 1
        cat_map[name] = cat
    db.session.flush()

    rcat_map = {}
    for name, desc, icon, order in RECIPE_CATEGORIES_SEED:
        slug = slugify(name)
        rcat = RecipeCategory.query.filter_by(name=name).first()
        if not rcat:
            rcat = RecipeCategory(name=name, slug=slug, description=desc, icon=icon, sort_order=order)
            db.session.add(rcat)
            counts["recipe_categories"] += 1
        rcat_map[name] = rcat
    db.session.flush()

    ing_map = {}
    for name, cat_name, unit in COMMON_INGREDIENTS_SEED:
        norm = normalize_ingredient_name(name)
        ing = Ingredient.query.filter_by(normalized_name=norm).first()
        if not ing:
            cat_obj = cat_map.get(cat_name)
            ing = Ingredient(
                name=name,
                normalized_name=norm,
                category_id=cat_obj.id if cat_obj else None,
                category_name=cat_name,
                default_unit=unit,
                is_common=True,
            )
            db.session.add(ing)
            counts["ingredients"] += 1
        ing_map[norm] = ing
    db.session.flush()

    for r_data in CURATED_RECIPES_SEED:
        existing = Recipe.query.filter_by(title=r_data["title"], is_curated=True).first()
        if existing:
            continue
        rcat = rcat_map.get(r_data["meal_type"])
        recipe = Recipe(
            user_id=None,
            category_id=rcat.id if rcat else None,
            title=r_data["title"],
            slug=slugify(r_data["title"]),
            description=r_data["description"],
            meal_type=r_data["meal_type"],
            prep_time_minutes=r_data["prep_time"],
            cook_time_minutes=r_data["cook_time"],
            difficulty=r_data["difficulty"],
            servings=r_data["servings"],
            image_url=resolve_recipe_image(None, r_data["meal_type"], r_data["title"]),
            nutrition_is_estimated=True,
            source="curated",
            is_curated=True,
        )
        recipe.nutrition_info = r_data.get("nutrition")
        recipe.dietary_tags = r_data.get("dietary_tags", [])
        db.session.add(recipe)
        db.session.flush()

        for idx, (ing_name, qty, unit, notes) in enumerate(r_data["ingredients"]):
            norm = normalize_ingredient_name(ing_name)
            ing_obj = ing_map.get(norm)
            if not ing_obj:
                ing_obj = Ingredient(
                    name=ing_name,
                    normalized_name=norm,
                    category_id=cat_map["Lainnya"].id,
                    category_name="Lainnya",
                    default_unit=unit,
                    is_common=True,
                )
                db.session.add(ing_obj)
                db.session.flush()
                ing_map[norm] = ing_obj
            db.session.add(
                RecipeIngredient(
                    recipe_id=recipe.id,
                    ingredient_id=ing_obj.id,
                    name=ing_name,
                    quantity=qty,
                    unit=unit,
                    notes=notes or None,
                    sort_order=idx + 1,
                )
            )

        for idx, (instruction, est_min) in enumerate(r_data["steps"]):
            db.session.add(
                CookingStep(
                    recipe_id=recipe.id,
                    step_number=idx + 1,
                    instruction=instruction,
                    estimated_minutes=est_min,
                )
            )
        counts["recipes"] += 1

    default_settings = [
        ("ai_provider", current_app.config.get("AI_PROVIDER", "openrouter"), "Provider AI aktif (openrouter, gemini, openai, openai_compatible, fallback)", False),
        ("ai_model", current_app.config.get("AI_MODEL", "openrouter/free"), "Model AI yang digunakan", False),
        ("image_provider", current_app.config.get("IMAGE_PROVIDER", "pollinations"), "Provider image generation (pollinations, openrouter, openai, gemini, disabled)", False),
        ("image_model", current_app.config.get("IMAGE_MODEL", "flux"), "Model image generation", False),
        ("app_name", "PantryAI – Smart Meal Planner", "Nama aplikasi", True),
        ("default_servings", "2", "Jumlah porsi bawaan untuk generator resep", True),
    ]
    for key, val, desc, is_pub in default_settings:
        if not AppSetting.query.filter_by(key=key).first():
            db.session.add(AppSetting(key=key, value=val, description=desc, is_public=is_pub))

    if create_default_admin:
        admin_email = (current_app.config.get("ADMIN_EMAIL") or "").strip().lower()
        admin_pw = current_app.config.get("ADMIN_PASSWORD") or ""
        if admin_email and admin_pw and not User.query.filter_by(email=admin_email).first():
            admin = User(name="Administrator PantryAI", email=admin_email, role="admin")
            admin.set_password(admin_pw)
            db.session.add(admin)
            db.session.flush()
            db.session.add(UserPreference(user_id=admin.id, is_halal=True, default_servings=2))

        demo_email = (current_app.config.get("DEMO_USER_EMAIL") or "").strip().lower()
        demo_pw = current_app.config.get("DEMO_USER_PASSWORD") or ""
        if demo_email and demo_pw and not User.query.filter_by(email=demo_email).first():
            demo_user = User(name="Pengguna PantryAI", email=demo_email, role="user")
            demo_user.set_password(demo_pw)
            db.session.add(demo_user)
            db.session.flush()
            db.session.add(UserPreference(user_id=demo_user.id, is_halal=True, default_servings=2))

    db.session.commit()
    return counts
