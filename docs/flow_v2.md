# Flow v2: one analysis pass, then planning and cutting (2026-10-17)

No book text in this file. Numbers are observed in this session unless marked *(assumed)*.

## 1. Why the flow changed

The principle: analyse each sound file once and log everything needed.
After that, all work is planning and cutting. The data agrees.

### Cost: per-clip re-checks vs one pass

| Work | Whisper / alignment compute |
|---|---|
| Re-transcribing cut clips (ch. 1 interleaved v1: 313 units × 2; v3: 151 units; lesson bank: 65 clips) | ≈ 64 min |
| One full pass, EN ch. 1: transcript 6.1 min, CTC emissions + alignment 4.9 min, gap pass 6.6 min (unbatched) | ≈ 18 min |
| One full pass, NL ch. 1: emissions 5.3 min, alignment 1 s, transcript 8.4 min, gap pass 2.6 min (398 gaps in 28 batched windows) | ≈ 16 min |
| Index build from the cached pass | 3–5 s per source |
| Lesson build from the indexes (plan + cut + render, no ASR) | ~20 s |

Whisper's cost is **per 30 s window**, not per second of audio, so a 1 s clip costs as much
as 30 s of speech. The per-clip checks averaged ~7 s per unit for that reason. Batching gaps
into 28 s windows made the gap pass about 15× faster (28 windows instead of ~380 calls).

### Does the index alone predict what clip re-transcription found?

`batkol/validate_index.py` takes every historical clip, reads from the index which words lie
inside the cut, adds the index's signal risks, and compares with what whisper heard on that clip.

| Clip set | Edges with a defect found by re-transcription | Flagged by the index | Clean edges also flagged |
|---|---|---|---|
| EN ch. 1 interleaved v1 (313 units) | 7 | **7 (100 %)** | 20.8 % |
| EN ch. 1 interleaved v3 (239 units) | 2 | **2 (100 %)** | 8.8 % |
| NL ch. 1 interleaved v1 | 19 | 16 (84 %) | 30.6 % |
| NL ch. 1 interleaved v3 | 13 | 11 (85 %) | 10.8 % |

The index rules that predict defects:
1. Token diff: words of the expected text vs the index words inside the cut. This catches
   leaked neighbour words and narrator additions.
2. A cut edge not in a real pause (≥ 0.12 s quiet).
3. An edge word with CTC alignment score < 0.3. These are overlapping, whispered or emotional
   lines; it caught every English miss of rules 1–2 ("the Potters" 0.01, "frightened" 0.00,
   "oh" 0.01, "Muggles" 0.04).
4. Unindexed sound inside a clip margin.

The v1 vs v3 difference in false flags shows that better cut rules mostly *avoid* risky edges.
In flow v2 the planner avoids them up front, so flags rarely reach a build.

**Index cuts reproduce the verified cuts exactly:** the 10 lesson-1 clips shared by both
builds are identical to the millisecond.

### Where re-transcription found things the old pass did not log

All of these are gaps in the old pass, now closed inside the pass:
- **No Dutch transcript**, so narrator additions ("en", "ja", "nee", a repeated "Lily en
  James") were invisible. *Fixed:* the NL transcript is diffed against the book (4,493 ok,
  71 spelling, 109 differs, 31 unheard, 42 added before the gap pass).
- **Long-form whisper drops short words** ("Shoo!", "Nee,", "Ja,"). *Fixed:* a batched gap
  re-transcription for both languages. Only confidently aligned results become words;
  157 of 159 English gap tokens were hallucinations ("thank you", "i'll see you next time")
  and stay out of the word list.
- **No measure of how cleanly a boundary can be cut inside speech.** *Fixed:* per-boundary
  `depth_db` and onset cut. The 3 leaked buildup onsets sit at the shallowest dips (−7.5,
  −5.5 dB) or after a ≤ 3-letter word (−21.1 dB).

Listening stays necessary for one thing: whether a cut inside speech *sounds* clean.
A transcript cannot measure that.

## 2. Flow v2

```
audio + book text ──► INDEX (once per source; cached, resumable)
                        whisper transcript (long-form) + batched gap pass
                        CTC alignment (MMS_FA, 120 s windows)
                        diff vs book: ok | fuzzy | differs | unheard | added | omitted
                        energy pause map: per boundary pause, cut_end, cut_start,
                        onset cut, depth_db; unindexed sound
                     ──► PLAN (text + index only)
                        NL↔EN sentence pairing (LaBSE + DP, n:m), pause chunks,
                        items as BOOK-TOKEN ranges, backward buildup (risky onsets
                        filtered), recombination, recall schedule
                     ──► CUT + RENDER (index lookups + ffmpeg, no ASR)
                        gate: a cut landing in speech is dropped;
                        "needs ear" clips go to one listening list
                     ──► QA (measures, never re-analyses)
                        listening verdicts (gate future builds) +
                        sampled re-transcription (measures the index),
                        both in the span bank, keyed by word span
```

### Index file `~/work/index/<key>.json`

| Key | Content |
|---|---|
| `words[]` | `tok, s, e, score, sent, book_i, status` (+`gap`, `heard`) |
| `bounds[k]` | Before word k: `gap, pause, kind (pause\|short\|none), cut_end, cut_start, onset, onset_db, depth_db, speech_in_gap, thr` |
| `omitted[]` | Book tokens never spoken (EN cast drift: 91 in ch. 1) |
| `unindexed[]` | Speech-energy regions with no word |
| `meta` | `gap_tokens_dropped` (EN hallucinations kept for audit) |

Keys: `nl_ch01`, `en_ch01`, `pims_L01`.

### Identities that survive reprocessing

- **Lesson items** are book-token ranges (`batkol/lessons/lesson01.json`).
- **Clip verdicts** are keyed by `span_id` = (source, first word start, last word end,
  onset/pause), not by cut times. A cut-rule change keeps the verdict.
