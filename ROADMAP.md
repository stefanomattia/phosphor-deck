# Roadmap

Planned improvements for Phosphor Deck, in the order they will be done. Each release builds on the one before it.

| Release | Theme | Main result | Size |
|---|---|---|---|
| 1.1.0 | Long-video polish | No visible jumps or borrowed labels in long edits | Done |
| 1.2.0 | Faster rendering | Renders use every CPU core; quick draft previews | Done |
| 1.3.0 | Variants and longer loops | Long videos stop repeating the same 10 s event | Large |
| 1.4.0 | Sound | Every clip gets a matching, seamless audio track | Medium |
| 2.0.0 | Packaging | Installable package, bundled fonts, automatic tests | Large |

Sizes are rough: small is a session or two, large is several.

---

## 1.1.0 - Long-video polish (released)

**Goal:** a looped clip should show nothing that betrays the loop.

- [x] **Clocks that wrap cleanly.** Sidebar clocks currently jump back 10 s at every loop (device status, navigation, life support, data handling, crew status). Replace them with readouts that repeat a whole number of times per loop, or freeze the slow digits.
  *Done when:* the last frame and the first frame of every panel show the same clock values.
- [x] **Shared `WORLD` block in `crtlib.py`.** One place for mission day, ship time, ship name, crew list and which crew are awake. Panels read from it instead of hard-coding their own values.
  *Done when:* changing the mission day in `WORLD` changes it on every panel.
- [x] **Original labels in `ship_status.py`.** Replace *L.A.V.*, *SED RATE*, *SECT.*, *FFS-N*, *AUTODECOUNT* and *SYSTEM # 4*, which come from film screenshots.

## 1.2.0 - Faster rendering (released)

**Goal:** make extra variants and long videos cheap to render. Comes before 1.3.0 for that reason.

- [x] **`render_parallel.py`.** Split a clip into one frame range per CPU core with `--frames A:B`, render them at the same time, and join them with `ffmpeg -c copy`. The afterglow warm-up (now 12 frames) keeps the joins invisible.
  *Verified:* right frame count, frames in order, no seam (lossless comparison with a single render).
  *Measured* on a 14-core Mac: a 10 s panel renders in 6.6 s with 6 workers, against 19.9 s for a normal render (3.0×). Beyond 6 workers there is no further gain.
- [x] ~~**Static layer cache.**~~ Replaced by a faster CRT step: profiling showed drawing is only about 20% of the frame time. The CRT step is now 25-30% faster on one core, with pixel-identical output.
- [x] **`--draft` option.** Renders at 960x540, about 3x faster per frame.
- [x] **Render script uses the parallel renderer.** `make_timeline.py` writes `render_*.sh` with `render_parallel.py` calls, and `--draft` plans for quick rough cuts.

## 1.3.0 - Variants and longer loops

**Goal:** a 40-minute video without the same event repeating fifteen times in a row.

- [ ] **`--seconds N` option.** Longer loops in which the event plays once and the rest of the loop stays calm and nominal, rather than slowing all motion down.
  *Done when:* `python thermal.py --seconds 30` gives a seamless 30 s loop with one 10 s event.
- [ ] **`--variant N` option.** A different random seed and a different event per variant, for example *generator 2 trips* instead of generator 1 on the power panel.
  *Done when:* every panel has at least two variants, all seamless.
- [ ] **Timeline uses variants.** `make_timeline.py` alternates variants and loop lengths, and the screen switch accepts `--from-variant` and `--to-variant`.

## 1.4.0 - Sound

**Goal:** the video sounds like a working ship computer. Generated with NumPy only, with no audio files in the repo.

- [ ] **Audio per clip.** Each script writes a WAV next to its video: a low CRT hum, soft clicks as the log types, and alarm tones on red events, all timed from the event times already in the code.
  *Done when:* the audio loops without a click at the seam and matches the video length exactly.
- [ ] **Transitions with sound:** a relay click on the screen switch, a power-down hum on the fade-out, a start-up tone on boot.
- [ ] **Timeline audio.** `make_timeline.py` joins the audio together with the video in the rough cut.
- [ ] **`--mute` option** for clips without sound.

## 2.0.0 - Packaging

**Goal:** a project anyone can install and contribute to. Major version because the commands change.

- [ ] **Package layout.** Panels in `phosphor_deck/panels/`, one entry point: `python -m phosphor_deck render thermal`. The old per-script commands stay as thin wrappers for one release.
- [ ] **`pyproject.toml`**, so the project installs with `pip install -e .`.
- [ ] **Bundled fonts.** IBM Plex Sans and IBM Plex Mono (SIL Open Font License, licence file included), so renders look identical on macOS and Linux.
- [ ] **Automatic tests.** A smoke test that renders one frame from every panel and transition, run by GitHub Actions on every push.
- [ ] **More output options:** `--scale 2` for 4K, `--palette amber` or `green` for single-colour terminals, `--codec prores` for smoother editing.

---

## Ideas not scheduled yet

- Animated GIF or WebM previews in the README
- More panels: radiation and environment, docking
