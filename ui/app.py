"""ui/app.py — Streamlit 分析ダッシュボード (Phase 1-C)"""

import json
import math
import sqlite3
from collections import Counter
from itertools import combinations, product as iproduct
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ── 定数 ──────────────────────────────────────────────────────────────────────

DB_PATH = Path(__file__).parent.parent / "shared" / "db" / "lottery.db"

GAME_META: dict[str, dict] = {
    "numbers3": {"kind": "numbers", "digits": 3, "positions": ["百の位", "十の位", "一の位"]},
    "numbers4": {"kind": "numbers", "digits": 4, "positions": ["千の位", "百の位", "十の位", "一の位"]},
    "loto6":    {"kind": "loto",    "pick": 6,  "max": 43},
    "loto7":    {"kind": "loto",    "pick": 7,  "max": 37},
    "miniloto": {"kind": "loto",    "pick": 5,  "max": 31},
}

DISPLAY_NAMES: dict[str, str] = {
    "numbers3": "ナンバーズ3",
    "numbers4": "ナンバーズ4",
    "loto6":    "ロト6",
    "loto7":    "ロト7",
    "miniloto": "ミニロト",
}

st.set_page_config(page_title="Lottery Analyzer", layout="wide", page_icon="🎱")


# ── データ取得 ─────────────────────────────────────────────────────────────────

@st.cache_data
def load_summary() -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        """SELECT game_type,
                  COUNT(*)       AS 件数,
                  MAX(draw_no)   AS 最新回号,
                  MAX(draw_date) AS 最終更新日
           FROM draw_results
           GROUP BY game_type
           ORDER BY game_type""",
        conn,
    )
    conn.close()
    return df


@st.cache_data
def load_draws(game_type: str) -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        "SELECT draw_no, draw_date, numbers, bonus_number "
        "FROM draw_results WHERE game_type=? ORDER BY draw_no DESC",
        conn, params=(game_type,),
    )
    conn.close()
    df["numbers"] = df["numbers"].apply(json.loads)
    df["draw_date"] = pd.to_datetime(df["draw_date"])
    return df


def apply_period(df: pd.DataFrame, period: str) -> pd.DataFrame:
    if period == "直近100回":
        return df.head(100).reset_index(drop=True)
    if period == "直近500回":
        return df.head(500).reset_index(drop=True)
    return df.reset_index(drop=True)


# ── Page 1: Overview ──────────────────────────────────────────────────────────

def page_overview(df: pd.DataFrame, game_type: str) -> None:
    summary = load_summary()
    row = summary[summary["game_type"] == game_type].iloc[0]

    c1, c2, c3 = st.columns(3)
    c1.metric("表示件数", f"{len(df):,} 件")
    c2.metric("最新回号", f"第 {int(row['最新回号'])} 回")
    c3.metric("最終更新", str(row["最終更新日"]))

    st.subheader("全種目 件数サマリー")
    st.dataframe(summary.set_index("game_type"), use_container_width=True)


# ── Page 2: 出現頻度 ──────────────────────────────────────────────────────────

def page_frequency(df: pd.DataFrame, game_type: str) -> None:
    meta = GAME_META[game_type]
    nums_list = df["numbers"].tolist()

    if meta["kind"] == "numbers":
        positions = meta["positions"]
        n_dig = meta["digits"]

        rows = []
        for pos in range(n_dig):
            freq = Counter(row[pos] for row in nums_list)
            for d in range(10):
                rows.append({"桁": positions[pos], "数字": str(d), "出現回数": freq.get(d, 0)})

        fig = px.bar(
            pd.DataFrame(rows), x="数字", y="出現回数", color="桁", barmode="group",
            title="桁別 出現頻度",
        )
        st.plotly_chart(fig, use_container_width=True)

    else:
        max_num = meta["max"]
        freq: Counter = Counter()
        for nums in nums_list:
            freq.update(nums)

        cdf = pd.DataFrame({
            "数字": list(range(1, max_num + 1)),
            "出現回数": [freq.get(n, 0) for n in range(1, max_num + 1)],
        })
        fig = px.bar(
            cdf, x="数字", y="出現回数",
            color="出現回数", color_continuous_scale="Blues",
            title="数字別 出現回数",
        )
        st.plotly_chart(fig, use_container_width=True)

        # 2D ヒートマップ
        n_cols = 10
        n_rows = math.ceil(max_num / n_cols)
        z = [[0.0] * n_cols for _ in range(n_rows)]
        text = [[""] * n_cols for _ in range(n_rows)]
        for n in range(1, max_num + 1):
            r, c = divmod(n - 1, n_cols)
            z[r][c] = freq.get(n, 0)
            text[r][c] = f"{n}<br>{freq.get(n, 0)}回"

        y_labels = [
            f"{i * 10 + 1}–{min((i + 1) * 10, max_num)}" for i in range(n_rows)
        ]
        fig2 = go.Figure(go.Heatmap(
            z=z, text=text, texttemplate="%{text}",
            colorscale="Blues", showscale=True,
            y=y_labels,
        ))
        fig2.update_layout(
            title="出現頻度ヒートマップ",
            xaxis={"showticklabels": False},
            yaxis={"autorange": "reversed"},
        )
        st.plotly_chart(fig2, use_container_width=True)


