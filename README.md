# Phosphor Deck

Retro spaceship monitoring screens, rendered in Python as glowing vector graphics on a simulated CRT.

![All eleven panels and the boot screen](docs/images/contact_sheet.jpg)

Phosphor Deck draws the status displays of a fictional deep-space freighter: propulsion, power, navigation, life support, a hypersleep bay and more. Each panel is a 10-second loop with a small story of its own: a fault appears, the ship reacts, things return to normal. The loops repeat without a visible jump, so you can chain them into videos of any length, from a 30-second clip to an hour of ambient footage.

Everything is drawn from code, with no image assets. Wireframes, text and gauges are drawn as lines, then passed through a CRT simulation: phosphor afterglow, bloom, scanlines, a rolling refresh bar, slight flicker, grain and curved glass.

## Contents

- [Panels](#panels)
- [Transition clips](#transition-clips)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Rendering on all cores](#rendering-on-all-cores)
- [Making a long video](#making-a-long-video)
- [Mission day and ship time](#mission-day-and-ship-time)
- [Checking the loops](#checking-the-loops)
- [How it works](#how-it-works)
- [Writing your own panel](#writing-your-own-panel)
- [Project layout](#project-layout)
- [Credits](#credits)
- [License](#license)

## Panels

| Script | Panel | Story in the loop |
|---|---|---|
| `ship_status.py` | Device status | Diagnostic scan of the ship; coolant loop B loses pressure, flow is rerouted, pressure recovers |
| `navigation.py` | Navigation | Terrain flyover; the ship drifts off track, a course-correction burn brings it back |
| `propulsion.py` | Propulsion | Main engine start-up, burn and shutdown; turbopump vibration during the burn |
| `power.py` | Power | Bus A overloads, generator 1 trips, the bus tie closes, the battery helps out, then recovery |
| `aocs.py` | Attitude control | Slew to a target; a reaction wheel saturates and thrusters unload it; slew back |
| `thermal.py` | Thermal | Eclipse, sunrise, a radiator overheats, radiators rotate edge-on, heaters back on in shadow |
| `life_support.py` | Life support | Watch crew meets in the mess, CO₂ rises, the scrubber swaps beds and regenerates |
| `comms.py` | Communications | Antenna search, signal lock, a fade, a priority message, acknowledgement, loss of signal |
| `data_handling.py` | Data handling | Particle event, memory bank fault, data moved to the spare bank, test, restore |
| `collision.py` | Collision avoidance | New debris contact on a collision course; avoidance burn moves the miss distance out of the keep-out zone |
| `crew_status.py` | Crew status | Hypersleep bay; one sleeper develops an irregular heartbeat, the pod stabilises it |

The panels share one story world, defined once in `WORLD` at the top of `crtlib.py`: the ship's name, the mission day and ship time, and the crew of seven, of whom three are awake on watch and four are in hypersleep. Every panel that shows one of these reads it from there.

<p>
<img src="docs/images/ship_status.jpg" width="49%" alt="Device status">
<img src="docs/images/navigation.jpg" width="49%" alt="Navigation">
<img src="docs/images/propulsion.jpg" width="49%" alt="Propulsion">
<img src="docs/images/power.jpg" width="49%" alt="Power">
<img src="docs/images/aocs.jpg" width="49%" alt="Attitude control">
<img src="docs/images/thermal.jpg" width="49%" alt="Thermal">
<img src="docs/images/life_support.jpg" width="49%" alt="Life support">
<img src="docs/images/comms.jpg" width="49%" alt="Communications">
<img src="docs/images/data_handling.jpg" width="49%" alt="Data handling">
<img src="docs/images/collision.jpg" width="49%" alt="Collision avoidance">
<img src="docs/images/crew_status.jpg" width="49%" alt="Crew status">
<img src="docs/images/no_signal.jpg" width="49%" alt="No signal">
</p>

## Transition clips

| Script | Length | What it does |
|---|---|---|
| `boot.py` | 10 s, once | Display fades in; cold start with memory test, subsystem check and the ship wireframe drawing itself, then *ALL SYSTEMS READY* |
| `channel_switch.py` | 0.8 s, once | Quiet switch between two panels: two brightness dips, a short blank, the new panel redrawn top to bottom |
| `no_signal.py` | 10 s loop | Dark screen with a blinking *NO SIGNAL* message and a retry counter |
| `power_off.py` | 2.5 s, once | The panel fades out to a dark screen |

![Boot sequence](docs/images/boot.jpg)

The screen switch and the power-off fade continue the panels exactly where their loops start or end, so the joins are invisible:

```
python channel_switch.py --from navigation --to collision
python no_signal.py --source "COMMUNICATIONS"
python channel_switch.py --from comms --to no_signal --source "COMMUNICATIONS"
python power_off.py --from ship_status
```

## Requirements

- macOS or Linux
- Python 3.10 or newer
- [ffmpeg](https://ffmpeg.org/) on your `PATH`
- NumPy, OpenCV (headless) and Pillow (see `requirements.txt`)

The scripts use system fonts: Helvetica and Menlo on macOS, Liberation Sans and DejaVu Sans Mono on Linux. To use other fonts, edit `FONT_FILES` at the top of `crtlib.py`.

## Installation

```
git clone https://github.com/stefanomattia/phosphor-deck.git
cd phosphor-deck
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
brew install ffmpeg            # macOS; on Debian/Ubuntu: sudo apt install ffmpeg
```

Check the setup:

```
python -c "import numpy, cv2, PIL; print('ok')"
ffmpeg -version | head -1
```

## Quick start

Render a single frame to see what a panel looks like:

```
python thermal.py --at 4            # writes preview.png (the frame at t = 4 s)
```

Render the full 10-second loop:

```
python thermal.py                   # writes thermal.mp4 (1920x1080, 30 fps)
```

Every script accepts the same options:

| Option | Meaning |
|---|---|
| `--at T` | Render one PNG at time `T` seconds instead of a video |
| `--out FILE` | Output file name (default: `preview.png` or `<script>.mp4`) |
| `--fps N` | Frame rate (default 30) |
| `--frames A:B` | Render only frames `A` to `B`, e.g. to split a long render |
| `--preset NAME` | x264 preset; `ultrafast` encodes faster but makes bigger files |
| `--crf N` | x264 quality, default 17; higher numbers give smaller files (23 is still good) |
| `--draft` | Half-size 960x540 output for quick previews, about 3x faster; files end in `_draft` |
| `--day N` | Mission day shown on the panels (default 211) |
| `--time HH:MM` | Ship time shown on the panels (default 14:27) |

A script refuses to overwrite an existing video. Delete the file or pass another `--out` name. A video only appears once it is complete, so stopping a render never leaves a half-written file.

On one CPU core a frame takes roughly 0.3 to 0.5 seconds, so a 10-second loop takes 2 to 3 minutes. To use all cores, see the next section.

## Rendering on all cores

`render_parallel.py` renders one clip on all CPU cores. Put it in front of any render command:

```
python render_parallel.py thermal.py                                  # writes thermal.mp4
python render_parallel.py channel_switch.py --from power --to thermal --out sw.mp4
python render_parallel.py navigation.py --draft                        # quick half-size preview
python render_parallel.py thermal.py --jobs 4                          # limit to 4 workers
```

The clip is split into one frame range per worker. Each worker rebuilds the phosphor afterglow from the 12 frames before its range, so the pieces join without a visible seam, and they are then joined without re-encoding. All the script's own options (`--from`, `--to`, `--source`, `--day`, `--time`, `--draft`, `--crf`, ...) pass straight through.

To see the speed-up on your machine:

```
time python thermal.py --out bench_single.mp4
time python render_parallel.py thermal.py --out bench_parallel.mp4
rm bench_*.mp4
```

## Making a long video

`make_timeline.py` plans a video of any length and writes everything you need to render and edit it:

```
python make_timeline.py --minutes 40
```

| File | Content |
|---|---|
| `timeline_40min.csv` | Edit list: start, end, clip, number of repeats, duration and a note for every segment |
| `render_40min.sh` | Commands that render every clip the plan needs, each on all CPU cores |
| `timeline_40min_concat.txt` | ffmpeg concat list for a rough cut of the whole timeline |

Render the clips, then make a rough cut to check the result:

```
caffeinate -i bash render_40min.sh 2>&1 | tee render.log     # caffeinate keeps a Mac awake; omit it on Linux
ffmpeg -f concat -safe 0 -i timeline_40min_concat.txt -c copy rough_cut_40min.mp4
```

The render script skips clips that already exist, so you can stop it and run it again later: an interrupted clip is never left half-written. To keep some cores free, set the number of workers: `JOBS=4 bash render_40min.sh`.

For a quick look at a whole plan first, add `--draft`. That gives half-size clips with names ending in `_draft`, kept apart from the final ones:

```
python make_timeline.py --minutes 40 --draft
bash render_40min_draft.sh
ffmpeg -f concat -safe 0 -i timeline_40min_draft_concat.txt -c copy rough_cut_40min_draft.mp4
```

### A 5-minute video

The same steps with a 5-minute plan. It shows every panel at least once, for 20 to 30 seconds each, with two short NO SIGNAL dropouts, and needs 28 clips:

```
python make_timeline.py --minutes 5
caffeinate -i bash render_05min.sh 2>&1 | tee render.log
ffmpeg -f concat -safe 0 -i timeline_05min_concat.txt -c copy rough_cut_05min.mp4
```

That's about 4,600 frames: roughly 30 minutes on a single core, and much less with several cores (the benchmark above shows the speed-up on your machine). A 5-minute plan uses the same panel clips as the 40-minute one, so once one of them is rendered, the other only needs a few extra transitions.

### Other lengths

Other lengths work the same way. Clips are shared between plans, so a second plan only renders the few transitions it doesn't have yet.

```
python make_timeline.py --minutes 5                  # every panel once, about 20 s each
python make_timeline.py --minutes 5 --min-loops 1    # 10 s visits, faster pace
python make_timeline.py --minutes 12 --name teaser   # custom file names
```

To change the order of the panels, their share of screen time or the NO SIGNAL interruptions, edit the `PLAN` list at the top of `make_timeline.py`.

## Mission day and ship time

The clocks on the panels show hours and minutes with a blinking colon. Minutes don't advance within a 10-second loop, so a clip can repeat for as long as you like without its clock jumping back.

To show a later time in a later part of a long video, render a second copy of a clip with `--day` and `--time`:

```
python navigation.py --time 15:10 --out navigation_1510.mp4
python crew_status.py --day 212 --time 06:45 --out crew_status_d212.mp4
```

Everything that depends on the clock follows: mission elapsed time, how long the watch crew has been awake, system uptime and the date of the next revival. To change the defaults, the ship's name or the crew, edit `WORLD` at the top of `crtlib.py`.

## Checking the loops

`check_seams.py` makes sure no readout jumps at the loop point. It reads every number each panel draws in each frame and compares the change across the loop point with the largest change the same readout makes anywhere inside the loop:

```
python check_seams.py                 # all panels, about a minute each
python check_seams.py thermal comms   # only these
```

Each panel prints `OK` or `FAIL`, with the readouts that jump. Run it after changing a panel. Story events that restart with the loop, like a sequence going from *DONE* back to *PENDING*, change text rather than numbers, so they are not reported.

## How it works

- **Frames are pure functions of time.** Each panel has a `draw(u)` function, where `u` goes from 0 to 1 over the loop. Nothing is carried from one frame to the next, so any frame can be rendered on its own.
- **Seamless loops.** All motion uses whole numbers of cycles per loop. Moving flow lines (`flow_phase`) are corrected so the dashes line up at the loop point. Clocks show hours and minutes only, and counters reset at the start of their next event rather than at the loop point. `check_seams.py` tests this.
- **Four phosphor layers.** Drawing happens in four greyscale layers (blue, green, amber, red) at twice the final resolution, then the layers are mixed into colour.
- **CRT pipeline (`crtlib.CRT`).** Phosphor afterglow carried from frame to frame, two-scale bloom, scanlines, a rolling refresh bar, flicker, grain, curved glass, vignette and a faint glass reflection. It takes about 80% of the render time, drawing the other 20%. Because the afterglow depends on earlier frames, every render first warms up with the 12 frames before its start.
- **Output.** Frames are piped as raw RGB into ffmpeg and encoded as H.264 (`yuv420p`, CRF 17 by default). `render_parallel.py` runs several renders side by side, each limited to one thread, and joins their output.

## Writing your own panel

A new panel only needs a `draw(u)` function. `crtlib.py` provides the screen layout, the drawing tools and the renderer.

```python
from crtlib import *

SECONDS = 10


def draw(u):
    pen = Pen()
    w = TAU * u                                      # use whole multiples of w for seamless loops
    pen.ellipse(700, 380, 120 + 20 * sin(2 * w), 120, "green", 0.9, 2.0)
    clip_view(pen)                                   # keep the main display inside its box
    layout(pen, u, "MY PANEL", "ALL NOMINAL", "normal", "SYS :1:")
    field(pen, u, 156, "TEMPERATURE", [f"{20 + 2 * sin(w):4.1f} C"])
    return pen


if __name__ == "__main__":
    run(draw, "my_panel", SECONDS)
```

Useful building blocks in `crtlib.py`:

- **Layout:** `layout`, `clock_box`, `field`, `block_gauge`, `table`, `log`, `bits`
- **Instruments:** `strip`, `dial`, `vbar`, `hbar`
- **Flow and 3D:** `dashes`, `flow_phase`, `proj`, `wire`, `rotate`, `draw_edges`, `ship_model`
- **Story world:** `WORLD`, `ship_time`, `mission_elapsed`, `since_revival`
- **Helpers:** `step`, `smooth`, `frac`, `blink`

The existing panels show how to use each of them.

## Project layout

```
phosphor-deck/
├── crtlib.py            shared library: drawing, layout, CRT pipeline, renderer
├── ship_status.py       \
├── navigation.py         |
├── propulsion.py         |
├── power.py              |
├── aocs.py               |
├── thermal.py            |  panels (10 s seamless loops)
├── life_support.py       |
├── comms.py              |
├── data_handling.py      |
├── collision.py          |
├── crew_status.py       /
├── boot.py              \
├── channel_switch.py     |  transition clips
├── no_signal.py          |
├── power_off.py         /
├── make_timeline.py     plans a video of any length
├── render_parallel.py   renders one clip on all CPU cores
├── check_seams.py       checks that no readout jumps at the loop point
├── docs/images/         screenshots used in this README
├── requirements.txt
├── CHANGELOG.md
├── ROADMAP.md
└── LICENSE
```

All scripts must stay in the same folder: the panels import `crtlib.py`, and the transitions load the panel scripts by name.

## Credits

The visual style is inspired by the vector CRT displays of late-1970s science fiction, especially the ship screens in *Alien* (1979). This is an independent fan project, not affiliated with or endorsed by the film's rights holders.

## License

[MIT](LICENSE).
