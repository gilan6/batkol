"""Every MP3 carries its own timed text: the line being said, preferably the book's own words, in its ID3v2.4
tag. Open one with viewer.html (on Drive: gdrive:batkol-out/viewer.html; it plays the file, highlights and
scrolls the lines, a tap jumps there), or a music player with synced lyrics.

  TXXX BATKOL_TIMELINE  every segment: time, kind, language, text (JSON), for the viewer
  SYLT                  one synced-lyrics line per segment
  USLT                  the same lines as LRC ([mm:ss.xx] text), which some players read instead

Lessons and listening checks: the book's words via the index (word -> book token -> sentence text), Pimsleur
frames by the phrase their clip holds, Piper glosses by their text. Interleaved chapters: each unit's NL and
EN book sentences at the three plays. The builds tag their MP3s; older builds can be tagged in place:

  python -m batkol.subtitles lesson ~/work/lesson07          # <dir>/<name>.mp3 + <name>.json (timeline)
  python -m batkol.subtitles check ~/work/lesson07/listening/lesson07_listen_check.mp3 ch01
  python -m batkol.subtitles interleaved ~/work/b2ch05/interleaved   # its MP3 + units.json
"""
import json
import struct
import sys
from pathlib import Path

from . import align, sources
from .sentences import chapter_sentences
from .textnorm import WORD, fold

FRAMES = {"how do you say": "How do you say:", "listen and repeat": "Listen and repeat.",
          "do you remember how to say": "Do you remember how to say:"}  # as batkol.lesson
FRAMES_NL = {"hoe zegt u": "Hoe zegt u?", "probeer te zeggen": "Probeer te zeggen:", "zeg": "Zeg:",
             "luister en herhaal": "Luister en herhaal."}  # batkol.lesson.FRAMES_NL, as shown


def token_spans(text, lang):
    """The original-text span of each spoken token of `text`, as align.spoken_tokens makes them."""
    folded, origin = [], []
    for i, c in enumerate(text):
        f = fold(c)
        folded.append(f)
        origin += [i] * len(f)
    folded = "".join(folded)
    spans = []
    for m in WORD.finditer(folded):
        a, b = m.start(), m.end()
        while a < b and folded[a] == "'":
            a += 1
        while b > a and folded[b - 1] == "'":
            b -= 1
        if a < b:
            w = folded[a:b]
            spans += [(origin[a], origin[b - 1] + 1)] * (len(align.spoken_tokens(w, lang)) if w.isdigit() else 1)
    return spans


class Book:
    """Book token index -> the book's own words, with their punctuation and quotes."""

    def __init__(self, text_path, lang):
        self.sents = chapter_sentences(text_path)
        self.toks = []
        for s in self.sents:
            self.toks += [(s["id"], a, b) for a, b in token_spans(s["text"], lang)]

    def text(self, i0, i1):
        (s0, a, _), (s1, _, b) = self.toks[i0], self.toks[i1]
        first, last = self.sents[s0]["text"], self.sents[s1]["text"]
        while a > 0 and not first[a - 1].isspace():  # an opening quote or bracket
            a -= 1
        while b < len(last) and not last[b].isspace():  # closing punctuation
            b += 1
        if s0 == s1:
            return first[a:b]
        return " ".join([first[a:]] + [self.sents[k]["text"] for k in range(s0 + 1, s1)] + [last[:b]])


class Texts:
    """The text of a clip of a chapter's audio, a Pimsleur frame or a gloss."""

    def __init__(self, chapter, idx=None):
        self.chapter, self.idx, self.books = chapter, dict(idx or {}), {}

    def index(self, source):
        if source not in self.idx:  # pims: Pimsleur lesson 1; pims29: lesson 29; else <lang>_<chapter>
            from .index import Index
            key = (f"pims_L{source[4:] or '01'}" if source.startswith("pims") else f"{source}_{self.chapter}")
            self.idx[source] = Index(key)
        return self.idx[source]

    def book(self, lang):
        if lang not in self.books:
            self.books[lang] = Book(sources.load(self.chapter)[lang]["text"], lang)
        return self.books[lang]

    def clip(self, source, start, end, file=None):
        if source == "tts":
            return (file or "").split(":", 1)[-1]
        ws = [w for w in self.index(source).words if w["s"] >= start - 0.03 and w["e"] <= end + 0.03]
        if source.startswith("pims"):
            heard = " ".join(w["tok"] for w in ws)
            return FRAMES_NL.get(heard) or next((t for p, t in FRAMES.items() if p in heard), heard.capitalize())
        bi = [w["book_i"] for w in ws if w.get("book_i") is not None]
        return self.book(source).text(min(bi), max(bi)) if bi else " ".join(w["tok"] for w in ws)


