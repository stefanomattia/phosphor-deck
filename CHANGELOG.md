# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-30

First public release.

### Added
- `crtlib.py`: shared library with the layered vector pen, panel layout (frame, title, status box, sidebar fields, tables, log, gauges, dials, strip charts), moving flow lines, 3D wireframe projection, the shared ship model, the CRT pipeline (afterglow, bloom, scanlines, rolling bar, flicker, grain, curved glass, vignette) and the command-line renderer.
- Eleven panels, each a seamless 10 s loop with its own short story: device status, navigation, propulsion, power, attitude control (AOCS), thermal, life support, communications, data handling, collision avoidance and crew status.
- Four transition clips in a quiet computer-display style: boot sequence, screen switch between any two panels, NO SIGNAL screen and power-off fade.
- `make_timeline.py`: builds an edit timeline of any length, with the matching render script and an ffmpeg concat list for a rough cut.
