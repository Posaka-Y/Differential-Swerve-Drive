#!/usr/bin/env bash
# Offline build only. Run at repository root with Python mcap and the DEV7 toolchain.
set -euo pipefail
v=$(realpath "${1:?DEV7 source tree with release manifest}")
deps=$(realpath "${2:?central dependencies}")
bag=$(realpath "${3:?MCAP}")
mkdir -p firmware/build
d=$(mktemp -d firmware/build/codec.XXXXXXXX)
echo "isolated build: $d"
git archive ede00537a1c23aee2ee69d5f004c76e5c595dc3e firmware/{canonical,include,src,linker,upper_body} central_firmware/{include,src} |tar -xC "$d"
python3 - "$v" "$d" <<'PY'
import hashlib,json,shutil,sys
from pathlib import Path
v,d=map(Path,sys.argv[1:])
manifest=json.loads((v/'firmware/releases/central-v3-dev7-20261220/manifest.json').read_text())
for name,digest in manifest['source_overrides_sha256'].items():
    if Path(name).is_absolute() or '..' in Path(name).parts:
        raise ValueError(name)
    if hashlib.sha256((v/name).read_bytes()).hexdigest()!=digest:
        raise ValueError(name)
    shutil.copy(v/name,d/name)
PY
export CPLUS_INCLUDE_PATH="$deps/c++/13.2.1:$deps/c++/13.2.1/arm-none-eabi"
build() { bash "$d/firmware/canonical/build_central_usb.sh" "$deps" --can-relay; }
build
python3 -m tools.log_competition.g474.prepare "$d" "$bag"
src=tools/log_competition/g474
g++ -Wall -Wextra -Werror -fsanitize=address,undefined -no-pie -I"$d/firmware/canonical" "$src/test.cpp" -o "$d/test"
cp "$src/receive.py" "$d/"
(cd "$d" && ./test && python3 receive.py offline)
build
