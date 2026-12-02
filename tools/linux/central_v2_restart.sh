#!/bin/bash
# Restart the operator-hold image through USB DFU so a new RC session can start.
# Usage: tools/linux/central_v2_restart.sh <existing_log_dir>
set -eu
fail() { echo "中央V2再起動: $*" >&2; exit 1; }

[[ $# == 1 && -d ${1:-} ]] || fail "ログの保存先フォルダーを指定してください。"
repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
dfu=${DFU_UTIL:-}
if [[ -n $dfu ]]; then
    dfu=$(command -v -- "$dfu") || fail "DFU_UTILで指定したdfu-utilを実行できません。オフラインで利用できる実行ファイルのパスを確認してください。"
elif [[ -x $repo_dir/tmp/central-v2-dfu/pkg/usr/bin/dfu-util ]]; then
    dfu=$repo_dir/tmp/central-v2-dfu/pkg/usr/bin/dfu-util
else
    dfu=$(command -v dfu-util) || fail "dfu-utilが見つかりません。準備済みの実行ファイルをDFU_UTILで指定してください。"
fi
[[ -f $dfu && -x $dfu ]] || fail "dfu-utilに実行権限があることを確認してください: $dfu"
python=$repo_dir/.venv/bin/python
if [[ ! -x $python ]]; then
    python=$(command -v python3) || fail "Python環境が見つかりません。準備済みの.venvを確認してください。"
fi

exec "$python" "$repo_dir/tools/linux/central_v2_restart.py" "$dfu" "$1/restart-leave.log" "${CENTRAL_V2_DFU_SERIAL-383637573435}"
