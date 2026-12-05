# Virtual Player & Bundles (2026-12-05)

No book text in this file. Numbers are observed unless marked *(assumed)*.

## Flow

Both interleaved chapters (`batkol.interleaved`) and Pimsleur-style lessons (`batkol.lesson`) default to
uncompressed `ZIP_STORED` bundles played in the offline-first PWA (`batkol/pwa/`, hosted with zero user
data at `https://gilan6.github.io/batkol/`). Pass `--mp3` to either command for a legacy baked MP3.

- **Interleaved chapter (`<name>.zip`):** `<name>.json` (~74 KB) + original `nl_<ch>.opus` and
  `en_<ch>.opus` (no re-encoding).
- **Lessons (`<ch>_sources.zip` once + `<lesson>.zip` per lesson):**
  - `<ch>_sources.zip` (~32.7 MB once per chapter): `nl_<ch>.opus` + `en_<ch>.opus` + shared `frames.opus`
    (183 KB holding all passed Dutch/English Pimsleur prompt takes, leveled to −18 LUFS).
  - `<lesson>.zip` (~538 KB per lesson): manifest JSON + `<lesson>_extras.opus` packing Piper TTS glosses,
    10 ms-faded in-speech buildup/part cuts, and `ffmpeg atempo=0.8` first-play clips (`baked_speed`,
    played at native `1.0×` for click-free slow audio). Normal pause-bounded clips stream from the cached
    chapter `.opus` files.

```bash
uv run python -m batkol.interleaved b2ch07                # default: <name>.zip bundle (~20 s)
uv run python -m batkol.lesson batkol/lessons/lesson09.json ~/work/lesson09  # default: lesson09.zip (~15 s)
uv run python -m batkol.bundle sources ch01 --out ~/work/bundles            # one-time shared chapter+frames pack
uv run python -m batkol.bundle lesson lesson09            # bundle an existing lesson sidecar
uv run python -m batkol.bundle interleaved b2ch07         # bundle an existing chapter from units.json
uv run python -m batkol.bundle serve --dir DIR --port 8765                  # local Range server for batkol/pwa/
bash scripts/deploy_pwa.sh                                # publish batkol/pwa/ to gh-pages
```

## Measured Comparison

| Output | Baked MP3 (`--mp3`) | Bundle (default) | Ratio |
|---|---|---|---|
| `hp2_ch07` (231 units, 102 min) | 71 MB (4.9 min) | **27.47 MB** (19.8 s) | **2.6× smaller, ~15× faster** |
| `lesson09` (277 steps, 34 min) | 24 MB | **538 KB** (+ 32.7 MB `ch01_sources.zip` shared across all ch. 1 lessons) | **~45× smaller per lesson** |

## Player Features (`batkol/pwa/`)

- **Persistent state:** IndexedDB (cached bundles, shared chapter/frame audio preserved on lesson delete,
  positions, presets, starred items) with `localStorage` fallback and JSON export/import. No cookies.
- **Audio modes:** defaults to **Audio: Direct** (native `<audio>`, loudness balanced via `.volume`
  attenuation) to avoid Android `createMediaElementSource` + `playbackRate` clicks; toggle **Audio: WebAudio**
  in Controls for `+dB` boost + peak limiter.
- **Hands-free / earbud controls (MediaSession):**
  - **Play / Pause (2-tap):** detects external Android pauses (navigation prompts, calls) and auto-rewinds
    to the start of the current unit on resume (after an interruption or pause > 2.5 s).
  - **Prev (3-tap left):** 1st press replays the current unit/step from the start; 2nd press within 5 s
    jumps to the previous unit/step.
  - **Next (3-tap right):** skips the remaining silence pause during a lesson, or jumps to the next unit/step.
  - **Auto-next queue:** plays a gentle chime on completion and automatically starts the next cached item.
- **Controls:** full-chapter/lesson scrubber, preset patterns + saved named custom drag-and-drop speed/order
  blocks, text blur/peek, optional Wake Lock, and screen-off Diagnostics.
