# SAKIMEE（サキミー）v0.1 — 前方一致・先読み予測ベンチマーク（200問）

日本語入力の**前方一致・先読み予測（prefix completion / prediction）**を測るための
200 問ベンチマークです。単語・複合語の途中入力から完成語を当てる問題（A）、
文・句の途中入力から続きを当てる問題（B）、直前に文脈がある状態で当てる問題（C）を収録しています。

- **AI 生成文は一切使っていません。** 全 200 問は、実在の公開日本語データ
  — **JWTD v2.0**（日本語 Wikipedia 誤り訂正文データセット）の正解文 `post_text` と
  **EDRDG JMdict** の語彙・読み — だけから、seed 固定の決定論スクリプトで抽出・加工しています。
  読み付与には SudachiPy + SudachiDict-core（Apache-2.0）を使用。
- データセットのライセンスは出典に従います（**JMdict = CC-BY-SA-4.0 / JWTD v2.0 = CC-BY-SA-3.0**）。
  詳細は [`SOURCES.md`](SOURCES.md) 参照。
- 同梱の `results/` は、SweetIME Lite / sweet-engine の `predict` 系 × v3 辞書 3 種の
  **コールドスタート初回実測**（200 問・n=12）の生データと集計です。

> このベンチは「当てられたか（完全一致）」「どれだけ打鍵を減らせたか（KSR）」
> 「どの辞書・どんな条件で当たりやすいか」を軽く比較するためのものです。
> ふんわり運用（ブランチ保護なし）なので、Issue や PR は気軽にどうぞ。

---

## データセット構成（合計 200 問）

| カテゴリ | 副区分 | 問数 | 内容 | 出典 | ライセンス |
|---|---|---:|---|---|---|
| **A** 単語・複合語の前方一致 | `prefix2` / `prefix3` / `half` | 30 / 30 / 20 = **80** | JMdict の優先語（普通名詞・形容詞的名詞・副詞など）を、読みの 2 kana / 3 kana / 約 50% で途中入力 | JMdict (EDRDG) | CC-BY-SA-4.0 |
| **B** 短文・文節・フレーズの前方一致 | `clause` / `phrase` | 40 / 40 = **80** | JWTD v2.0 `post_text`（修正後の Wikipedia 文）を節・2〜5 チャンクの句に切り、最後の語の途中で入力 | JWTD v2.0 (test/gold) | CC-BY-SA-3.0 |
| **C** 直前文脈ありの前方一致 | `context` | **40** | 同じ `post_text` の直前節を `context_prev` に、次の節の先頭句を短い prefix で入力 | JWTD v2.0 (test/gold) | CC-BY-SA-3.0 |

すべて `prefix_yomi` は `target_yomi` のひらがな先頭部分（確定入力の途中）です。
スライス比 `slice_ratio = len(prefix_yomi) / len(target_yomi)` は
A 平均 0.488（0.25–0.60）、B 平均 0.768（0.50–0.846）、C 平均 0.768（0.556–0.833）。

### レコード例

| id | cat | subtype | context_prev | prefix_yomi → target_surface（target_yomi） | slice_ratio |
|---|---|---|---|---|---:|
| SAKIMEE-001 | A | prefix2 | — | `だし` → 出し入れ（だしいれ） | 0.5 |
| SAKIMEE-031 | A | prefix3 | — | `こうき` → 高機能（こうきのう） | 0.6 |
| SAKIMEE-066 | A | half | — | `きんゆう` → 金融機関（きんゆうきかん） | 0.5714 |
| SAKIMEE-081 | B | clause | — | `たそがれのむすめ` → 黄昏の娘たち（たそがれのむすめたち） | 0.8 |
| SAKIMEE-121 | B | phrase | — | `るいじしたにん` → 類似した人間性（るいじしたにんげんせい） | 0.6364 |
| SAKIMEE-161 | C | context | 風穴に吸い込まれた際 | `かまでかざ` → 鎌で風穴（かまでかざあな） | 0.7143 |
| SAKIMEE-168 | C | context | 剣戟の点においては連載初期に比べ | `がりょくのこうじ` → 画力の向上（がりょくのこうじょう） | 0.8 |

### フィールド

