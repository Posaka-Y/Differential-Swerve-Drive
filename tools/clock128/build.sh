#!/usr/bin/env bash
# Offline build only. Run at repository root with the DEV7 toolchain.
set -euo pipefail
v=$(realpath "${1:?DEV7 source tree with release manifest}")
deps=$(realpath "${2:?central dependencies}")
mkdir -p firmware/build
d=$(mktemp -d firmware/build/road128.XXXXXXXX)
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
function verify_original() {
    echo "$1  $d/firmware/build/$2" |sha256sum -c -
}
verify_original db1caed5d73f5952e63fbdd446b2b0ae2d8afd23c9686465bf0dc398a3ae169e canonical-relay/central_v3_g474.bin
verify_original 7933505c634e4ef0318c2d93215565fb7a5ebf323f1c971bbe50cb92e8fbe1b3 canonical-can/drive_v3_can_g474.bin
cp tools/clock128/run128.h "$d/firmware/include/platform/"
python3 tools/clock128/apply.py "$d/firmware/canonical"
build
