# Virtual Player & Bundles (2026-12-05)

No book text in this file. Numbers are observed unless marked *(assumed)*.

## Flow

Instead of rendering a 40–90 MB baked MP3 per interleaved chapter, `batkol.interleaved` packs an
uncompressed `ZIP_STORED` bundle (`<name>.zip`) containing:

- `<name>.json` (~70 KB): unit `[start, end]` timestamps, per-source LUFS gain, defaults, and book text.
- The chapter's original source audio (`nl_<chapter>.opus`, `en_<chapter>.opus`), untouched (no re-encoding).

Open the offline-first PWA (`batkol/pwa/`, hosted with zero user data at
`https://gilan6.github.io/batkol/`) and import `<name>.zip` once. The PWA slices audio straight into
IndexedDB with zero RAM copy and works offline (including screen-off playback).

```bash
uv run python -m batkol.interleaved b2ch07                # default: <name>.zip bundle (~15 s)
uv run python -m batkol.interleaved b2ch07 --mp3          # legacy baked MP3 (~5 min)
uv run python -m batkol.bundle interleaved b2ch07          # bundle an existing build from units.json
uv run python -m batkol.bundle serve --dir DIR --port 8765  # local Range server for batkol/pwa/
bash scripts/deploy_pwa.sh                                # publish batkol/pwa/ to gh-pages
```

## Measured Comparison (`b2ch07`, 231 units, 102 min virtual)

| Metric | Baked MP3 (`--mp3`) | Bundle (default) |
|---|---|---|
| Output size | 71 MB (`hp2_ch07.mp3`) | **27.47 MB** (`hp2_ch07.zip`: 7.17 NL + 20.23 EN + 74 KB JSON) |
| Build time (after indexes) | 4.9 min | **~15 s** (two `ffmpeg ebur128` passes + `ZIP_STORED` pack) |
| Audio generation loss | Re-encoded to 96 kbps MP3 | None (original `.opus`) |
| Speeds, pattern & text | Fixed at render time | Live full-chapter scrubber, presets + drag-and-drop custom blocks, text blur/peek |

## Player Notes (`batkol/pwa/`)

- **Persistent state:** IndexedDB (cached bundles, positions, presets/custom blocks, starred units) with
  `localStorage` fallback and JSON export/import. Cookies are not used.
- **Direct vs WebAudio:** defaults to **Audio: Direct** (native `<audio>` playback; balances NL/EN
  loudness by attenuating the louder track via `.volume`) to avoid Android's `createMediaElementSource` +
  `playbackRate` resampling clicks. Switch to **Audio: WebAudio** in Controls for `+dB` boost + limiter.
- **Screen-off:** loops a tiny silent WAV `<audio>` keep-alive during pauses and updates MediaSession
  lock-screen text/position. Controls include a Diagnostics line (`screen-off` clips, max cut overshoot,
  max pause drift, slow seeks).