必須: `id`（SAKIMEE-001〜200）, `category`（A/B/C）, `subtype`, `source`, `prefix_yomi`,
`context_prev`（C のみ非空）, `target_surface`, `target_yomi`, `slice_ratio`, `license`。

追加: `source_url`, `reading_source`, `target_tail_surface`, `target_tail_yomi`,
`prefix_end_word`（B/C）, `homophones_same_reading`（A）。
全フィールドの定義は [`SOURCES.md`](SOURCES.md) §2.4 を参照。

### 品質・リーク防止

- 決定論生成: `random.Random(20261225)`。再ビルドで `sakimee_200.jsonl` の SHA-256
  `fc5d74d740f35c347e92066338097463a1de2b52da6e70a4dcb1dce6b8564219` が一致。
- 既存コーパス 19 ファイル（AJIMEE-Bench、ZenzLite v3 系のキャリブレーション/dev/eval 等）との
  **8-gram 重複 0 件**（NFKC・空白除去・カナ→ひら正規化後、除外 8-gram 集合 436,571 個）。
  200 問間の 8-gram 共有も 0 件。検証結果は [`results/validate_sakimee.json`](results/validate_sakimee.json)。
- 除外対象・取得手順・再生成コマンドは [`SOURCES.md`](SOURCES.md)。

---

## 評価指標

| 指標 | 定義 |
|---|---|
| **Hit@k** | 上位 k 件の候補に `target_surface` が完全一致で含まれた問の割合 |
| **MRR@k** | 最初に一致した順位の逆数の平均（k 位以内のみ） |
| **KSR@k**（打鍵削減率・理論値） | 問 i で Hit@k の場合に `(L_i − P_i) / L_i × 100`（L=対象読みの文字数、P=入力済み prefix の文字数）。未ヒットは 0 として全問平均 |
| **12キーKSR@k**（参考モデル） | 日本語 12 キー（あ行=あいうえお…）のマルチタップ押下数モデルへの換算。濁点/半濁点/小書きは +1。確定キー等は含めない |
| **partial_hit@k**（参考） | 正規化後、候補と正解の片方がもう片方の先頭部分（2 文字以上）になっている部分ヒット |
| **tail_hit@k**（参考、B/C） | 候補が完成語 `target_tail_surface` で終わっている（最後の語だけ当たった）割合 |

---

## 初回実測結果（v3 辞書 3 種 / コールドスタート）

計測: `sakimee-eval`（Rust）で sweet-engine（SweetIME Lite v3.0.2 系 fork、`feat(predict)` 配線込み）の
`predict` / `predict_sentence` / `predict_with_conversion` を、個人学習 OFF・ユーザー辞書なし・
外部辞書なし・n=12（AQUOS の候補上限 12 件と同条件）・`min_tail_chars=2` で計測。
**ホスト x86_64（Linux コンテナ）での実測**であり、実機（AQUOSケータイ3 等）の計測ではありません。

| 辞書 | サイズ | Hit@1 | Hit@3 | Hit@5 | Hit@10 | MRR@10 | KSR@1 | KSR@5 | 12キーKSR@5 | 平均 ms | p50 ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `sw02_d7000_k1024r.dict` | 14.18 MB | **7.5%** | **16.5%** | **21.0%** | **29.0%** | **0.1355** | **2.18%** | **5.97%** | **6.02%** | **0.070** | 0.036 | 0.256 |
| `sw02_d5500_k1024r.dict` | 4.84 MB | 7.0% | 13.0% | 16.0% | 19.5% | 0.1073 | 2.11% | 4.45% | 4.57% | 0.055 | 0.025 | 0.125 |
| `sw02_d4750_k512.dict` | 2.17 MB | 4.5% | 8.5% | 11.0% | 13.0% | 0.0701 | 1.24% | 2.82% | 2.87% | 0.022 | 0.016 | 0.073 |

![v3 辞書 3 種の比較グラフ](results/sakimee_v3_compare.png)

### カテゴリ別・副区分別の Hit@10（全体の抜粋）

