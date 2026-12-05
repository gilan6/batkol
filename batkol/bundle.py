"""Virtual-player bundles (manifest JSON + original source audio in an uncompressed ZIP_STORED archive)
and a local Range-capable server for `batkol/pwa/`.

  python -m batkol.bundle interleaved b2ch07                # bundle from existing ~/work/b2ch07/interleaved/units.json
  python -m batkol.bundle serve --dir ~/work/b2ch07/interleaved --port 8765

Uncompressed ZIP_STORED lets the offline PWA slice `.opus` files straight into IndexedDB with zero RAM copy.
"""
import argparse
import json
import mimetypes
import re
import subprocess
import tempfile
import wave
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np

from . import build, sources, subtitles

WORK = Path.home() / "work"
SPRITE_PAD_S = 0.20  # silence between clips in opus sprites so codec frames never bleed across cuts
FRAMES_DIR = WORK / "frames"
PWA_DIR = Path(__file__).resolve().parent / "pwa"
PWA_FILES = {"index.html", "manifest.webmanifest", "sw.js", "icon.svg", "icon-192.png", "icon-512.png"}
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

mimetypes.add_type("audio/ogg", ".opus")
mimetypes.add_type("audio/mp4", ".m4b")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("image/svg+xml", ".svg")


def lufs_file(path: Path | str) -> float:
    """Integrated loudness of an audio file via ffmpeg ebur128 (no numpy decode)."""
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    vals = re.findall(r"I:\s+(-?[\d.]+)\s+LUFS", r.stderr)
    if not vals:
        raise RuntimeError(f"ebur128 returned no integrated loudness for {path}")
    return float(vals[-1])


def virtual_seconds(units: list[dict], speeds=(0.8, 1.0, 1.0), gap: float = 1.0) -> float:
    s1, se, s2 = speeds
    total = 0.0
    for u in units:
        nl = u["nl_end"] - u["nl_start"]
        en = u["en_end"] - u["en_start"]
        total += nl / s1 + en / se + nl / s2 + 3 * gap
    return total


def interleaved_manifest(chapter: str, name: str, units: list[dict], nl_name: str, en_name: str,
                         gain_nl: float, gain_en: float, speeds=(0.8, 1.0, 1.0), gap: float = 1.0) -> dict:
    s1, se, s2 = speeds
    return {
        "v": 1,
        "id": name,
        "title": f"{name} (interleaved)",
        "kind": "interleaved",
        "chapter": chapter,
        "sources": {
            "nl": {"file": nl_name, "url": f"audio/{nl_name}", "gain_db": round(gain_nl, 1)},
            "en": {"file": en_name, "url": f"audio/{en_name}", "gain_db": round(gain_en, 1)},
        },
        "defaults": {
            "pattern": ["nl1", "en", "nl2"],
            "speeds": {"nl1": s1, "en": se, "nl2": s2},
            "gap": gap,
        },
        "units": [
            {
                "idx": u["idx"],
                "nl": [round(u["nl_start"], 3), round(u["nl_end"], 3)],
                "en": [round(u["en_start"], 3), round(u["en_end"], 3)],
                "nl_text": u["nl_text"],
                "en_text": u["en_text"],
            }
            for u in units
        ],
    }


def write_bundle(bundle_path: Path, manifest: dict, manifest_name: str, audio_files: list[tuple[str, Path]]) -> Path:
    """Write an uncompressed ZIP_STORED bundle (manifest JSON + original audio files)."""
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp = bundle_path.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(manifest_name, payload)
        for arcname, src in audio_files:
            zf.write(src, arcname=arcname)
    tmp.replace(bundle_path)
    return bundle_path


def pack_interleaved(chapter: str, units: list[dict], nl_local: Path | str, en_local: Path | str,
                     out: Path, name: str, gap: float = 1.0, speeds=(0.8, 1.0, 1.0)) -> dict:
    """Measure source loudness and pack `<name>.zip` (+ `<name>.json`) without re-encoding audio."""
    nl_path, en_path = Path(nl_local), Path(en_local)
    gain_nl = round(build.TARGET_LUFS - lufs_file(nl_path), 1)
    gain_en = round(build.TARGET_LUFS - lufs_file(en_path), 1)
    manifest = interleaved_manifest(chapter, name, units, nl_path.name, en_path.name, gain_nl, gain_en, speeds, gap)
    (out / f"{name}.json").write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")))
    bpath = write_bundle(out / f"{name}.zip", manifest, f"{name}.json",
                         [(nl_path.name, nl_path), (en_path.name, en_path)])
    return {
        "kind": "bundle",
        "bundle": bpath.name,
        "size_mb": round(bpath.stat().st_size / 1e6, 2),
        "gain_nl": gain_nl,
        "gain_en": gain_en,
        "seconds": round(virtual_seconds(units, speeds, gap), 1),
        "speeds": list(speeds),
    }


