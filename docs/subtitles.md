# Text with the audio: plan (2026-11-21)

Goal: while an interleaved chapter or a lesson plays, see the text being spoken, preferably the book's own
(the EPUB sentences the indexes already align), on a phone, offline.

Already there, no new audio pass needed: per unit, the NL and EN book sentences and their times in the MP3
(`<chapter>.tsv`: `out_start`, `out_en`, `out_nl2`; word times in the indexes). Per lesson, the timeline of
every segment: frame, EN cue (book sentence or gloss), NL target (book tokens).

## Candidates

| format | what shows | plays in | effort |
|---|---|---|---|
| LRC sidecar (enhanced: word times) | the current line; some players highlight words | music players with lyrics | low |
| MP3 with ID3 SYLT (synced lyrics) | as LRC, in the MP3 itself | fewer players than LRC | low |
| M4B audiobook, one chapter per segment titled with its text | current sentence as the chapter title; skip = next sentence | audiobook players | low |
| MP4 video: plain background, text drawn in, plus a soft subtitle track | always visible: NL above EN, the word being said highlighted | any video player, Drive's preview | medium (render time, size) |
| EPUB 3 with Media Overlays | the book page, sentence highlighted; tap a sentence to hear it | Apple Books, Thorium, Storyteller; few Android readers | medium-high |
| WebVTT + an offline HTML player | transcript with highlight, tap to seek | any browser, once downloaded | medium |

Drive's own player shows no lyrics or subtitles for MP3 *(assumed: check on the phone)*.

## Plan

1. Build a ~3-min sample in each format from existing data: the start of book 2 ch. 5 and of lesson 07.
2. Put them in `HP/listening/subtitles/` with a README saying which app opens which.
3. Try them on the phone and pick one. Criteria: works offline in an app worth using, readable while
   walking, sentence vs word highlight, size, effort per build.
4. Make the chosen format an output of `interleaved` and `lesson`, published with each MP3.