| 副区分 | 問数 | d7000 | d5500 | d4750 |
|---|---:|---:|---:|---:|
| A-prefix2（2 文字） | 30 | 3.3% | 3.3% | 3.3% |
| A-prefix3（3 文字） | 30 | 46.7% | 26.7% | 10.0% |
| A-half（約 50%） | 20 | 30.0% | 10.0% | 5.0% |
| B-clause（節） | 40 | 17.5% | 10.0% | 5.0% |
| B-phrase（句） | 40 | 42.5% | 32.5% | 30.0% |
| C-context（文脈あり） | 40 | 32.5% | 27.5% | 17.5% |

### 分かったこと（要約）

1. **辞書サイズ（コスト閾値）がそのまま効く** — d7000 は d4750 の Hit@10 が約 2.2 倍（58 件 vs 26 件）。
2. **短すぎる接頭辞は当たらない** — 2 文字接頭辞（A-prefix2）はどの辞書でも 1/30（3.3%）。
   3 文字・約 50% スライス・句（B-phrase）は明確に当たりやすい。
3. **カテゴリ C は文脈あり・なしで 0/40 件の変化** — 現状の `predict_with_conversion` は先に
   文脈なしの `predict` で n 件を埋めて返す経路のため、自然文脈では順位が変わらなかった。
4. **レイテンシはホスト上で 0.02〜0.07 ms 平均**（辞書 mmap ロード除く）。
5. **読み付与（Sudachi）の目視誤差は 30 問中 1 件** の明確な誤り＋2 件の要確認
   （[`results/reading_spotcheck.md`](results/reading_spotcheck.md)）。

詳細な表・考察・限界は [`REPORT_SAKIMEE.md`](REPORT_SAKIMEE.md) を参照。

---

## リポジトリ構成

```
.
├── README.md                     # このファイル
├── LICENSE                       # コードの MIT ライセンス
├── SOURCES.md                    # 出典・ライセンス・リーク防止・再生成手順
├── REPORT_SAKIMEE.md             # 仕様・実測結果・考察・限界（詳細レポート）
├── sakimee_200.jsonl             # データセット本体（200 行）
├── build_sakimee.py              # データ生成（seed=20261225、決定論）
├── eval/
│   ├── Cargo.toml / Cargo.lock   # sakimee-eval（Rust、sweet-engine をパス参照）
│   ├── src/main.rs               # 評価ハーネス
│   ├── aggregate_results.py      # 集計（metrics JSON/CSV、per-item CSV、比較グラフ）
│   └── validate_sakimee.py       # 200行・スキーマ・prefix整合性・リーク検証
├── results/
│   ├── sakimee_v3_compare.png    # 比較グラフ
│   ├── sakimee_v3_metrics.json / .csv
│   ├── sakimee_v3_per_item.csv   # 1 問 × 1 辞書の順位・Hit・レイテンシ・上位候補
│   ├── eval_<dict>.jsonl / .meta.json  # 生の候補列（最大 12 件）と計測メタ
│   ├── build_manifest.json       # 入力 SHA-256・除外コーパス一覧
│   ├── validate_sakimee.json     # 検証結果
│   └── reading_spotcheck.md      # 読み付与の目視スポットチェック（30 問）
└── .github/
    ├── pull_request_template.md
    └── ISSUE_TEMPLATE/
        ├── config.yml
        ├── problem_report.yml    # 問題・読み誤り・リーク指摘
        └── benchmark_result.yml  # 他 IME / 辞書の計測結果共有
```

`raw/`（JWTD v2.0・JMdict の取得データ、約 600 MB）と `pylibs/`（SudachiPy + SudachiDict-core、約 198 MB）は
リポジトリに含めていません。`SOURCES.md` §5 の手順で再取得できます（`.gitignore` で除外）。

---

## 再現手順（概要）

詳細なコマンドと期待 SHA-256 は [`SOURCES.md`](SOURCES.md) §5 を参照。

1. `SOURCES.md` §5 の手順で `raw/`（JWTD v2.0 の test/gold、JMdict）と `pylibs/` を取得。
2. `TMPDIR=$PWD/tmp PYTHONPATH=pylibs python3 build_sakimee.py` → `sakimee_200.jsonl` を生成
   （SHA-256 一致を確認）。
