# Changelog

## 0.5.4

- **In the plugin list for the Adventurer 5M, the FLSUN T1 Pro and the
  V400 too.** Nothing in the tests had to change for them. Klipper itself ran
  every test file with each printer's own Kiln OS settings again, and now
  the head's real path was followed as well: always on the plate (the round
  one of the FLSUNs too) and above it. No test has been printed on these
  three printers yet.
- On a delta with a smaller round bed, a test that doesn't fit is refused
  with the reason.
- On the AD5X the test files are the same.

## 0.5.3

- **No leftover pressure advance on slots 5 and up** (an IFS with a
  splitter, or Happy Hare with more than four gates). Kiln Edge keeps values
  for slots 1 to 4. After a change to a higher slot, the value of the slot
  before stayed on; now the printer's own pressure advance is set, and its
  own retraction length if you let Kiln Edge set that.
- **The test prints say what they are printed with** (`MATERIAL=` on the
  `PRINT_START` line). Kiln OS can then keep the part fan off after an ABS
  test when you have switched on the fan after the print (`KILN_END_FAN`).
  It matters on printers without slots, such as the Neptune 4 Max. Older
  versions of Kiln OS ignore it.

## 0.5.2

- **The OrcaSlicer profile always has the right nozzle temperature.** With
  the temperature test skipped it had none, and OrcaSlicer used its own
  default. Now it gets the temperature the other tests printed at. Filaments
  saved from this version on remember their own; for older ones, Kiln
  Edge's temperature for the material is used. Thank you, goldfinv!
- The results page says that the profile leaves pressure advance off on
  purpose: the printer sets it.

## 0.5.1

- **OrcaSlicer profile for a saved filament.** Every filament under "Saved
  filaments" has the button now. Before, it was only on the results page at
  the end of the tests. Thank you, goldfinv!

## 0.5.0

- **Printers with one hotend and no filament changer.** Pick the loaded
  filament on the page (material, and if you like brand, name and
  temperatures), or let Kiln Edge follow Spoolman's active spool. The tests
  start with the printer's own `PRINT_START`, with the names that macro
  takes for the temperatures. The results are saved per filament as
  before, and the pressure advance is set when you pick a filament and at
  every print start. Checked on Klipper with the Kiln OS configs of the
  Neptune 4 Max, the Adventurer 5M, the FLSUN T1 Pro and the V400.
- The first layer test needs a Z offset that Kiln OS saves, so the Neptune
  4 Max and the Adventurer 5M don't have it.
- Printers with several tools (Creator 5, Snapmaker U1) are not supported
  yet. The page says so, and nothing is started.
- Fixed: Klipper answers for objects a printer doesn't have, with empty
  values. Kiln Edge took that for Kiln's IFS, so with Happy Hare on it could
  show empty slots and miss the loaded one.
- With Kiln's IFS nothing changes: the test files are the same.

## 0.4.1

From goldfinv's feedback again. Thank you!

- **First layer test: Z offset steps half as big.** Seventeen tiles, 0.0125 mm
  apart, instead of nine squares 0.025 mm apart. The range is the same.
- **Temperature test: the material's own range.** PLA prints 190 to 230 °C and
  PETG 220 to 260 °C, also when a temperature is saved for the filament
  already. Before, the tower was then centred on that one, so PLA saved at
  220 °C got 200 to 240 °C. A saved temperature outside the range still moves
  the tower there.
- **More filaments with their own temperatures.** PVA, BVOH, wood, PHA, PP,
  PEBA, PET-CF, PC-CF, PC-ABS and the fibre-filled nylons had one general range of
  230 to 270 °C, or that of a filament they only resemble. That was too hot
  for PVA and wood, which can burn and clog the nozzle, and too cold for
  PET-CF and PA6-CF. The page warns about filaments that need special care.
- **Ready for beds of another size.** The tests print in the middle of the
  printer's own bed, also where that middle is X0 Y0 (deltas, the Adventurer
  5M). Before, they were placed for the AD5X's bed. The bed stays 5 °C under the
  printer's own limit. Kiln Edge still needs the IFS or Happy Hare.

## 0.4.0

All four from goldfinv's feedback. Thank you!

- **Temperature test: a new tower where the differences show.** Every band
  has a lip that leans out (45, then 55 degrees), the gap for strings, and
  a 12 mm bridge between two posts. Band 5 stands out on the narrow post, to
  count by. It prints without supports with every nozzle size; small layers
  print slower so they can cool. It takes longer and uses more filament
  than the two plain pillars (about 2.4 m instead of 1.3 m with a 0.4 mm
  nozzle). The pictures and the reading help on the page are new too.
- **Pressure advance test: the lines come off in one piece.** A strip about
  2 mm wide on the right joins the ends of all lines, and the counting marks
  on the left now hang on the frame. The part of the lines you judge is
  unchanged.
- **A slot whose spool has run out.** The page now says where the filament
  is: none at the IFS, or the spool's end past the IFS and the rest still in
  the toolhead. Before, such a test was started and stopped at its first
  line with "IFS_MAP_TOOL: slot 3 has no filament". Now a short test (the
  pressure advance lines, for example) can print with the rest, after a
  warning; one that needs more filament than can be left, or a test of an
  empty slot, isn't started, and the page says why.
- **The page follows the printer.** It shows whether a test is printing,
  paused, finished or stopped with an error (and which), and the slots stay
  up to date. Before, "Printing" could stay on the page after a print had
  ended. Tests still never start by themselves: the next one starts when
  you press "Print this test".
