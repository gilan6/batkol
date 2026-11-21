# ASR options: snapping to the book, Parakeet (2026-11-17)

No book text in this file. Numbers are observed unless marked *(assumed)*.

Every ASR run uses Parakeet since 2026-11-21 (chapters, Pimsleur lessons, lesson QA), after a listening check
of ch. 5 (all cuts good). New chapters also snap (since 2026-11-18): `batkol.sources fetch` writes
`~/work/<chapter>/flow.json` (`{"asr": "parakeet", "snap": true}`). A chapter without one keeps its cached
whisper transcripts, unsnapped, so its rebuilds don't change (checked on ch. 5: same indexes and edition runs).
`BATKOL_ASR=whisper|parakeet` and `BATKOL_SNAP=0|1` override; `python -m batkol.sources show <chapter>` prints
the flow.

- Snap (`batkol/snap.py`): where the transcript and the book differ, book and heard tokens are
  paired 1:1 up to 3:1 or 1:3 (compounds written split or joined) and snapped when their spelling or a rough
  phonetic key is close (`fuzz.ratio` ≥ 70). A leftover substitution or omission whose book word aligns with a
  CTC score ≥ 0.5 counts as misheard, not as a deviation. `batkol.edition` (stats, runs) and `batkol.index`
  (statuses, added words, EN omissions) use it. NL gets the scores from `nl_align.json` (`analyze nl` reruns
  the edition check after the alignment); EN aligns the book text to `en_emission.npy` (~1 s).
- Parakeet (`batkol/asr.py`): NVIDIA Parakeet TDT 0.6B v3 through whisper.cpp's `parakeet-cli`, located by
  `PARAKEET_CLI` and `PARAKEET_MODEL` in `batkol/sources_local.py` (or `BATKOL_PARAKEET_CLI`,
  `BATKOL_PARAKEET_MODEL`). A Windows `.exe` works from WSL2 and uses the GPU through Vulkan: MSYS2 package
  `mingw-w64-ucrt-x86_64-whisper.cpp`, model `ggml-parakeet-tdt-0.6b-v3-q8_0.bin`
  (huggingface.co/ggml-org/parakeet-GGUF). The language is detected.

## HP2 ch. 5 (6-core laptop CPU, integrated GPU)

Transcripts against the book (5519 NL / 5358 EN tokens; the cast leaves ~100 EN tokens out, the same for every
transcript). Parakeet mishears names and literary words; snapping removes most of it, and whisper's own misses:

| mismatch vs book | NL | EN |
|---|---|---|
| whisper | 6.9 % | 3.1 % |
| Parakeet | 11.0 % | 4.5 % |
| whisper + snap | 1.8 % | 2.0 % |
| Parakeet + snap | 1.8 % | 2.1 % |

The chapter rebuilt three ways from the same emissions and NL alignment:

| | ASR steps | units | text-run merges | risk flags | cuts in speech | units as in whisper + snap |
|---|---|---|---|---|---|---|
| whisper (published build) | ~55 min | 270 | 2 | 34 | 0 | 268 |
| whisper + snap | ~55 min | 272 | 0 | 17 | 0 | 272 |
| Parakeet + snap | ~11.5 min | 265 | 0 | 12 | 0 | 259, 99.9 % of their cuts within 20 ms |

- **Snap alone** only drops the two text-run merges: the other 268 units and all their cuts are unchanged.
- **Parakeet + snap:** 6 units each merge 2–3 whisper units, at edges where its EN words align with lower
  scores or leave no pause: longer units, no unsafe cut. One cut moved (0.67 s): whisper missed an EN
  sentence's first word, Parakeet heard it, and the clip now starts with it. A one-word interjection whisper
  heard nothing of gets EN audio ("uh").
- **Compute:** ASR steps 4.8× faster, so a chapter takes ~48 min instead of ~92 *(assumed: same emissions and
  render)*. The emissions (~30 min) are now the largest step.

## Not covered

- Other chapters. Aligning the snapped book words instead of Parakeet's EN words (could avoid the extra EN
  merges). Parakeet's f16 model. Faster steps: `docs/speed.md`.
