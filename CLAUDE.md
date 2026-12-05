# Batkol

Pimsleur-style Dutch lessons and interleaved audiobooks, cut from the Harry Potter audiobooks:
- Dutch: one narrator, Jan Meng.
- English: Audible full cast.
- Instruction phrases ("frames"): Pimsleur Dutch I.

## What goes in this repo (it is public)

This repo is the product: code that runs, docs on how to use it, and the measured results behind its
defaults. Plans, experiments in progress, build journals, TODOs and anything about the user, their machine or
accounts go in `private/` (git-ignored here; tracked only in the private workspace repo). For example:
- `docs/asr.md`, what the ASR settings do and the numbers behind them: here.
- A plan of subtitle formats to try, or a TODO list of drill types: `private/docs/`.
- A chapter's build journal (timings, levels, what broke): `private/docs/`; the fix it led to: here.

- Commit messages are public too. Publishing here needs the user's OK each time; the private repo may be
  pushed at will.
- Git hooks block personal data in commits and pushes. Enable them once per clone:
  `git config core.hooksPath scripts/hooks`. Never bypass them: fix the hit or ask the user.
- Rewriting public history needs the user's OK.

Private notes, where present: @private/CLAUDE.md

## Where it runs

Linux or WSL2 (x86_64), 16 GB RAM: torch on the CPU; ASR is Parakeet (whisper.cpp's `parakeet-cli`; a Windows
build uses the GPU from WSL2, `docs/asr.md`). Setup and verification: `docs/setup.md`.
- The repo and `~/work` live in the Linux filesystem, never under `/mnt` (slow).
- `~/work` persists between sessions. Seed it once from Drive:
  ```bash
  bash scripts/restore_state.sh [chapter ...]   # ~/work from gdrive:batkol-out/state + inputs from gdrive:batkol
                                                # (chapter ids in batkol/sources_local.py; default ch01)
  ```
  After that, don't restore per session: it would only re-copy what is already there.
- Drive: `gdrive:` is an rclone remote for Google Drive. It is slow: never a working directory; inputs are
  copied to `~/work` first. Write only inside `gdrive:batkol-out/`; `gdrive:batkol/` is read-only input.
  Never delete anything on Drive.
- Long runs need the machine awake: WSL stops when Windows sleeps.

## Where things live

| What | Where | In git? |
|---|---|---|
| Code, docs, lesson specs (book-token ranges, no text) | this repo | yes |
| Inputs: audiobooks, EPUBs, Pimsleur | `gdrive:batkol/` (read-only); paths in `batkol/sources_local.py` (git-ignored; template `sources_local.example.py`) | never |
| State: indexes, stage caches, clip bank, repaired text | `~/work`, backed up to `gdrive:batkol-out/state/` | never |
| Listening outputs (`.zip` bundles for interleaved chapters and lessons; `--mp3` optional) | `gdrive:batkol-out/HP/{lessons,book1,book2}/`, `gdrive:batkol-out/50l/lessons/` | never |
| Offline PWA player (`batkol/pwa/`, hosted zero-data at `https://gilan6.github.io/batkol/`) and legacy MP3 viewer (`batkol/viewer.html`) | `gh-pages` branch (`scripts/deploy_pwa.sh`); `gdrive:batkol-out/viewer.html` | yes |
| Listening tests, with their clip lists and instructions | `gdrive:batkol-out/HP/listening/` (a subfolder per experiment) | never |
| Their metadata: sidecar JSON, TSV, reports, READMEs | `gdrive:batkol-out/HP/meta/` and `50l/meta/`, one folder per lesson or chapter | never |

- **No book text, audio or transcripts in git.** Write to Drive only inside `gdrive:batkol-out/`.
- Put outputs on Drive with `bash scripts/publish.sh AUDIO_DIR META_DIR FILE...`: audio files go to
  AUDIO_DIR, every other file to META_DIR, so the audio folders never hold anything else.
- **Lesson folders hold only the lessons** (the Pimsleur-style drills). Replaced versions go to
  `HP/archive/lessons/`.
- **Listening tests go in a `listening/` folder**, never next to lessons or chapters. Builds write them to
  `<out>/listening/`, standalone tests to `~/work/listening/<test>/`. On Drive each sits in `HP/listening/`
  with its clip list; its instructions go in `HP/listening/README.md`.
