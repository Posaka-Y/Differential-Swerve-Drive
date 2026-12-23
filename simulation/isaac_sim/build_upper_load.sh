#!/bin/bash
set -eu
mkdir -p tmp
d=central_firmware/build/host
cmake -S central_firmware -B "$d" -DCMAKE_C_FLAGS=-O2 -DCMAKE_CXX_FLAGS=-O2
cmake --build "$d" -j12
# Use the original R5 object ahead of the static archive. All other sources match.
git diff --exit-code 8baeac3d HEAD -- firmware/include firmware/src firmware/canonical/drive_v3_app.h
git show 8baeac3d:firmware/canonical/drive_v3_app.c >tmp/r5.c
cc -O2 -fPIC -Ifirmware/canonical -Ifirmware/include -Icentral_firmware/include -c tmp/r5.c -o tmp/r5.o
c++ -shared -o tmp/r5.so "$d"/sil/CMakeFiles/dsd_v3_sim.dir/*.o tmp/r5.o "$d"/lib{differential_swerve_central_core,canonical_drive}.a
ctest --test-dir "$d" --output-on-failure
c++ "$(find "$d/CMakeFiles/drive_v3_app_test.dir" -name drive_v3_app_test.c.o)" tmp/r5.o "$d/libcanonical_drive.a" -o tmp/r5test
tmp/r5test --r5
