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
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import build, sources

WORK = Path.home() / "work"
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
    else:
        serve(Path(a.dir).expanduser(), a.port, a.lan)


if __name__ == "__main__":
    main()
