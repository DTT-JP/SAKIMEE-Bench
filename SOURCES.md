# SAKIMEE v0.1 — 出典・ライセンス・リーク防止・再生成手順

実施日: 2026-12-25（Asia/Tokyo）
作業ディレクトリ: `/workspace/sweet-build/sakimee-bench/`
データセット: `sakimee_200.jsonl`（200 行、sha256 `fc5d74d740f35c347e92066338097463a1de2b52da6e70a4dcb1dce6b8564219`）

> **AI 生成文は一切使用していません。** 全 200 問は、実在の公開日本語データ
> （JWTD v2.0 の正解文 `post_text`、EDRDG JMdict の語彙・読み、SudachiDict-core の読み）だけから
> 決定論的（seed = `20261225`）に抽出・加工したものです。手書き例文・LLM 出力・水増しはありません。

---

## 1. 使用した公開データとライセンス

| # | ソース | 版・取得日 | 取得元 URL | ライセンス | 使ったフィールド | 本データでの用途 |
|---|---|---|---|---|---|---|
| 1 | **JWTD v2.0**（Japanese Wikipedia Typo Dataset v2.0, 京都大学 黒橋・褚・村脇研究室） | 2026-12-25 取得（配布物の mtime 2021-03-16。配布ページ表記は Release 2020-04-25） | 配布ページ: <https://nlp.ist.i.kyoto-u.ac.jp/EN/index.php?JWTD> ／ DL: `https://nlp.ist.i.kyoto-u.ac.jp/DLcounter/lime.cgi?down=https://nlp.ist.i.kyoto-u.ac.jp/nl-resource/JWTD/jwtd_v2.0.tar.gz&name=JWTDv2.0.tar.gz` | **CC-BY-SA 3.0**（配布ページの License 欄: "The license for this dataset is the same as the license for Japanese Wikipedia, which is CC-BY-SA 3.0."）。出典: Tanaka et al., ACL 2020 SRW (aclanthology 2020.acl-srw.31) | `post_text`（修正後の正解文）, `page`, `post_rev` | カテゴリ B（80問）・C（40問）の文・句・文脈 |
| 2 | **JMdict**（EDRDG, `JMdict_e.gz`） | Rev 1.09 XML、配布 gzip の mtime 2026-12-25 02:17（取得 2026-12-25） | <https://www.edrdg.org/pub/Nihongo/JMdict_e.gz> ／ ライセンス: <https://www.edrdg.org/edrdg/licence.html> | **CC BY-SA 4.0**（EDRDG "General Dictionary Licence Statement" §3: "made available under a Creative Commons Attribution-ShareAlike Licence (V4.0)"） | `<k_ele>/<keb>`, `<ke_pri>`, `<r_ele>/<reb>`, `<re_pri>`, `<re_restr>`, `<pos>`, `<misc>` | カテゴリ A（80問）の語・読み・品詞・頻度タグ |
| 3 | **SudachiPy** + **SudachiDict-core**（Works Applications） | SudachiPy 0.7.0 / SudachiDict-core 20261015（PyPI から 2026-12-25 取得） | <https://pypi.org/project/SudachiPy/> / <https://pypi.org/project/SudachiDict-core/> | **Apache-2.0**（両パッケージの METADATA に明記） | 形態素分割・`reading_form()`・`dictionary_form()`・`part_of_speech()` | カテゴリ B/C の `target_yomi` 付与と語境界（読み付与器） |

### 取得ファイルの同定（SHA-256）

| ファイル（`raw/` 配下） | サイズ (bytes) | SHA-256 |
|---|---:|---|
| `raw/jwtd_v2.0.tar.gz` | 98,567,960 | `2c6d864905adbac75a2c0181aa8796c81d3f86df41aa8bf79b37d47ee8ec5025` |
| `raw/jwtd_v2.0/test.jsonl`（5,440 行） | 3,751,500 | `8b1f2219ded3a9f25329ebf3847afa4c7974203e654252337d607d67d7ea36c7` |
| `raw/jwtd_v2.0/gold.jsonl`（1,127 行） | 562,897 | `1a84e103788d42f5c75bc346f4523532e39209c0bbb92c4ee4ea176777ec0408` |
| `raw/JMdict_e.gz`（219,569 entries） | 10,649,865 | `65f686bf82c1345c2f39a13100a861e44f4a843648437e6035bc2b6b73134ce4` |

