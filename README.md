# Kiln Edge

A Kiln OS plugin that helps you tune a new filament, on the Flashforge AD5X
with its IFS and on printers with one hotend and no filament changer
("Printers" below). A page walks you through short test prints one at a time. Each
test has pictures of what it prints and what to look for. You tap the best
result on a drawing of the print, and Kiln Edge keeps the values for that
filament.

- **Pressure advance** is set by the printer itself whenever that filament
  is loaded: on a tool change, at the start of a print, or when you load it
  from the screen.
- **Retraction** can be set by the printer in the same way, for files
  sliced with "Use firmware retraction" ("Retraction: the printer's or the
  slicer's" below). That is off until you switch it on.
- **The first layer (Z offset)** belongs to the printer: the test saves
  the Z offset every print starts with.
- **Flow, temperature, retraction and max volumetric speed** belong in the
  slicer. Kiln Edge gives you an OrcaSlicer filament profile with them, and
  can put them into Kiln Fire (the web slicer plugin) when that is
  installed.

Needs Kiln OS with plugin API 1.14 or newer. It runs on both Klipper hosts
Kiln OS has (klippy and kiln-host): it uses only macros and a Moonraker
component.

## Printers

| Printer | Kiln Edge |
| --- | --- |
| Flashforge AD5X | Yes: Kiln's IFS or Happy Hare, slots 1-4 (slots 5 and up of a splitter get the printer's own pressure advance) |
| Elegoo Neptune 4 Max, Flashforge Adventurer 5M / 5M Pro | Yes, all but the first layer test: Kiln OS doesn't keep their Z offset the way it needs |
| FLSUN T1 Pro, V400 | Yes, all six tests |
| Flashforge Creator 5, Snapmaker U1 | No: several tools. The page says so and nothing is started |

For the printers without a filament changer, Klipper itself has run every
test file with that printer's own Kiln OS config, every move on the plate and
above it (`tests/test_onespool_klippy.py`). Another printer with
one hotend works when its `PRINT_START` takes the two temperatures (`BED`,
`BED_TEMP` or `BED_TEMPERATURE`, and `EXTRUDER`, `EXTRUDER_TEMP`,
`EXTRUDER_TEMPERATURE`, `HOTEND` or `NOZZLE`): Kiln Edge reads the names
from the macro.

**Without a filament changer** you tell the page what is loaded: the
material, and if you like the brand, the name and the two temperatures
(empty: the usual ones for that material). Or press **Use Spoolman's active
spool** when Moonraker has Spoolman: Kiln Edge then follows it, also when you
pick another spool there. A filament tuned before has a **Use** button in the
list of saved ones. The pressure advance (and, switched on, the retraction)
is set when you pick the filament and at every print start, until you pick
another one: do that whenever you change the filament. With no filament
picked, Kiln Edge sets nothing.

What several tools would need: a filament per tool, the pressure advance
set at every tool change, and a start for one chosen tool. The Creator 5's
`PRINT_START` takes `TOOL=`, so that can come; the Snapmaker U1's doesn't heat
or home at all, its slicer profile does.

## Using it

1. Switch it on: `ENABLE_PLUGIN NAME=edge`, or in the plugin list.
2. Open the page: **Kiln Edge** in Mainsail's menu, or run `KILN_EDGE` in
   Fluidd's console for the link. The page is at `/server/kiln_edge/ui` on
   the printer's address.
3. Pick the IFS slot with the new filament. Its material, brand and name
   come from the slot (set them on the screen, in the slicer, or with
   Spoolman). Without a filament changer, say what is loaded ("Printers"
   above).
4. Pick **Express** (the tests that matter most for that material) or
   **Full** (all six, the first layer first).
5. For each test: read what to look for, press **Print this test**, check
   the temperatures in the confirm box, and start it. The page shows when it
   is printing, paused, finished or stopped; the next test never starts by
   itself. When it is done and
   cool, tap the best one on the drawing (or type the value, also one
   between two), then go on. You can skip a test, and for flow and
   retraction print a finer pass around your pick.
