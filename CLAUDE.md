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
| Audio for listening (audio files only; each MP3 carries its text) | `gdrive:batkol-out/HP/{lessons,book1,book2}/`, `gdrive:batkol-out/50l/lessons/` | never |
| The viewer for those MP3s (`batkol/viewer.html`) | `gdrive:batkol-out/viewer.html`, once | yes |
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
3. **Cut and render:** index lookups plus ffmpeg (`batkol/lesson.py`). Lessons continue in chapter
   order. Reviews come from the learner state (`batkol/learner.py`, `~/work/learner/state.json`;
   one lesson per day assumed). Lesson pauses are reaction time plus 1.3 × the narrator's length (no cap);
   the first play of a new item or part is at 0.8×, pitch kept. Frames are Pimsleur's own prompts: "Hoe zegt
   u?", "Probeer te zeggen" and "Zeg" in turn for "How do you say", "Luister en herhaal" (Pimsleur lessons
   29–30, takes that passed a listening check), "Do you remember how to say" in English; a spec's
   `"frames": "en"` keeps all three English (lessons 1–8 were built that way). The interleaved audiobook (`batkol/interleaved.py`) plays each unit
   NL slowed to 0.8× with the pitch kept (`build.atempo`), then EN, then NL at normal speed.
   Levels (`batkol/build.py`): every source to -18 LUFS; an utterance more than 3 dB off is pulled
   back (by at most 6 dB); a -1 dBFS look-ahead limiter on the final mix.
   Every MP3 (lesson, listening check, interleaved chapter) carries its timed text in its ID3 tag
   (`batkol/subtitles.py`): the book's own words per segment, for `viewer.html` and for music players with
   synced lyrics.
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
uv run python -m batkol.interleaved b2ch02              # leveled MP3/TSV/report from the indexes (~5 min, no ASR)
# Per unit: NL at 0.8x (pitch kept), 1 s, EN, 1 s, NL, 1 s. --speeds 1,1,1 plays all three at normal speed
# (first NL, EN, second NL; each 0.5-2; docs/interleaved_speed.md).
# Every ASR run (chapters, Pimsleur, QA) uses Parakeet: whisper.cpp's parakeet-cli, PARAKEET_CLI and PARAKEET_MODEL
# in sources_local.py (BATKOL_ASR=whisper falls back). New chapters (fetch writes ~/work/<chapter>/flow.json) also
# snap misheard words to the book (edition, index); older ones keep their whisper transcripts, unsnapped (docs/asr.md).
bash scripts/publish.sh HP/book2 HP/meta/book2/b2ch02 ~/work/b2ch02/interleaved/*.{mp3,tsv,md} ~/work/b2ch02/edition_*.md
uv run python -m batkol.index nl_ch01 en_ch01 pims_L01                 # (re)build indexes from caches (seconds)
uv run python -m batkol.lesson view 7 12                                # pause chunks + book ranges for item selection
# batkol/lessons/ch01_plan.json: DRAFT items for all of ch. 1 (A-W hand-picked; u012.* automatic and
# unreviewed). Review a lesson's share before using it (batkol/plan.py; LaBSE vectors cached on Drive).
uv run python -m batkol.lesson batkol/lessons/lesson03.json ~/work/lesson03  # build a lesson (records learner state)
uv run python -m batkol.lesson batkol/lessons/lesson05.json ~/work/lesson05_v2 --items 5 --no-record  # rebuild, state untouched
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