# ── Page 3: 直近未出現 (loto 専用) ───────────────────────────────────────────

def page_absent(df: pd.DataFrame, game_type: str) -> None:
    meta = GAME_META[game_type]
    max_num = meta["max"]

    draw_nos = df["draw_no"].tolist()
    nums_sets = [set(nums) for nums in df["numbers"].tolist()]

    last_seen: dict[int, int | None] = {n: None for n in range(1, max_num + 1)}
    absent_cnt: dict[int, int] = {n: 0 for n in range(1, max_num + 1)}

    for draw_no, num_set in zip(draw_nos, nums_sets):
        for n in range(1, max_num + 1):
            if last_seen[n] is None:
                if n in num_set:
                    last_seen[n] = int(draw_no)
                else:
                    absent_cnt[n] += 1

    adf = pd.DataFrame([
        {"数字": n, "最終出現回号": last_seen[n] or "範囲外", "未出現回数": absent_cnt[n]}
        for n in range(1, max_num + 1)
    ]).sort_values("未出現回数", ascending=False)

    fig = px.bar(
        adf, x="数字", y="未出現回数",
        color="未出現回数", color_continuous_scale="Oranges",
        title="直近未出現回数（表示期間内）",
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption("⚠️ 未出現回数の多さは次回の出現を保証するものではありません。傾向の参考としてご利用ください。")
    st.dataframe(adf.reset_index(drop=True), use_container_width=True)


# ── Page 4: 合計値分布 (numbers 専用) ────────────────────────────────────────

def page_sum_dist(df: pd.DataFrame, game_type: str) -> None:
    sums = df["numbers"].apply(sum)
    median_val = float(sums.median())
    mean_val = float(sums.mean())

    fig = px.histogram(
        sums, x=sums, nbins=25,
        title=f"{game_type} 合計値分布",
        labels={"x": "合計値"},
        color_discrete_sequence=["steelblue"],
    )
    fig.add_vline(x=median_val, line_dash="dash", line_color="red",
                  annotation_text=f"中央値 {median_val:.1f}", annotation_position="top right")
    fig.add_vline(x=mean_val, line_dash="dot", line_color="green",
                  annotation_text=f"平均 {mean_val:.1f}", annotation_position="top left")
    st.plotly_chart(fig, use_container_width=True)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("平均", f"{mean_val:.2f}")
    c2.metric("中央値", f"{median_val:.1f}")
    c3.metric("最小", int(sums.min()))
    c4.metric("最大", int(sums.max()))


# ── Page 5: ダブル・トリプル率 (numbers 専用) ─────────────────────────────────

def page_double_triple(df: pd.DataFrame, game_type: str) -> None:
    pattern_counts: Counter = Counter()
    for nums in df["numbers"]:
        c = Counter(nums)
        mx = max(c.values())
        doubles = list(c.values()).count(2)
        if mx == 1:
            label = "全桁異なる"
        elif mx == 2:
            label = "ダブル×2" if doubles >= 2 else "ダブル"
        elif mx == 3:
            label = "トリプル"
        else:
            label = "全同じ"
        pattern_counts[label] += 1

    total = len(df)
    labels = list(pattern_counts.keys())
    values = list(pattern_counts.values())

    fig = go.Figure(go.Pie(labels=labels, values=values, hole=0.35,
                            textinfo="label+percent"))
    fig.update_layout(title=f"{game_type} 出現パターン分布")
    st.plotly_chart(fig, use_container_width=True)

    cols = st.columns(len(labels))
    for col, (lbl, cnt) in zip(cols, pattern_counts.items()):
        col.metric(lbl, f"{cnt} ({cnt / total * 100:.1f}%)")


# ── Page 6: 奇偶・連番分析 (loto 専用) ──────────────────────────────────────

def page_odd_even(df: pd.DataFrame, game_type: str) -> None:
    meta = GAME_META[game_type]
    pick = meta["pick"]

    odd_cnts: list[int] = []
    consec_cnts: list[int] = []

    for nums in df["numbers"]:
        odd_cnts.append(sum(1 for n in nums if n % 2 == 1))
        sn = sorted(nums)
        consec_cnts.append(
            sum(1 for i in range(len(sn) - 1) if sn[i + 1] - sn[i] == 1)
        )

    col1, col2 = st.columns(2)

    with col1:
        odf = (
            pd.Series(odd_cnts, name="奇数個数")
            .value_counts().sort_index().rename_axis("奇数個数").reset_index(name="回数")
        )
        avg_odd = sum(odd_cnts) / len(odd_cnts)
        fig = px.bar(odf, x="奇数個数", y="回数",
                     title=f"奇数個数の分布（全{pick}個中）",
                     color="回数", color_continuous_scale="Purples")
        fig.add_vline(x=avg_odd, line_dash="dash",
                      annotation_text=f"平均 {avg_odd:.2f}")
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        pdf = (
            pd.Series(consec_cnts, name="連番ペア数")
            .value_counts().sort_index().rename_axis("連番ペア数").reset_index(name="回数")
        )
        avg_consec = sum(consec_cnts) / len(consec_cnts)
        fig2 = px.bar(pdf, x="連番ペア数", y="回数",
                      title="連番ペア出現分布",
                      color="回数", color_continuous_scale="Greens")
        st.plotly_chart(fig2, use_container_width=True)

    c1, c2 = st.columns(2)
    c1.metric(f"平均奇数個数 (/{pick}個)", f"{avg_odd:.2f}")
    c2.metric("平均連番ペア数", f"{avg_consec:.2f}")


# ── Page 7: 今日の候補 ────────────────────────────────────────────────────────

def _score_numbers(df: pd.DataFrame, game_type: str) -> list[dict]:
    meta = GAME_META[game_type]
    n_dig = meta["digits"]
    total = len(df)
    nums_list = df["numbers"].tolist()

    pos_scores: list[dict[int, float]] = []
    for pos in range(n_dig):
        freq = Counter(row[pos] for row in nums_list)
        last_seen: dict[int, int] = {}
        for i, row in enumerate(nums_list):
            d = row[pos]
            if d not in last_seen:
                last_seen[d] = i

        scores: dict[int, float] = {}
        for d in range(10):
            freq_s = 1 - freq.get(d, 0) / total if total > 0 else 0.0
            absent_s = min(last_seen.get(d, total) / 20.0, 1.0)
            scores[d] = freq_s * 0.5 + absent_s * 0.5
        pos_scores.append(scores)

    median_sum = n_dig * 4.5
    max_dev = n_dig * 4.5

    candidates = []
    for combo in iproduct(range(10), repeat=n_dig):
        base = sum(pos_scores[p][d] for p, d in enumerate(combo))
        s = sum(combo)
        sum_s = 1.0 - abs(s - median_sum) / max_dev
        score = base * 0.7 + sum_s * 0.3
        candidates.append(("".join(str(d) for d in combo), round(score, 4), s))

    candidates.sort(key=lambda x: -x[1])
    return [{"候補": c, "スコア": s, "合計値": sm} for c, s, sm in candidates[:5]]


def _score_loto(df: pd.DataFrame, game_type: str) -> list[dict]:
    meta = GAME_META[game_type]
    max_num = meta["max"]
    pick = meta["pick"]
    total = len(df)
    nums_list = df["numbers"].tolist()

    freq: Counter = Counter()
    last_seen: dict[int, int] = {}
    for i, nums in enumerate(nums_list):
        for n in nums:
            freq[n] += 1
            if n not in last_seen:
                last_seen[n] = i

    expected = total * pick / max_num if max_num > 0 else 1.0
    num_scores: dict[int, float] = {}
    for n in range(1, max_num + 1):
        freq_s = max(0.0, 1.0 - freq.get(n, 0) / expected)
        absent_s = min(last_seen.get(n, total) / 20.0, 1.0)
        num_scores[n] = freq_s * 0.5 + absent_s * 0.5

    top_pool = sorted(num_scores, key=lambda n: -num_scores[n])[:14]

    candidates = []
    for combo in combinations(top_pool, pick):
        base = sum(num_scores[n] for n in combo)
        odd = sum(1 for x in combo if x % 2 == 1)
        balance = min(odd, pick - odd) / (pick / 2.0) if pick > 1 else 1.0
        score = base * 0.7 + balance * 0.3
        candidates.append((list(combo), round(score, 4), odd, pick - odd))

    candidates.sort(key=lambda x: -x[1])
    return [
        {"候補": str(c), "スコア": s, "奇数": o, "偶数": e}
        for c, s, o, e in candidates[:5]
    ]


def page_today(df: pd.DataFrame, game_type: str) -> None:
    meta = GAME_META[game_type]
    score_hint = (
        "合計値（中央値近傍を高評価）" if meta["kind"] == "numbers" else "奇偶バランス"
    )
    st.caption(f"スコア要素: 出現頻度（逆張り）・未出現期間・{score_hint}")
    st.caption("⚠️ ルールベースの参考スコアです。当選を保証するものではありません。")

    with st.spinner("スコア計算中..."):
        results = (
            _score_numbers(df, game_type)
            if meta["kind"] == "numbers"
            else _score_loto(df, game_type)
        )

    st.dataframe(pd.DataFrame(results), use_container_width=True)


# ── Page 8: AI 考察（空枠） ───────────────────────────────────────────────────

def analyze_with_llm(game_type: str, stats: dict) -> str:  # noqa: ARG001
    return "Coming Soon - Anthropic API 連携予定"


def page_ai() -> None:
    st.info("🤖 Coming Soon — Anthropic API 連携予定")
    st.markdown(
        "このページでは過去データの統計を **Claude API** に送信し、"
        "自然言語による考察・パターン解説を生成します。"
    )


# ── メインレイアウト ───────────────────────────────────────────────────────────

def main() -> None:
    st.title("🎱 Lottery Analyzer")

    with st.sidebar:
        st.header("設定")
        game_type = st.selectbox(
            "種目",
            ["numbers3", "numbers4", "loto6", "loto7", "miniloto"],
            format_func=lambda x: DISPLAY_NAMES.get(x, x),
        )
        period = st.selectbox("期間", ["全期間", "直近100回", "直近500回"])

    meta = GAME_META[game_type]
    df_all = load_draws(game_type)
    df = apply_period(df_all, period)

    if df.empty:
        st.warning("データが取得できませんでした。")
        return

    if meta["kind"] == "numbers":
        tabs = st.tabs(["Overview", "出現頻度", "合計値分布", "ダブル・トリプル率", "今日の候補", "AI考察"])
        t_ov, t_fr, t_su, t_dt, t_td, t_ai = tabs
        with t_ov:  page_overview(df, game_type)
        with t_fr:  page_frequency(df, game_type)
        with t_su:  page_sum_dist(df, game_type)
        with t_dt:  page_double_triple(df, game_type)
        with t_td:  page_today(df, game_type)
        with t_ai:  page_ai()
    else:
        tabs = st.tabs(["Overview", "出現頻度", "直近未出現", "奇偶・連番分析", "今日の候補", "AI考察"])
        t_ov, t_fr, t_ab, t_oe, t_td, t_ai = tabs
        with t_ov:  page_overview(df, game_type)
        with t_fr:  page_frequency(df, game_type)
        with t_ab:  page_absent(df, game_type)
        with t_oe:  page_odd_even(df, game_type)
        with t_td:  page_today(df, game_type)
        with t_ai:  page_ai()


if __name__ == "__main__":
    main()
