# PantryAI – Smart Meal Planner

Aplikasi web full-stack berbasis Flask, MySQL, dan AI yang membantu pengguna mengelola stok bahan makanan di rumah, menghasilkan rekomendasi resep pintar, mencari substitusi bahan yang aman, merencanakan menu harian (3–30 hari), dan membuat daftar belanja otomatis.

## Fitur Utama

- **Autentikasi & Profil Lengkap**: Register, Login, Logout, Lupa/Reset Password bertoken, Edit Profil (+ upload foto tervalidasi), Ubah Password, dan Role-Based Access Control (`user` & `admin`).
- **Dashboard Interaktif**: Sapaan personal, ringkasan stok pantry & peringatan kedaluwarsa, resep favorit, rekomendasi masakan hari ini, menu terjadwal, riwayat terakhir, dan inspirasi masakan.
- **Pantry Management**: CRUD bahan via Fetch API tanpa reload, pencarian & filter kategori/status, autocomplete bahan makanan, satuan lengkap (`gram`, `kg`, `ml`, `liter`, `pcs`, `sendok makan`, `sendok teh`, dll.), tanggal kedaluwarsa, serta penanda hampir habis.
- **AI Recipe Generator**: Pilih bahan dari pantry atau input manual, tentukan porsi, kategori makanan, waktu memasak, dan tingkat kesulitan. AI memprioritaskan bahan yang dimiliki dan menghitung persentase kecocokan secara akurat.
- **Detail Resep & Smart Ingredient Substitution**: Daftar bahan beserta status ketersediaan, langkah memasak berurutan, estimasi nutrisi (dengan keterangan estimasi), simpan favorit, cetak resep, bagikan resep, generate resep serupa, kirim bahan kurang ke daftar belanja, tandai sudah dimasak, dan alternatif bahan pengganti aman.
- **AI Meal Planner**: Rencana makan 3, 7, 14, hingga 30 hari (Sarapan, Makan Siang, Makan Malam, Camilan), ganti satu menu, regenerate menu, dan buat daftar belanja untuk seluruh meal plan.
- **Smart Shopping List**: Dikelompokkan per kategori, deteksi otomatis bahan yang sudah tersedia di pantry, dan pemindahan item terbeli langsung ke Pantry.
- **Preferensi Diet & Alergi**: Vegetarian, Vegan, Halal, Bebas Gluten, Rendah Gula, Tidak Pedas, serta daftar pantangan/alergi yang divalidasi secara ketat di backend.
- **AI Food Image Generation**: Integrasi provider gambar modular (`openrouter`, `openai`, `gemini`) dengan prompt food photography otomatis, penyimpanan file PNG persisten di `app/static/generated_images/`, pencatatan metadata (`recipe_images` & `chat_recipe_images`), fallback placeholder aman bila gagal, serta tombol **Generate / Regenerate / View Image**.
- **Chat AI Chef & Permanent Chat History**: Antarmuka 3 kolom ala ChatGPT yang tersimpan permanen di MySQL (`conversations`, `chat_messages`, `chat_recipes`, `chat_recipe_images`, `chat_recipe_ingredients`, `chat_recipe_steps`, `chat_recipe_tips`). Mendukung **New Chat**, pencarian, rename, arsip, hapus, pengelompokan tanggal, pemulihan penuh panel *Rincian Kebutuhan* & snapshot resep, serta pemilihan multi-resep dalam satu percakapan.
- **AI Agent Tool Calling & Multi-Step Automation**: Tool registry (`app/ai/tools/registry.py`) dan `PantryAgent` (`app/ai/agent.py`) untuk mengontrol Pantry, Resep, Shopping List, Meal Planner, Preferensi, dan Dashboard via bahasa natural. Dilengkapi **Conservative Auto-Action Settings** (`ai_action_settings`), pratinjau konfirmasi (`pending_ai_actions`) idempoten untuk tindakan sensitif/berisiko tinggi, dan audit log (`ai_action_logs`).
- **Versioned REST API (`/api/v1/`)**: Endpoint terstruktur di `app/routes/api_v1.py` untuk auth, pantry, recipes (+ `generate-image` & `regenerate-image`), chat conversations/messages/recipes, AI actions (`confirm`/`cancel`), AI settings, shopping, dan meal plans.
- **Admin Panel & PWA**: Statistik aplikasi, monitoring status AI & image generation, audit log tindakan agent & error log, serta dukungan PWA (`manifest.json`, `sw.js`, ikon aplikasi).

## Struktur Folder

```text
.
├── app/
│   ├── __init__.py
│   ├── extensions.py
│   ├── models/
│   ├── routes/
│   ├── services/
│   │   ├── ai_service.py
│   │   ├── meal_plan_service.py
│   │   ├── pantry_service.py
│   │   ├── recipe_service.py
│   │   ├── seed_service.py
│   │   └── shopping_service.py
│   ├── static/
│   │   ├── css/
│   │   ├── images/
│   │   ├── js/
│   │   ├── manifest.json
│   │   └── sw.js
│   ├── templates/
│   └── utils/
├── migrations/
├── tests/
├── config.py
├── requirements.txt
├── .env.example
├── .gitignore
├── run.py
└── README.md
```

## Prasyarat

- Python 3.11+
- MySQL Server 8.0+ / MariaDB (misal via XAMPP, Laragon, atau MySQL Installer)

## Cara Instalasi & Menjalankan

### 1. Buat Virtual Environment & Install Dependensi

```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# Linux/macOS:
# source venv/bin/activate

pip install -r requirements.txt
```

### 2. Konfigurasi MySQL & Environment Variables

1. Buat database MySQL bernama `pantry_ai_db`:
   ```sql
   CREATE DATABASE IF NOT EXISTS pantry_ai_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. Salin `.env.example` menjadi `.env` dan sesuaikan nilainya:
   ```bash
   cp .env.example .env
   ```
   Isi konfigurasi MySQL (`DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`) dan `SECRET_KEY`.

### 3. Konfigurasi AI Provider (Opsional)

PantryAI mendukung integrasi AI modular (`gemini`, `openai`, `openai_compatible`, atau `fallback`):
- Isi `AI_PROVIDER=gemini` dan `AI_API_KEY=<api_key_anda>` di `.env` (atau `AI_PROVIDER=openai` untuk OpenAI / endpoint kompatibel).
- Jika `AI_API_KEY` dibiarkan kosong, aplikasi otomatis memakai **Database Culinary Fallback Engine** sehingga seluruh fitur tetap berjalan penuh.

### 4. Migrasi Database & Seed Data Awal

```bash
flask --app run.py db upgrade
flask --app run.py seed-db
```

Perintah `seed-db` akan mengisi kategori bahan, kategori resep, master bahan untuk autocomplete, 14+ resep kurasi awal, pengaturan aplikasi, serta akun admin sesuai `ADMIN_EMAIL` & `ADMIN_PASSWORD` di `.env`.

### 5. Jalankan Aplikasi

```bash
python run.py
```

Buka browser dan akses `http://127.0.0.1:5000`.

## Menjalankan Pengujian Otomatis

```bash
.\venv\Scripts\pytest.exe -v
```
