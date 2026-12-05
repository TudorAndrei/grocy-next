"""Keep saved nutrition rows intact when the micronutrient columns arrive."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

from grocy.domains.nutrition.schemas import EXTENDED_NUTRIENT_FIELDS

NEW_COLUMNS = ("iron_mg", "vitamin_d_ug", "sodium_mg", "iodine_ug", "allergens_json")


def test_micronutrient_upgrade_keeps_rows_and_reads_new_fields_as_null(tmp_path: Path):
    database = tmp_path / "nutrition.db"
    environment = {**os.environ, "GROCY_DATABASE_URL": f"sqlite+aiosqlite:///{database}"}
    backend = Path(__file__).parents[2]

    def upgrade(target: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", target],
            cwd=backend,
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert result.returncode == 0, result.stdout + result.stderr

    upgrade("20261029_0026")
    with sqlite3.connect(database) as db:
        db.create_function("grocy_user_setting", 1, lambda key: None)
        # The first migration builds tables from the current models, so remove the new
        # columns to get the schema that a database saved before this release has.
        for name in EXTENDED_NUTRIENT_FIELDS:
            db.execute(f"ALTER TABLE product_nutrition DROP COLUMN {name}")
        db.execute("ALTER TABLE product_nutrition DROP COLUMN allergens_json")
        db.execute("ALTER TABLE nutrition_revisions DROP COLUMN allergens_json")
        columns = {row[1] for row in db.execute("PRAGMA table_info(product_nutrition)")}
        assert not columns & set(NEW_COLUMNS)
        db.execute(
            "INSERT INTO product_nutrition(id,product_id,revision,is_current,basis_quantity,"
            "basis_unit,energy_kcal,protein_g,source_type) "
            "VALUES (7,1,3,1,100,'g',370,13.5,'manual')"
        )
        db.execute(
            "INSERT INTO nutrition_revisions(id,product_id,nutrition_id,revision,basis_quantity,"
            "basis_unit,nutrients_json,origin,review_status) "
            """VALUES (4,1,7,3,100,'g','{"energy_kcal": "370"}','web','committed')"""
        )
        before = db.execute(
            "SELECT id,product_id,revision,basis_quantity,energy_kcal,protein_g "
            "FROM product_nutrition"
        ).fetchall()
    upgrade("head")
    with sqlite3.connect(database) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(product_nutrition)")}
        assert set(NEW_COLUMNS) <= columns
        after = db.execute(
            "SELECT id,product_id,revision,basis_quantity,energy_kcal,protein_g "
            "FROM product_nutrition"
        ).fetchall()
        assert after == before
        assert db.execute(
            "SELECT iron_mg,vitamin_d_ug,sodium_mg,iodine_ug,allergens_json FROM product_nutrition"
        ).fetchone() == (None, None, None, None, None)
        revision = db.execute("SELECT nutrients_json,allergens_json FROM nutrition_revisions")
        assert revision.fetchone() == ('{"energy_kcal": "370"}', None)
