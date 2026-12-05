# Batkol

*Bat kol* (Hebrew בת קול, "daughter of a voice") is an echo: a real voice that comes back to you.

**Built by an AI agent, to be run by an AI agent.** The author never read the code: every
change and every run goes through Claude Code. Batkol is a tool to adjust and build on, not a
finished app: ask the agent to change any part of it.

**Every target-language word you hear is a real native speaker, from audio you provide.** Nothing in the target
language is ever synthesized.

## What it does

This project turns native content you already own into audio for practising listening and
pronunciation. You hear short pieces of real native speech and mimic them, many times over.
It makes two kinds of audio: Pimsleur-style lessons, and an interleaved audiobook that plays
a chapter sentence by sentence in both languages.

The first case built is Dutch for English speakers, from the Harry Potter audiobooks: Jan
Meng's Dutch reading, the English audiobook, and instruction phrases from Pimsleur Dutch I.

Target-language audio is always cut from the recording. If a clip can't be cut cleanly, the
item is dropped, not synthesized. Native-language audio (cues and instructions) also comes
from recordings when they exist, and falls back to an offline TTS voice (Piper) when they
don't.

The same pipeline also builds lessons from learner content: 50languages, a free course whose
100 lessons say every sentence in English and then twice in Dutch.

## What it makes

Batkol outputs lightweight **virtual-player `.zip` bundles** for both interleaved chapters and
Pimsleur-style lessons (played offline in `https://gilan6.github.io/batkol/` with synced book text,
hands-free earbud controls, and live speed/pattern controls; `--mp3` still renders standalone MP3s). Voices
are leveled to the same loudness. The videos below exist only for this page.

### Pimsleur-style lessons

Each item is an instruction and an English cue, then a pause where you say it in Dutch. The
Dutch narrator follows, then a pause where you repeat. Long phrases are built up from their
end, and items come back at growing intervals and as reviews in later lessons. Lessons train
pronunciation, and they also improve comprehension.

https://github.com/user-attachments/assets/9c2955b6-9bca-40a9-9e74-ba691a98faf6

*Example: one item from lesson 1 (46 s). "How do you say…", the English line, your turn,
the Dutch narrator, your turn. Then "Listen and repeat", and the phrase built up from its end.
[Listen to the MP3](https://github.com/gilan6/batkol/releases/download/readme-examples/lesson_example.mp3)*

### Interleaved audiobook

One `.zip` bundle per chapter (manifest + original audio, ~2.5× smaller than a rendered MP3; `--mp3` still
available): default `NL (0.8×) → EN → NL` with 1 s gaps, customizable live in the offline PWA (`batkol/pwa/`,
`docs/virtual_player.md`). It trains listening comprehension.

https://github.com/user-attachments/assets/d67a66dc-70d7-4142-824a-1b0411acc359

*Example: one sentence from book 2, chapter 4 (11 s), taken from the 132-minute chapter file.
[Listen to the MP3](https://github.com/gilan6/batkol/releases/download/readme-examples/interleaved_example.mp3)*

### Lessons from learner content (50languages)

The same lesson pattern, built from 50languages. Each Dutch sentence comes from two
speakers, and you repeat after both. How the source is laid out, and how lessons are built
from it, is in `docs/fiftylang.md`.

https://github.com/user-attachments/assets/cabad96b-aea8-46d7-b5a7-bf93f8a671c9

*Example: one item from lesson 1 (21 s). "How do you say…", the English line, your turn, then the first and
the second Dutch speaker, each followed by your turn. Audio © Goethe Verlag (50languages),
CC BY-NC-ND 3.0. [Listen to the MP3](https://github.com/gilan6/batkol/releases/download/readme-examples/fiftylang_example.mp3)*

## What you bring

- **Required:** target-language audio and its text, for example an audiobook and its EPUB.
- **Optional:** the same work in your own language. Its recording gives natural cues and is
  needed for the interleaved audiobook; without it, lesson cues are read by Piper.
- **Optional:** instruction phrases from a course you own. Without them, Piper reads them.

The repo holds code and lesson specs only, which point at positions in the book. No book
text or audio is in git. Your own file paths go in `batkol/sources_local.py`, which git
ignores; start from `batkol/sources_local.example.py`.

## How to use it

Open the repo in Claude Code and ask in plain words, for example:

- "Set up this machine from docs/setup.md."
- "Add chapter 2 of book 1 and build its interleaved audiobook."
- "Build lesson 6."
- "Listening list for lesson 6: 3 and 7 sound clipped."

`CLAUDE.md` is the agent's manual: where things live, the commands, and the working rules.
`docs/` holds the design notes, with measured numbers.

Today, quality is checked by ear, but automated quality checks can be requested from the agent.

Requirements: Linux or Windows with WSL2 (x86_64), CPU only, 16 GB RAM, uv and ffmpeg, plus
rclone if your inputs live on Google Drive.
