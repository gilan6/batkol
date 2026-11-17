"""Transcription with word timestamps: faster-whisper (default) or Parakeet.

BATKOL_ASR=parakeet runs NVIDIA Parakeet TDT 0.6B v3 through whisper.cpp's `parakeet-cli`
(BATKOL_PARAKEET_CLI; a Windows .exe works from WSL and can use the GPU through Vulkan) with a ggml model
(BATKOL_PARAKEET_MODEL, e.g. ggml-parakeet-tdt-0.6b-v3-q8_0.bin from huggingface.co/ggml-org/parakeet-GGUF).
On HP2 ch. 5 it was ~7x faster than whisper (integrated GPU) but misheard more (names, literary words); pair
it with BATKOL_SNAP=1 (`batkol.snap`). The language is detected, not forced.
"""
import json
import os
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

from . import progress

SR = 16000
THREADS = int(os.environ.get("BATKOL_THREADS", 4))  # CPU threads; align.py reads the same variable
BACKEND = os.environ.get("BATKOL_ASR", "whisper")    # whisper | parakeet
PARAKEET_CLI = os.environ.get("BATKOL_PARAKEET_CLI")
PARAKEET_MODEL = os.environ.get("BATKOL_PARAKEET_MODEL")
TOKEN = re.compile(r'^\s*\[\s*\d+\]\s+id=.*?\bp=([\d.]+)\s+plog=\S+\s+t0=\s*(\d+)\s+t1=\s*(\d+)\s+'
                   r'word_start=(true|false)\s+"(.*)"\s*$')

_models = {}


def _cli_path(p):
    """A path as the CLI sees it: a Windows .exe started from WSL needs a Windows path."""
    if PARAKEET_CLI.lower().endswith(".exe"):
        return subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True, check=True).stdout.strip()
    return str(p)


def parakeet_segments(audio, t0=0.0, on_segment=None):
    """Words from parakeet-cli's token list (-ps; times in 10 ms units), as sentence segments."""
    if not (PARAKEET_CLI and PARAKEET_MODEL):
        raise SystemExit("BATKOL_ASR=parakeet needs BATKOL_PARAKEET_CLI and BATKOL_PARAKEET_MODEL")
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "audio.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((np.clip(np.asarray(audio, np.float32), -1, 1) * 32767).astype("<i2").tobytes())
        cmd = [PARAKEET_CLI, "-m", _cli_path(PARAKEET_MODEL), "-f", _cli_path(wav), "-t", str(THREADS), "-ps"]
        if os.environ.get("BATKOL_PARAKEET_GPU", "1") == "0":
            cmd.append("-ng")
        r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"parakeet-cli exit {r.returncode}: {r.stderr.decode('utf-8', 'replace')[-400:]}")
    words = []
    for line in (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").splitlines():
        m = TOKEN.match(line)
        if not m:
            continue
        p, a, b, start, txt = float(m[1]), int(m[2]) / 100, int(m[3]) / 100, m[4] == "true", m[5]
        if start or not words:
            words.append(dict(w=txt.replace("▁", ""), s=t0 + a, e=t0 + b, p=p))
        else:
            w = words[-1]
            w["w"] += txt
            w["e"], w["p"] = max(w["e"], t0 + b), min(w["p"], p)
    segs, cur = [], []
    for w in words:
        cur.append(w)
        if w["w"][-1:] in ".?!":
            segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)
    for s in segs:
        if on_segment:
            on_segment(s[-1]["e"] - t0)
    return segs


def segments(audio, lang, size="large-v3-turbo", beam=5, t0=0.0, on_segment=None):
    """on_segment(end_s) is called as each segment is decoded (end_s within `audio`), for progress bars."""
    if BACKEND == "parakeet":
        return parakeet_segments(audio, t0, on_segment)
    from faster_whisper import WhisperModel
    if size not in _models:
        _models[size] = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=THREADS)
    segs, _ = _models[size].transcribe(audio, language=lang, beam_size=beam, word_timestamps=True,
                                       condition_on_previous_text=False)
    out = []
    for seg in segs:  # lazy: each step decodes one segment
        if on_segment:
            on_segment(seg.end)
        if seg.words:
            out.append([dict(w=w.word.strip(), s=t0 + w.start, e=t0 + w.end, p=w.probability) for w in seg.words])
    return out


def transcribe(audio, lang, t0=0.0, **kw):
    return [w for seg in segments(audio, lang, t0=t0, **kw) for w in seg]


def transcribe_long(audio, lang, cache, t0=0.0, win_s=300, budget_s=None):
    """Resumable: 5-min windows, one JSON line each in `cache`. The last segment
    of a window is dropped and re-transcribed at the start of the next one, so
    no word is cut by a window edge. The progress bar advances per decoded segment.
    budget_s: start no new window after this many seconds; returns None while
    windows remain (rerun to continue)."""
    cache = Path(cache)
    recs = [json.loads(l) for l in cache.read_text().splitlines()] if cache.exists() else []
    t = recs[-1]["next"] if recs else 0.0
    dur = len(audio) / SR
    pb = progress.bar(f"{BACKEND} {lang}", dur, t, disable=t >= dur - 0.5)
    started = time.time()
    with open(cache, "a") as f:
        while t < dur - 0.5:
            if budget_s is not None and time.time() - started >= budget_s:
                break
            final = t + win_s >= dur
            segs = segments(audio[int(t * SR):int((t + win_s) * SR)], lang, t0=t0 + t,
                            on_segment=lambda e: progress.to(pb, t + e))
            if not final and len(segs) > 1:
                nxt, segs = segs[-1][0]["s"] - t0, segs[:-1]
            else:
                nxt = min(dur, t + win_s)
            rec = dict(start=t, next=nxt, words=[w for s in segs for w in s])
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            progress.to(pb, nxt)
            progress.note(f"  asr window {t:.0f}-{nxt:.0f} s: {len(rec['words'])} words")
            t = nxt
    pb.close()
    if t < dur - 0.5:
        return None
    recs = [json.loads(l) for l in cache.read_text().splitlines()]
    return [w for r in recs for w in r["words"]]