6. Press **Save for this filament**.

The first layer test also runs on its own: the **First layer (Z offset)**
card, with any slot that names its material. Test it once, and again
after a nozzle or bed plate change.

The test files go to `gcodes/kiln-edge/`. Each one starts like a print from
Kiln's own slicer profiles (`IFS_MAP_TOOL TOOL=0 SLOT=<slot>`, then
`PRINT_START`), so the printer heats, homes, levels as set up, loads the
slot and purges as it always does. Without a filament changer it is
`PRINT_START` with the two temperatures, no IFS or Happy Hare command. Every
start line also names the material (`MATERIAL=`), so Kiln OS keeps the fan
after the print (`KILN_END_FAN`) off for ABS and the like. At the end it puts the slot's saved
pressure advance back and runs `PRINT_END`. Nothing starts without the
confirm on the page, and never while a print is running or paused.

**When the slot's spool has run out**, the page says so. If its end is past
the IFS and the rest is still in the toolhead, a test that needs less than
can be left (the slot's way from the IFS to the nozzle) can print with that
rest, after a warning: nobody can measure how much is left, and if it ends
too soon the printer pauses, or goes on with another slot (auto-refill), and
the test doesn't count. The file then uses the slot's own tool
(`IFS_MAP_TOOL TOOL=2 SLOT=3`, `PRINT_START ... TOOL=2` for slot 3), the only
one the IFS accepts for an empty slot; nothing is loaded or cut. A longer
test, or one of an empty slot, isn't started.

## What each test does

| Test | What it prints | What you pick |
| --- | --- | --- |
| First layer (Z offset) | Seventeen tiles of one layer (12 x 25 mm), 0.0125 mm apart, each at a different Z offset: from 0.125 mm further from the bed than the saved offset (tile 1, front left, a short line in front of it) to 0.075 mm closer (tile 17), furthest first | The flattest, smoothest tile with the lines joined: no gaps, no ridges or rough, see-through spots; between two, the further one |
| Temperature | A tower, 5 °C cooler every 5 mm band, hottest at the bottom. Each band has a lip leaning out on the left, a 20 mm gap, and a 12 mm bridge between two posts on the right; band 5 stands out on the narrow post | The hottest band with a smooth lip, no strings in the gap, a straight bridge, and layers that hold |
| Pressure advance | Lines that go slow, fast, slow, each with a higher value, in a frame; every fifth line has a mark, a 2 mm strip on the right joins them all | The line that stays the same width all along (then lift the strip: it all comes off in one piece) |
| Flow | Nine small squares, about 1 mm tall, each with a little more filament (90-110 %, then a finer pass of 0.5 % steps around your pick) | The smoothest top: no gaps, no ridges |
| Retraction | Two pillars, a longer retraction every 4 mm band (0.2 mm steps, then a finer pass of 0.05 mm steps around your pick), no Z hop | The lowest band with a clean gap between the pillars |
| Max volumetric speed | One thick wall, faster every 3 mm band | The band below the first rough or gappy one |

The first layer squares are printed on top of the Z offset the print
started with (`_KILN_EDGE_Z RECORD=1` keeps it; each square sets it plus
its step with Kiln's `SET_GCODE_OFFSET Z= MOVE=0`). Kiln applies a `Z=`
during a print for that print only, never saves it, and `PRINT_END` (or
`CANCEL_PRINT`) puts the saved offset back. No square is ever closer than
40 % of the first layer's height under the saved offset: with a thin first
layer (a 0.2 or 0.25 mm nozzle) the closest ones are held there, and the
page says so. Don't baby-step during this test: the squares would no
longer match their numbers.

Picking a square saves it at once (the printer must be idle): the saved Z
offset plus the square's step becomes the new saved one, through Kiln's
`SET_GCODE_OFFSET Z=` (so the console says "Z offset saved"), and the
page reads it back. A result outside Kiln's range (`min_z`..`max_z`,
-1 to 1 mm unless `local.cfg` changes them) is refused: the print start
finds the bed with the probe, so the offset is only a small correction.

Every test is printed at the values found so far: the chosen temperature,
the pressure advance, and below 80 % of the max volumetric speed once
that is known.

The retraction test retracts the way your prints will: with the printer's
own G10/G11 at each band's length when Kiln Edge sets the retraction
("Set the retraction too"), else with the moves in the file, as slicers
write them. The retraction speeds differ: G10/G11 use
`[firmware_retraction]` `retract_speed` and `unretract_speed` (35 mm/s on
the AD5X), the moves in the file 35 mm/s, 20 mm/s for TPU.

## Retraction: the printer's or the slicer's

Which retraction a print uses is decided when it is sliced:

- **As usual**, the slicer writes its own retraction moves into the file.
  The printer can't change them. The tuned value belongs in the slicer's
  filament profile (the OrcaSlicer profile Kiln Edge makes has it).
- With **Use firmware retraction**, the file has only G10 (retract) and G11
  (back), and the printer uses its own length. Switch on **Set the
  retraction too, whenever a filament is loaded** on the page, and that
  length is the one tuned for the loaded filament.

In OrcaSlicer: **Printer settings > Basic information > Advanced > Use
firmware retraction** (with Orca's Advanced settings shown). If it asks
about "Retract before wipe", answer Yes: Orca switches wiping off, which
it can't do with firmware retraction. Set it once in the printer profile; a
filament profile can't switch it on. Slice the file again.

**Several colours: use a prime tower with it.** After a colour change the
printer purges and pulls the new filament back 3 mm. A slicer with its own
retraction puts those 3 mm back; with firmware retraction the file only
says G11, which puts back one retraction length. The rest, about 2 mm, is
missing at the start of each colour, and without a prime tower that can
leave a gap in the part. So for several colours turn the prime tower on, or
leave **Use firmware retraction** off. It is the same with Kiln Edge's
switch on or off.

With the switch on:

- The length is set at the same moments as the pressure advance: a slot
  change, a print start, an auto-refill, a load from the screen. A filament
  with nothing saved gets the printer's configured length
  (`[firmware_retraction]` `retract_length`: 0.7 mm on the AD5X, or yours
  from `local.cfg`), never the last filament's.
- A length somebody else sets during a print is kept to the end of that
  print, colour changes included: the screen's Settings > Printing >
  Retraction Settings, `SET_RETRACTION` in the console or in the file. The
  console says so once. The next print start, or loading a filament with no
  print running, sets the saved one again. A length set before a print is
  replaced at its start.
- Only the length is set. The two speeds and `unretract_extra_length` stay
  what the printer or you set.
- In files with the slicer's own retraction it does nothing useful and no
  harm: a colour change to a filament with another length makes one extra
  retraction and back.

It is off by default, for new and existing users: a retraction saved
earlier was tuned for the slicer, and a file with firmware retraction would
suddenly print with another length than before. Switched off again, the
printer's configured length is put back.

**How it changes the length in the middle of a print.** `SET_RETRACTION`
makes Klipper forget that the filament is retracted, and Klipper's status
doesn't say whether it is. OrcaSlicer writes a colour change as G10, `T1`,
a travel, G11: a plain `SET_RETRACTION` after the `T1` makes that G11 do
nothing, and the print goes on short of filament. So
`_KILN_EDGE_RETRACT` sends a G10 first and looks at the extruder: Klipper
moves it only when the filament was not retracted. If it moved, G11 and the
new length. If not, the new length, a G10 with it, and the old length
forward: the filament is then exactly the new length back, Klipper knows it
is retracted, and the file's G11 brings it all back. The filament is never
pushed out past where the print left it (only an `unretract_extra_length`
of yours is, for a moment).

## Express and full, by material

Express runs the tests that change the most for that kind of filament.
Full runs all six: the first layer first (the pressure advance lines and
the tiles are one layer, so a nozzle too far or too close spoils them),
then temperature. The first layer is never in Express: it is the
printer's, not the filament's. The ranges below are what the tests
sweep. The material names come from the slot; anything not listed is
tuned as "Nylon, carbon fibre or other".

| Family | Express | Temperature sweep | Pressure advance | Retraction | Max volumetric speed |
| --- | --- | --- | --- | --- | --- |
| PLA | Pressure advance, flow | 190-230 °C | 0-0.08 | 0.2-2 mm | 8-30 mm³/s |
| Silk, matte or specialty PLA | Temperature, pressure advance, flow | 195-235 °C | 0-0.08 | 0.2-2 mm | 6-22 mm³/s |
| PETG | Pressure advance, flow, retraction | 220-260 °C | 0-0.12 | 0.4-2.4 mm | 6-24 mm³/s |
| ABS, ASA or PC | Pressure advance, flow | 230-270 °C | 0-0.08 | 0.2-2 mm | 8-26 mm³/s |
| TPU or other flexible | Max volumetric speed, flow, retraction | 200-240 °C | 0-0.1 | 0-1.2 mm | 2-12 mm³/s |
| Nylon, carbon fibre or other | Pressure advance, flow | 230-270 °C | 0-0.1 | 0.4-2.4 mm | 6-20 mm³/s |

- These types have their own temperature sweep inside their family, taken
  from the makers' data sheets and guides. The spool's label comes first.

  | Type | Sweep | Type | Sweep |
  | --- | --- | --- | --- |
  | PLA-CF | 195-235 °C | PA, nylon | 240-280 °C |
  | Wood, PLA wood | 190-220 °C | PA-CF, PA-GF | 250-290 °C |
  | PHA | 185-210 °C | PA12-CF, PAHT-CF | 260-290 °C |
  | PVA, BVOH | 190-220 °C | PA6-CF, PA6-GF | 270-300 °C |
  | PP | 210-250 °C | PET-CF | 260-300 °C |
  | PEBA | 220-250 °C | ASA | 235-275 °C |
  | PETG-CF | 225-265 °C | PC-ABS | 240-280 °C |
  | PC | 250-290 °C | PC-CF | 255-295 °C |
  | PPA, PPA-CF | 280-320 °C | PPS, PPS-CF | 300-340 °C |

- The temperature tower uses this sweep. Only when the
  temperature saved for the filament is outside it, the tower is centred on
  that one. It always stays 10 °C under the hot end's `max_temp`.
- ABS, ASA and PC: close the door or use an enclosure and let the bed heat
  fully, or the tests can lift and warp.
- TPU: everything prints slowly; express finds the melt limit first.
- Nylon and fibre-filled filament: dry the spool first, and use a hardened
  nozzle for carbon or glass fibre.

The table is in code in `python/kiln_edge_lib/materials.py`; a test checks
that this README matches it.

## Where the results go

- **Kiln Edge's own store**: Moonraker database, namespace `kiln_edge`. One
  record per filament, with values per nozzle size. The key is the slot's
  filament id when it has one (`id:<id>`), else brand, name and type
  (`name:<brand>|<name>|<type>`), else the material type alone
  (`type:PLA`). A type-only record is used for every filament of that type
  that has no record of its own. A `.` in a key becomes `_` (Moonraker's database
  reads a dot as a nested field).
- **Pressure advance in Klipper**: the plugin's macro `_KILN_EDGE_APPLY`
  holds a value for each slot. The Moonraker part keeps them up to date
  from the store, watches which slot is loaded and sets its value
  whenever that changes (any load, swap or auto-refill, from a print, the
  screen, Fluidd or Mainsail) and when a print starts. A swap holds
  Klipper's G-code queue until it ends, so the value is set right after
  it, before the print's next line. A slot with nothing saved gets the
  printer's own `[extruder] pressure_advance`.
- **Retraction in Klipper** (when switched on): the same macro holds a
  length for each slot and sets it at the same moments. The switch is kept
  in namespace `kiln_edge_printer`, key `retraction`.
- **HelixScreen**: the pressure advance is also written to HelixScreen's
  own store (`helix-screen` / `pressure_advance`), where other programs
  can read the latest results. HelixScreen itself (1.2.0-beta.1) only adds
  its own results to it and doesn't show it. Other entries there are kept.
  What it can show is a line in a slot's menu ("On the screen" below).
- **Kiln Fire** (when installed and the box is ticked): flow for the
  material type, retraction and max volumetric speed for the nozzle size,
  in Kiln Fire's `webslicer` / `tune` record. Everything else there is
  kept. After saving, a link opens Kiln Fire with a test model and the
  tuned values (Kiln Fire 0.5.0 or newer; an older one opens as usual).
- **OrcaSlicer**: the page downloads a filament profile with the tuned
  temperature, flow ratio, retraction and max volumetric speed, on top of
  Orca's own generic filament for the material (`Generic PLA @System`,
  `Generic PETG @System`, ...), which gives everything else. Import it
  with File, Import, Import Configs. Its retraction is the tuned one, right
  for files with the slicer's own retraction; with "Use firmware
  retraction" on, Orca ignores it and the printer sets the same length. The
  profile can't switch that on, it is in the printer profile. Pressure
  advance stays off in it, since the printer sets it itself. The test prints lay their lines as
  Orca does (line spacing, volumetric speed), so a flow of 100 % on a
  tile is 100 % in Orca.

- **The Z offset** (first layer test): Kiln's own saved offset
  (`save_variables` `zoffset`, the one HelixScreen shows), set through
  `SET_GCODE_OFFSET`. Kiln Edge keeps what it changed in namespace
  `kiln_edge_printer`, key `first_layer`: the last change (from, by, to,
  tile, nozzle, time) and the 10 before it. The card on the page shows the
  saved offset and the last change.

- **The picked filament** (no changer): namespace `kiln_edge_printer`, key
  `filament`.

The **Saved filaments** list on the page shows every record, and can
forget one.

## On the screen

HelixScreen 1.2 (beta 1 or newer) can show what the printer sets for a
slot: hold a filament slot, and its menu has a greyed line "Tuned values"
with, for example, "Retraction 0.35 mm, PA 0.042" under it. It is a small
HelixScreen plugin that Kiln Edge copies into the config folder
(`helixscreen/plugins/kiln-edge/`), so it needs no root and no change to
Kiln OS. HelixScreen never switches a plugin on by itself: do that once in
its own **Settings > Plugins > Kiln Edge** (not Kiln's plugin list). It
only reads and asks for no permissions. The retraction is shown only while
"Set the retraction too" is on.

`screen_menu: False` in a `[kiln_edge]` section of your `moonraker.conf`
leaves it out. It goes with Kiln Edge when that is switched off.

## Klipper side

`plugin.cfg` adds:

- `KILN_EDGE`: prints the page's link in the console.
- `_KILN_EDGE_APPLY [CHANNEL=<1-4>] [PA=0] [RESET=1]`: sets the saved
  pressure advance and, switched on, the retraction for a slot (default:
  the loaded one). `PA=0`: only the retraction. `RESET=1` (a print start):
  a retraction set by hand is no longer kept. Variables `pa1` to `pa4` and
  `retract1` to `retract4` (`-1`: nothing saved), `retraction` (1: on).
- `_KILN_EDGE_RETRACT`, `_KILN_EDGE_RETRACT_SET`: its two steps for the
  retraction ("How it changes the length" above). Variables `last` (the
  length Kiln Edge set last, `-1` none) and `held` (1: set by hand in this
  print).
- `_KILN_EDGE_Z RECORD=1` / `DELTA=<mm>`: the first layer test. RECORD
  keeps the live Z offset (variable `base`), DELTA sets `base + DELTA`
  with `SET_GCODE_OFFSET Z= MOVE=0`.

No IFS command, G10 or G11 is wrapped or replaced (up to 0.2.1 `IFS_SWAP` and
`IFS_LOAD` were, and Klipper stopped at start with the Happy Hare plugin
on).

## Who drives the IFS (AD5X)

Kiln Edge works with whichever plugin drives the IFS:

- **Kiln's IFS** (no plugin, or the `afc` plugin, which loads through
  Kiln): slots, materials and the loaded slot from `printer.ifs` and
  `printer.ifs_materials`.
- **Happy Hare** (the `happy-hare` plugin): gates 1-4 as slots 1-4, from
  Happy Hare's gate map (`printer.mmu`: material, colour, temperature,
  brand, name, spool). Happy Hare keeps no Spoolman filament id per gate,
  so a saved result is found by brand and name, else by material type.
  A test print loads its slot with `MMU_CHANGE_TOOL GATE=` before it
  starts and calls `PRINT_START` without `TOOL=`, so Happy Hare's tool map
  stays as it is.

