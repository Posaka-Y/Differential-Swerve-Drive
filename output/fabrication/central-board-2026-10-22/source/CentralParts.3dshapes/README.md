# Central board local 3D assets

Imported 2026-10-18 from user-provided SamacSys Downloads ZIPs. Archive hashes are recorded in `output/kicad-check/central-3d-fix-2026-10-18/manifest.json` at repository root. Keep original supplier ownership/licensing; these assets are not authored by this project.

- B3F-1002-G, EEUFR1A101, EEUFR1A471, 0451.250MRL, 0451.125MRL, TPS259470LRPWR, XT30PW-M: supplied STEP files.
- JS102011SAQN: copied from the existing shared repository model.
- JST_XH_S2B-XH-A_1x02_P2.50mm_Horizontal: installed KiCad 10 model, paired with its matching standard footprint because the downloaded footprint body faced the opposite direction.

All production references use `${KIPRJMOD}/CentralParts.3dshapes/`. Legacy SamacSys `at` translations in inches were converted to KiCad `offset` in mm. XT30 translation additionally accounts for the different footprint origin; existing pad numbering remains unchanged. TPS uses the existing corrected 10-pin footprint, not the downloaded 14-pad numbering.

Update 2026-10-18: selected footprints are now assigned and placed in a staging column on the PCB. C104 polarity and SW211 contact mapping were corrected and netlist-checked. The 3D gallery remains a mechanical preview, not a production board. J102 uses a local standard-derived solder-wire footprint with no optional wire model, because that model is absent from the installation.
