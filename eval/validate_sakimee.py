#!/usr/bin/env python3
"""Validate SAKIMEE v0.1 invariants and leak-freeness.

Usage: python3 eval/validate_sakimee.py
Writes results/validate_sakimee.json and exits non-zero on failure.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HIRA = "\u3041-\u3096"
RE_HIRA = re.compile(rf"^[{HIRA}]+$")
REQUIRED = ["id", "category", "source", "prefix_yomi", "target_surface",
            "target_yomi", "slice_ratio", "license"]

NGRAM = 8


def kata2hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if 0x30A1 <= ord(c) <= 0x30F6 else c for c in s)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", "", s)
    return kata2hira(s)


def load_exclusion_grams():
    """Rebuild the leak-check n-grams (same sources as build_sakimee.py)."""
    import build_sakimee as B
    ws = ROOT.parent
    ex = B.build_exclusion(ws)
    return ex


def main():
    p = ROOT / "sakimee_200.jsonl"
    lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    items = [json.loads(l) for l in lines]
    errors = []

    if len(items) != 200:
        errors.append(f"expected 200 lines, got {len(items)}")

    cats = Counter(x["category"] for x in items)
    if cats != Counter({"A": 80, "B": 80, "C": 40}):
        errors.append(f"category counts {dict(cats)}")
    if len({x["id"] for x in items}) != len(items):
        errors.append("duplicate ids")
    if [x["id"] for x in items] != [f"SAKIMEE-{i:03d}" for i in range(1, 201)]:
        errors.append("ids not sequential SAKIMEE-001..200")

    for it in items:
        for k in REQUIRED:
            if k not in it:
                errors.append(f"{it.get('id')}: missing field {k}")
        py, ty = it["prefix_yomi"], it["target_yomi"]
        if not RE_HIRA.match(ty):
            errors.append(f"{it['id']}: target_yomi not hiragana: {ty}")
        if not RE_HIRA.match(py):
            errors.append(f"{it['id']}: prefix_yomi not hiragana: {py}")
        if ty.startswith(py) is False or len(ty) <= len(py):
            errors.append(f"{it['id']}: prefix is not a proper prefix: {py} / {ty}")
        if abs(it["slice_ratio"] - len(py) / len(ty)) > 1e-3:
            errors.append(f"{it['id']}: slice_ratio mismatch {it['slice_ratio']} vs {len(py)/len(ty):.4f}")
        if it["category"] == "C":
            if not it.get("context_prev"):
                errors.append(f"{it['id']}: C without context_prev")
        else:
            if it.get("context_prev"):
                errors.append(f"{it['id']}: non-C has context_prev")
        if not it["license"].startswith("CC-BY-SA"):
            errors.append(f"{it['id']}: unexpected license {it['license']}")

    subs = Counter((x["category"], x["subtype"]) for x in items)
    expect_sub = {
        ("A", "prefix2"): 30, ("A", "prefix3"): 30, ("A", "half"): 20,
        ("B", "clause"): 40, ("B", "phrase"): 40, ("C", "context"): 40,
    }
    if dict(subs) != expect_sub:
        errors.append(f"subtype counts {dict(subs)}")

    # duplicate target surfaces across all 200
    ts = [x["target_surface"] for x in items]
    dup = [s for s, c in Counter(ts).items() if c > 1]
    if dup:
        errors.append(f"duplicate target_surface: {dup[:5]}")

    # leak check
    ex = load_exclusion_grams()
    leaks = []
    for it in items:
        for field in ("target_surface", "target_yomi"):
            if ex.overlaps(it[field]):
                leaks.append((it["id"], field, it[field]))
    if leaks:
        errors.append(f"leaks into exclusion corpora: {len(leaks)} {leaks[:5]}")

    # overlap with AJIMEE-Bench alone (8-gram surface+reading)
    aj_path = ROOT.parent / "bench" / "evaluation_items.json"
    aj = json.loads(aj_path.read_text(encoding="utf-8"))
    aj_grams = set()
    for a in aj:
        for k in ("context_text", "input", "original_text"):
            s = norm(a.get(k) or "")
            for i in range(len(s) - NGRAM + 1):
                aj_grams.add(s[i:i + NGRAM])
        for e in a.get("expected_output", []):
            s = norm(e)
            for i in range(len(s) - NGRAM + 1):
                aj_grams.add(s[i:i + NGRAM])
    aj_leaks = 0
    for it in items:
        for field in ("target_surface", "target_yomi"):
            s = norm(it[field])
            if any(s[i:i + NGRAM] in aj_grams for i in range(max(0, len(s) - NGRAM + 1))):
                aj_leaks += 1
    if aj_leaks:
        errors.append(f"AJIMEE 8-gram overlaps: {aj_leaks}")

    # internal 8-gram self-duplication check (report only)
    seen = {}
    self_dup = 0
    for it in items:
        s = norm(it["target_yomi"])
        for i in range(max(0, len(s) - NGRAM + 1)):
            g = s[i:i + NGRAM]
            if g in seen and seen[g] != it["id"]:
                self_dup += 1
            seen.setdefault(g, it["id"])

    out = {
        "ok": not errors,
        "n": len(items),
        "categories": dict(cats),
        "subtypes": {f"{a}-{b}": c for (a, b), c in subs.items()},
        "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
        "exclusion_source_files": len(ex.sources),
        "exclusion_ngrams": len(ex.grams),
        "leak_items": len(leaks),
        "ajimee_ngram_overlaps": aj_leaks,
        "internal_8gram_shared_between_items": self_dup,
        "errors": errors,
    }
    out_path = ROOT / "results" / "validate_sakimee.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
