"""scraper/loto_scraper.py — ロト6/7/ミニロト 過去データ取得。

みずほ銀行の個別回CSVファイルから取得する。
URL: /retail/takarakuji/loto/{game}/csv/A10{prefix}{draw_no:04d}.CSV
curl_cffi (Chrome TLS impersonation) で Akamai CDN を突破。
"""

import sys
import re
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent.parent))

from shared.scraper.base_scraper import init_db, upsert_result

BASE = "https://www.mizuhobank.co.jp"
HEADERS = {"Accept-Language": "ja,en;q=0.9"}

# (game_type, url_path, prefix, num_count, has_bonus)
GAME_CONFIG = {
    "miniloto": ("/retail/takarakuji/loto/miniloto/csv/A101{draw_no:04d}.CSV", 5, True),
    "loto6":    ("/retail/takarakuji/loto/loto6/csv/A102{draw_no:04d}.CSV",    6, True),
    "loto7":    ("/retail/takarakuji/loto/loto7/csv/A103{draw_no:04d}.CSV",    7, True),
}

# 最新回号の二分探索における初期上限値（実際の最新より大きければよい）
SEARCH_HI = {"loto6": 2500, "loto7": 900, "miniloto": 1600}


def _normalize_date(s: str) -> str:
    s = s.strip()
    m = re.search(r"(\d{4})[年/\-](\d{1,2})[月/\-](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    ERA = {"令和": 2018, "平成": 1988, "昭和": 1925}
    for era_name, base_year in ERA.items():
        m = re.search(rf"{era_name}(\d+)年(\d+)月(\d+)日", s)
        if m:
            year = base_year + int(m.group(1))
            return f"{year}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return s


def _parse_loto_csv(game_type: str, draw_no: int, csv_text: str) -> dict | None:
    """ロト系CSVを1レコードにパースする。

    Format:
      A52
      第2100回ロト６,...,令和8年5月7日,...
      支払期間,...
      本数字,08,17,24,32,35,41,ボーナス数字,28
      ...
    """
    text = csv_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [l.strip() for l in text.split("\n")]

    draw_date = ""
    numbers   = []
    bonus     = None

    for line in lines:
        # 日付
        if not draw_date:
            m = re.search(r"第\d+回[^,]*,(.+?,)?(.+?\d+年.+?\d+日)", line)
            if m:
                draw_date = _normalize_date(m.group(2) or "")
            else:
                m2 = re.search(r"(\d{4}年\d+月\d+日)", line)
                if m2:
                    draw_date = _normalize_date(m2.group(1))

        # 本数字 / ボーナス数字
        m = re.search(r"本数字,(.+)", line)
        if m:
            parts = m.group(1).split(",")
            bonus_idx = next(
                (i for i, p in enumerate(parts) if "ボーナス" in p), None
            )
            if bonus_idx is not None:
                num_parts   = parts[:bonus_idx]
                bonus_parts = parts[bonus_idx + 1:]
            else:
                num_parts   = parts
                bonus_parts = []

            numbers = [int(p) for p in num_parts if re.fullmatch(r"\d+", p.strip())]
            if bonus_parts:
                b = bonus_parts[0].strip()
                if re.fullmatch(r"\d+", b):
                    bonus = b

    if not numbers or not draw_date:
        return None

    _, num_count, _ = GAME_CONFIG[game_type]
    if len(numbers) < num_count:
        return None

    return {
        "game_type":    game_type,
        "draw_no":      draw_no,
        "draw_date":    draw_date,
        "numbers":      sorted(numbers[:num_count]),
        "bonus_number": bonus,
    }


def find_latest_draw(session, game_type: str) -> int:
    url_tpl, _, _ = GAME_CONFIG[game_type]
    hi = SEARCH_HI.get(game_type, 1000)

    # hi が有効な場合、100刻みで上方探索して404になる境界を見つける
    while session.get(BASE + url_tpl.format(draw_no=hi), headers=HEADERS, timeout=10).status_code == 200:
        hi += 100

    # [lo, hi] で最大の有効回号を二分探索
    lo = max(1, hi - 200)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        r = session.get(BASE + url_tpl.format(draw_no=mid), headers=HEADERS, timeout=10)
        if r.status_code == 200:
            lo = mid
        else:
            hi = mid - 1

    return lo


def scrape_loto(game_types: list[str] | None = None, count: int = 15, save_db: bool = True) -> list[dict]:
    """指定ゲームの最新 count 件を取得する。

    Args:
        game_types: ["loto6", "loto7", "miniloto"] のサブセット（None で全ゲーム）
        count:      各ゲームの取得回数
    """
    from curl_cffi import requests as cffi_requests

    if game_types is None:
        game_types = list(GAME_CONFIG.keys())

    session = cffi_requests.Session(impersonate="chrome131")
    all_results: list[dict] = []

    for game_type in game_types:
        url_tpl, _, _ = GAME_CONFIG[game_type]
        print(f"[{game_type}] 最新回号を検索中...")
        latest = find_latest_draw(session, game_type)
        print(f"[{game_type}] 最新回号: 第{latest}回")

        fetched = 0
        for draw_no in range(latest, latest - count, -1):
            if draw_no <= 0:
                break
            url = BASE + url_tpl.format(draw_no=draw_no)
            try:
                r = session.get(url, headers=HEADERS, timeout=10)
                if r.status_code != 200:
                    continue
                content = r.content.decode("shift_jis", errors="replace")
                row = _parse_loto_csv(game_type, draw_no, content)
                if row:
                    all_results.append(row)
                    fetched += 1
            except Exception as e:
                print(f"  [WARN] {game_type} 第{draw_no}回: {e}")
            time.sleep(0.3)

        print(f"[{game_type}] 取得: {fetched}件")

    if save_db and all_results:
        conn = init_db()
        for r in all_results:
            upsert_result(conn, r)
        conn.close()
        print(f"[DB] {len(all_results)}件を保存")

    return all_results


if __name__ == "__main__":
    results = scrape_loto(count=10, save_db=True)
    by_type: dict = {}
    for r in results:
        by_type.setdefault(r["game_type"], []).append(r)
    for gt, rows in by_type.items():
        print(f"\n[{gt}] {len(rows)}件")
        for r in rows[:10]:
            print(f"  {r['draw_no']:>5}  {r['draw_date']}  {r['numbers']}  bonus={r['bonus_number']}")