補足: JWTD v2.0 には `train.jsonl`（696,189 行、約 474 MB）も含まれるが、**train は一切使用していない**
（test 5,440 行と gold 1,127 行のみから抽出）。JWTD は元々 Wikipedia の編集差分から作られた誤り→修正文対で、
ここでは「正解文」である `post_text` だけを使う。AJIMEE-Bench と同じ JWTD 由来のため、
AJIMEE との重複は §3 の 8-gram 除外で除去している（重複 0 を検証）。

### 読み（yomi）の付与方法

- **カテゴリ A**: JMdict の `<reb>` をそのまま `target_yomi` にしている（自動解析器の推定なし）。
  その語の漢字形 `<keb>` に紐づく最初の読み（`<re_restr>` 制約付きの場合は該当読みのみ）を採用。
- **カテゴリ B / C**: JWTD の `post_text` を句読点で文節/句に分割し、SudachiPy（SplitMode.C）で
  形態素解析。各形態素の `reading_form()`（カタカナ）をひらがなへ変換して連結している。
  隣接する名詞系トークン（名詞・接尾辞・接頭辞・形状詞・連体詞・代名詞）は助詞を挟まない場合
  1 つの複合語チャンクにまとめ、最後のチャンクが「予測で完成させる語」になる。
- 読み付与の誤差チェック（目視サンプル確認）は `results/reading_spotcheck.md` に記録。
  無作為抽出 30 問（`random.Random(7).sample`）で **明確な誤り 1/30（3.3%）**（SAKIMEE-173
  「同慶帝」→ `どうけいみかど`、正しくは `どうけいてい`）、読みの揺れ・要確認 2/30
  （SAKIMEE-086「改札階」`かいさつかい`/`かいさつがい`、SAKIMEE-162「浜勝」固有名詞のため読み不確実）、
  残り 27/30 は妥当。詳しくは `results/reading_spotcheck.md`。

---

## 2. データセットの作り方（決定論・フィルタ）

`build_sakimee.py` が唯一のビルダー。乱数は `random.Random(20261225)` のみで、
入力を固定すれば毎回 **バイト単位で同一**の `sakimee_200.jsonl` を出力する（再実行で sha256 一致を確認済み）。

### 2.1 カテゴリ配分（合計 200 問ちょうど）

| カテゴリ | 内容 | 副区分 | 問数 | ソース |
|---|---|---|---:|---|
| **A** | 単語・複合語の前方一致（短〜中接頭辞） | `prefix2`（2 文字）/ `prefix3`（3 文字）/ `half`（約 50% 長） | 30 / 30 / 20 = **80** | JMdict |
| **B** | 短文・文節・フレーズの前方一致（実文由来） | `clause`（節全体）/ `phrase`（2〜5 チャンクの句） | 40 / 40 = **80** | JWTD v2.0 `post_text` |
| **C** | 直前文脈ありの前方一致 | `context` | **40** | JWTD v2.0 `post_text`（直前の節を `context_prev` に） |

### 2.2 カテゴリ A（JMdict）のフィルタ

- JMdict の優先タグが「common word」相当（`ke_pri`/`re_pri` に `news1`/`news2`/`ichi1`/`ichi2`/`spec1`/`spec2` のいずれか）の語のみ。
- 見出し（`<keb>`）: 漢字を含む日本語文字のみ（漢字・ひらがな、`々` 含む）、2〜8 文字、記号・英数字なし。
  語の主表記（最初の `<keb>`）に紐づく最初の読みのみを採用。
