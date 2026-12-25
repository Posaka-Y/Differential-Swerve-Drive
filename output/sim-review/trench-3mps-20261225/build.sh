set -eu
D=$(dirname "$0")
B=$D/build
cmake -S central_firmware -B "$B" -DCMAKE_BUILD_TYPE=Release -DCMAKE_POSITION_INDEPENDENT_CODE=ON
cmake --build "$B" -j6 --target dsd_v3_sim
c++ -shared -fPIC -O3 -Icentral_firmware/include -Ifirmware/include "$D/probe.cpp" "$B"/sil/CMakeFiles/dsd_v3_sim.dir/*.o "$B"/libdifferential_swerve_central_core.a "$B"/libcanonical_drive.a -Wl,--wrap=_ZN3dsd7central13CentralRtCore4stepEmNS0_8RtInputsE -o "$B/probe.so"
