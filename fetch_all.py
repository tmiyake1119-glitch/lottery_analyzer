"""fetch_all.py — 全過去データ一括取得スクリプト。

各種目の第1回から最新回まで全件取得して SQLite に保存する。
失敗した回号はスキップしてログファイルに記録する。

実行時間目安: Numbers(~7000回) + MinLoto(~1200) + Loto6(~2100) + Loto7(~600)
             sleep=0.5s × ~11000回 ≈ 約90分
"""

import sys
import json
import time
import logging
from pathlib import Path
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))

from shared.scraper.base_scraper import init_db
from scraper.numbers_scraper import _parse_csv, find_latest_draw as _find_latest_numbers
from scraper.loto_scraper import (
    _parse_loto_csv,
    find_latest_draw as _find_latest_loto,
    GAME_CONFIG as LOTO_CONFIG,
)

BASE = "https://www.mizuhobank.co.jp"
HEADERS = {"Accept-Language": "ja,en;q=0.9"}
SLEEP = 0.5
LOG_PATH = Path(__file__).parent / "fetch_all_errors.log"

# 実測済みの最古取得可能回号（サーバー側の保存期間による）
OLDEST_DRAW = {
    "numbers":  2701,
    "miniloto": 521,
    "loto6":    461,
    "loto7":    1,
}