3. `PYTHONPATH=pylibs python3 eval/validate_sakimee.py` → 200 行・スキーマ・リーク 0 件を検証。
4. `eval/` の `sakimee-eval` をビルド（`sweet-engine = { path = "../../gh-sweet-ime-lite/crates/engine" }`
   のパス依存があるため、SweetIME Lite 系リポジトリを sibling に配置して `cargo build --release --offline`）。
5. v3 辞書 3 種で全 200 問を実行 → `python3 eval/aggregate_results.py` で集計。

> `SOURCES.md`・`REPORT_SAKIMEE.md`・`results/*.json` の `/workspace/sweet-build/...` は
> 構築時のローカルパスの記録です。手元で再現する場合は読み替えてください。
> v3 辞書 3 種（`sw02_*.dict`）はこのリポジトリには含まれていません。

---

## 既知の注意点・限界

- **読み付与の誤差**: カテゴリ B/C の読みは SudachiPy + SudachiDict-core による自動付与。
  無作為抽出 30 問の目視確認で明確な誤り 1 件（3.3%: SAKIMEE-173「同慶帝」→ `どうけいみかど`、
  正しくは `どうけいてい`）、揺れ・要確認 2 件（SAKIMEE-086「改札階」、SAKIMEE-162「浜勝」）。
  詳細は [`results/reading_spotcheck.md`](results/reading_spotcheck.md)。
- **ホスト x86_64 実測**であり、AQUOSケータイ3 等の実機レイテンシ・RSS ではありません。
- **コールドスタート（個人学習 OFF）・リランカーなし**のシステム辞書のみの計測。
  学習履歴・ユーザー辞書・外部辞書・再ランクを使った構成は未計測。
- **n=12 固定**（AQUOS の候補上限）。デスクトップ既定の 5 件は Hit@5 列に対応。
- **KSR は理論値**（候補選択操作・確定キー・長押し時間を含まない）。
- **サンプル数**: 各副区分 20〜40 問。数 pt の差は統計的に有意とは言えません。
- **リーク防止は 8-gram ベース**で、意味的近接・同分布までは排除していません。
- **A の出題は JMdict 優先語からの一様抽出**（頻度重み付けなし）。実際の入力分布とは異なります。
- **B/C は JWTD の Wikipedia 文由来**で、固有名詞タグ漏れ（SAKIMEE-162「浜勝」）や
  やや不自然な句の切り出しが残ります。

---

## ライセンス

- **コード**（`build_sakimee.py`, `eval/`, その他スクリプト）: [MIT License](LICENSE)
- **データセット `sakimee_200.jsonl` およびその派生物**: 各レコードの `license` フィールドに従います。
  - カテゴリ A（JMdict 由来）: **CC-BY-SA-4.0**
  - カテゴリ B / C（JWTD v2.0 由来）: **CC-BY-SA-3.0**
  - 出典表示・ライセンス条件は [`SOURCES.md`](SOURCES.md) を参照してください。
- 読み付与に使用した SudachiPy / SudachiDict-core は Apache-2.0（データの生成にのみ使用、同梱なし）。

### 出典

- **JWTD v2.0** (Japanese Wikipedia Typo Dataset v2.0) — 京都大学 黒橋・褚・村脇研究室,
  Tanaka et al., ACL 2020 SRW. License: CC-BY-SA 3.0.
  <https://nlp.ist.i.kyoto-u.ac.jp/EN/index.php?JWTD>
- **JMdict** — Electronic Dictionary Research and Development Group (EDRDG). License: CC BY-SA 4.0.
  <https://www.edrdg.org/pub/Nihongo/JMdict_e.gz>
- **SudachiPy / SudachiDict-core** — Works Applications. License: Apache-2.0.
  <https://pypi.org/project/SudachiPy/> / <https://pypi.org/project/SudachiDict-core/>

---

## コントリビューション（ゆるふわ運用）

ブランチ保護や必須チェックは設定していません。読み誤り・出題の不備・リークの疑いは
[問題・読み誤り報告](.github/ISSUE_TEMPLATE/problem_report.yml) から、
他の IME や辞書で計測した結果は [ベンチマーク結果の共有](.github/ISSUE_TEMPLATE/benchmark_result.yml) からどうぞ。
PR のテンプレートは [`.github/pull_request_template.md`](.github/pull_request_template.md) です。
