# 試験ログ 2026-12-01〜02（非公開・ログ専用ブランチ）

このブランチは生ログの受け渡し用で、作業ブランチ・mainへはマージしない。Flash退避と個体原点は含まない。
リポジトリを公開する前に、このブランチの扱いを `docs/checklists/PUBLIC_RELEASE_CHECKLIST.md` で確認する。

- `float/<run>/`: 空転試験。`manual.jsonl.gz` 生ログ、`converted/` は `tools/linux/runlog.py convert` の出力、`dry/` は直前の無励磁確認
  - 235928・000500・000723: dev.14 `dffe3202` / 001808: 舵候補 `e24689a1` / 002743: 舵候補＋摩擦補償450 `73b11c18`
- `dataset/float_runs.jsonl`: `tools/linux/float_dataset.py` の台帳（Simの合わせ込み用）
- `odom-dev9/`: F405のdev.8読取りとdev.9の受信・診断
- `dry/`・`startup/`: 無励磁確認、12/01起動確認。`scripts/`: 解析に使った一時スクリプト
