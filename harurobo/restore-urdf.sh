#!/usr/bin/env bash
set -euo pipefail

handoff_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
archive_dir="$handoff_dir/model-archive"
if [[ -e "$handoff_dir/URDF" || -L "$handoff_dir/URDF" ]]; then
    printf 'URDF already exists: %s\n' "$handoff_dir/URDF" >&2
    exit 1
fi

(cd -- "$archive_dir" && sha256sum -c SHA256SUMS)
cat -- "$archive_dir"/URDF.tar.gz.part-* | "${TAR:-tar}" -xzf - -C "$handoff_dir"