- 読み（`<reb>`）: ひらがなのみ、3〜12 文字。
- 品詞（`<pos>`）: 名詞（普通名詞）・サ変名詞・形容詞的名詞・副詞系のみ。
- 固有名詞・略語・古語・俗語・詩語・作品名・製品名・会社名・地名・人名・擬音語・四字熟語など
  （`<misc>` の 50 種のタグ）を持つ語は除外。
- **読みの曖昧さフィルタ**: 同じ読みを持つ表層の種類数（上記フィルタ通過語ベース）が **8 を超える読みは除外**
  （「1 文字だけの極端な多義語」等を整理）。各問に `homophones_same_reading` を付与。
- スライス: `prefix2` は読み ≥ 4 kana から先頭 2 kana、`prefix3` は ≥ 5 kana から先頭 3 kana、
  `half` は ≥ 7 kana から `ceil(L/2)` kana（4〜5 kana、スライス比 0.5〜0.6 前後）。
- 同一読み・同一表層は 200 問全体で一意（重複なし）。

### 2.3 カテゴリ B / C（JWTD v2.0 `post_text`）の作り方

1. `test.jsonl` と `gold.jsonl` の各行の `post_text` を句読点・括弧類で分割し、
   4〜34 文字・漢字/かな/カタカナのみの節に分ける。
2. SudachiPy（SplitMode.C）で形態素解析し、助詞を挟まない名詞系トークンを複合チャンクにまとめる
   （例: `反対|側` → `反対側`、`国歌|法` → `国歌法`、`野球|部員` → `野球部員`）。
3. 各チャンクに「完成語になれるか」判定（`chunk_eligible_w`）:
   - OOV・固有名詞タグを含まない
   - 表層が日本語文字のみ・読みが純ひらがな、表層≠読み（純ひらがな語は除く）
   - 最後のトークンが名詞/接尾辞（普通名詞）または動詞・形容詞・形状詞・副詞の**辞書形**
     （`dictionary_form == surface`。活用形は完成先にできないので除外）
   - 読みの長さ 3〜10 kana
4. **B `clause`（40問）**: 節全体を対象。節の先頭が助詞/助動詞でなく、最後のチャンクが完成語。
   読み 8〜26 kana・表層 6〜30 文字。
   **B `phrase`（40問）**: 2〜5 チャンクの連続した句（節全体は除く）。先頭チャンクは名詞系・副詞など
   （助詞・助動詞・接続詞・活用形の途中から始めない）、最後のチャンクが完成語。読み 6〜16 kana。
   **完成語の途中で切る**: 最後のチャンク W の読みのうち k kana（2 ≤ k < |W|）を入力済みとし、
   `prefix_yomi` = 句の読みの先頭から W の k 文字目まで。切り方は決定論的に `rng.choice`。
   スライス比が 0.40〜0.85 になる k のみ採用。
5. **C `context`（40問）**: 同じ `post_text` の連続する 2 節（直前の節 → 対象の節）を使う。
   `context_prev` = 直前の節の表層（2〜30 文字、漢字を含む。カナだけの読み仮名節は除外）。
   対象 = 対象節の先頭から最初の完成語チャンクまで（先頭チャンクは名詞系等）。
   読み 4〜14 kana（短め）、`prefix_yomi` は 2〜10 kana で W の途中まで（スライス比 0.35〜0.85）。
6. 1 つの元データ行（`file:line`）は B 内で最大 1 問、C では節位置込みで一意。`target_surface` は
   200 問全体で一意（重複なし）。`target_surface` に固有名詞タグのトークンを含む候補は除外。

### 2.4 各レコードのフィールド