## API

The page uses these (Moonraker's usual auth applies):

| Endpoint | What it does |
| --- | --- |
| `GET /server/kiln_edge/state` | Slots (with where their filament is), nozzle, saved values, families, what is printing |
| `GET /server/kiln_edge/plan?slot=&mode=express\|full` | The tests to run |
| `POST /server/kiln_edge/test` | Makes a test print (`{slot, test, values, centre, range, start}`); `start: true` starts it when idle and the slot has filament. In the answer, `block` says why it can't start, `warning` what to know first |
| `POST /server/kiln_edge/save` | Saves results for the slot's filament (`{slot, values, tests, webslicer}`) |
| `POST /server/kiln_edge/zoffset` | The first layer pick: the saved Z offset plus `delta` becomes the saved one (`{delta, tile, layer_height}`; idle only, `delta` within ±0.2 mm, the result inside `SET_GCODE_OFFSET`'s range) |
| `POST /server/kiln_edge/retraction` | "Set the retraction too" on or off (`{on: true\|false}`) |
| `POST /server/kiln_edge/filament` | Without a changer: the loaded filament (`{material, vendor, name, temp, bed_temp}`, or `{spoolman: true}` to follow Spoolman's active spool). It is slot 1 for the others here |
| `GET /server/kiln_edge/orca?slot=` | The slot's OrcaSlicer profile |
| `GET /server/kiln_edge/orca?key=&nozzle=` | A saved filament's OrcaSlicer profile |
| `GET /server/kiln_edge/records` | Every saved record |
| `POST /server/kiln_edge/forget` | Deletes one record (`{key}`) |

## Switching it off

`DISABLE_PLUGIN NAME=edge`. The Mainsail menu entry and the HelixScreen
line go (root script `root/uninstall.sh`); with the next Klipper start the
retraction is the printer's configured one. The saved results stay in Moonraker's database for
the next time.

## Tests

```
python3 -m unittest discover -s tests
KILN_TOOLS=<kiln-os>/tools python3 tests/test_plugin.py   # with Kiln's plugin manager
<kiln-os>/tools/check_plugin.py .
```

With `HAPPY_HARE=<kiln-happy-hare checkout>` the plugin manager test
also enables Edge together with Happy Hare. `tests/test_klippy.py` starts
Klipper itself (test mode, no printer) on Edge's `plugin.cfg` alone and
with Happy Hare's IFS macros: it needs `KLIPPY=<klipper>/klippy`,
`KLIPPY_PYTHON=` (a Python with greenlet, cffi and jinja2),
`KLIPPY_DICT=` (an MCU data dictionary, e.g. kiln-os
`klipper/mcu-dicts/<FLASHED>/mainboard.dict`) and `HAPPY_HARE=`; without
them it is skipped. `tests/test_retraction_klippy.py` prints files with
firmware retraction on Klipper and checks the filament's position at every
extrusion (the same variables without `HAPPY_HARE`; with `KILN_HOST=` and
`KILN_CONFIG_DUMP=` on kiln-host too). `tests/test_onespool_klippy.py` prints every test on Klipper with the
configs of the printers without a changer (the same variables without
`HAPPY_HARE`; the configs are those of the kiln-os that `KLIPPY_DICT` or
`KILN_TOOLS` is in). `tests/test_screen.py` runs the
screen's line with `LUA=<a Lua 5.4 interpreter>`.

## Licence

GPL-3.0, see `LICENSE`.