- After any costly step (audio pass, model pass, lesson build, verdicts), run `bash scripts/backup_state.sh`.
  It saves every costly byproduct to `gdrive:batkol-out/state/`. The local disk is the only live copy,
  so this is the off-site backup. Never recompute what is already in `~/work`.

## Flow v2: one analysis pass per source, then only planning and cutting

See `docs/flow_v2.md` for the reasons, with data.

1. **Index** (`batkol/index.py`), once per audio file:
   - ASR transcript (Parakeet; chapters before 2026-11-18 keep their whisper transcripts) plus CTC (MMS_FA) alignment;
   - diff against the book;
   - energy pause map → `~/work/index/<key>.json`.

   It records words (timings, scores, status vs the book), boundaries (pause, cut points,
   onset cut) and unindexed sound.
2. **Plan:** pairing (LaBSE), chunks, items as book-token ranges, schedule.
   Pure computation on indexes; no ASR.
3. **Cut and pack:** index lookups (`batkol/lesson.py`, `batkol/interleaved.py`, `batkol/bundle.py`,
   `docs/virtual_player.md`). Both interleaved chapters and lessons default to uncompressed `ZIP_STORED`
   bundles (`<name>.zip`) played offline in `batkol/pwa/` (`https://gilan6.github.io/batkol/`), with
   full-chapter/lesson scrubbing, hands-free earbud/interruption controls, custom speed/order blocks and
   text reveal; `--mp3` renders legacy baked MP3s with ID3 timed text (`batkol/subtitles.py`, `viewer.html`).
   Lessons continue in chapter order and reuse one shared `<ch>_sources.zip` (`nl`/`en` `.opus` + 183 KB
   `frames.opus`), packing only TTS glosses, 10 ms-faded in-speech cuts and `atempo` 0.8× first-plays into
   each ~500 KB `<lesson>.zip`. Reviews come from the learner state (`batkol/learner.py`,
   `~/work/learner/state.json`; one lesson per day assumed). Lesson pauses are reaction time plus 1.3 × the
   narrator's length (no cap); the first play of a new item or part is at 0.8×, pitch kept. Frames are
   Pimsleur's own prompts: "Hoe zegt u?", "Probeer te zeggen" and "Zeg" in turn for "How do you say",
   "Luister en herhaal" (Pimsleur lessons 29–30, takes that passed a listening check), "Do you remember how
   to say" in English; a spec's `"frames": "en"` keeps all three English (lessons 1–8 were built that way).
   Levels (`batkol/build.py`): every source to -18 LUFS (sprites & MP3s leveled with per-utterance trim +
   -1 dBFS limiter; streamed chapter sources balanced via manifest gains).
4. **QA:** listening verdicts (gate builds) and sampled re-transcription (measures the
   index, never gates), both in `~/work/bank/spans.jsonl` (`batkol/clipbank.py`).

## Commands

