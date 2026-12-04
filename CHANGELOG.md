# Changelog

## 0.2.0

- First layer (Z offset) test: nine one-layer squares, each at the saved
  Z offset plus a step from +0.125 mm (further) to -0.075 mm (closer),
  furthest first, never closer than 40 % of the first layer's height. On
  its own from the new **First layer (Z offset)** card, and the first test
  of every Full tuning (never Express). Picking a square saves the saved
  offset plus its step as the new one, through Kiln's `SET_GCODE_OFFSET`,
  only when the printer is idle and inside its -1 to 1 mm range; the
  change is kept in the database (`kiln_edge_printer`). New macro
  `_KILN_EDGE_Z`, new endpoint `POST /server/kiln_edge/zoffset`.
- Fixed: a test started for a slot that isn't loaded sent `IFS_SWAP SLOT=`;
  `IFS_SWAP` takes `CHANNEL=`.
- Fixed: the number on a picked tile was the colour of the tile.

## 0.1.0

First version.

- Tuning page (`/server/kiln_edge/ui`, Mainsail menu, `KILN_EDGE` for the
  link): pick an IFS slot, Express or Full, then one test at a time with
  pictures of what it prints and what to look for, and a drawing of the
  print to tap the best result on.
- Five tests made as G-code by the plugin: temperature tower, pressure
  advance lines, flow tiles (with a finer pass), retraction towers, max
  volumetric speed wall. They start through Kiln's `IFS_MAP_TOOL` and
  `PRINT_START`, after a confirm, never during a print.
- Express picks per material family (PLA; silk, matte or specialty PLA;
  PETG; ABS, ASA or PC; TPU; nylon, carbon fibre or other).
- Results kept per filament (filament id, else brand and name, else the
  material type) and per nozzle size.
- Pressure advance set whenever a slot is loaded: `IFS_SWAP` and
  `IFS_LOAD` wrapped, plus loads that don't come through G-code.
- Pressure advance also written to HelixScreen's store; flow, retraction
  and max volumetric speed optionally to Kiln Fire's settings; an
  OrcaSlicer filament profile to download.
