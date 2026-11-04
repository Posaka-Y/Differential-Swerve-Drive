# Portable firmware images

`CURRENT.json` is the entry point. Each role has a versioned manifest, configuration,
HEX/BIN and SHA256SUMS. These are the original built images with byte hashes checked;
Git attributes prevent line-ending conversion. Read each manifest's validation scope.

ELF/MAP, device Flash/calibration, local deployment records and raw captures remain
under the Windows workspace's ignored `.local/firmware/` and original `output/` packages.
The original builds include dirty-worktree sources; their recorded base commit alone
does not reconstruct them. This handoff provides the current development sources and
the exact prebuilt images separately. A new checkout/compiler can change source-byte
hashes or generated binaries; a source build tag alone is not a binary checksum.

For new releases, increment the firmware development version, retain immutable artifacts,
record their hashes and update the current index. Never copy one unit's calibration
Flash to another unit. See `docs/software/MINIPC_FIRMWARE_HANDOFF.md`.