| フィールド | 必須 | 内容 |
|---|---|---|
| `id` | ○ | `SAKIMEE-001` 〜 `SAKIMEE-200`（A: 001–080, B: 081–160, C: 161–200） |
| `category` | ○ | `A` / `B` / `C` |
| `subtype` | 追加 | `prefix2` / `prefix3` / `half` / `clause` / `phrase` / `context` |
| `source` | ○ | A: `JMdict (ent_seq=..., keb=..., reb=...)` / B・C: `JWTD v2.0 test.jsonl:L1160 (page=..., post_rev=...)` など |
| `source_url` | 追加 | 取得元 URL |
| `prefix_yomi` | ○ | 入力するひらがな読み（確定入力の途中） |
| `context_prev` | ○（C のみ非空） | 直前の文脈（表層、C のみ。A/B は `""`） |
| `target_surface` | ○ | 正解の表層（完成結果の全文） |
| `target_yomi` | ○ | 正解のひらがな読み全文 |
| `slice_ratio` | ○ | `len(prefix_yomi) / len(target_yomi)`（4 桁丸め） |
| `license` | ○ | A: `CC-BY-SA-4.0` / B・C: `CC-BY-SA-3.0` |
| `reading_source` | 追加 | `JMdict r_ele/reb` または `SudachiPy 0.7.0 + SudachiDict-core 20261015 (Apache-2.0)` |
| `target_tail_surface` / `target_tail_yomi` | 追加 | 完成語（最後のチャンク）の表層・読み（参考指標用。A は語全体） |
| `prefix_end_word` | 追加（B/C） | 完成語の表層（= `target_tail_surface`） |
| `homophones_same_reading` | 追加（A） | 同じ読みを持つ JMdict 見出し表層の種類数（曖昧さの記録） |

`slice_ratio` の分布: A 平均 0.488（0.25–0.60）、B 平均 0.768（0.50–0.846）、C 平均 0.768（0.556–0.833）。
読みの長さ: A 4–11 kana、B 6–22 kana、C 6–14 kana。

---

## 3. リーク防止（学習・最適化・既存評価セットとの分離）

**方針**: 候補（`post_text` 全体、`target_surface`、`target_yomi`）が、次の既存コーパス群と
**8 文字 n-gram を 1 つでも共有したら除外**する。正規化は
`NFKC → 空白除去 → カタカナ→ひらがな` で、表層と読みを同じ文字空間に落として比較する。
8 文字未満の短い文字列は、8-gram 集合中の任意の要素に対する部分文字列一致で判定する。
除外用に作った 8-gram 集合は **436,571 個 / 19 ファイル**。

### 3.1 除外に使った既存コーパス（すべて読み取りのみ、変更なし）

- `/workspace/sweet-build/bench/evaluation_items.json`（AJIMEE-Bench 200 件。全フィールド）
- `/workspace/sweet-build/zenzlite-v3-opt/corpus/` 配下:
  `calib.jsonl`, `calib2.jsonl`, `calib3.jsonl`, `dev.jsonl`, `wiki_eval2_items.json`,
  `wiki_eval_items.json`, `nonajimee_eval_items.json`, `wiki/wiki_intros.json`, `wtest.json`,
  `aozora/botchan.html`, `aozora/ginga.html`, `aozora/wagahai.html`, `botchan.html`
  （ZenzLite v3 のキャリブレーション・imatrix 用コーパス。合成 dict 語列・青空文庫 3 作品・
  Wikipedia ランダム記事冒頭 810 記事を含む）
- `/workspace/sweet-build/zenzlite-v3-szxs/corpus/` 配下: `calib3.jsonl`, `dev.jsonl`,
  `nonajimee_eval_items.json`, `wiki_eval2_items.json`
- `/workspace/sweet-build/zenzlite-v3-daifuku/corpus/ajimee_samples.jsonl`

完全な一覧は `results/build_manifest.json` の `exclusion_corpus_files`。

### 3.2 検証結果（`eval/validate_sakimee.py` → `results/validate_sakimee.json`）

- 除外コーパスとの 8-gram 重複: **0 件**（`leak_items: 0`）
- AJIMEE-Bench の 8-gram 重複: **0 件**（`ajimee_ngram_overlaps: 0`）
- 200 問間で 8-gram を共有する項目: **0 件**（`internal_8gram_shared_between_items: 0`）
- スキーマ・カウント・一意性・`prefix_yomi` が `target_yomi` の真の先頭部分であること 等: すべて OK

### 3.3 注意（残余リスク）

