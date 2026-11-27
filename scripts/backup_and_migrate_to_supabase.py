"""Backup local MySQL PantryAI database and migrate schema + data to Supabase PostgreSQL.

Usage:
  1. Backup MySQL only:
       python scripts/backup_and_migrate_to_supabase.py --backup-only
  2. Migrate schema + data to SUPABASE_DB_URL:
       set SUPABASE_DB_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
       python scripts/backup_and_migrate_to_supabase.py --migrate
"""

import argparse
from datetime import datetime
import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import Boolean, create_engine, text
from app import create_app
from app.extensions import db
import app.models  # noqa: F401
from config import _normalize_postgres_uri

TABLE_ORDER = [
    "users",
    "user_preferences",
    "ingredient_categories",
    "ingredients",
    "pantry_items",
    "recipe_categories",
    "recipes",
    "recipe_ingredients",
    "cooking_steps",
    "favorite_recipes",
    "recipe_history",
    "recipe_images",
    "meal_plans",
    "meal_plan_items",
    "shopping_lists",
    "shopping_list_items",
    "app_settings",
    "ai_usage_logs",
    "conversations",
    "chat_messages",
    "chat_recipes",
    "chat_recipe_images",
    "chat_recipe_ingredients",
    "chat_recipe_steps",
    "chat_recipe_tips",
    "ai_action_logs",
    "ai_action_settings",
    "pending_ai_actions",
    "ai_generator_history",
    "ai_generator_results",
]


def backup_mysql(output_path: Path) -> dict[str, list[dict]]:
    app = create_app("development")
    snapshot: dict[str, list[dict]] = {}
    with app.app_context():
        for table in TABLE_ORDER:
            rows = db.session.execute(text(f"SELECT * FROM {table}")).mappings().all()
            serializable = []
            for row in rows:
                d = {}
                for k, v in row.items():
                    if hasattr(v, "isoformat"):
                        d[k] = v.isoformat()
                    else:
                        d[k] = v
                serializable.append(d)
            snapshot[table] = serializable
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return snapshot


def migrate_to_supabase(supabase_db_url: str, snapshot: dict[str, list[dict]]) -> None:
    pg_uri = _normalize_postgres_uri(supabase_db_url)
    pg_engine = create_engine(pg_uri, pool_pre_ping=True)

    # Create all SQLAlchemy tables in Supabase PostgreSQL
    db.metadata.create_all(bind=pg_engine)

    with pg_engine.begin() as conn:
        for table in TABLE_ORDER:
            rows = snapshot.get(table) or []
            if not rows:
                continue
            existing = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() or 0
            if existing > 0:
                print(f"[SKIP] {table}: already has {existing} rows")
                continue
            cols = list(rows[0].keys())
            tbl_obj = db.metadata.tables.get(table)
            bool_cols = {
                c.name for c in tbl_obj.columns if isinstance(c.type, Boolean)
            } if tbl_obj is not None else set()
            clean_rows = []
            for r in rows:
                nr = dict(r)
                for bc in bool_cols:
                    if bc in nr and nr[bc] is not None:
                        nr[bc] = bool(nr[bc])
                clean_rows.append(nr)

            col_list = ", ".join(cols)
            param_list = ", ".join(f":{c}" for c in cols)
            conn.execute(text(f"INSERT INTO {table} ({col_list}) VALUES ({param_list})"), clean_rows)
            conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), COALESCE((SELECT MAX(id) FROM {table}), 1), true)"
                )
            )
            print(f"[OK] {table}: migrated {len(rows)} rows")


def main() -> None:
    parser = argparse.ArgumentParser(description="Backup MySQL and migrate PantryAI data to Supabase PostgreSQL.")
    parser.add_argument("--backup-only", action="store_true", help="Only export MySQL backup JSON.")
    parser.add_argument("--migrate", action="store_true", help="Create schema and migrate data to SUPABASE_DB_URL.")
    parser.add_argument("--backup-file", type=str, default="", help="Use an existing MySQL backup JSON file for --migrate.")
    args = parser.parse_args()

    if args.backup_file and Path(args.backup_file).is_file():
        backup_file = Path(args.backup_file)
        snapshot = json.loads(backup_file.read_text(encoding="utf-8"))
        total_rows = sum(len(v) for v in snapshot.values())
        print(f"Loaded existing backup: {backup_file} ({len(snapshot)} tables, {total_rows} rows)")
    else:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = BASE_DIR / "backups" / f"mysql_backup_{ts}.json"
        snapshot = backup_mysql(backup_file)
        total_rows = sum(len(v) for v in snapshot.values())
        print(f"MySQL backup saved: {backup_file} ({len(snapshot)} tables, {total_rows} rows)")

    if args.migrate:
        sb_url = os.environ.get("SUPABASE_DB_URL", "").strip()
        if not sb_url:
            raise SystemExit("ERROR: SUPABASE_DB_URL environment variable is required for --migrate.")
        migrate_to_supabase(sb_url, snapshot)
        print("Migration to Supabase PostgreSQL completed successfully.")


if __name__ == "__main__":
    main()