logging.basicConfig(
    filename=str(LOG_PATH),
    encoding="utf-8",
    level=logging.WARNING,
    format="%(asctime)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── DB ヘルパー ────────────────────────────────────────────────────────────

def _bulk_upsert(conn, rows: list[dict]) -> None:
    if not rows:
        return
    conn.executemany(
        """INSERT OR IGNORE INTO draw_results
           (game_type, draw_no, draw_date, numbers, bonus_number)
           VALUES (:game_type, :draw_no, :draw_date, :numbers, :bonus_number)""",
        [
            {
                "game_type":    r["game_type"],
                "draw_no":      r["draw_no"],
                "draw_date":    r["draw_date"],
                "numbers":      json.dumps(r["numbers"], ensure_ascii=False),
                "bonus_number": r.get("bonus_number"),
            }
            for r in rows
        ],
    )
    conn.commit()


# ── ナンバーズ3/4 ──────────────────────────────────────────────────────────

def fetch_numbers_all(session, conn) -> dict[str, int]:
    """ナンバーズ3/4 を第1回から最新回まで全件取得する。"""
    url_tpl = "/retail/takarakuji/numbers/csv/A100{draw_no:04d}.CSV"

    print("[Numbers] 最新回号を検索中...")
    latest = _find_latest_numbers(session)
    oldest = OLDEST_DRAW["numbers"]
    print(f"[Numbers] 取得範囲: 第{oldest}回〜第{latest}回")

    batch: list[dict] = []
    counts = {"numbers3": 0, "numbers4": 0}
    skipped = 0
    t0 = time.time()

    for draw_no in range(oldest, latest + 1):
        url = BASE + url_tpl.format(draw_no=draw_no)
        try:
            r = session.get(url, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                if r.status_code != 404:
                    logger.warning("numbers 第%d回: HTTP %d", draw_no, r.status_code)
                    skipped += 1
                time.sleep(SLEEP)
                continue
            content = r.content.decode("shift_jis", errors="replace")
            rows = _parse_csv(draw_no, content)
            for row in rows:
                batch.append(row)
                counts[row["game_type"]] += 1
        except Exception as e:
            logger.warning("numbers 第%d回 取得失敗: %s", draw_no, e)
            skipped += 1

        if len(batch) >= 200:
            _bulk_upsert(conn, batch)
            batch.clear()

        if draw_no % 500 == 0:
            elapsed = time.time() - t0
            done = draw_no - oldest + 1
            total = latest - oldest + 1
            rate = done / elapsed if elapsed > 0 else 1
            remain = (total - done) / rate
            print(
                f"  [Numbers] 第{draw_no}回/{latest}回 "
                f"(n3={counts['numbers3']}, 残り約{remain/60:.0f}分)"
            )

        time.sleep(SLEEP)

    _bulk_upsert(conn, batch)
    print(
        f"[Numbers] 完了: numbers3={counts['numbers3']}件,"
        f" numbers4={counts['numbers4']}件, スキップ={skipped}件"
    )
    return counts


# ── ロト系 ────────────────────────────────────────────────────────────────

def fetch_loto_all(session, conn, game_type: str) -> int:
    """指定ゲームを第1回から最新回まで全件取得する。"""
    url_tpl, _, _ = LOTO_CONFIG[game_type]

    print(f"[{game_type}] 最新回号を検索中...")
    latest = _find_latest_loto(session, game_type)
    oldest = OLDEST_DRAW.get(game_type, 1)
    print(f"[{game_type}] 取得範囲: 第{oldest}回〜第{latest}回")

    batch: list[dict] = []
    count = 0
    skipped = 0
    t0 = time.time()

    for draw_no in range(oldest, latest + 1):
        url = BASE + url_tpl.format(draw_no=draw_no)
        try:
            r = session.get(url, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                if r.status_code != 404:
                    logger.warning("%s 第%d回: HTTP %d", game_type, draw_no, r.status_code)
                    skipped += 1
                time.sleep(SLEEP)
                continue
            content = r.content.decode("shift_jis", errors="replace")
            row = _parse_loto_csv(game_type, draw_no, content)
            if row:
                batch.append(row)
                count += 1
        except Exception as e:
            logger.warning("%s 第%d回 取得失敗: %s", game_type, draw_no, e)
            skipped += 1

        if len(batch) >= 200:
            _bulk_upsert(conn, batch)
            batch.clear()

        if draw_no % 200 == 0:
            elapsed = time.time() - t0
            done = draw_no - oldest + 1
            total = latest - oldest + 1
            rate = done / elapsed if elapsed > 0 else 1
            remain = (total - done) / rate
            print(
                f"  [{game_type}] 第{draw_no}回/{latest}回"
                f" ({count}件取得, 残り約{remain/60:.0f}分)"
            )

        time.sleep(SLEEP)

    _bulk_upsert(conn, batch)
    print(f"[{game_type}] 完了: {count}件取得, スキップ={skipped}件")
    return count


# ── サマリー ──────────────────────────────────────────────────────────────

def print_db_summary(conn) -> None:
    cur = conn.execute(
        "SELECT game_type, COUNT(*) AS cnt FROM draw_results"
        " GROUP BY game_type ORDER BY game_type"
    )
    rows = cur.fetchall()

    print("\n" + "=" * 50)
    print("【取得件数サマリー (DB)】")
    print("=" * 50)
    total = 0
    for row in rows:
        gt, cnt = row["game_type"], row["cnt"]
        mark = ""
        if gt == "numbers3":
            mark = "  [OK]" if cnt >= 1000 else f"  [NG: {cnt}/1000件]"
        print(f"  {gt:<12}: {cnt:>6}件{mark}")
        total += cnt
    print("-" * 50)
    print(f"  {'合計':<12}: {total:>6}件")
    print("=" * 50)


# ── エントリポイント ───────────────────────────────────────────────────────

def main() -> None:
    from curl_cffi import requests as cffi_requests

    start = datetime.now()
    print("=" * 60)
    print("lottery_analyzer — 全過去データ一括取得")
    print(f"開始: {start:%Y-%m-%d %H:%M:%S}")
    print(f"エラーログ: {LOG_PATH}")
    print("=" * 60)

    conn = init_db()
    session = cffi_requests.Session(impersonate="chrome131")

    print("\n--- ナンバーズ3/4 ---")
    fetch_numbers_all(session, conn)

    for game in ["miniloto", "loto6", "loto7"]:
        print(f"\n--- {game} ---")
        fetch_loto_all(session, conn, game)

    conn.close()

    conn2 = init_db()
    print_db_summary(conn2)
    conn2.close()

    elapsed = datetime.now() - start
    print(f"\n終了: {datetime.now():%Y-%m-%d %H:%M:%S}")
    print(f"所要時間: {elapsed}")
    print(f"エラーログ: {LOG_PATH}")


if __name__ == "__main__":
    main()
