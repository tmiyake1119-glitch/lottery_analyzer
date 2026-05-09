"""shared/scraper/base_scraper.py — スクレイパー基底クラス。"""

import sqlite3
import json
import os
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "db" / "lottery.db"
SCHEMA_PATH = Path(__file__).parent.parent / "db" / "schema.sql"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ja,en;q=0.9",
}


def init_db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())
    conn.commit()
    return conn


def upsert_result(conn: sqlite3.Connection, row: dict) -> None:
    conn.execute(
        """INSERT OR IGNORE INTO draw_results
           (game_type, draw_no, draw_date, numbers, bonus_number)
           VALUES (:game_type, :draw_no, :draw_date, :numbers, :bonus_number)""",
        {
            "game_type":    row["game_type"],
            "draw_no":      row["draw_no"],
            "draw_date":    row["draw_date"],
            "numbers":      json.dumps(row["numbers"], ensure_ascii=False),
            "bonus_number": row.get("bonus_number"),
        },
    )
    conn.commit()
