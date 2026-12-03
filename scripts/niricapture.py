#!/usr/bin/env python3
"""niricapture: screenshots with annotation for the niri compositor.

Captures frozen output images with grim, reads the output layout and focus
over niri IPC, and opens them in the HyprCapture editor (hyprcapture-ui).
`niricapture record ...` runs niricapture-record.
"""

import argparse
import json
import math
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import uuid


VERSION = "0.1.0"
MIB = 1024 * 1024
MAX_ARTIFACT_BYTES = 512 * MIB
MAX_SESSION_BYTES = 768 * MIB


def run(*argv, stdout=subprocess.PIPE, timeout=12):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=stdout,
                              stderr=subprocess.PIPE, check=True, timeout=timeout)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode(errors="replace").strip()
        raise RuntimeError(f"{argv[0]} failed: {detail or exc.returncode}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{argv[0]} timed out") from exc


def query(name):
    return json.loads(run("niri", "msg", "--json", name).stdout)


def output_layout(outputs, focus):
    if not isinstance(outputs, dict):
        raise ValueError("invalid niri outputs response")
    layouts = []
    for connector, data in outputs.items():
        if not isinstance(data, dict):
            raise ValueError("invalid niri output")
        logical = data.get("logical")
        if logical is None:  # disabled output
            continue
        if not isinstance(logical, dict):
            raise ValueError("invalid niri logical geometry")
        geo = {key: logical[key] for key in ("x", "y", "width", "height")}
        if any(type(v) is not int or abs(v) > 1_000_000 for v in geo.values()):
            raise ValueError("invalid niri output geometry")
        if min(geo["width"], geo["height"]) < 1:
            raise ValueError("empty niri output")
        scale = float(logical["scale"])
        if not math.isfinite(scale) or not 0.01 <= scale <= 100:
            raise ValueError("invalid niri output scale")
        name = data.get("name", connector)
        if not isinstance(name, str) or not name or name.startswith("-"):
            raise ValueError("invalid niri connector name")
        # grim returns display-oriented pixels; do not rotate the artifact twice.
        layouts.append({"name": name, "geometry": geo, "scale": scale,
                        "transform": 0, "focused": name == focus})
    if not 1 <= len(layouts) <= 64:
        raise ValueError("expected 1–64 active niri outputs")
    if not any(m["focused"] for m in layouts):
        layouts[0]["focused"] = True
    return layouts


def runtime_root():
    # Use the same root as the Qt helper, with no reliance on /dev/shm capacity.
    tmp = Path(tempfile.gettempdir()).resolve()
    root = tmp / f"hyprcapture-{os.geteuid()}"
    root.mkdir(mode=0o700, exist_ok=True)
    st = root.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise RuntimeError(f"unsafe capture scratch directory: {root}")
    return root


def capture_output(layout, scratch, idx, cursor, remaining):
    from PIL import Image  # imported lazily so --help works without Pillow

    png = scratch / f"monitor-{idx}.png"
    rgba = scratch / f"monitor-{idx}.rgba"
    with png.open("xb") as out:
        run("grim", *(["-c"] if cursor else []), "-o", layout["name"], "-", stdout=out)
    with Image.open(png, formats=("PNG",)) as image:
        width, height = image.size
        size = width * height * 4
        if not (0 < width <= 32768 and 0 < height <= 32768 and
                size <= min(remaining, MAX_ARTIFACT_BYTES)):
            raise ValueError("screenshot exceeds the HyprCapture UI's image budget")
        with rgba.open("xb") as out:
            out.write(image.convert("RGBA").tobytes())
    png.unlink()
    return ({**layout, "artifactPath": str(rgba), "artifactWidth": width,
             "artifactHeight": height, "artifactTopDown": True}, size)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["record"]:
        recorder = Path(__file__).resolve().with_name("niricapture-record")
        target = str(recorder) if recorder.exists() else "niricapture-record"
        os.execvp(target, [target, *argv[1:]])
    parser = argparse.ArgumentParser(
        prog="niricapture", formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
        epilog="modes:\n  region   frozen desktop, drag a region, annotate, save or copy\n"
               "  screen   quick screenshot of the focused output (--all: every output)\n"
               "  window   niri's native focused-window screenshot\n"
               "  record   screen recording; see `niricapture record --help`")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    parser.add_argument("mode", nargs="?", default="region", choices=("region", "screen", "window"),
                        help="interactive frozen desktop, quick focused screen, or native focused window")
    parser.add_argument("--cursor", action="store_true", help="include the mouse pointer in capture")
    parser.add_argument("--all", action="store_true", help="capture all screens in screen mode")
    parser.add_argument("--output", help="capture this output (connector name) in screen mode")
    parser.add_argument("--save-dir", type=Path, help="custom save directory for the Qt capture UI")
    args = parser.parse_args(argv)
    if (args.all or args.output) and args.mode != "screen":
        parser.error("--all and --output require screen mode")
    if args.all and args.output:
        parser.error("--all and --output are mutually exclusive")
    if args.save_dir and args.mode == "window":
        parser.error("window uses niri's configured screenshot path")
    if not os.environ.get("NIRI_SOCKET") or not os.environ.get("WAYLAND_DISPLAY"):
        raise RuntimeError("run niricapture from within a niri Wayland session")

    os.umask(0o077)
    if args.mode == "window":
        run("niri", "msg", "action", "screenshot-window",
            f"--show-pointer={str(args.cursor).lower()}")
        return 0

    outputs = query("outputs")
    focused = query("focused-output")
    layouts = output_layout(outputs, (focused or {}).get("name"))
    if args.mode == "screen" and args.output:
        layouts = [m for m in layouts if m["name"] == args.output]
        if not layouts:
            raise RuntimeError(f"no active niri output named {args.output!r}")
        layouts[0]["focused"] = True
    elif args.mode == "screen" and not args.all:
        layouts = [m for m in layouts if m["focused"]]

    root = runtime_root()
    with tempfile.TemporaryDirectory(prefix="niri-", dir=root) as path:
        scratch = Path(path)
        remaining = MAX_SESSION_BYTES
        monitors = []
        for idx, layout in enumerate(layouts):
            monitor, size = capture_output(layout, scratch, idx, args.cursor, remaining)
            remaining -= size
            monitors.append(monitor)
        defaults = {"mode": "region" if args.mode == "region" else "fullscreen",
                    "fullscreenScope": "all" if args.all else "current",
                    "overlayScope": "focus",
                    "save": True, "clipboard": True, "rememberSettings": False,
                    "dynamicWindowMetadata": False, "windowWheelScroll": False,
                    "fushionMode": False, "inPlaceEditToolbar": args.mode == "region",
                    "showHdrControl": False, "showThumbnail": True}
        if args.save_dir:
            defaults["saveDir"] = str(args.save_dir.expanduser().absolute())
        session = {"id": f"niri-{uuid.uuid4().hex}", "regionCaptureAvailable": True,
                   "defaults": defaults, "monitors": monitors, "windows": []}
        metadata = scratch / "session.json"
        metadata.write_text(json.dumps(session), encoding="utf-8")

        cmd = ["hyprcapture-ui", "--session-json-file", str(metadata)]
        if args.mode == "screen":
            cmd.append("--quick")
        env = dict(os.environ, HYPRCAPTURE_NIRI="1", TMPDIR=str(root.parent), QT_QPA_PLATFORM="wayland")
        # Wait for the UI to finish so its raw artifacts remain valid until read.
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, env=env).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        print(f"niricapture: {exc}", file=sys.stderr)
        raise SystemExit(1)
