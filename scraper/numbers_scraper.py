"""scraper/numbers_scraper.py — ナンバーズ3/4 過去データ取得。

みずほ銀行の個別回CSVファイルから取得する。
URL: /retail/takarakuji/numbers/csv/A100{draw_no:04d}.CSV
curl_cffi (Chrome TLS impersonation) で Akamai CDN を突破。
"""

import sys
import re
import json
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent.parent))

from shared.scraper.base_scraper import init_db, upsert_result

BASE = "https://www.mizuhobank.co.jp"
CSV_PATH = "/retail/takarakuji/numbers/csv/A100{draw_no:04d}.CSV"
HEADERS = {"Accept-Language": "ja,en;q=0.9"}


# ── ユーティリティ ──────────────────────────────────────────────────────────

def _normalize_date(s: str) -> str:
    """'令和8年2月16日' or '2024年01月15日' → '2026-02-16'"""
    s = s.strip()

    # 西暦パターン
    m = re.search(r"(\d{4})[年/\-](\d{1,2})[月/\-](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    # 元号パターン
    ERA = {"令和": 2018, "平成": 1988, "昭和": 1925}
    for era_name, base_year in ERA.items():
        m = re.search(rf"{era_name}(\d+)年(\d+)月(\d+)日", s)
        if m:
            year = base_year + int(m.group(1))
            return f"{year}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"

    return s


def _parse_csv(draw_no: int, csv_text: str) -> list[dict]:
    """1ファイルをパースしてNumbers3/4のレコードを返す。"""
    # 文字コードを正規化（全角→半角）
    text = csv_text.replace("\r\n", "\n").replace("\r", "\n")

    lines = [l.strip() for l in text.split("\n")]
    results = []

    draw_date = ""
    for line in lines:
        # 日付行: 第6920回ナンバーズ,...,令和8年2月16日,...
        if draw_date == "":
            m = re.search(r"第\d+回.+?,(.+?,)?(.+?\d+年.+?\d+日)", line)
            if m:
                draw_date = _normalize_date(m.group(2) or m.group(1) or "")
            else:
                # 西暦パターン
                m2 = re.search(r"(\d{4}年\d+月\d+日)", line)
                if m2:
                    draw_date = _normalize_date(m2.group(1))

        # ナンバーズ3
        m3 = re.search(r"ナンバーズ[３3]抽せん数字,(\d{3})", line)
        if m3:
            nums = [int(c) for c in m3.group(1)]
            results.append({
                "game_type":    "numbers3",
                "draw_no":      draw_no,
                "draw_date":    draw_date,
                "numbers":      nums,
                "bonus_number": None,
            })

        # ナンバーズ4
        m4 = re.search(r"ナンバーズ[４4]抽せん数字,(\d{4})", line)
        if m4:
            nums = [int(c) for c in m4.group(1)]
            results.append({
                "game_type":    "numbers4",
                "draw_no":      draw_no,
                "draw_date":    draw_date,
                "numbers":      nums,
                "bonus_number": None,
            })

    return results


# ── 最新回号の二分探索 ──────────────────────────────────────────────────────

def find_latest_draw(session, lo: int = 6900, hi: int = 7500) -> int:
    """最新の回号を二分探索で特定する。"""
    while lo < hi:
        mid = (lo + hi + 1) // 2
        url = BASE + CSV_PATH.format(draw_no=mid)
        r = session.get(url, headers=HEADERS, timeout=10)
        if r.status_code == 200:
            lo = mid
        else:
            hi = mid - 1
    return lo


# ── メインスクレイパー ──────────────────────────────────────────────────────

def scrape_numbers(count: int = 20, save_db: bool = True) -> list[dict]:
    """最新 count 件のナンバーズ3/4データを取得する。

    Args:
        count:   取得する抽選回数（ナンバーズ3/4 それぞれ count 件）
        save_db: True の場合 SQLite に保存する

    Returns:
        パースしたレコードのリスト
    """
    from curl_cffi import requests as cffi_requests

    session = cffi_requests.Session(impersonate="chrome131")

    print("[Numbers] 最新回号を検索中...")
    latest = find_latest_draw(session)
    print(f"[Numbers] 最新回号: 第{latest}回")

    all_results: list[dict] = []
    failed = 0

    for draw_no in range(latest, latest - count, -1):
        if draw_no <= 0:
            break
        url = BASE + CSV_PATH.format(draw_no=draw_no)
        try:
            r = session.get(url, headers=HEADERS, timeout=10)
            if r.status_code != 200:
                failed += 1
                continue
            # Shift-JIS で読み直す
            content = r.content.decode("shift_jis", errors="replace")
            rows = _parse_csv(draw_no, content)
            all_results.extend(rows)
        except Exception as e:
            print(f"  [WARN] 第{draw_no}回 取得失敗: {e}")
            failed += 1
        time.sleep(0.3)

    print(f"[Numbers] 取得完了: {len(all_results)}件 (失敗: {failed}回)")

    if save_db and all_results:
        conn = init_db()
        for r in all_results:
            upsert_result(conn, r)
        conn.close()
        print(f"[DB] {len(all_results)}件を保存しました")

    return all_results


def print_results(results: list[dict], limit: int = 10) -> None:
    n3 = [r for r in results if r["game_type"] == "numbers3"]
    n4 = [r for r in results if r["game_type"] == "numbers4"]

    print(f"\n{'='*55}")
    print(f"ナンバーズ3: {len(n3)}件 / ナンバーズ4: {len(n4)}件")
    print("="*55)

    if n3:
        print("\n[ナンバーズ3]")
        print(f"  {'draw_no':>6}  {'draw_date':>12}  numbers")
        print(f"  {'-'*6}  {'-'*12}  -------")
        for r in n3[:limit]:
            print(f"  {r['draw_no']:>6}  {r['draw_date']:>12}  {r['numbers']}")

    if n4:
        print("\n[ナンバーズ4]")
        print(f"  {'draw_no':>6}  {'draw_date':>12}  numbers")
        print(f"  {'-'*6}  {'-'*12}  -------")
        for r in n4[:limit]:
            print(f"  {r['draw_no']:>6}  {r['draw_date']:>12}  {r['numbers']}")


if __name__ == "__main__":
    results = scrape_numbers(count=15, save_db=True)
    print_results(results, limit=15)