- 8-gram 除外は「8 文字以上の完全一致」を見るもので、統計的な同分布までは否定しない
  （JWTD 自体が Wikipedia 由来なので、v3-opt の Wikipedia 記事冒頭と内容傾向は近い）。
- カテゴリ A の語彙（JMdict）は、評価に使う v3 辞書（Mozc OSS 系 `system.dict` の圧縮版）の語彙と
  当然ながら一部重なる。これは「辞書が当てられるかを測る」意図であり、出題元を Mozc に依存させない
  という意味で JMdict を独立ソースにしている（Mozc 辞書の単語一覧をそのまま出題元にはしていない）。
- Sudachi の読み誤差（§1、1/30 程度）と、固有名詞タグ漏れ（SAKIMEE-162「浜勝」）は残存する。

---

## 4. 評価に使ったアーティファクト（読み取り参照のみ・未改造）

- **sweet-engine の参照元**: `/workspace/sweet-build/gh-sweet-ime-lite`
  （SweetIME Lite v3.0.2-sw2.4.0、branch `perf/runtime-loader-opt`、commit `aa382f0`
  `perf(engine): ARMv7 NEONカーネル・fat LTO・SoftkeyBarキャッシュ最適化`、24 行目時点で `git status` クリーン）。
  - 理由: 上流 tarball の `sweet-ime-main`（2.4.0）は `SWDICT01` のみ対応だが、v3 辞書 3 種は
    `SWDICT02` 形式であり、また `feat(predict)` の配線（commit `da35aa0`）は
    gh 側 fork にのみ入っているため。**既存ファイルは一切変更していない**（Cargo のビルドは
    `sakimee-bench/eval/target/` に行い、repo 内に書き込んでいない。計測時点で repo の `git status` はクリーン）。
  - 参照 API: `Converter::predict`, `Converter::predict_sentence`,
    `Converter::predict_with_conversion`, `Converter::convert_best`, `Dictionary::open`。
  - アプリ側 PR `feat(predict)`（commit `da35aa0`）の配線（ソース確認）:
    - `Session::suggestion_limit`（既定 5、AQUOS の Context が 12 に設定）
    - `min_suggest_chars = 2`（`always_show_suggestions` 時は 1。既定は 2）
    - `live.rs` の `refresh()`: 左文脈つき live 変換の結果 `live_best` を作り、
      `conv.predict_with_conversion(reading, limit, live_best.as_ref(), min_suggest_chars)` を呼ぶ。
      予測は「学習履歴 (`learning::predictive`) → ユーザー辞書 (`user_dict::predictive`) →
      外部辞書 → システム辞書 (`Converter::predict`)」の順で重複除去・上限 `limit` 件。
    - 本ベンチではコールドスタート（学習履歴・ユーザー辞書・外部辞書なし、
      `converter.configure(false, false)` で neural rerank OFF・learning OFF）のため、
      予測は実質システム辞書のみ。AQUOS の上限 12 件に合わせて `n = 12`、`min_tail_chars = 2`。
    - カテゴリ C はアプリの左文脈の流れに合わせ、
      `best = convert_best(prefix_yomi, &[], context_prev)` の先頭候補を
      `predict_with_conversion(prefix_yomi, 12, best, 2)` に渡す（`left_context` を効かせた変換 → 予測）。
- **v3 辞書 3 種**（`/workspace/sweet-build/v3-assets/`、読み取り参照のみ）:

| ファイル | サイズ (bytes) | SHA-256 | 形式・語数（既存レポートより） |
|---|---:|---|---|
| `sw02_d7000_k1024r.dict` | 14,175,519 | `63db32c52c79bf8781744933cfb388a2f906106d829c675c7a83f1a00b9891ff` | SWDICT02, cost≤7000, K=1015(1024r), 509,260 エントリ / 401,823 固有表層 |
| `sw02_d5500_k1024r.dict` | 4,839,279 | `e9569190f8b50b790be9bfccf46ed911dbe88c2bd2dec4d5a4a3addfaf4d81ec` | SWDICT02, cost≤5500, K=1015(1024r), 148,069 エントリ |
| `sw02_d4750_k512.dict` | 2,171,528 | `857e91b4667ad148047b41ad557d61d19a5fafe3fa2287f1c8eca6f05ba03313` | SWDICT02, cost≤4750, K=512, 73,557 エントリ |

