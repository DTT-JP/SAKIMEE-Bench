#!/usr/bin/env python3
"""SAKIMEE (サキミー) 200: 前方一致・先読み予測ベンチマーク データセット構築スクリプト.

SAKIMEE v0.1 — 200 questions, built ONLY from real public Japanese data:
  * Category A (80): word / compound prefix completion from JMdict
    (EDRDG, CC BY-SA 4.0).  Reading comes directly from JMdict <reb>.
    30 x 2-kana prefix / 30 x 3-kana prefix / 20 x ~50% length prefix.
  * Category B (80): short sentence / phrase prefix completion from JWTD v2.0
    post_text (corrected Japanese Wikipedia sentences; CC BY-SA 3.0).
    40 x clause, 40 x phrase.   Reading via SudachiPy + SudachiDict-core.
  * Category C (40): prefix completion with preceding context from JWTD v2.0.
    context_prev = the preceding clause (surface); prefix_yomi = short prefix.

No AI-generated / hand-written examples are used.  Sampling is deterministic
(seed = SEED).  Any candidate that shares an 8-character n-gram (after
NFKC + whitespace removal + katakana->hiragana normalisation) with:
  - AJIMEE-Bench (`/workspace/sweet-build/bench/evaluation_items.json`), or
  - the existing ZenzLite v3 calibration / imatrix / dev / eval corpora
    (`zenzlite-v3-opt/corpus/**`, `zenzlite-v3-szxs/corpus/**`,
     `zenzlite-v3-daifuku/corpus/**`)
is excluded (leak prevention).

Usage:
  PYTHONPATH=pylibs python3 build_sakimee.py [--out sakimee_200.jsonl]

Inputs (raw/, download instructions in SOURCES.md):
  raw/JMdict_e.gz
  raw/jwtd_v2.0/test.jsonl, raw/jwtd_v2.0/gold.jsonl
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import json
import random
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "pylibs"))
from sudachipy import dictionary, tokenizer  # noqa: E402

SEED = 20261225
NGRAM = 8

HIRA = "\u3041-\u3096"
KATA = "\u30a1-\u30fa\u30fc"
KANJI = "\u4e00-\u9fff\u3005\u3006"
RE_HIRA = re.compile(rf"^[{HIRA}]+$")
RE_JPWORD = re.compile(rf"^[{KANJI}{HIRA}]+$")
RE_JPWORD_KATA = re.compile(rf"^[{KANJI}{HIRA}{KATA}]+$")
RE_KANJI = re.compile(rf"[{KANJI}]")
RE_PUNCT_SPLIT = re.compile(
    r"[、。！？「」『』（）()〈〉《》【】〔〕［］\[\]・…‥：:；;／/\"'“”‘’\s]+"
)

# URLs / provenance
URL_JWTD = "https://nlp.ist.i.kyoto-u.ac.jp/EN/index.php?JWTD"
URL_JWTD_DL = (
    "https://nlp.ist.i.kyoto-u.ac.jp/DLcounter/lime.cgi?"
    "down=https://nlp.ist.i.kyoto-u.ac.jp/nl-resource/JWTD/jwtd_v2.0.tar.gz"
    "&name=JWTDv2.0.tar.gz"
)
URL_JMDICT = "https://www.edrdg.org/pub/Nihongo/JMdict_e.gz"
URL_JMDICT_LIC = "https://www.edrdg.org/edrdg/licence.html"
SUDACHI_VER = "SudachiPy 0.7.0 + SudachiDict-core 20261015 (Apache-2.0)"

LIC_JWTD = "CC-BY-SA-3.0"
LIC_JMDICT = "CC-BY-SA-4.0"


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------
def kata2hira(s: str) -> str:
    return "".join(
        chr(ord(c) - 0x60) if 0x30A1 <= ord(c) <= 0x30F6 else c for c in s
    )


def norm_ngram(s: str) -> str:
    """Normalisation used for leak checking (same space for surface & reading)."""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", "", s)
    return kata2hira(s)


class Exclusion:
    """8-gram (and short-string substring) leak checker."""

    def __init__(self):
        self.grams: set[str] = set()
        self.joined: str = ""
        self.sources: list[str] = []

    def add_text(self, text: str) -> None:
        if not text:
            return
        s = norm_ngram(text)
        if len(s) < NGRAM:
            return
        for i in range(len(s) - NGRAM + 1):
            self.grams.add(s[i : i + NGRAM])

    def finalize(self) -> None:
        self.joined = "\u0000".join(self.grams)  # only used via _index map below

    def overlaps(self, text: str) -> bool:
        s = norm_ngram(text)
        if not s:
            return False
        if len(s) >= NGRAM:
            gram = self.grams
            for i in range(len(s) - NGRAM + 1):
                if s[i : i + NGRAM] in gram:
                    return True
            return False
        # Short string (< 8 chars): check every 8-gram of the short string is
        # vacuous, so require absence as a substring of any known corpus 8-gram.
        # Every corpus 8-gram containing s would have s among its substrings.
        return any(s in g for g in self.grams)


def _strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return html.unescape(raw)


def build_exclusion(ws: Path) -> Exclusion:
    """Collect leak-check n-grams from AJIMEE-Bench and ZenzLite v3 corpora."""
    ex = Exclusion()
    aj_path = ws / "bench" / "evaluation_items.json"
    if aj_path.exists():
        aj = json.loads(aj_path.read_text(encoding="utf-8"))
        for it in aj:
            for k in ("context_text", "input", "expected_output", "original_text"):
                v = it.get(k)
                if isinstance(v, list):
                    for e in v:
                        ex.add_text(e or "")
                else:
                    ex.add_text(v or "")
        ex.sources.append(str(aj_path))

    corpus_dirs = [
        ws / "zenzlite-v3-opt" / "corpus",
        ws / "zenzlite-v3-szxs" / "corpus",
        ws / "zenzlite-v3-daifuku" / "corpus",
    ]
    seen_files: set[Path] = set()
    for cdir in corpus_dirs:
        if not cdir.exists():
            continue
        files: list[Path] = []
        for name in (
            "calib.jsonl",
            "calib2.jsonl",
            "calib3.jsonl",
            "dev.jsonl",
            "ajimee_samples.jsonl",
        ):
            p = cdir / name
            if p.exists():
                files.append(p)
        for name in (
            "wiki_eval2_items.json",
            "wiki_eval_items.json",
            "nonajimee_eval_items.json",
        ):
            p = cdir / name
            if p.exists():
                files.append(p)
        wi = cdir / "wiki" / "wiki_intros.json"
        if wi.exists():
            files.append(wi)
        wt = cdir / "wtest.json"
        if wt.exists():
            files.append(wt)
        for p in sorted(cdir.glob("*.jsonl")):
            if p.name.endswith("_ids.jsonl") or p.name.endswith("_ids_v3.jsonl"):
                continue
            if p not in files:
                files.append(p)
        for hp in sorted(cdir.glob("**/*.html")):
            files.append(hp)

        for p in files:
            rp = p.resolve()
            if rp in seen_files:
                continue
            seen_files.add(rp)
            ex.sources.append(str(p))
            try:
                if p.suffix == ".html":
                    ex.add_text(_strip_html(p.read_text(encoding="utf-8", errors="ignore")))
                    continue
                if p.name.endswith(".jsonl"):
                    with open(p, encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                d = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            if isinstance(d, dict):
                                for k in ("context", "reading", "output", "text"):
                                    v = d.get(k)
                                    if isinstance(v, str):
                                        ex.add_text(v)
                    continue
                d = json.loads(p.read_text(encoding="utf-8"))
                if p.name == "wiki_intros.json" and isinstance(d, dict):
                    for k, v in d.items():
                        ex.add_text(k)
                        ex.add_text(v)
                elif p.name == "wtest.json":
                    pages = d.get("query", {}).get("pages", {})
                    for page in pages.values():
                        ex.add_text(page.get("title", ""))
                        ex.add_text(page.get("extract", ""))
                elif isinstance(d, list):
                    for it in d:
                        if not isinstance(it, dict):
                            continue
                        for k in ("context_text", "input", "expected_output", "original_text"):
                            v = it.get(k)
                            if isinstance(v, list):
                                for e in v:
                                    ex.add_text(e or "")
                            elif isinstance(v, str):
                                ex.add_text(v)
                elif isinstance(d, dict):
                    for v in d.values():
                        if isinstance(v, str):
                            ex.add_text(v)
            except Exception as e:  # noqa: BLE001
                print(f"[warn] exclusion source {p}: {e}", file=sys.stderr)
    ex.finalize()
    return ex


# --------------------------------------------------------------------------
# JMdict -> Category A
# --------------------------------------------------------------------------
BAD_MISC_SUBSTR = [
    "abbreviation", "organization name", "archaic", "rare term", "historical term",
    "colloquial", "onomatopoeic", "yojijukugo", "idiomatic expression", "slang",
    "work of art", "company name", "proverb", "formal or literary", "honorific",
    "obsolete term", "dated term", "product name", "derogatory", "polite",
    "Internet slang", "humble", "vulgar", "jocular", "poetical", "sensitive",
    "familiar language", "service", "children's language", "character",
    "female term", "male term", "family or surname", "place name", "event",
    "euphemistic", "manga slang", "full name", "quotation", "deity", "fiction",
    "legend", "mythology", "given name", "object", "unclassified name",
    "ship name", "document", "creature", "religion", "group",
]
GOOD_POS_PREFIX = (
    "noun (common)", "noun or participle", "adjectival nouns",
    "noun or verb acting", "adverb (fukushi)", "adverb taking",
)


def parse_jmdict(path: Path):
    entries = []
    with gzip.open(path, "rb") as f:
        for _ev, el in ET.iterparse(f, events=("end",)):
            if el.tag != "entry":
                continue
            kebs, rebs, pos, misc = [], [], [], []
            for ke in el.findall("k_ele"):
                keb = ke.findtext("keb")
                pris = [p.text for p in ke.findall("ke_pri")]
                if keb:
                    kebs.append((keb, pris))
            for re_ in el.findall("r_ele"):
                reb = re_.findtext("reb")
                pris = [p.text for p in re_.findall("re_pri")]
                restr = [r.text for r in re_.findall("re_restr")]
                nokanji = re_.find("re_nokanji") is not None
                if reb:
                    rebs.append((reb, pris, restr, nokanji))
            for sense in el.findall("sense"):
                for p in sense.findall("pos"):
                    if p.text and p.text not in pos:
                        pos.append(p.text)
                for m in sense.findall("misc"):
                    if m.text and m.text not in misc:
                        misc.append(m.text)
            entries.append(
                {
                    "seq": el.findtext("ent_seq"),
                    "kebs": kebs,
                    "rebs": rebs,
                    "pos": pos,
                    "misc": misc,
                }
            )
            el.clear()
    return entries


def build_category_a(entries, ex: Exclusion, rng: random.Random):
    def bad_misc(misc):
        return any(any(s in m for s in BAD_MISC_SUBSTR) for m in misc)

    raw_good = []
    for e in entries:
        if not e["kebs"] or not e["rebs"]:
            continue
        if bad_misc(e["misc"]):
            continue
        if not any(p.startswith(GOOD_POS_PREFIX) for p in e["pos"]):
            continue
        pris = set()
        for _, pl in e["kebs"]:
            pris |= set(pl)
        for _, pl, _, _ in e["rebs"]:
            pris |= set(pl)
        # JMdict "common word" priority tags only (drop frequency-band-only nf/gai)
        if not any(p.startswith(("news", "ichi", "spec")) for p in pris):
            continue
        for keb, _kpris in e["kebs"]:
            if not RE_JPWORD.match(keb) or not (2 <= len(keb) <= 8):
                continue
            if not RE_KANJI.search(keb):
                continue
            cand = [
                r for r, _, restr, nokanji in e["rebs"]
                if not nokanji and (not restr or keb in restr)
            ]
            if not cand:
                continue
            for reb in cand:
                if RE_HIRA.match(reb) and 3 <= len(reb) <= 12:
                    raw_good.append(
                        {"reb": reb, "keb": keb, "seq": e["seq"], "pris": sorted(pris)}
                    )
            break  # first kanji form only
    # ambiguity count: number of distinct surfaces sharing the exact reading
    by_reading = defaultdict(set)
    for w in raw_good:
        by_reading[w["reb"]].add(w["keb"])
    amb = {r: len(s) for r, s in by_reading.items()}

    pool = [w for w in raw_good if amb[w["reb"]] <= 8]  # drop extremely ambiguous readings
    # deterministic per-word tie-break (independent of dict iteration details)
    rng.shuffle(pool)

    quotas = [("prefix2", 30), ("prefix3", 30), ("half", 20)]
    used_readings: set[str] = set()
    used_surfaces: set[str] = set()
    items = []

    def slice_len(kind: str, L: int) -> int | None:
        if kind == "prefix2":
            return 2 if L >= 4 else None
        if kind == "prefix3":
            return 3 if L >= 5 else None
        # ~50% prefix: target reading >= 7 kana so the slice is >= 4 kana
        if L >= 7:
            pl = (L + 1) // 2
            if 2 <= pl <= L - 2:
                return pl
        return None

    for kind, quota in quotas:
        n = 0
        for w in pool:
            if n >= quota:
                break
            r, s = w["reb"], w["keb"]
            if r in used_readings or s in used_surfaces:
                continue
            plen = slice_len(kind, len(r))
            if plen is None:
                continue
            prefix = r[:plen]
            if ex.overlaps(s) or ex.overlaps(r):
                continue
            used_readings.add(r)
            used_surfaces.add(s)
            items.append(
                {
                    "category": "A",
                    "subtype": kind,
                    "source": f"JMdict (ent_seq={w['seq']}, keb={s}, reb={r})",
                    "source_url": URL_JMDICT,
                    "prefix_yomi": prefix,
                    "context_prev": "",
                    "target_surface": s,
                    "target_yomi": r,
                    "slice_ratio": round(len(prefix) / len(r), 4),
                    "license": LIC_JMDICT,
                    "reading_source": "JMdict r_ele/reb",
                    "target_tail_surface": s,
                    "target_tail_yomi": r,
                    "homophones_same_reading": amb[r],
                }
            )
            n += 1
        if n < quota:
            raise RuntimeError(f"category A {kind}: only {n}/{quota} candidates")
    return items, used_surfaces


# --------------------------------------------------------------------------
# JWTD -> Categories B / C (with Sudachi readings)
# --------------------------------------------------------------------------
class Token:
    __slots__ = ("surface", "reading", "pos", "dic", "oov")

    def __init__(self, surface, reading, pos, dic, oov):
        self.surface = surface
        self.reading = reading
        self.pos = pos
        self.dic = dic
        self.oov = oov


def make_tokenizer():
    return dictionary.Dictionary(dict="core").tokenizer()


def tokenize(tok, text: str):
    out = []
    for m in tok.tokenize(text, tokenizer.Tokenizer.SplitMode.C):
        pos = m.part_of_speech()
        out.append(
            Token(
                m.surface(),
                kata2hira(m.reading_form()),
                pos,
                m.dictionary_form(),
                m.is_oov(),
            )
        )
    return out


# Adjacent noun-ish tokens with no particle between are one compound chunk
# (e.g. 反対|側 -> 反対側, 国歌|法 -> 国歌法, 野球|部員 -> 野球部員).
NOUNISH_POS0 = ("名詞", "接尾辞", "接頭辞", "形状詞", "連体詞", "代名詞")
# A phrase / context target must start at a nominal-ish chunk (not a particle,
# auxiliary, conjunction, or an inflected verb fragment such as した / おける).
CONTENT_START_POS0 = (
    "名詞", "接尾辞", "接頭辞", "形状詞", "連体詞", "代名詞", "副詞",
)


def chunk_tokens(tokens):
    chunks = []
    cur = []
    for t in tokens:
        merge = (
            bool(cur)
            and cur[-1].pos[0] in NOUNISH_POS0
            and t.pos[0] in NOUNISH_POS0
            and not cur[-1].oov
            and not t.oov
        )
        if merge:
            cur.append(t)
        else:
            if cur:
                chunks.append(cur)
            cur = [t]
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks:
        out.append(
            {
                "surface": "".join(t.surface for t in ch),
                "reading": "".join(t.reading for t in ch),
                "tokens": ch,
                "pos0": ch[0].pos[0],
                "pos_last": ch[-1].pos[0],
                "oov": any(t.oov for t in ch),
                "proper": any(t.pos[1] == "固有名詞" for t in ch),
            }
        )
    return out


def chunk_eligible_w(ch) -> bool:
    """A chunk that can be the word a prefix completion ends on."""
    if ch["oov"] or ch["proper"]:
        return False
    s, r = ch["surface"], ch["reading"]
    if not RE_JPWORD_KATA.match(s) or not RE_HIRA.match(r):
        return False
    if s == r:  # pure hiragana: no conversion needed
        return False
    if not (RE_KANJI.search(s) or re.search(rf"[{KATA}]", s)):
        return False
    last = ch["tokens"][-1]
    if last.pos[0] in ("名詞", "接尾辞"):
        if last.pos[1] == "固有名詞":
            return False
        if last.dic != last.surface and last.pos[2] != "サ変可能":
            return False
        return 3 <= len(r) <= 10
    if last.pos[0] in ("動詞", "形容詞", "形状詞", "副詞"):
        if last.dic != last.surface:  # dictionary form only
            return False
        return 3 <= len(r) <= 10
    return False


def chunks_ok_for_target(chs) -> bool:
    for ch in chs:
        if ch["oov"] or ch["proper"]:
            return False
        if not RE_JPWORD_KATA.match(ch["surface"]):
            return False
        if not RE_HIRA.match(ch["reading"]):
            return False
    return True


def split_clauses(text: str):
    return [c for c in (p.strip() for p in RE_PUNCT_SPLIT.split(text)) if c]


def feasible_cuts(target_len: int, w_len: int, ratio_lo: float, ratio_hi: float):
    """k = kana typed of the final word W.  Returns list of (k, ratio)."""
    out = []
    for k in range(2, w_len):
        prefix_len = target_len - (w_len - k)
        if prefix_len < 2:
            continue
        ratio = prefix_len / target_len
        if ratio_lo <= ratio <= ratio_hi:
            out.append((k, ratio))
    return out


def load_jwtd(rows_dir: Path):
    rows = []
    for fname in ("test.jsonl", "gold.jsonl"):
        p = rows_dir / fname
        with open(p, encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                rows.append(
                    {
                        "file": fname,
                        "line": lineno,
                        "page": d.get("page", ""),
                        "post_rev": d.get("post_rev", ""),
                        "text": d.get("post_text", ""),
                    }
                )
    return rows


def build_jwtd_candidates(rows, ex: Exclusion, tok):
    """Chunked clause info for JWTD rows that pass the leak check."""
    info = []
    for ri, r in enumerate(rows):
        text = r["text"]
        if not text:
            continue
        if ex.overlaps(text):
            continue
        clauses = []
        for c in split_clauses(text):
            if not (4 <= len(c) <= 34):
                continue
            if not RE_JPWORD_KATA.match(c):
                continue
            toks = tokenize(tok, c)
            chs = chunk_tokens(toks)
            if not chs or not chunks_ok_for_target(chs):
                continue
            clauses.append(
                {
                    "text": c,
                    "chunks": chs,
                    "surface": "".join(x["surface"] for x in chs),
                    "reading": "".join(x["reading"] for x in chs),
                }
            )
        info.append({"row": r, "idx": ri, "clauses": clauses})
    return info


def build_category_b(rows, ex: Exclusion, tok, rng: random.Random, used_surfaces: set[str]):
    info = build_jwtd_candidates(rows, ex, tok)
    clause_cands = []
    phrase_cands = []
    for rec in info:
        for ci, cl in enumerate(rec["clauses"]):
            chs = cl["chunks"]
            total = len(chs)
            # ---- clause subtype: the whole clause, ending at an eligible word ----
            if (
                total >= 2
                and chs[0]["pos0"] not in ("助詞", "助動詞", "補助記号")
                and chunk_eligible_w(chs[-1])
            ):
                tgt_s, tgt_r = cl["surface"], cl["reading"]
                if 8 <= len(tgt_r) <= 26 and 6 <= len(tgt_s) <= 30:
                    cuts = feasible_cuts(len(tgt_r), len(chs[-1]["reading"]), 0.40, 0.85)
                    if cuts:
                        clause_cands.append((rec, ci, chs, chs[-1], cuts, "clause"))
            # ---- phrase subtype: 2..5 chunks, ending at an eligible word ----
            for i in range(1, total):
                w = chs[i]
                if not chunk_eligible_w(w):
                    continue
                for j in range(max(0, i - 4), i):
                    if chs[j]["pos0"] not in CONTENT_START_POS0:
                        continue
                    if j == 0 and i == total - 1:
                        continue  # whole clause belongs to the clause subtype
                    sub = chs[j : i + 1]
                    if not (2 <= len(sub) <= 5):
                        continue
                    if not chunks_ok_for_target(sub):
                        continue
                    tgt_r = "".join(x["reading"] for x in sub)
                    tgt_s = "".join(x["surface"] for x in sub)
                    if not (6 <= len(tgt_r) <= 16 and 4 <= len(tgt_s) <= 24):
                        continue
                    cuts = feasible_cuts(len(tgt_r), len(w["reading"]), 0.40, 0.85)
                    if cuts:
                        phrase_cands.append((rec, ci, sub, w, cuts, "phrase"))

    rng.shuffle(clause_cands)
    rng.shuffle(phrase_cands)

    used_sources: set[tuple] = set()
    items = []

    def emit(cands, subtype: str, quota: int):
        n = 0
        for rec, ci, sub, w, cuts, _st in cands:
            if n >= quota:
                break
            row = rec["row"]
            src_key = (row["file"], row["line"])
            if src_key in used_sources:
                continue
            tgt_s = "".join(x["surface"] for x in sub)
            tgt_r = "".join(x["reading"] for x in sub)
            if tgt_s in used_surfaces:
                continue
            if ex.overlaps(tgt_s) or ex.overlaps(tgt_r):
                continue
            k, ratio = rng.choice(cuts)
            prefix = tgt_r[: len(tgt_r) - (len(w["reading"]) - k)]
            used_sources.add(src_key)
            used_surfaces.add(tgt_s)
            items.append(
                {
                    "category": "B",
                    "subtype": subtype,
                    "source": (
                        f"JWTD v2.0 {row['file']}:L{row['line']} "
                        f"(page={row['page']}, post_rev={row['post_rev']})"
                    ),
                    "source_url": URL_JWTD,
                    "prefix_yomi": prefix,
                    "context_prev": "",
                    "target_surface": tgt_s,
                    "target_yomi": tgt_r,
                    "slice_ratio": round(len(prefix) / len(tgt_r), 4),
                    "license": LIC_JWTD,
                    "reading_source": SUDACHI_VER,
                    "target_tail_surface": w["surface"],
                    "target_tail_yomi": w["reading"],
                    "prefix_end_word": w["surface"],
                }
            )
            n += 1
        if n < quota:
            raise RuntimeError(f"category B {subtype}: only {n}/{quota} candidates")

    emit(clause_cands, "clause", 40)
    emit(phrase_cands, "phrase", 40)
    return items, used_surfaces


def build_category_c(rows, ex: Exclusion, tok, rng: random.Random, used_surfaces: set[str]):
    info = build_jwtd_candidates(rows, ex, tok)
    cands = []
    for rec in info:
        cls = rec["clauses"]
        if len(cls) < 2:
            continue
        for ci in range(1, len(cls)):
            prev, cur = cls[ci - 1], cls[ci]
            ctx = prev["surface"]
            if not (2 <= len(ctx) <= 30):
                continue
            chs = cur["chunks"]
            if len(chs) < 2:
                continue
            if chs[0]["pos0"] not in CONTENT_START_POS0:
                continue
            if len(ctx) < 4 or not RE_KANJI.search(ctx):
                continue
            chosen = None
            for i in range(1, len(chs)):
                w = chs[i]
                if not chunk_eligible_w(w):
                    continue
                sub = chs[: i + 1]
                if not chunks_ok_for_target(sub):
                    continue
                tgt_r = "".join(x["reading"] for x in sub)
                tgt_s = "".join(x["surface"] for x in sub)
                if not (4 <= len(tgt_r) <= 14 and 3 <= len(tgt_s) <= 22):
                    continue
                cuts = [
                    (k, ratio)
                    for k, ratio in feasible_cuts(len(tgt_r), len(w["reading"]), 0.35, 0.85)
                    if 2 <= len(tgt_r) - (len(w["reading"]) - k) <= 10
                ]
                if cuts:
                    chosen = (sub, w, cuts)
                    break
            if chosen is None:
                continue
            sub, w, cuts = chosen
            cands.append((rec, ci, ctx, sub, w, cuts))
    rng.shuffle(cands)

    used_sources: set[tuple] = set()
    items = []
    n = 0
    for rec, ci, ctx, sub, w, cuts in cands:
        if n >= 40:
            break
        row = rec["row"]
        src_key = (row["file"], row["line"], ci)
        if src_key in used_sources:
            continue
        tgt_s = "".join(x["surface"] for x in sub)
        tgt_r = "".join(x["reading"] for x in sub)
        if tgt_s in used_surfaces:
            continue
        if ex.overlaps(tgt_s) or ex.overlaps(tgt_r):
            continue
        k, ratio = rng.choice(cuts)
        prefix = tgt_r[: len(tgt_r) - (len(w["reading"]) - k)]
        used_sources.add(src_key)
        used_surfaces.add(tgt_s)
        items.append(
            {
                "category": "C",
                "subtype": "context",
                "source": (
                    f"JWTD v2.0 {row['file']}:L{row['line']} clause#{ci} "
                    f"(page={row['page']}, post_rev={row['post_rev']})"
                ),
                "source_url": URL_JWTD,
                "prefix_yomi": prefix,
                "context_prev": ctx,
                "target_surface": tgt_s,
                "target_yomi": tgt_r,
                "slice_ratio": round(len(prefix) / len(tgt_r), 4),
                "license": LIC_JWTD,
                "reading_source": SUDACHI_VER,
                "target_tail_surface": w["surface"],
                "target_tail_yomi": w["reading"],
                "prefix_end_word": w["surface"],
            }
        )
        n += 1
    if n < 40:
        raise RuntimeError(f"category C: only {n}/40 candidates")
    return items


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "sakimee_200.jsonl"))
    ap.add_argument("--manifest", default=str(ROOT / "results" / "build_manifest.json"))
    args = ap.parse_args()

    ws = ROOT.parent  # /workspace/sweet-build
    rng = random.Random(SEED)

    print("[1/5] building exclusion n-gram index ...", flush=True)
    ex = build_exclusion(ws)
    print(f"      exclusion 8-grams: {len(ex.grams):,} from {len(ex.sources)} files")

    print("[2/5] parsing JMdict ...", flush=True)
    entries = parse_jmdict(ROOT / "raw" / "JMdict_e.gz")
    a_items, used_surfaces = build_category_a(entries, ex, rng)
    print(f"      category A: {len(a_items)}")

    print("[3/5] loading JWTD v2.0 test/gold ...", flush=True)
    rows = load_jwtd(ROOT / "raw" / "jwtd_v2.0")
    tok = make_tokenizer()

    print("[4/5] building category B / C ...", flush=True)
    b_items, used_surfaces = build_category_b(rows, ex, tok, rng, used_surfaces)
    # already includes A surfaces through shared set
    c_items = build_category_c(rows, ex, tok, rng, used_surfaces)
    print(f"      category B: {len(b_items)}, category C: {len(c_items)}")

    all_items = a_items + b_items + c_items
    if len(all_items) != 200:
        raise RuntimeError(f"expected 200 items, got {len(all_items)}")
    for i, it in enumerate(all_items, 1):
        it["id"] = f"SAKIMEE-{i:03d}"

    # canonical field order
    order = [
        "id", "category", "subtype", "source", "source_url",
        "prefix_yomi", "context_prev", "target_surface", "target_yomi",
        "slice_ratio", "license", "reading_source",
        "target_tail_surface", "target_tail_yomi", "prefix_end_word",
        "homophones_same_reading",
    ]
    out_path = Path(args.out)
    with open(out_path, "w", encoding="utf-8") as f:
        for it in all_items:
            row = {k: it[k] for k in order if k in it}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    manifest = {
        "name": "SAKIMEE",
        "version": "v0.1",
        "seed": SEED,
        "ngram": NGRAM,
        "total": len(all_items),
        "counts": {
            "A": len(a_items), "B": len(b_items), "C": len(c_items),
            "A_prefix2": sum(1 for x in a_items if x["subtype"] == "prefix2"),
            "A_prefix3": sum(1 for x in a_items if x["subtype"] == "prefix3"),
            "A_half": sum(1 for x in a_items if x["subtype"] == "half"),
            "B_clause": sum(1 for x in b_items if x["subtype"] == "clause"),
            "B_phrase": sum(1 for x in b_items if x["subtype"] == "phrase"),
        },
        "inputs": {
            "JMdict_e.gz": {
                "path": str(ROOT / "raw" / "JMdict_e.gz"),
                "sha256": sha256_of(ROOT / "raw" / "JMdict_e.gz"),
            },
            "jwtd_v2.0/test.jsonl": {
                "path": str(ROOT / "raw" / "jwtd_v2.0" / "test.jsonl"),
                "sha256": sha256_of(ROOT / "raw" / "jwtd_v2.0" / "test.jsonl"),
            },
            "jwtd_v2.0/gold.jsonl": {
                "path": str(ROOT / "raw" / "jwtd_v2.0" / "gold.jsonl"),
                "sha256": sha256_of(ROOT / "raw" / "jwtd_v2.0" / "gold.jsonl"),
            },
        },
        "exclusion_corpus_files": sorted(ex.sources),
        "exclusion_ngram_count": len(ex.grams),
        "output": {"path": str(out_path), "sha256": sha256_of(out_path)},
    }
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"[5/5] wrote {out_path} ({len(all_items)} items)")
    print(json.dumps(manifest["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
