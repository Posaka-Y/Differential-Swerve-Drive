# Git運用ルール

## 1. 単一正本ブランチ原則（Trunk-Based）

正本は `claude/sync-20261216`。正式昇格後は `main` に一本化し、案内と下記の変数も更新する。長期分岐版の実機配備は禁止。実験条件は正本の設定構造体、YAMLプリセット、明示的なビルドフラグで切り替える。`apply.py` や `build_*.py` 等でビルド時に正本のC/Pythonソースを文字列置換するパッチは禁止。

## 2. 並列AI作業とworktree

開始前に統合担当を1人決め、各スレッド・子エージェントに独立したworktreeと重複しない担当ファイルを割り当てる。共有文書の反映は統合担当に集約する。担当が重なれば編集前に再配分する。

親の正本checkoutを操作できるのは統合担当だけ。子はローカルでコミットし、SHA・変更ファイル・検証結果を渡す。子からの直接pushと一時ブランチのoriginへのpushは禁止。統合担当だけが担当範囲と親の未コミット変更との干渉を確認し、統合・検証・正本のpushを行う。

## 3. ブランチの命名・寿命・後片付け

1課題ごとに短命の `<type>/<short-topic>` を使う。種別は `feat/`、`fix/`、`exp/`、T3の `t3/`。不採用実験は条件・結果・理由を `PROGRESS.md` や `output/sim-review/` に残し、必要なら `archive/<date>-<topic>` タグだけを残して分岐を削除する。未マージの履歴破棄は個別に確認する。

マージ済み作業の完了条件は、既存の一時リモート分岐の削除、使用終了したworktreeの解除、ローカル分岐の削除の順。統合担当が正本のpush後に実施する。現役スレッドの接続、未保存の成果物（無視ファイル含む）、未統合コミットがあれば保留する。

削除用テンプレート。対象を照合し、存在するものだけを1行ずつ実行する。判定失敗時は中止し、強制削除しない。

```bash
base=claude/sync-20261216
branch=exp/example
wt=/path/to/worktree
git fetch origin
git worktree list
git merge-base --is-ancestor "$branch" "origin/$base"
git -C "$wt" status --short --ignored
# 同名の一時リモートが存在する場合のみ、先端の統合も確認して削除
git merge-base --is-ancestor "origin/$branch" "origin/$base" && git push origin --delete "$branch"
git worktree remove "$wt"
git branch -d "$branch"
```

<a id="feature-integration"></a>
## 採用済み機能の引継ぎ確認

2026-12-21追記。機能追加・移植・統合時に、担当者と統合担当が以下を確認する。記録は既存の進捗ログや試験記録にまとめ、同じ内容を別の台帳に転記しない。

### どこで機能が抜けたか

| 事例 | 見落とした点 | 再発を検出する確認 |
|---|---|---|
| [6モーターの1 kHz収録](../testing/V3_FULLRATE_CANONICAL.md) | 旧版はビルド時に一時コピーへ処理を追加していた。専用スクリプトと配布物はGitに残ったが、通常ビルドへ機能が移らなかった。 | 正本の標準手順で生成した中央・駆動を使い、収録予約から全3局の復号、1 ms間隔、欠落・終端検査まで通す。50 Hz診断も確認する。 |
| [低速始動とSILの差](../../output/sim-review/r5-onset-20261221/README.md) | 旧版比較用の駆動実装がROS 2用SILにも残り、実機側のゲイン変更が反映されなかった。指令をそのまま返す模擬では未始動も見逃した。 | 現行SILのリンク先と設定を照合し、[発進する条件と失速する条件](../../output/sim-review/r6-onset-20261221/README.md)の両方を試す。旧版比較は版を明記して分ける。 |

### 機能追加時の手順