def _encode_opus_sprite(samples: np.ndarray, path: Path, bitrate: str = "32k") -> Path:
    """Encode mono float32 audio (at build.OUT_SR) into a small VoIP Ogg Opus sprite."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".opus.tmp")
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(build.OUT_SR), "-ac", "1", "-i", "-",
         "-c:a", "libopus", "-b:a", bitrate, "-application", "voip", "-f", "ogg", str(tmp)],
        stdin=subprocess.PIPE,
    )
    for y in build.limited(samples):
        p.stdin.write(y.astype(np.float32).tobytes())
    p.stdin.close()
    if p.wait():
        raise subprocess.CalledProcessError(p.returncode, "ffmpeg")
    tmp.replace(path)
    return path


def _level_clip(x: np.ndarray, gain_db: float) -> np.ndarray:
    """Apply source gain plus per-utterance trim toward build.TARGET_LUFS (matches build.match_loudness)."""
    y = x * np.float32(10 ** (gain_db / 20.0))
    if len(y) >= build.OUT_SR // 2:
        off = build.lufs(y) - build.TARGET_LUFS
        if -60 < off + build.TARGET_LUFS and abs(off) > build.TRIM_DB:
            y = y * np.float32(10 ** (-np.sign(off) * min(abs(off) - build.TRIM_DB, build.MAX_TRIM_DB) / 20.0))
    return y


def _tts_wav_path(file_field: str) -> Path:
    text = file_field.split(":", 1)[-1]
    slug = re.sub(r"\W+", "_", text.lower()).strip("_")
    return WORK / "tts" / f"tts_{slug}.wav"


def _load_wav_mono(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        raw = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
        fr = w.getframerate()
    return np.interp(np.arange(0, len(raw), fr / build.OUT_SR), np.arange(len(raw)), raw).astype(np.float32)


def ensure_frames_sprite(chapter: str = "ch01", rebuild: bool = False) -> tuple[Path, dict]:
    """Build or load the shared Pimsleur prompt sprite (`~/work/frames/frames.opus` + `frames_map.json`).
    Holds all passed Dutch prompt takes (L29-L30) and English frames (L01), pre-leveled to -18 LUFS."""
    opus_path = FRAMES_DIR / "frames.opus"
    map_path = FRAMES_DIR / "frames_map.json"
    if not rebuild and opus_path.exists() and map_path.exists():
        return opus_path, json.loads(map_path.read_text())

    from . import lesson
    from .clipbank import SpanBank

    src = lesson.Sources(chapter)
    bank = SpanBank(WORK / "bank/spans.jsonl")
    # Collect both Dutch-prompt frames and English-only frames so any lesson (L01..L99) matches
    all_clips: dict[str, dict] = {}
    for dutch in (True, False):
        for takes in lesson.find_frames(src, bank, dutch=dutch).values():
            for c in takes:
                if c["src"] != "tts":
                    all_clips.setdefault(c["id"], c)

    by_src: dict[str, list[tuple[str, np.ndarray]]] = {}
    for cid in sorted(all_clips):
        c = all_clips[cid]
        x = build.clip(src.idx[c["src"]].local, c["start"], c["end"])
        by_src.setdefault(c["src"], []).append((cid, x))

    leveled: dict[str, np.ndarray] = {}
    for s, items in by_src.items():
        xs, _ = build.match_loudness([x for _, x in items])
        for (cid, _), y in zip(items, xs):
            leveled[cid] = y

    pad = np.zeros(int(SPRITE_PAD_S * build.OUT_SR), np.float32)
    parts: list[np.ndarray] = [pad]
    pos = len(pad)
    fmap: dict[str, list[float]] = {}
    for cid in sorted(leveled):
        y = leveled[cid]
        st = round(pos / build.OUT_SR, 3)
        en = round((pos + len(y)) / build.OUT_SR, 3)
        fmap[cid] = [st, en]
        parts.extend([y, pad])
        pos += len(y) + len(pad)

    _encode_opus_sprite(np.concatenate(parts), opus_path)
    map_path.write_text(json.dumps(fmap, indent=1) + "\n")
    return opus_path, fmap


def pack_chapter_sources(chapter: str, out: Path, rebuild_frames: bool = False) -> dict:
    """Pack a one-time shared audio pack `<chapter>_sources.zip` (NL + EN chapter opus + shared frames.opus)."""
    src = sources.load(chapter)
    nl_path, en_path = Path(src["nl"]["local"]), Path(src["en"]["local"])
    frames_path, fmap = ensure_frames_sprite(chapter, rebuild=rebuild_frames)
    out.mkdir(parents=True, exist_ok=True)
    bpath = out / f"{chapter}_sources.zip"
    tmp = bpath.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zf:
        for p in (nl_path, en_path, frames_path):
            zf.write(p, arcname=p.name)
    tmp.replace(bpath)
    return {
        "kind": "sources_pack",
        "bundle": bpath.name,
        "size_mb": round(bpath.stat().st_size / 1e6, 2),
        "files": [nl_path.name, en_path.name, frames_path.name],
        "frames_clips": len(fmap),
    }


def _is_in_speech(row: dict) -> bool:
    if row.get("start_kind") == "onset":
        return True
    return any(r.startswith(("end_none", "end_short")) for r in row.get("risk", []))


def pack_lesson(target: str | Path, out: Path | None = None, standalone: bool = False,
                keep_loose: bool = False) -> dict:
    """Pack a Pimsleur lesson sidecar into a lightweight `<name>.zip` virtual-player bundle.

    Shared sources (`nl`, `en`, `frames.opus`) are referenced as `shared: true` (imported once via
    `<chapter>_sources.zip`). Per-lesson `<name>_extras.opus` packs Piper TTS glosses, in-speech cuts
    (10 ms faded cleanly), and slowed first-play clips (pre-stretched via `build.atempo` so they play
    at native 1.0x in `Audio: Direct` with zero clicks).
    """
    p = Path(target).expanduser()
    if p.is_file():
        side = p
    elif p.is_dir():
        side = next(p.glob("*.json"))
    else:
        side = WORK / str(target) / f"{target}.json"
    if not side.exists():
        raise SystemExit(f"Missing lesson sidecar: {side}")

    data = json.loads(side.read_text())
    rep, timeline = data["report"], data["timeline"]
    name = rep.get("lesson") or side.stem
    chapter = rep.get("chapter", "ch01")
    gains = rep.get("gains_db", {})
    out = Path(out).expanduser() if out else side.parent
    out.mkdir(parents=True, exist_ok=True)

    src = sources.load(chapter)
    nl_path, en_path = Path(src["nl"]["local"]), Path(src["en"]["local"])
    frames_path, fmap = ensure_frames_sprite(chapter)
    texts = subtitles.Texts(chapter)
    segs = subtitles.lesson_segments(timeline, texts)

    # Build per-lesson extras sprite: TTS + in-speech cuts + slowed first-plays (atempo) + unmapped frames
    sprite_map: dict[tuple, tuple[float, float]] = {}
    pad = np.zeros(int(SPRITE_PAD_S * build.OUT_SR), np.float32)
    sprite_parts: list[np.ndarray] = [pad]
    sprite_pos = len(pad)
    used_shared_frames = False
    counts = {"frames": 0, "tts": 0, "in_speech": 0, "slow_atempo": 0, "stream": 0}

    clip_durs: list[float] = []
    resolved: list[dict] = []

    for row, seg in zip(timeline, segs):
        skey = row["source"]
        cid = row["clip_id"]
        speed = float(row.get("speed", 1.0))
        in_speech = skey in ("nl", "en") and _is_in_speech(row)

        if skey.startswith("pims") and cid in fmap:
            used_shared_frames = True
            st, en = fmap[cid]
            cdur = (en - st) / speed
            resolved.append(dict(src="frames", s=st, e=en, speed=speed, baked=None, fi=0.01, fo=0.01))
            clip_durs.append(cdur)
            counts["frames"] += 1
            continue

        needs_extras = (skey == "tts") or skey.startswith("pims") or in_speech or (speed != 1.0)
        if not needs_extras:
            st, en = round(row["start"], 3), round(row["end"], 3)
            resolved.append(dict(src=skey, s=st, e=en, speed=1.0, baked=None, fi=0.04, fo=0.04))
            clip_durs.append(en - st)
            counts["stream"] += 1
            continue

        ekey = (cid, round(speed, 3), in_speech)
        if ekey not in sprite_map:
            g_db = float(gains.get(skey, 0.0))
            if skey == "tts":
                wav = _tts_wav_path(row["file"])
                if not wav.exists():
                    raise SystemExit(f"Missing TTS wav: {wav}")
                x = _level_clip(_load_wav_mono(wav), g_db)
                counts["tts"] += 1
            else:
                local_path = nl_path if skey == "nl" else (en_path if skey == "en" else texts.index(skey).local)
                fi = 0.01 if row.get("start_kind") == "onset" else build.FADE
                fo = 0.01 if any(r.startswith(("end_none", "end_short")) for r in row.get("risk", [])) else build.FADE
                x = _level_clip(build.clip(local_path, row["start"], row["end"], fade_in=fi, fade_out=fo), g_db)
                if speed != 1.0:
                    x = build.atempo(x, speed)
                    counts["slow_atempo"] += 1
                elif in_speech:
                    counts["in_speech"] += 1
            st = round(sprite_pos / build.OUT_SR, 3)
            en = round((sprite_pos + len(x)) / build.OUT_SR, 3)
            sprite_map[ekey] = (st, en)
            sprite_parts.extend([x, pad])
            sprite_pos += len(x) + len(pad)

        st, en = sprite_map[ekey]
        baked = speed if speed != 1.0 else None
        resolved.append(dict(src="extras", s=st, e=en, speed=1.0, baked=baked, fi=0.01, fo=0.01))
        clip_durs.append(en - st)

    extras_name = f"{name}_extras.opus"
    has_extras = bool(sprite_map)

    steps = []
    for i, (row, seg, res, cdur) in enumerate(zip(timeline, segs, resolved, clip_durs)):
        pause = round(max(0.0, timeline[i + 1]["t"] - row["t"] - cdur), 2) if i + 1 < len(timeline) else 1.0
        step = {
            "src": res["src"],
            "s": res["s"],
            "e": res["e"],
            "pause": pause,
            "kind": row["kind"],
            "lang": seg["lang"],
            "text": seg["text"],
        }
        if row.get("item") is not None:
            step["item"] = row["item"]
        if res["baked"] is not None:
            step["baked_speed"] = res["baked"]
        elif res["speed"] != 1.0:
            step["speed"] = res["speed"]
        if res["fi"] != 0.04:
            step["fi"] = res["fi"]
        if res["fo"] != 0.04:
            step["fo"] = res["fo"]
        steps.append(step)

    pack_hint = f"{chapter}_sources.zip"
    manifest_sources: dict[str, dict] = {
        "nl": {"file": nl_path.name, "url": f"audio/{nl_path.name}", "gain_db": float(gains.get("nl", 0.0)),
               "shared": True, "pack": pack_hint},
        "en": {"file": en_path.name, "url": f"audio/{en_path.name}", "gain_db": float(gains.get("en", 0.0)),
               "shared": True, "pack": pack_hint},
    }
    if used_shared_frames:
        manifest_sources["frames"] = {
            "file": frames_path.name, "url": f"audio/{frames_path.name}", "gain_db": 0.0,
            "shared": True, "pack": pack_hint,
        }
    if has_extras:
        manifest_sources["extras"] = {
            "file": extras_name, "url": f"audio/{extras_name}", "gain_db": 0.0,
            "shared": False,
        }

    manifest = {
        "v": 1,
        "id": name,
        "title": f"{name} ({chapter}, day {rep.get('day', '?')})",
        "kind": "lesson",
        "chapter": chapter,
        "sources": manifest_sources,
        "defaults": {
            "pause_scale": 1.0,
            "first_speed": rep.get("first_play_speed", 0.8),
        },
        "steps": steps,
    }

    bname = f"{name}_full.zip" if standalone else f"{name}.zip"
    with tempfile.TemporaryDirectory() as td:
        extras_path = (out / extras_name) if keep_loose else (Path(td) / extras_name)
        if has_extras:
            _encode_opus_sprite(np.concatenate(sprite_parts), extras_path)
        extras_kb = round(extras_path.stat().st_size / 1024, 1) if has_extras else 0.0
        if keep_loose:
            (out / f"{name}_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, separators=(",", ":")))
        bundle_audio: list[tuple[str, Path]] = []
        if has_extras:
            bundle_audio.append((extras_name, extras_path))
        if standalone:
            bundle_audio += [(nl_path.name, nl_path), (en_path.name, en_path)]
            if used_shared_frames:
                bundle_audio.append((frames_path.name, frames_path))
        bpath = write_bundle(out / bname, manifest, f"{name}_manifest.json", bundle_audio)

    total_sec = sum((s["e"] - s["s"]) / s.get("speed", 1.0) + s["pause"] for s in steps)
    return {
        "kind": "lesson_bundle",
        "bundle": bpath.name,
        "size_kb": round(bpath.stat().st_size / 1024, 1),
        "extras_kb": extras_kb,
        "steps": len(steps),
        "minutes": round(total_sec / 60, 2),
        "counts": counts,
        "shared_pack": pack_hint,
    }


def _make_handler(data_dir: Path):
    data_root = data_dir.resolve()

    class RangeHandler(BaseHTTPRequestHandler):
        def _resolve(self) -> Path | None:
            raw_path = unquote(urlsplit(self.path).path)
            if raw_path in ("/", "/index.html", "/player.html"):
                return PWA_DIR / "index.html"
            rel = raw_path.lstrip("/")
            if rel in PWA_FILES:
                cand = PWA_DIR / rel
                return cand if cand.is_file() else None
            if ".." in Path(rel).parts:
                return None
            cand = data_root / rel
            if not cand.is_file():
                return None
            try:
                cand.parent.resolve().relative_to(data_root)
            except ValueError:
                return None
            return cand

        def do_HEAD(self):
            self._serve(send_body=False)

        def do_GET(self):
            self._serve(send_body=True)

        def _serve(self, send_body: bool):
            path = self._resolve()
            if path is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            size = path.stat().st_size
            ctype, _ = mimetypes.guess_type(path.name)
            ctype = ctype or "application/octet-stream"
            start, end, status = 0, size - 1, HTTPStatus.OK
            rng = self.headers.get("Range")
            if rng:
                m = RANGE_RE.match(rng.strip())
                if not m:
                    self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    return
                s_str, e_str = m.groups()
                if s_str:
                    start, end = int(s_str), (int(e_str) if e_str else size - 1)
                elif e_str:
                    start, end = max(0, size - int(e_str)), size - 1
                if start >= size or start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                status = HTTPStatus.PARTIAL_CONTENT
            length = end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            if status == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if not send_body:
                return
            with open(path, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(65536, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        break
                    left -= len(chunk)

        def log_message(self, fmt, *args):
            print(f"[batkol.bundle] {self.address_string()} {fmt % args}", flush=True)

    return RangeHandler


def serve(data_dir: Path, port: int = 8765, lan: bool = False):
    host = "0.0.0.0" if lan else "127.0.0.1"
    srv = ThreadingHTTPServer((host, port), _make_handler(data_dir))
    print(f"Serving {PWA_DIR} + {data_dir} on http://{host}:{port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def main():
    from .interleaved import default_name
    ap = argparse.ArgumentParser(description="Build virtual-player bundles or serve batkol/pwa/ locally.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_int = sub.add_parser("interleaved", help="Pack <name>.zip from ~/work/<chapter>/interleaved/units.json")
    p_int.add_argument("chapter")
    p_int.add_argument("--name")
    p_int.add_argument("--out", help="output directory (default ~/work/<chapter>/interleaved)")

    p_src = sub.add_parser("sources", help="Pack shared <chapter>_sources.zip (NL + EN chapter opus + frames.opus)")
    p_src.add_argument("chapter")
    p_src.add_argument("--out", default=str(WORK / "bundles"))
    p_src.add_argument("--rebuild-frames", action="store_true")

    p_les = sub.add_parser("lesson", help="Pack a lesson sidecar into <name>.zip (reuses <chapter>_sources.zip)")
    p_les.add_argument("lesson", help="Lesson name (e.g. lesson09) or path to dir / json")
    p_les.add_argument("--out", help="output directory (default alongside the lesson sidecar)")
    p_les.add_argument("--standalone", action="store_true", help="Include shared NL/EN/frames inside the zip")

    p_srv = sub.add_parser("serve", help="Serve batkol/pwa/ + a data directory with HTTP Range support")
    p_srv.add_argument("--dir", default=str(WORK))
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.add_argument("--lan", action="store_true")

    a = ap.parse_args()
    if a.cmd == "interleaved":
        name = a.name or default_name(a.chapter)
        out = Path(a.out).expanduser() if a.out else WORK / a.chapter / "interleaved"
        units = json.loads((WORK / a.chapter / "interleaved/units.json").read_text())
        src = sources.load(a.chapter)
        out.mkdir(parents=True, exist_ok=True)
        stats = pack_interleaved(a.chapter, units, src["nl"]["local"], src["en"]["local"], out, name)
        print(json.dumps(stats, indent=1))
    elif a.cmd == "sources":
        stats = pack_chapter_sources(a.chapter, Path(a.out).expanduser(), rebuild_frames=a.rebuild_frames)
        print(json.dumps(stats, indent=1))
    elif a.cmd == "lesson":
        stats = pack_lesson(a.lesson, Path(a.out).expanduser() if a.out else None, standalone=a.standalone)
        print(json.dumps(stats, indent=1))
    else:
        serve(Path(a.dir).expanduser(), a.port, a.lan)


if __name__ == "__main__":
    main()