```bash
# A new chapter's interleaved audiobook: one audio pass per source,
# then cutting only. Register it in batkol/sources_local.py; the id's ch<number> picks the EPUB chapter.
# BATKOL_THREADS = physical cores (ASR; default 4); append each run to ~/work/logs/<chapter>.log (live bars: tail -f).
bash scripts/chapter.sh b2ch02                          # every step below back to back (resumable)
uv run python -m batkol.sources fetch b2ch02            # resolve Drive paths, download audio + EPUBs
uv run python -m batkol.analyze b2ch02 nl --slice 60    # time a slice first (working rule)
uv run python -m batkol.analyze b2ch02 nl --stop-after asr   # Parakeet ASR (~0.1x the audio length on the iGPU)
uv run python -m batkol.edition b2ch02 nl               # audiobook vs EPUB(s): picks the text, decides book|reconcile|stop
uv run python -m batkol.analyze b2ch02 nl               # emissions + alignment + gap pass + index (same for en)
# Longer chapters, so no run passes 25 min: --asr-minutes 15 (rerun until ASR is done), then
# --stop-after emissions, then the plain run (alignment, gap pass, index).
uv run python -m batkol.interleaved b2ch02              # virtual-player .zip bundle/TSV/report (~15 s, no ASR/re-encode)
# Default manifest plays NL 0.8x, 1 s, EN, 1 s, NL, 1 s; editable live in batkol/pwa/ (https://gilan6.github.io/batkol/).
# Pass --mp3 for a legacy baked MP3 (~5 min); --speeds 1,1,1 changes default speeds (docs/interleaved_speed.md).
uv run python -m batkol.bundle interleaved b2ch07       # bundle an existing build from units.json
uv run python -m batkol.bundle serve --dir DIR --port 8765  # local Range server for batkol/pwa/
# Every ASR run (chapters, Pimsleur, QA) uses Parakeet: whisper.cpp's parakeet-cli, PARAKEET_CLI and PARAKEET_MODEL
# in sources_local.py (BATKOL_ASR=whisper falls back). New chapters (fetch writes ~/work/<chapter>/flow.json) also
# snap misheard words to the book (edition, index); older ones keep their whisper transcripts, unsnapped (docs/asr.md).
bash scripts/publish.sh HP/book2 HP/meta/book2/b2ch02 ~/work/b2ch02/interleaved/*.{zip,tsv,md} ~/work/b2ch02/edition_*.md
bash scripts/deploy_pwa.sh                              # publish batkol/pwa/ to gh-pages (zero user data)
uv run python -m batkol.index nl_ch01 en_ch01 pims_L01                 # (re)build indexes from caches (seconds)
uv run python -m batkol.lesson view 7 12                                # pause chunks + book ranges for item selection
# batkol/lessons/ch01_plan.json: DRAFT items for all of ch. 1 (A-W hand-picked; u012.* automatic and
# unreviewed). Review a lesson's share before using it (batkol/plan.py; LaBSE vectors cached on Drive).
uv run python -m batkol.lesson batkol/lessons/lesson09.json ~/work/lesson09  # build lesson .zip bundle (records learner state; --mp3 for legacy MP3)
uv run python -m batkol.lesson batkol/lessons/lesson05.json ~/work/lesson05_v2 --items 5 --no-record  # rebuild, state untouched
uv run python -m batkol.bundle sources ch01 --out ~/work/bundles            # one-time shared chapter + frames pack for lessons
uv run python -m batkol.bundle lesson lesson09                              # bundle an existing lesson sidecar
bash scripts/publish.sh HP/lessons HP/meta/lessons/lesson03 ~/work/lesson03/*  # after writing its README.md there
bash scripts/publish.sh HP/listening HP/listening ~/work/lesson03/listening/*  # its listening list
uv run python -m batkol.subtitles lesson ~/work/lesson07_v2 ch01        # put the text into an older build's MP3
uv run python -m batkol.subtitles interleaved ~/work/b2ch05/interleaved  # (builds do it themselves)
# Long items (> 12 words / 4.5 s speech) need "parts" in the spec: book ranges cut where ok_cut allows,
# each with "en_book" (audiobook cue) and/or "gloss" (Piper). Report field "uncovered" must stay empty.
uv run python -m batkol.validate_index all                             # index vs re-transcription history
uv run python -m batkol.clipbank qa ~/work/lesson01/lesson01.json ~/work/bank/spans.jsonl 10
uv run python -m batkol.clipbank verdict2 ~/work/bank/spans.jsonl <span_id> pass|fail [note]
```
- Legacy, pre-index: `batkol/pipeline.py` built the HP1 ch. 1 interleaved audiobook (v3, re-transcription
  verified) and its stage caches, which the HP1 indexes read. New chapters use `analyze` + `interleaved`;
  per-clip verification is not part of the flow any more.

## Working rules

- Plan first. Time a 1-minute slice before any full run.
- Keep every long step ≤ 25 min and resumable. Run it as a harness-tracked background
  task, never a hand-rolled `pgrep` watcher.
- Report observed vs assumed separately; never claim an unobserved result.
- If the same fix fails twice on the same symptom: stop and report what fails, what is
  ruled out, and the cheapest next test.
- No Dutch TTS. English TTS (Piper, free, offline) only as a fallback. No paid APIs.
- Lessons: prepare lesson n only. Have everything lesson n+1 needs from lesson n ready (where it starts,
  what building n found), but write no specs or checks for it.
- Push back when you disagree; stick to the ground truth.
