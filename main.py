"""main.py — Phase 1-A: 宝くじ過去データ取得エントリポイント。"""

import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))

from scraper.numbers_scraper import scrape_numbers, print_results as print_numbers
from scraper.loto_scraper    import scrape_loto


def main() -> None:
    print("=" * 60)
    print("Phase 1-A: ナンバーズ データ取得")
    print("=" * 60)
    numbers_results = scrape_numbers(count=15, save_db=True)
    print_numbers(numbers_results, limit=15)

    print("\n" + "=" * 60)
    print("Phase 1-A: ロト データ取得")
    print("=" * 60)
    loto_results = scrape_loto(game_types=["loto6"], count=10, save_db=True)

    by_type: dict = {}
    for r in loto_results:
        by_type.setdefault(r["game_type"], []).append(r)
    for gt, rows in by_type.items():
        print(f"\n[{gt}] 取得件数: {len(rows)}件")
        print(f"  {'draw_no':>6}  {'draw_date':>12}  numbers  bonus")
        for r in rows[:10]:
            print(f"  {r['draw_no']:>6}  {r['draw_date']:>12}  {r['numbers']}  {r['bonus_number']}")

    # 成功基準チェック
    n3 = [r for r in numbers_results if r["game_type"] == "numbers3"]
    print(f"\n{'='*60}")
    if len(n3) >= 10:
        print(f"[OK] 成功基準達成: numbers3 {len(n3)}件取得（10件以上）")
    else:
        print(f"[NG] 成功基準未達: numbers3 {len(n3)}件（10件以上必要）")
    print("=" * 60)


if __name__ == "__main__":
    main()
