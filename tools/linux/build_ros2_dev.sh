#!/usr/bin/env bash
# Source Jazzy first. Restart nodes after Python/YAML edits. New console
# entry points and changes to generated messages still require a build.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root/ros2_ws"
colcon build --symlink-install "$@"

# Some setuptools versions lack "develop" and colcon falls back to copying
# the package. Use the source Python package first and link installed data.
install_base=install
args=("$@")
for i in "${!args[@]}"; do
    case "${args[i]}" in
        --install-base) install_base="${args[i+1]}" ;;
        --install-base=*) install_base="${args[i]#*=}" ;;
    esac
done
install_base="$(realpath "$install_base")"
share="$install_base/dsd_ros2/share/dsd_ros2"
if [[ -d "$install_base/share/dsd_ros2" ]]; then
    share="$install_base/share/dsd_ros2"
fi
src="$PWD/src/dsd_ros2"
for file in "$src"/launch/*.launch.py "$src"/config/*.yaml "$src"/config/trials/*.yaml; do
    dest="$share/${file#"$src"/}"
    if [[ -f "$dest" && ! "$dest" -ef "$file" ]]; then
        ln -sfn "$file" "$dest"
    fi
done
printf 'In each terminal run\nsource %q/setup.bash\nexport PYTHONPATH=%q:%q:${PYTHONPATH:-}\n' "$install_base" "$src" "$root"
