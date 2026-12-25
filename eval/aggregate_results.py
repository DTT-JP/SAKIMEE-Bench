#!/usr/bin/env python3
"""Aggregate SAKIMEE v0.1 evaluation results into metrics, CSV and chart.

Usage:
  python3 eval/aggregate_results.py

Inputs (results/):
  eval_<dict>.jsonl   per-item candidate lists (from sakimee-eval)
  eval_<dict>.meta.json  load time / RSS metadata
  ../sakimee_200.jsonl   dataset
Outputs (results/):
  sakimee_v3_metrics.json
  sakimee_v3_metrics.csv
  sakimee_v3_per_item.csv
  sakimee_v3_compare.png
"""
from __future__ import annotations

import csv
import json
import statistics
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
DICTS = [
    ("sw02_d7000_k1024r", "d7000_k1024r (14.18 MB / Large)"),
    ("sw02_d5500_k1024r", "d5500_k1024r (4.84 MB / Medium)"),
    ("sw02_d4750_k512", "d4750_k512 (2.17 MB / Light)"),
]

GROUP_DEFS = [
    ("all", None, None),
    ("A", "A", None),
    ("B", "B", None),
    ("C", "C", None),
    ("A_prefix2", "A", "prefix2"),
    ("A_prefix3", "A", "prefix3"),
    ("A_half", "A", "half"),
    ("B_clause", "B", "clause"),
    ("B_phrase", "B", "phrase"),
    ("C_context", "C", "context"),
]

# ---------------- 12-key toggle (multi-tap) reference model ----------------
ROWS_12KEY = {
    "あ": "あいうえお", "か": "かきくけこ", "さ": "さしすせそ", "た": "たちつてと",
    "な": "なにぬねの", "は": "はひふへほ", "ま": "まみむめも", "や": "やゆよ",
    "ら": "らりるれろ", "わ": "わをん",
}
KANA_12KEY: dict[str, int] = {}
for first, row in ROWS_12KEY.items():
    for i, ch in enumerate(row, 1):
        KANA_12KEY[ch] = i
# voiced / semi-voiced / small kana -> base press count + 1 (dakuten/handakuten/small key)
for base, voiced in [
    ("か", "が"), ("き", "ぎ"), ("く", "ぐ"), ("け", "げ"), ("こ", "ご"),
    ("さ", "ざ"), ("し", "じ"), ("す", "ず"), ("せ", "ぜ"), ("そ", "ぞ"),
    ("た", "だ"), ("ち", "ぢ"), ("つ", "づ"), ("て", "で"), ("と", "ど"),
    ("は", "ば"), ("ひ", "び"), ("ふ", "ぶ"), ("へ", "べ"), ("ほ", "ぼ"),
]:
    KANA_12KEY[voiced] = KANA_12KEY[base] + 1
for base, hand in [("は", "ぱ"), ("ひ", "ぴ"), ("ふ", "ぷ"), ("へ", "ぺ"), ("ほ", "ぽ")]:
    KANA_12KEY[hand] = KANA_12KEY[base] + 1
for base, small in [
    ("あ", "ぁ"), ("い", "ぃ"), ("う", "ぅ"), ("え", "ぇ"), ("お", "ぉ"),
    ("つ", "っ"), ("や", "ゃ"), ("ゆ", "ゅ"), ("よ", "ょ"), ("わ", "ゎ"),
]:
    KANA_12KEY[small] = KANA_12KEY[base] + 1
KANA_12KEY["ー"] = 1
KANA_12KEY["ゔ"] = KANA_12KEY["う"] + 1


def presses_12key(yomi: str) -> int:
    total = 0
    for ch in yomi:
        if ch not in KANA_12KEY:
            # unknown kana/punctuation: count as 1 key press
            total += 1
        else:
            total += KANA_12KEY[ch]
    return total


def kata2hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if 0x30A1 <= ord(c) <= 0x30F6 else c for c in s)


PUNCT = str.maketrans("", "", "、。，．,.!?！？「」『』（）()・…‥ 　")