- The confirm box says how much filament the test needs.

## 0.3.1

- README and page: with **Use firmware retraction**, print several colours
  with a prime tower. The printer pulls new filament back 3 mm after a
  colour change's purge, and such a file puts only one retraction length
  back, so about 2 mm is missing at the start of each colour. Found on a
  simulated AD5X; the file OrcaSlicer 2.5.2 writes says the same. Not caused by Kiln
  Edge, and only a warning: nothing else changed.

## 0.3.0

- **The printer can set the retraction too**, per filament, as it does the
  pressure advance: at a slot change, a print start and an auto-refill.
  For files sliced with **Use firmware retraction** (OrcaSlicer: Printer
  settings > Basic information > Advanced), where the file only says
  "retract now" (G10, G11) and the printer decides how far. A filament with
  nothing saved gets the printer's configured `[firmware_retraction]`
  length. Thanks to EberN150 for the question.
  It is **off until you switch it on** (page, card "Retraction: the
  printer's or the slicer's"), so nothing changes for a retraction you
  saved for the slicer.
- A colour change of such a file sits between its G10 and its G11, and
  Klipper's `SET_RETRACTION` forgets that the filament is retracted: the
  G11 then does nothing and the print goes on short of filament. Kiln Edge
  finds out first whether the filament is retracted and keeps it so. No
  command is wrapped. New macros `_KILN_EDGE_RETRACT` and
  `_KILN_EDGE_RETRACT_SET`.
- A retraction set by hand during a print (the screen's Retraction
  Settings, `SET_RETRACTION`, also inside the file) is kept to the end of
  that print.
- Retraction test: a finer pass around your pick (0.05 mm steps, 0.2 mm to
  each side; the first pass has 0.2 mm steps, so 0.35 couldn't be hit).
  With the switch on, the bands are printed with G10/G11 at the printer's
  own retraction speed, as your prints will be.
- A typed value between two lines, tiles or bands is shown as such on the
  drawing; one out of range is refused at once.
- Each slot on the page shows what the printer sets when it is loaded
  (pressure advance, retraction), and which of them are the printer's own.
- HelixScreen 1.2 (beta 1 or newer): a filament slot's long-press menu can
  show the same, for example "Retraction 0.35 mm, PA 0.042". Switch on
  **Kiln Edge** in HelixScreen's own Settings > Plugins; it asks for no
  permissions. `screen_menu: False` in `[kiln_edge]` leaves it out.
- A test print that is cancelled no longer leaves the last pressure advance
  or retraction it tried until the next print.
- README: HelixScreen doesn't show the last calibration from its pressure
  advance store; it only adds its own results to it.

## 0.2.2

- Fixed: with the Happy Hare plugin on, Klipper stopped at start with
  "Existing command 'IFS_SWAP' not found in gcode_macro rename". Kiln Edge
  wrapped `IFS_SWAP` and `IFS_LOAD` with `rename_existing`; Happy Hare
  turns Kiln's IFS module off and brings its own `IFS_SWAP` and
  `IFS_LOAD` macros, and Klipper merged the two into one macro that
  renamed a command that wasn't there. Kiln Edge now wraps no IFS command:
  its Moonraker part watches the loaded slot and sets its pressure
  advance whenever it changes and when a print starts. A swap holds
  Klipper's G-code queue to its end, so the value still lands right after
  the swap, before the print's next line.
- Happy Hare driving the IFS: the slots, their materials and the loaded
  one come from Happy Hare's gate map (`printer.mmu`), so the pressure
  advance follows its tool changes, and the page and test prints work.
  A test print loads its slot with `MMU_CHANGE_TOOL GATE=` before it
  starts and calls `PRINT_START` without `TOOL=` (no `IFS_MAP_TOOL`).
  Results saved with Kiln's IFS are found again by brand and name, else
  by type (Happy Hare keeps no filament id per gate).
- The `afc` plugin loads through Kiln's IFS: nothing changes there.

## 0.2.1

- Fixed: the flow test read about 107.5 % for nearly every filament, and
  that value over-extruded in OrcaSlicer. The tiles' lines were a full
  line width apart, where Orca lays them one line spacing apart (width
  minus height x (1 - pi/4), its rounded line section), so the tiles got
  about 10 % less plastic than Orca gives the same area. All solid areas
  (flow tiles, first layer squares, the base plates of the temperature,
  retraction and max volumetric speed prints) and the two walls of the
  towers now use Orca's spacing: 100 % on a tile is 100 % in Orca.
  **Flow values saved with 0.2.0 or older are about 10 % too high: run
  the flow test again** (they are not changed for you). The first layer
  squares print a little fuller than before too.
- Fixed: the max volumetric speed wall counted mm³/s as width x height x
  speed; Orca counts its rounded section, so each band really pushed
  about 13 % less than its label. The bands now run at the speed that
  gives the labelled mm³/s as Orca counts it; a max volumetric speed
  saved before is on the safe side, rerun the test to get the full value.
- Fixed: the OrcaSlicer profile imported as "0 configs imported". Orca
  skips a file without a `version`; the profile now has one and inherits
  Orca's generic filament for its material (`Generic PLA @System`,
  `Generic PETG @System`, ...), so what Kiln Edge doesn't tune keeps
  Orca's defaults. A name with `/` or other path characters is cleaned,
  since Orca refuses a name that would leave its folder.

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
