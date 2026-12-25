//! sakimee-eval: SAKIMEE (サキミー) 200 cold-start baseline measurement for
//! sweet-engine prefix prediction (predict / predict_sentence /
//! predict_with_conversion).
//!
//! Usage:
//!   sakimee-eval <dict> <sakimee_200.jsonl> <out.jsonl> [dict_label]
//!
//! Conditions (cold start = personal learning OFF, no user dict, no external dict):
//!   * Converter::new(Dictionary::open(dict)); converter.configure(false, false)
//!     (neural rerank OFF, learning OFF)
//!   * n = 12, min_tail_chars = 2 (same as the AQUOS fork's feat(predict)
//!     wiring: Session::suggestion_limit = 12, min_suggest_chars = 2)
//!   * category A: primary = Converter::predict(prefix, 12)
//!                 alt     = Converter::predict_sentence(prefix, 12)
//!   * category B: primary = Converter::predict_sentence(prefix, 12)
//!                 alt     = Converter::predict(prefix, 12)
//!   * category C: primary = context-aware app path:
//!                   best = Converter::convert_best(prefix, &[], context_prev).next()
//!                   Converter::predict_with_conversion(prefix, 12, best, 2)
//!                 noc_context = Converter::predict_sentence(prefix, 12)
//!                 alt = predict(prefix, 12)
//!
//! Latency: one warm-up pass, then one call per item (the completion cache
//! for a prefix is not yet populated on that item's first call).

use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};
use std::time::Instant;

use serde::{Deserialize, Serialize};
use sweet_engine::{Converter, Dictionary};

const N: usize = 12;
const MIN_TAIL_CHARS: usize = 2;

#[derive(Deserialize)]
struct Item {
    id: String,
    category: String,
    subtype: String,
    source: String,
    prefix_yomi: String,
    #[serde(default)]
    context_prev: String,
    target_surface: String,
    target_yomi: String,
    slice_ratio: f64,
    #[serde(default)]
    target_tail_surface: String,
    #[serde(default)]
    target_tail_yomi: String,
}

#[derive(Serialize)]
struct Row {
    dict: String,
    id: String,
    category: String,
    subtype: String,
    source: String,
    prefix_yomi: String,
    context_prev: String,
    target_surface: String,
    target_yomi: String,
    slice_ratio: f64,
    target_tail_surface: String,
    target_tail_yomi: String,
    primary: Vec<String>,
    alt: Vec<String>,
    noc_context: Vec<String>,
    latency_ms: f64,
    alt_latency_ms: f64,
}

fn rss_hwm_kb() -> Option<u64> {
    let s = std::fs::read_to_string("/proc/self/status").ok()?;
    for line in s.lines() {
        if let Some(rest) = line.strip_prefix("VmHWM:") {
            return rest.split_whitespace().next().and_then(|v| v.parse().ok());
        }
    }
    None
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 4 {
        eprintln!("usage: sakimee-eval <dict> <sakimee_200.jsonl> <out.jsonl> [label]");
        std::process::exit(2);
    }
    let dict_path = &args[1];
    let data_path = &args[2];
    let out_path = &args[3];
    let label = args
        .get(4)
        .cloned()
        .unwrap_or_else(|| dict_path.rsplit('/').next().unwrap_or(dict_path).to_string());

    let t_load = Instant::now();
    let dict = Dictionary::open(dict_path).expect("open dictionary");
    let conv = Converter::new(dict);
    conv.configure(false, false); // cold start: neural rerank OFF, learning OFF
    let load_ms = t_load.elapsed().as_secs_f64() * 1000.0;

    // read items
    let f = File::open(data_path).expect("open data");
    let items: Vec<Item> = BufReader::new(f)
        .lines()
        .map(|l| l.expect("read line"))
        .filter(|l| !l.trim().is_empty())
        .map(|l| serde_json::from_str(&l).expect("parse item"))
        .collect();
    assert_eq!(items.len(), 200, "SAKIMEE must have exactly 200 items");

    // warm-up (does not touch the cache keys of the items below: unusual kana)
    for p in ["ぬ", "ぬぼ", "ゔぉ", "ゔぉらーる", "てすとようれい"] {
        let _ = conv.predict(p, N);
        let _ = conv.predict_sentence(p, N);
        let _ = conv.convert_best(p, &[], "ぬ");
    }

    let out = File::create(out_path).expect("create out");
    let mut w = BufWriter::new(out);
    let mut total_ms = 0.0f64;
    let mut by_cat: std::collections::BTreeMap<String, f64> = Default::default();

    for it in &items {
        let (primary, alt, noc, latency_ms, alt_ms) = match it.category.as_str() {
            "A" => {
                let t = Instant::now();
                let p = conv.predict(&it.prefix_yomi, N);
                let ms = t.elapsed().as_secs_f64() * 1000.0;
                let t2 = Instant::now();
                let a = conv.predict_sentence(&it.prefix_yomi, N);
                let ms2 = t2.elapsed().as_secs_f64() * 1000.0;
                (p, a, Vec::new(), ms, ms2)
            }
            "B" => {
                let t = Instant::now();
                let p = conv.predict_sentence(&it.prefix_yomi, N);
                let ms = t.elapsed().as_secs_f64() * 1000.0;
                let t2 = Instant::now();
                let a = conv.predict(&it.prefix_yomi, N);
                let ms2 = t2.elapsed().as_secs_f64() * 1000.0;
                (p, a, Vec::new(), ms, ms2)
            }
            "C" => {
                let t = Instant::now();
                let best = conv
                    .convert_best(&it.prefix_yomi, &[], &it.context_prev)
                    .into_iter()
                    .next();
                let p = conv.predict_with_conversion(
                    &it.prefix_yomi,
                    N,
                    best.as_ref(),
                    MIN_TAIL_CHARS,
                );
                let ms = t.elapsed().as_secs_f64() * 1000.0;
                let t2 = Instant::now();
                let nc = conv.predict_sentence(&it.prefix_yomi, N);
                let ms2 = t2.elapsed().as_secs_f64() * 1000.0;
                let a = conv.predict(&it.prefix_yomi, N);
                (p, a, nc, ms, ms2)
            }
            other => panic!("unknown category {other}"),
        };
        total_ms += latency_ms;
        *by_cat.entry(it.category.clone()).or_default() += latency_ms;
        let row = Row {
            dict: label.clone(),
            id: it.id.clone(),
            category: it.category.clone(),
            subtype: it.subtype.clone(),
            source: it.source.clone(),
            prefix_yomi: it.prefix_yomi.clone(),
            context_prev: it.context_prev.clone(),
            target_surface: it.target_surface.clone(),
            target_yomi: it.target_yomi.clone(),
            slice_ratio: it.slice_ratio,
            target_tail_surface: it.target_tail_surface.clone(),
            target_tail_yomi: it.target_tail_yomi.clone(),
            primary,
            alt,
            noc_context: noc,
            latency_ms,
            alt_latency_ms: alt_ms,
        };
        writeln!(w, "{}", serde_json::to_string(&row).unwrap()).expect("write row");
    }
    w.flush().expect("flush");

    let rss = rss_hwm_kb();
    let meta = serde_json::json!({
        "dict": label,
        "dict_path": dict_path,
        "load_ms": load_ms,
        "total_primary_ms": total_ms,
        "mean_primary_ms": total_ms / items.len() as f64,
        "by_category_ms": by_cat,
        "rss_hwm_kb": rss,
        "n": items.len(),
        "n_candidates": N,
        "min_tail_chars": MIN_TAIL_CHARS,
        "cold_start": true,
    });
    println!("{}", meta);
}