def norm_surface(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.translate(PUNCT)
    return kata2hira(s)


def mrr(ranks: list[int | None], k: int) -> float:
    vals = [(1.0 / r) for r in ranks if r is not None and r <= k]
    return sum(vals) / len(ranks) if ranks else 0.0


def pctile(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    idx = max(0, min(n - 1, int(-(-q * n // 100)) - 1))
    return sorted_vals[idx]


def main():
    dataset = {}
    with open(ROOT / "sakimee_200.jsonl", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            dataset[d["id"]] = d

    all_rows = {}
    metas = {}
    for key, _label in DICTS:
        with open(RESULTS / f"eval_{key}.jsonl", encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip()]
        assert len(rows) == 200, (key, len(rows))
        all_rows[key] = rows
        mp = RESULTS / f"eval_{key}.meta.json"
        metas[key] = json.loads(mp.read_text()) if mp.exists() else {}

    metrics = {"dataset": "SAKIMEE v0.1 (200 items)", "n_candidates": 12,
               "cold_start": True, "dicts": {}}
    long_rows = []
    per_item_rows = []

    for key, label in DICTS:
        rows = all_rows[key]
        dm = {"label": label, "dict_key": key}
        dm.update({k: v for k, v in metas.get(key, {}).items() if k in
                   ("load_ms", "rss_hwm_kb", "mean_primary_ms", "total_primary_ms")})
        conv_cmp = None
        for gname, cat, sub in GROUP_DEFS:
            rs = [r for r in rows if (cat is None or r["category"] == cat)
                  and (sub is None or r["subtype"] == sub)]
            n = len(rs)
            ranks, nranks, pranks, tranks = [], [], [], []
            hits = {k: 0 for k in (1, 3, 5, 10)}
            nhits = {k: 0 for k in (1, 3, 5, 10)}
            phits = {k: 0 for k in (1, 3, 5, 10)}
            thits = {k: 0 for k in (1, 3, 5, 10)}
            ksr = {k: 0.0 for k in (1, 3, 5, 10)}
            ksr_cond = {k: 0.0 for k in (1, 3, 5, 10)}
            ksr12 = {k: 0.0 for k in (1, 3, 5, 10)}
            ksr12_cond = {k: 0.0 for k in (1, 3, 5, 10)}
            lat = []
            n_hit_any = 0
            for r in rs:
                cands = r["primary"]
                tgt = r["target_surface"]
                ntgt = norm_surface(tgt)
                tail = r.get("target_tail_surface") or ""
                ntail = norm_surface(tail) if tail else ""
                rank = next((i + 1 for i, c in enumerate(cands) if c == tgt), None)
                nrank = next((i + 1 for i, c in enumerate(cands)
                              if norm_surface(c) == ntgt), None)
                prank = next((i + 1 for i, c in enumerate(cands)
                              if min(len(norm_surface(c)), len(ntgt)) >= 2 and
                              (norm_surface(c).startswith(ntgt) or ntgt.startswith(norm_surface(c)))), None)
                trank = None
                if ntail:
                    trank = next((i + 1 for i, c in enumerate(cands)
                                  if norm_surface(c).endswith(ntail)), None)
                ranks.append(rank); nranks.append(nrank); pranks.append(prank); tranks.append(trank)
                for k in (1, 3, 5, 10):
                    h = rank is not None and rank <= k
                    hits[k] += int(h)
                    nhits[k] += int(nrank is not None and nrank <= k)
                    phits[k] += int(prank is not None and prank <= k)
                    thits[k] += int(trank is not None and trank <= k)
                L = len(r["target_yomi"]); P = len(r["prefix_yomi"])
                T = presses_12key(r["target_yomi"]); Tp = presses_12key(r["prefix_yomi"])
                save = (L - P) / L if L else 0.0
                save12 = (T - Tp) / T if T else 0.0
                for k in (1, 3, 5, 10):
                    h = rank is not None and rank <= k
                    if h:
                        ksr[k] += save * 100.0
                        ksr12[k] += save12 * 100.0
                if rank is not None:
                    n_hit_any += 1
                    for k in (1, 3, 5, 10):
                        if rank <= k:
                            ksr_cond[k] += save * 100.0
                            ksr12_cond[k] += save12 * 100.0
                lat.append(r["latency_ms"])

                per_item_rows.append({
                    "dict": key, "id": r["id"], "category": r["category"],
                    "subtype": r["subtype"], "prefix_yomi": r["prefix_yomi"],
                    "target_surface": tgt, "target_yomi": r["target_yomi"],
                    "slice_ratio": r["slice_ratio"],
                    "rank": rank or "", "norm_rank": nrank or "", "tail_rank": trank or "",
                    "hit1": int(rank == 1), "hit3": int(rank is not None and rank <= 3),
                    "hit5": int(rank is not None and rank <= 5),
                    "hit10": int(rank is not None and rank <= 10),
                    "latency_ms": round(r["latency_ms"], 4),
                    "top1": cands[0] if cands else "",
                    "top5": " | ".join(cands[:5]),
                })
            lat_sorted = sorted(lat)
            g = {
                "n": n,
                "hit@1": hits[1], "hit@3": hits[3], "hit@5": hits[5], "hit@10": hits[10],
                "hit@1_pct": round(100.0 * hits[1] / n, 2) if n else 0.0,
                "hit@3_pct": round(100.0 * hits[3] / n, 2) if n else 0.0,
                "hit@5_pct": round(100.0 * hits[5] / n, 2) if n else 0.0,
                "hit@10_pct": round(100.0 * hits[10] / n, 2) if n else 0.0,
                "mrr@5": round(mrr(ranks, 5), 4),
                "mrr@10": round(mrr(ranks, 10), 4),
                "norm_hit@1": nhits[1], "norm_hit@5": nhits[5], "norm_hit@10": nhits[10],
                "partial_hit@1": phits[1], "partial_hit@5": phits[5], "partial_hit@10": phits[10],
                "tail_hit@1": thits[1], "tail_hit@5": thits[5], "tail_hit@10": thits[10],
                "ksr@1_pct": round(ksr[1] / n, 2) if n else 0.0,
                "ksr@3_pct": round(ksr[3] / n, 2) if n else 0.0,
                "ksr@5_pct": round(ksr[5] / n, 2) if n else 0.0,
                "ksr@10_pct": round(ksr[10] / n, 2) if n else 0.0,
                "ksr@1_cond_pct": round(ksr_cond[1] / hits[1], 2) if hits[1] else 0.0,
                "ksr@5_cond_pct": round(ksr_cond[5] / hits[5], 2) if hits[5] else 0.0,
                "ksr12@1_pct": round(ksr12[1] / n, 2) if n else 0.0,
                "ksr12@3_pct": round(ksr12[3] / n, 2) if n else 0.0,
                "ksr12@5_pct": round(ksr12[5] / n, 2) if n else 0.0,
                "ksr12@10_pct": round(ksr12[10] / n, 2) if n else 0.0,
                "ksr12@1_cond_pct": round(ksr12_cond[1] / hits[1], 2) if hits[1] else 0.0,
                "ksr12@5_cond_pct": round(ksr12_cond[5] / hits[5], 2) if hits[5] else 0.0,
                "latency_mean_ms": round(statistics.mean(lat), 4) if lat else 0.0,
                "latency_p50_ms": round(statistics.median(lat), 4) if lat else 0.0,
                "latency_p95_ms": round(pctile(lat_sorted, 95), 4) if lat else 0.0,
                "latency_max_ms": round(max(lat), 4) if lat else 0.0,
                "items_with_any_hit": n_hit_any,
            }
            if gname == "C":
                diff = sum(1 for r in rs if r["primary"] != r["noc_context"])
                nh = sum(1 for r in rs if r["target_surface"] in r["noc_context"][:10])
                h1n = sum(1 for r in rs if r["target_surface"] in r["noc_context"][:1])
                g["context_changed_items"] = diff
                g["noc_context_hit@1"] = h1n
                g["noc_context_hit@10"] = nh
            dm[gname] = g
            for mname, val in g.items():
                if isinstance(val, (int, float)):
                    long_rows.append({"dict": key, "group": gname, "metric": mname, "value": val})
            dm.setdefault("latency_by_group", {})[gname] = {
                "mean": g["latency_mean_ms"], "p50": g["latency_p50_ms"],
                "p95": g["latency_p95_ms"], "max": g["latency_max_ms"],
            }
        metrics["dicts"][key] = dm

    (RESULTS / "sakimee_v3_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with open(RESULTS / "sakimee_v3_metrics.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["dict", "group", "metric", "value"])
        w.writeheader()
        w.writerows(long_rows)

    with open(RESULTS / "sakimee_v3_per_item.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(per_item_rows[0].keys()))
        w.writeheader()
        w.writerows(per_item_rows)

    print("wrote metrics json/csv and per-item csv")
    make_chart(metrics)


def make_chart(metrics):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    plt.rcParams["font.family"] = ["Noto Sans CJK KR", "IPAGothic", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    keys = [k for k, _ in DICTS]
    labels = ["d7000_k1024r\n(14.18 MB)", "d5500_k1024r\n(4.84 MB)", "d4750_k512\n(2.17 MB)"]
    colors = ["#2563eb", "#0d9488", "#d97706"]

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.5))
    fig.suptitle("SAKIMEE v0.1 (200問) — sweet-engine 前方一致予測 baseline / v3辞書3種 (cold start, x86_64 host)",
                 fontsize=14, fontweight="bold")

    # (1) Hit@1/3/5/10 overall
    ax = axes[0][0]
    ks = ["hit@1_pct", "hit@3_pct", "hit@5_pct", "hit@10_pct"]
    x = np.arange(len(ks)); wbar = 0.26
    for i, (k, lab, c) in enumerate(zip(keys, labels, colors)):
        vals = [metrics["dicts"][k]["all"][m] for m in ks]
        ax.bar(x + (i - 1) * wbar, vals, wbar, label=lab.replace("\n", " "), color=c)
        for xi, v in zip(x + (i - 1) * wbar, vals):
            ax.text(xi, v + 0.6, f"{v:.1f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels(["Hit@1", "Hit@3", "Hit@5", "Hit@10"])
    ax.set_ylabel("Hit rate (%) / 200問"); ax.set_title("① Hit@1 / 3 / 5 / 10 (全200問)")
    ax.set_ylim(0, max(metrics["dicts"][k]["all"]["hit@10_pct"] for k in keys) * 1.18)
    ax.grid(axis="y", alpha=0.3); ax.legend(fontsize=8, loc="upper left")

    # (2) KSR
    ax = axes[0][1]
    ks = ["ksr@1_pct", "ksr@5_pct", "ksr@10_pct", "ksr12@5_pct"]
    names = ["KSR@1\n(かな)", "KSR@5\n(かな)", "KSR@10\n(かな)", "KSR@5\n(12キー・トグル換算)"]
    x = np.arange(len(ks))
    for i, (k, lab, c) in enumerate(zip(keys, labels, colors)):
        vals = [metrics["dicts"][k]["all"][m] for m in ks]
        ax.bar(x + (i - 1) * wbar, vals, wbar, label=lab.replace("\n", " "), color=c)
        for xi, v in zip(x + (i - 1) * wbar, vals):
            ax.text(xi, v + 0.2, f"{v:.1f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels(names, fontsize=9)
    ax.set_ylabel("打鍵削減率 (%)／全問平均（未ヒットは0）")
    ax.set_title("② KSR (Keystroke Saving Rate, 理論値)")
    ax.set_ylim(0, max(metrics["dicts"][k]["all"][m] for k in keys for m in ks) * 1.22)
    ax.grid(axis="y", alpha=0.3); ax.legend(fontsize=8, loc="upper left")

    # (3) Hit@5 by category
    ax = axes[1][0]
    cats = [("A", "A 単語/複合語\n(80問)"), ("B", "B 文/フレーズ\n(80問)"),
            ("C", "C 文脈あり\n(40問)"), ("all", "全体\n(200問)")]
    x = np.arange(len(cats))
    for i, (k, lab, c) in enumerate(zip(keys, labels, colors)):
        vals = [metrics["dicts"][k][g]["hit@5_pct"] for g, _ in cats]
        ax.bar(x + (i - 1) * wbar, vals, wbar, label=lab.replace("\n", " "), color=c)
        for xi, v in zip(x + (i - 1) * wbar, vals):
            ax.text(xi, v + 0.6, f"{v:.1f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x); ax.set_xticklabels([n for _, n in cats], fontsize=9)
    ax.set_ylabel("Hit@5 (%)"); ax.set_title("③ カテゴリ別 Hit@5")
    ax.set_ylim(0, max(metrics["dicts"][k][g]["hit@5_pct"] for k in keys for g, _ in cats) * 1.18)
    ax.grid(axis="y", alpha=0.3); ax.legend(fontsize=8, loc="upper left")

    # (4) latency
    ax = axes[1][1]
    ms = ["latency_mean_ms", "latency_p50_ms", "latency_p95_ms"]
    x = np.arange(len(ms))
    for i, (k, lab, c) in enumerate(zip(keys, labels, colors)):
        vals = [metrics["dicts"][k]["all"][m] for m in ms]
        bars = ax.bar(x + (i - 1) * wbar, vals, wbar, label=lab.replace("\n", " "), color=c)
        for xi, v in zip(x + (i - 1) * wbar, vals):
            ax.text(xi, v * 1.15 + 1e-4, f"{v:.3f}", ha="center", va="bottom", fontsize=8)
    ax.set_yscale("log")
    ax.set_ylim(min(metrics["dicts"][k]["all"][m] for k in keys for m in ms) * 0.6,
                max(metrics["dicts"][k]["all"][m] for k in keys for m in ms) * 1.9)
    ax.set_xticks(x); ax.set_xticklabels(["mean", "p50", "p95"])
    ax.set_ylabel("レイテンシ (ms, log scale)")
    ax.set_title("④ レイテンシ（1問1回の primary 呼び出し, x86_64 host）")
    ax.grid(axis="y", alpha=0.3, which="both"); ax.legend(fontsize=8, loc="upper left")

    fig.tight_layout(rect=[0, 0, 1, 0.96])
    out = RESULTS / "sakimee_v3_compare.png"
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main()