1. **着手前に比較元を決める。** 変更箇所に関係する直近の採用版・実機試験記録・配布manifestを照合する。専用ビルド、追加フラグ、生成コード、ROSの上書きがあれば、その経路だけで動く機能を列挙する。採用済み、比較専用、保留、廃止を区別し、採用済み機能の削除や操作変更は先に相談する。
2. **実装担当は再現方法を添える。** 変更SHA、標準のビルド・起動手順、必要な設定、期待する出力、退行を検出する試験を渡す。複数層にまたがる場合は、取得元から通信、ホスト、保存、復号までの担当と未実装箇所を明示する。既定で無効の機能は有効時と無効時を試す。
3. **統合担当は正本の統合後SHAで再検証する。** 残存するビルド成果物や別worktreeのインストールに依存しない環境で標準手順を実行する。実際に使用したライブラリ、モジュール読込み先、対象版を照合する。変更した機能と、同じ経路を使う既存機能の代表例を回帰試験に残す。欠落・未対応版・異常入力を成功と誤判定しないことも確認する。
4. **結果を段階別に残す。** 正本統合、ビルド、オフライン検証、mini PC同期、実機書込み、実機検証を分け、未確認の段階と次の確認方法を書く。実機を動かす必要がある項目は[試験方針](../testing/TEST_POLICY.md)に従う。統合確認だけを理由に再給電しない。

記録例（記入枠）

```text
機能名／比較元の版／残す挙動
統合後SHA／ビルド手順／使用設定・読込み先
試験コマンド／期待値と実測／確認できなかった項目
mini PCのSHA／書込み版／実機試験IDまたは未実施の理由／次の確認
```

## 4. 統合・push前の必須5点チェック

1. `git fetch origin` 後に正本の遅れ・先行を確認。遅れがあれば差分を調べ、早送り、merge、または未公開分のrebase後に再検証する。正本の強制pushは `--force-with-lease` を含め禁止。
2. ステージと送信対象を機械検査し、生成物・Git管理外の個体情報・生ログ・校正ダンプ・認証情報の混入をゼロにする。名前で判別できない内容は差分でも確認する。
3. `git status -sb` と担当範囲を照合し、`git add -- <明示したファイル>` のみを使う。無関係な変更を含めず、ステージ済み差分を全件確認する。
4. 変更した分野の必須オフライン検証を統合後に実行し、結果を記録する。文書ならリンクと差分、制御なら該当する単体試験・SIL等を確認する。
5. コード・仕様変更と実機配備台帳 `firmware/releases/CURRENT.json` の更新は別コミットにする。

正本のルートでステージ後とpush直前に実行する。左列は遅れ、右列は先行。失敗時は送信しない。成功後も送信コミットと検証結果を確認してから `git push origin claude/sync-20261216` を実行する。

```bash
(
  set -eo pipefail
  base=claude/sync-20261216
  test "$(git branch --show-current)" = "$base"
  git fetch origin
  git rev-list --left-right --count "origin/$base...HEAD"
  git merge-base --is-ancestor "origin/$base" HEAD
  git status -sb
  git diff --cached --stat
  git diff --cached --check
  git log --oneline "origin/$base..HEAD"
  {
    git diff --cached --no-renames --diff-filter=ACMRT -z --name-only &&
    git log -m --format= --no-renames --diff-filter=ACMRT -z --name-only "origin/$base..HEAD"
  } | python3 -c '
import re, sys
deny = re.compile(rb"(?i)\.(bin|elf|hex|o|a|mcap|bag|db3|log|pem|key|p12)$|(^|/)(build|install|log|\.local|raw[_-]?logs?|calibration[_-]?dumps?|credentials?|secrets?)(/|\.|$)|(^|/)(\.env(\..*)?|id_rsa|id_ed25519)$|calib.*dump|raw[_-]?log")
bad = sorted({p for p in sys.stdin.buffer.read().split(b"\0") if deny.search(p)})
for p in bad: print("要除外", repr(p))
sys.exit(bool(bad))'
)
```

## 5. mini PC同期

mini PCは作業ツリーがクリーンな状態で正本を `git pull --ff-only` で同期する。使用版は正本上の確定コミットまたはそのタグに限定し、SHAを記録する。現地でのソース編集やローカルパッチツリー生成は禁止。対象版で `bash tools/linux/build_ros2_dev.sh`（`--symlink-install`）を一度実行し、試験ごとの切替は `ros2_ws/src/dsd_ros2/config/trials/*.yaml` の選択だけで行う。
