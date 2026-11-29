#!/usr/bin/env bash
# Build the offline-capable Java app with JDK 17 and Android API/Build Tools 35.
# With --setup, fetch pinned Linux x86_64 tools if the local toolchain is absent.
set -euo pipefail
export LC_ALL=C.UTF-8
app=$(cd -- "$(dirname -- "$0")" && pwd)
cache=${XDG_CACHE_HOME:-"$HOME/.cache"}/dsd-android
sdk=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-"$cache/sdk"}}
jdk=${JAVA_HOME:-"$cache/jdk-17.0.21.1"}
bt="$sdk/build-tools/35.0.0"
platform="$sdk/platforms/android-35/android.jar"
out="$app/../../output/mobile"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

fetch() {
    local url=$1 archive=$2 digest=$3
    local target="$cache/downloads/$archive"
    if [[ ! -f $target ]]; then
        curl --fail --location --silent --show-error --retry 3 "$url" -o "$work/$archive"
        printf '%s  %s\n' "$digest" "$work/$archive" | sha256sum --check --status
        mv -- "$work/$archive" "$target"
    fi
    printf '%s  %s\n' "$digest" "$target" | sha256sum --check
}

if [[ $# == 1 && $1 == --setup ]]; then
    [[ $(uname -s)/$(uname -m) == Linux/x86_64 ]] || { echo 'Automatic tool setup requires Linux x86_64.' >&2; exit 1; }
    mkdir -p "$cache/downloads"
    exec 8>"$cache/setup.lock"
    flock 8
    # Keep downloads under the user cache. Alternate SDK/JDK paths must already exist.
    google=https://dl.google.com/android/repository
    if [[ ! -x $jdk/bin/javac && $jdk == "$cache/jdk-17.0.21.1" ]]; then
        jdk_url=https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk_x64_linux_hotspot_17.0.21.1_2.tar.gz
        archive=temurin-17.0.21.1-linux-x64.tar.gz
        fetch "$jdk_url" "$archive" 0b0ac5eab6db6abaec68c9913bcddb31321e5da411c45073d520d9c125e6f7b4
        mkdir "$work/jdk"
        tar -xzf "$cache/downloads/$archive" -C "$work/jdk" --strip-components=1
        mv -- "$work/jdk" "$jdk"
    fi
    if [[ ! -f $platform && $sdk == "$cache/sdk" ]]; then
        archive='platform-35_r02.zip'
        fetch "$google/$archive" "$archive" 0988cacad01b38a18a47bac14a0695f246bc76c1b06c0eeb8eb0dc825ab0c8e0
        unzip -q "$cache/downloads/$archive" -d "$work/platform"
        mkdir -p "$sdk/platforms"
        mv -- "$work/platform/android-35" "$sdk/platforms/"
    fi
    if [[ ! -x $bt/aapt2 && $sdk == "$cache/sdk" ]]; then
        archive=build-tools_r35_linux.zip
        fetch "$google/$archive" "$archive" bd3a4966912eb8b30ed0d00b0cda6b6543b949d5ffe00bea54c04c81e1561d88
        unzip -q "$cache/downloads/$archive" -d "$work/tools"
        mkdir -p "$sdk/build-tools"
        mv -- "$work/tools/android-15" "$bt"
    fi
    flock -u 8
elif [[ $# -ne 0 ]]; then
    echo "Usage: $0 [--setup]" >&2
    exit 2
fi
if [[ ! -f $platform || ! -x $bt/apksigner || ! -x $jdk/bin/javac ]]; then
    echo 'Missing toolchain. Run build.sh --setup, or set ANDROID_HOME and JAVA_HOME to an existing installation.' >&2
    exit 1
fi
export JAVA_HOME="$jdk"
export PATH="$jdk/bin:$PATH"
mkdir -p "$work"/{classes,dex,generated}
"$bt/aapt2" compile --dir "$app/res" -o "$work/resources.zip"
"$bt/aapt2" link -I "$platform" --manifest "$app/AndroidManifest.xml" \
    --version-code 4 --version-name 0.4.0 --java "$work/generated" -A "$app/assets" \
    -o "$work/base.apk" "$work/resources.zip"
min_sdk=$("$bt/aapt" dump badging "$work/base.apk" | sed -n "s/^sdkVersion:'\([0-9]*\)'$/\1/p")
mapfile -d '' -t sources < <(find "$app/src" "$work/generated" -type f -name '*.java' -print0 | sort -z)
javac -encoding UTF-8 -source 8 -target 8 -bootclasspath "$bt/core-lambda-stubs.jar:$platform" \
    -d "$work/classes" "${sources[@]}"
jar --create --file "$work/classes.jar" -C "$work/classes" .
"$bt/d8" --min-api "$min_sdk" --lib "$platform" --output "$work/dex" "$work/classes.jar"
python3 - "$work" <<'PY'
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

work = Path(sys.argv[1])
with ZipFile(work / 'base.apk', 'a') as apk:
    for dex in sorted((work / 'dex').glob('classes*.dex')):
        member = ZipInfo(dex.name, date_time=(2008, 1, 1, 0, 0, 0))
        apk.writestr(member, dex.read_bytes())
PY
"$bt/zipalign" -f 4 "$work/base.apk" "$work/aligned.apk"

# This local development key persists across builds so the APK can be upgraded.
keys=${XDG_DATA_HOME:-"$HOME/.local/share"}/dsd-android
(umask 077; mkdir -p "$keys")
exec 9>"$keys/.key.lock"
flock 9
if [[ ! -f $keys/debug.p12 ]]; then
    (umask 077; keytool -genkeypair -noprompt -storetype PKCS12 \
        -keystore "$work/debug.p12" -storepass android -keypass android \
        -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 \
        -dname 'CN=DSD Android Debug')
    install -m 600 "$work/debug.p12" "$keys/debug.p12"
fi
flock -u 9
"$bt/apksigner" sign --ks "$keys/debug.p12" --ks-pass pass:android \
    --ks-key-alias androiddebugkey --v4-signing-enabled false \
    --out "$work/dsd-monitor.apk" "$work/aligned.apk"
"$bt/apksigner" verify --verbose --print-certs "$work/dsd-monitor.apk"
"$bt/zipalign" -c 4 "$work/dsd-monitor.apk"
mkdir -p "$out"
staged=$(mktemp "$out/.dsd-monitor.XXXXXXXX.apk")
trap 'rm -rf -- "$work"; rm -f -- "$staged"' EXIT
install -m 644 "$work/dsd-monitor.apk" "$staged"
mv -f -- "$staged" "$out/dsd-monitor.apk"
sha256sum "$out/dsd-monitor.apk"
