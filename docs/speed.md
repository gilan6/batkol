# Saving time: plan (2026-11-21)

Numbers observed on HP2 ch. 5 (6-core laptop CPU, integrated GPU) unless marked *(assumed)*.

## Where a chapter's time goes with Parakeet

| step | compute |
|---|---|
| emissions (MMS_FA on the CPU): NL ~16, EN ~14 | ~30 min |
| ASR (Parakeet on the GPU): NL 4.8, EN 4.4 | 9.2 min |
| render (`interleaved`) | 2.8 min |
| gap passes + indexes (29 + 8 Parakeet calls) | 2.3 min |
| fetch, slices, edition checks | ~2 min |
| **total** | **~47 min** |

Ch. 5 (whisper) took 2 h 16 min from fetch to backup: 92 min compute, a 36-min pause, ~8 min idle between
steps. So the saving has to come from compute.

## Plan, biggest saving first

1. **Emissions** (~30 of 47 min):
   - a. int8 dynamic quantization of MMS_FA's linear layers; 12 threads (SMT) instead of 6. Test on a 60 s
     slice: speed, and token times vs fp32 (accept: ≥ 99 % within 20 ms); then ch. 5 (cuts within 20 ms).
   - b. EN without emissions: time the cast's words with Parakeet's own timestamps (and the snapped book
     words) instead of CTC on the EN emissions: −14 min. A/B on ch. 5: cuts within 20/50 ms, merges, no cut in
     speech, then a listening check of what moves.
   - c. MMS_FA on the GPU (ONNX Runtime + DirectML, run on the Windows side like `parakeet-cli`). Needs
     downloads; only if a and b fall short.
2. **Overlap EN ASR (GPU) with NL emissions (CPU):** up to −4 min if they don't slow each other (whisper.cpp
   on the GPU plus whisper on the CPU gained nothing; Parakeet is lighter). Test: both alone, then together.
3. **Fewer Parakeet starts:** each call loads the model; `parakeet-cli` takes several files per call. One
   call per gap pass instead of one per 28 s window, one for a lesson's QA clips: −1–2 min per chapter.
4. **One command per chapter** (`scripts/chapter.sh`): every step back to back, resumable (each stage is
   cached), stopping where the edition check says reconcile or stop. Saves the idle minutes and the
   hand-offs between steps.
5. Small: no warm-up call in `--slice` for Parakeet; dropping the slice rule itself (~1 min per language)
   would be a working-rule change.

## Status

- 3, done (2026-11-21): `asr.transcribe_many`. The gap pass sends 12 windows per call, lesson QA one call per
  language. Ch. 5: same gap results and indexes; NL analyze (gap pass, index) 102 → 67 s. Lesson 07 QA,
  26 clips: 47 → 13 s, same results (whisper: 353 s).
- 4, done: `scripts/chapter.sh`. On a fully cached copy of ch. 5 every step ran (27 s) and changed nothing
  (indexes, edition results, units).
- Emissions on every logical CPU (12 threads on the 6 cores; `BATKOL_EM_THREADS`), now the default: 120 s
  slice 51.1 → 46.3 s (−10 %), the same token times.
- 1a, int8: rejected. A 120 s slice ran 1.45–1.55× faster, but a whole chapter (ch. 5) only 1.3× over fp32 on
  6 threads (NL 16.8 → 12.7 min; ~1.15× over 12 threads), and it moved word times (within 20 ms: NL 91 %,
  EN 61 %) and edge scores: 253 units instead of 265 (12 more merges). Cuts still clean (0 in speech).
- Next: 1b (EN without emissions, −14 min) or 1c (emissions on the GPU); each needs a chapter A/B.