（語数・K は `/workspace/sweet-build/zenzlite-v3/REPORT_V3.md` の表記に基づく。）

- 評価バイナリ: `eval/`（Rust, `sakimee-eval`）。`eval/src/main.rs` が上記 API を呼び、
  `results/eval_<dict>.jsonl`（1 行 = 1 問 × 1 辞書）に候補列（最大 12 件）とレイテンシを保存。
- 集計: `eval/aggregate_results.py`（metrics JSON/CSV・per-item CSV・PNG を生成）。

---

## 5. 再生成手順（コピー＆ペースト）

前提: 作業ディレクトリは `/workspace/sweet-build/sakimee-bench/`。
ネットワークは curl 用に開いており、`/tmp` が 128 MB tmpfs のため TMPDIR をワークスペース内へ逃がす。

```bash
cd /workspace/sweet-build/sakimee-bench
mkdir -p raw tmp results

# 1) 公開データ取得（取得日 2026-12-25）
curl -sSL -o raw/jwtd_v2.0.tar.gz \
  'https://nlp.ist.i.kyoto-u.ac.jp/DLcounter/lime.cgi?down=https://nlp.ist.i.kyoto-u.ac.jp/nl-resource/JWTD/jwtd_v2.0.tar.gz&name=JWTDv2.0.tar.gz'
tar xzf raw/jwtd_v2.0.tar.gz -C raw/
curl -sSL -o raw/JMdict_e.gz 'https://www.edrdg.org/pub/Nihongo/JMdict_e.gz'
sha256sum raw/jwtd_v2.0.tar.gz raw/JMdict_e.gz
# 期待値: 2c6d8649... (jwtd) / 65f686bf... (JMdict)

# 2) 読み付与器（SudachiPy + SudachiDict-core, Apache-2.0）をローカルに導入
TMPDIR=$PWD/tmp pip install --quiet --target pylibs sudachipy sudachidict_core
# 導入版: sudachipy 0.7.0 / sudachidict_core 20261015

# 3) SAKIMEE 200問を生成（決定論 seed=20261225）
TMPDIR=$PWD/tmp python3 build_sakimee.py
sha256sum sakimee_200.jsonl
# 期待値: fc5d74d740f35c347e92066338097463a1de2b52da6e70a4dcb1dce6b8564219

# 4) 検証（200行・スキーマ・prefix整合性・リーク 0 件）
TMPDIR=$PWD/tmp PYTHONPATH=pylibs python3 eval/validate_sakimee.py

# 5) 評価バイナリのビルド（gh-sweet-ime-lite への読み取りパス依存・オフライン可）
. /workspace/sweet-build/env.sh
(cd eval && cargo build --release --offline)

# 6) v3 辞書 3 種で全 200 問を実測（辞書は v3-assets を読み取り参照）
for name in sw02_d7000_k1024r sw02_d5500_k1024r sw02_d4750_k512; do
  eval/target/release/sakimee-eval \
    /workspace/sweet-build/v3-assets/$name.dict \
    sakimee_200.jsonl results/eval_$name.jsonl $name \
    > results/eval_$name.meta.json 2> results/eval_$name.err
done

# 7) 集計（metrics JSON/CSV, per-item CSV, 比較グラフ PNG）
python3 eval/aggregate_results.py
```

補足: `eval/Cargo.toml` は `sweet-engine = { path = "../../gh-sweet-ime-lite/crates/engine" }` を
参照する。`cargo build --offline` は `CARGO_HOME=/workspace/sweet-build/cargo` にある既存キャッシュで通る。
ビルド成果物は `eval/target/` にのみ生成され、既存リポジトリ・`v3-assets/`・GitHub・Hugging Face には
一切書き込んでいない。