def lesson_segments(timeline, texts):
    out = []
    for r in timeline:
        text = texts.clip(r["source"], r.get("start"), r.get("end"), r.get("file"))
        lang = "nl" if r["source"] == "nl" or text in FRAMES_NL.values() else "en"
        out.append(dict(t=round(r["t"], 2), kind=r["kind"], lang=lang, item=r.get("item"), text=text))
    return out


def check_segments(rows, texts):
    """A listening check: each clip twice; the line is its number and text."""
    return [dict(t=r["t"], kind="check", lang="nl" if r["source"] == "nl" else "en", item=r.get("item"),
                 text=f"{r['n']}. {texts.clip(r['source'], r['start'], r['end'])}") for r in rows]


def interleaved_segments(units):
    out = []
    for u in units:
        if "out_start" in u:
            out += [dict(t=round(u["out_start"], 2), kind="nl_slow", lang="nl", item=u["idx"], text=u["nl_text"]),
                    dict(t=round(u["out_en"], 2), kind="en", lang="en", item=u["idx"], text=u["en_text"]),
                    dict(t=round(u["out_nl2"], 2), kind="nl", lang="nl", item=u["idx"], text=u["nl_text"])]
    return out


def _syncsafe(n):
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def _frame(fid, data):
    return fid.encode() + _syncsafe(len(data)) + b"\x00\x00" + data


def id3_tag(title, kind, segs):
    """ID3v2.4, UTF-8 throughout."""
    u = lambda s: s.encode("utf-8")  # noqa: E731
    lines = [" ".join(s["text"].split()) for s in segs]
    lrc = "\n".join(f"[{int(s['t'] // 60):02d}:{s['t'] % 60:05.2f}]{line}" for s, line in zip(segs, lines))
    sylt = b"".join(u(line) + b"\x00" + struct.pack(">I", int(round(s["t"] * 1000))) for s, line in zip(segs, lines))
    timeline = json.dumps(dict(v=1, title=title, kind=kind, segments=segs), ensure_ascii=False)
    body = b"".join([
        _frame("TIT2", b"\x03" + u(title)),
        _frame("TXXX", b"\x03" + u("BATKOL_TIMELINE") + b"\x00" + u(timeline)),
        _frame("USLT", b"\x03" + b"dut" + b"\x00" + u(lrc)),
        _frame("SYLT", b"\x03" + b"dut" + b"\x02" + b"\x01" + b"\x00" + sylt),  # ms timestamps, lyrics
    ]) + b"\x00" * 1024
    return b"ID3\x04\x00\x00" + _syncsafe(len(body)) + body


def tag(mp3, title, kind, segs):
    """Write the text into the MP3, replacing an ID3v2 tag it already has; the audio is not touched."""
    mp3 = Path(mp3)
    data = mp3.read_bytes()
    if data[:3] == b"ID3":
        n = 10 + ((data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]) + (10 if data[5] & 0x10 else 0)
        data = data[n:]
    tmp = mp3.with_suffix(".tagging")
    tmp.write_bytes(id3_tag(title, kind, sorted(segs, key=lambda s: s["t"])) + data)
    tmp.replace(mp3)
    return len(segs)


def main(argv):
    what, path = argv[0], Path(argv[1]).expanduser()
    if what == "lesson":  # <dir>/<name>.mp3 and its timeline <name>.json
        side = next(path.glob("*.json")) if path.is_dir() else path.with_suffix(".json")
        d = json.loads(side.read_text())
        spec_chapter = d["report"].get("chapter") or (argv[2] if len(argv) > 2 else "ch01")
        n = tag(side.with_suffix(".mp3"), side.stem, "lesson", lesson_segments(d["timeline"], Texts(spec_chapter)))
        print(f"{side.with_suffix('.mp3')}: {n} lines")
    elif what == "check":  # <name>_listen_check.mp3 and its .json rows; argv[2] = chapter
        rows = json.loads(path.with_suffix(".json").read_text())
        n = tag(path, f"{path.stem.replace('_', ' ')}", "check", check_segments(rows, Texts(argv[2])))
        print(f"{path}: {n} lines")
    elif what == "interleaved":  # <dir> with <name>.mp3 and units.json
        mp3 = next(p for p in path.glob("*.mp3"))
        n = tag(mp3, mp3.stem, "interleaved", interleaved_segments(json.loads((path / "units.json").read_text())))
        print(f"{mp3}: {n} lines")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
