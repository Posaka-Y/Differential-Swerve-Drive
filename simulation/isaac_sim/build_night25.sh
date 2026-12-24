#!/bin/bash
# Host SIL only. Use unmodified, archived Drive sources before the static archive.
set -eu
d=central_firmware/build/host
mkdir -p tmp/night25/lab
cmake -S central_firmware -B "$d" -DCMAKE_C_FLAGS=-O2 -DCMAKE_CXX_FLAGS=-O2
cmake --build "$d" -j10
ctest --test-dir "$d" --output-on-failure
for item in r5:8baeac3d r6:8116069e; do
  rev=${item#*:}
  name=tmp/${item%:*}
  git diff --exit-code "$rev" HEAD -- firmware/include firmware/src firmware/canonical/drive_v3_app.h central_firmware/src \
    ':!firmware/include/platform/fdcan_fd_bench.h' ':!firmware/include/protocol/v3_trace.h' ':!firmware/src/platform/fdcan_fd_bench.c'
  git show "$rev":firmware/canonical/drive_v3_app.c >"$name.c"
  cc -O2 -fPIC -Ifirmware/canonical -Ifirmware/include -Icentral_firmware/include -c "$name.c" -o "$name.o"
  c++ -shared -o "$name.so" "$d"/sil/CMakeFiles/dsd_v3_sim.dir/*.o "$name.o" "$d"/lib{differential_swerve_central_core,canonical_drive}.a
done
c++ "$(find "$d/CMakeFiles/drive_v3_app_test.dir" -name drive_v3_app_test.c.o)" tmp/r5.o "$d/libcanonical_drive.a" -o tmp/r5test
tmp/r5test --r5
cmake -S simulation/isaac_sim -B tmp/night25/lab/build
cmake --build tmp/night25/lab/build --target dsd_sim_f405 -j8
