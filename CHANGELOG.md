# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [1.1.0] - 2026-12-30

Long-video polish: a looped clip no longer shows anything that betrays the loop.

### Added
- `WORLD` in `crtlib.py`: one place for the ship's name, mission day, ship time, crew and watch roster. Panels read from it instead of hard-coding their own values.
- `--day` and `--time` options on every script, to show a later mission day or ship time in later parts of a long video.
- `check_seams.py`: reports any readout that jumps at the loop point.
- The ship's name, MV KESTREL, on the boot screen.

### Changed
- Clocks show hours and minutes with a blinking colon instead of running seconds: device status, navigation, power, life support, data handling and crew status.
- Device status: original labels in place of ones taken from film screenshots; device table values now match the other panels (coolant pressure, scrubber cartridge, nitrogen tank, reactor output, heading).
- Navigation: fuel and oxidiser in whole percent; the burn's delta-v is shown until the next ignition instead of a running total.
- Counters reset at the start of their next event instead of at the loop point: attitude control thruster pulses, collision avoidance delta-v.
- NO SIGNAL counts its retries as a cycle of five (`ATTEMPT 1/5` to `5/5`).
- Propulsion: the sequence clock blanks after the engine is safed, so the next countdown starts cleanly.

### Fixed
- 21 readouts that jumped at the loop point on 11 of the 12 looping screens, including system counters, Doppler and range on communications, and the scrolling bit streams on every panel.

## [1.0.0] - 2026-12-30

First public release.

### Added
- `crtlib.py`: shared library with the layered vector pen, panel layout (frame, title, status box, sidebar fields, tables, log, gauges, dials, strip charts), moving flow lines, 3D wireframe projection, the shared ship model, the CRT pipeline (afterglow, bloom, scanlines, rolling bar, flicker, grain, curved glass, vignette) and the command-line renderer.
- Eleven panels, each a seamless 10 s loop with its own short story: device status, navigation, propulsion, power, attitude control (AOCS), thermal, life support, communications, data handling, collision avoidance and crew status.
- Four transition clips in a quiet computer-display style: boot sequence, screen switch between any two panels, NO SIGNAL screen and power-off fade.
- `make_timeline.py`: builds an edit timeline of any length, with the matching render script and an ffmpeg concat list for a rough cut.
