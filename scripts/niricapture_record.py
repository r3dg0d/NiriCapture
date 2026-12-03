#!/usr/bin/env python3
"""niricapture-record: single-instance screen recording for the niri compositor.

Recording runs wf-recorder (wlr-screencopy, which niri implements) inside a
transient systemd user unit, so there is exactly one recorder per session,
stopping always finalises the file with SIGINT, and nothing is left orphaned
when the launching shell, keybinding or widget goes away.

The recorder is a plain wf-recorder process on this Wayland display, so shells
that look for wf-recorder (iNiR's recorder widget, for example) see a
NiriCapture recording as active and can stop it, and `stop`/`toggle` here stop
a wf-recorder that such a shell started.
"""

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

VERSION = "0.1.0"
UNIT = "niricapture-recording.service"
TARGETS = ("screen", "region", "window")
AUDIO = ("system", "mic", "none")
CONTAINERS = ("mkv", "mp4")

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_CANCELLED = 130


class RecordError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


# ── small helpers ────────────────────────────────────────────────────────────

def run(argv, timeout=10, check=True):
    try:
        proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise RecordError(f"{argv[0]} is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise RecordError(f"{argv[0]} timed out") from exc
    if check and proc.returncode != 0:
        detail = (proc.stderr or "").strip() or f"exit status {proc.returncode}"
        raise RecordError(f"{argv[0]} failed: {detail}")
    return proc


def runtime_dir():
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        raise RecordError("XDG_RUNTIME_DIR is not set; run from your graphical session")
    path = Path(base) / "niricapture"
    path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    if not path.is_dir() or path.is_symlink() or st.st_uid != os.geteuid():
        raise RecordError(f"unsafe runtime directory: {path}")
    return path


def state_file():
    return runtime_dir() / "recording.json"


@contextlib.contextmanager
def session_lock():
    """Serialise start/stop/toggle so rapid key repeats cannot race."""
    with open(runtime_dir() / "record.lock", "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def notify(args, summary, body=""):
    if getattr(args, "quiet", False) or not shutil.which("notify-send"):
        return
    subprocess.Popen(["notify-send", "-a", "NiriCapture", "-i", "media-record", summary, body],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def socket_path(display, runtime):
    display = display or "wayland-0"
    return display if display.startswith("/") else f"{runtime}/{display}"


def our_socket():
    return socket_path(os.environ.get("WAYLAND_DISPLAY", ""), os.environ.get("XDG_RUNTIME_DIR", ""))


# ── recorder discovery ───────────────────────────────────────────────────────

def is_alive(pid, proc_root="/proc"):
    """True for a running process; an exited one its parent has not reaped is gone."""
    try:
        stat = Path(proc_root, str(pid), "stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[-1].split()[0] not in ("Z", "X")

def unit_main_pid():
    proc = run(["systemctl", "--user", "show", "--property=ActiveState,MainPID", "--value", UNIT],
               check=False)
    lines = (proc.stdout or "").split()
    if proc.returncode != 0 or len(lines) < 2:
        return 0
    state, pid = lines[0], lines[1]
    if state not in ("active", "activating", "deactivating"):
        return 0
    try:
        return int(pid)
    except ValueError:
        return 0


def session_recorder_pids(proc_root="/proc"):
    """wf-recorder processes of this user that capture this Wayland display."""
    uid, ours, pids = os.geteuid(), our_socket(), []
    for entry in Path(proc_root).iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if (entry / "comm").read_text().strip() != "wf-recorder":
                continue
            if not is_alive(entry.name, proc_root):
                continue
            if entry.stat().st_uid != uid:
                continue
            env = dict(item.split("=", 1) for item in
                       (entry / "environ").read_bytes().decode(errors="replace").split("\0")
                       if "=" in item)
        except OSError:
            continue
        if socket_path(env.get("WAYLAND_DISPLAY", ""), env.get("XDG_RUNTIME_DIR", "")) == ours:
            pids.append(int(entry.name))
    return sorted(pids)


def current_status():
    owned = unit_main_pid()
    foreign = [pid for pid in session_recorder_pids() if pid != owned]
    info = {"recording": bool(owned or foreign), "owner": None, "pid": None,
            "file": None, "target": None, "startedAt": None, "unit": UNIT}
    if owned:
        info.update(owner="niricapture", pid=owned)
        with contextlib.suppress(OSError, ValueError):
            saved = json.loads(state_file().read_text())
            # A state file from an earlier recording must not describe this one.
            if saved.get("pid") == owned:
                info.update({k: saved.get(k) for k in ("file", "target", "startedAt")})
    elif foreign:
        info.update(owner="external", pid=foreign[0])
    return info


# ── capture geometry ─────────────────────────────────────────────────────────

def niri_json(*what):
    try:
        return json.loads(run(["niri", "msg", "--json", *what]).stdout)
    except json.JSONDecodeError as exc:
        raise RecordError(f"unexpected niri IPC reply to {' '.join(what)}") from exc


def focused_output_name():
    output = niri_json("focused-output") or {}
    name = output.get("name")
    if not isinstance(name, str) or not name or name.startswith("-"):
        raise RecordError("niri reported no focused output")
    return name


def window_geometry():
    window = niri_json("focused-window")
    if not window:
        raise RecordError("no window is focused")
    layout = window.get("layout") or {}
    pos = layout.get("tile_pos_in_workspace_view")
    size = layout.get("window_size")
    offset = layout.get("window_offset_in_tile") or [0, 0]
    if not pos or not size:
        raise RecordError("niri reports on-screen positions only for floating windows; "
                          "float the window (toggle-window-floating) or record a region instead")
    workspaces = {ws.get("id"): ws for ws in niri_json("workspaces") or []}
    output_name = (workspaces.get(window.get("workspace_id")) or {}).get("output")
    outputs = niri_json("outputs") or {}
    output = outputs.get(output_name) or {}
    logical = output.get("logical")
    if not logical:
        raise RecordError("could not resolve the output that shows the focused window")
    x = logical["x"] + pos[0] + offset[0]
    y = logical["y"] + pos[1] + offset[1]
    w, h = size
    # Clip to the output: wf-recorder cannot capture off-screen pixels.
    x0, y0 = max(x, logical["x"]), max(y, logical["y"])
    x1 = min(x + w, logical["x"] + logical["width"])
    y1 = min(y + h, logical["y"] + logical["height"])
    if x1 - x0 < 2 or y1 - y0 < 2:
        raise RecordError("the focused window is not visible on its output")
    return f"{round(x0)},{round(y0)} {round(x1 - x0)}x{round(y1 - y0)}"


def region_geometry():
    proc = run(["slurp", "-d"], timeout=600, check=False)
    geometry = (proc.stdout or "").strip()
    if proc.returncode != 0 or not geometry:
        raise Cancelled()
    return geometry


def audio_args(mode):
    if mode == "none":
        return []
    if shutil.which("pactl"):
        if mode == "system":
            sink = run(["pactl", "get-default-sink"], check=False).stdout.strip()
            if sink:
                return [f"--audio={sink}.monitor"]
        else:
            source = run(["pactl", "get-default-source"], check=False).stdout.strip()
            if source:
                return [f"--audio={source}"]
    # wf-recorder's bare --audio uses the default source.
    return ["--audio"]


# ── commands ─────────────────────────────────────────────────────────────────

def video_dir(args):
    if args.output_dir:
        base = Path(args.output_dir).expanduser()
    elif os.environ.get("NIRICAPTURE_VIDEO_DIR"):
        base = Path(os.environ["NIRICAPTURE_VIDEO_DIR"]).expanduser()
    else:
        videos = ""
        if shutil.which("xdg-user-dir"):
            videos = run(["xdg-user-dir", "VIDEOS"], check=False).stdout.strip()
        if not videos or Path(videos) == Path.home():
            videos = str(Path.home() / "Videos")
        base = Path(videos) / "Recordings"
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def require_session():
    if not os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("NIRI_SOCKET"):
        raise RecordError("run niricapture-record from within a niri Wayland session")


def start(args):
    require_session()
    status = current_status()
    if status["recording"]:
        who = "NiriCapture" if status["owner"] == "niricapture" else "another wf-recorder"
        raise RecordError(f"{who} is already recording on this display (pid {status['pid']}); "
                          "use `niricapture-record stop` or `toggle`")
    recorder = shutil.which("wf-recorder")
    if not recorder:
        raise RecordError("wf-recorder must be installed to record")

    if args.target == "region":
        geometry = region_geometry()
        target = ["--geometry", geometry]
    elif args.target == "window":
        target = ["--geometry", window_geometry()]
    else:
        target = ["--output", args.output or focused_output_name()]

    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    out = video_dir(args) / f"niricapture-{stamp}.{args.container}"
    cmd = [recorder, *target, "--file", str(out), "--framerate", str(args.fps)]
    if args.codec:
        cmd += ["--codec", args.codec]
    cmd += audio_args(args.audio)

    # An absolute socket path cannot resolve against a different runtime dir.
    env = [f"--setenv=WAYLAND_DISPLAY={our_socket()}",
           f"--setenv=NIRI_SOCKET={os.environ['NIRI_SOCKET']}"]
    run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={UNIT}",
         "--service-type=exec", "--description=NiriCapture screen recording",
         "--property=KillSignal=SIGINT", "--property=KillMode=mixed",
         "--property=TimeoutStopSec=20s", "--property=UMask=0077",
         *env, "--", *cmd])

    # wf-recorder exits at once on a bad output, geometry or codec: say so
    # here instead of reporting a recording that is not happening.
    deadline = time.monotonic() + args.startup_grace
    while time.monotonic() < deadline:
        time.sleep(0.1)
        if not unit_main_pid():
            raise RecordError("wf-recorder exited during startup; see "
                              f"`journalctl --user -u {UNIT} -n 50`")
    pid = unit_main_pid()
    record = {"pid": pid, "file": str(out), "target": args.target,
              "startedAt": dt.datetime.now().astimezone().isoformat(timespec="seconds")}
    tmp = state_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(record))
    tmp.replace(state_file())
    print(f"Recording {args.target} → {out}")
    notify(args, "Recording started", out.name)
    return EXIT_OK


def wait_gone(pid, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not is_alive(pid):
            return True
        time.sleep(0.1)
    return False


def stop(args):
    status = current_status()
    if not status["recording"]:
        print("Not recording.", file=sys.stderr)
        return EXIT_FAIL
    if status["owner"] == "niricapture":
        # KillSignal=SIGINT lets wf-recorder write the container index.
        run(["systemctl", "--user", "stop", UNIT], timeout=30)
    else:
        foreign = [pid for pid in session_recorder_pids()]
        if len(foreign) != 1:
            raise RecordError(f"{len(foreign)} wf-recorder processes on this display; "
                              "refusing to guess which one to stop")
        pid = foreign[0]
        for sig, grace in ((signal.SIGINT, 5), (signal.SIGTERM, 5)):
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, sig)
            if wait_gone(pid, grace):
                break
        else:
            raise RecordError(f"wf-recorder {pid} did not stop")
    with contextlib.suppress(OSError):
        state_file().unlink()
    if status["file"]:
        print(f"Saved {status['file']}")
        notify(args, "Recording saved", Path(status["file"]).name)
    else:
        print("Stopped recording.")
        notify(args, "Recording stopped")
    return EXIT_OK


def toggle(args):
    return stop(args) if current_status()["recording"] else start(args)


def show_status(args):
    status = current_status()
    if args.json:
        print(json.dumps(status))
    elif status["recording"]:
        where = f" → {status['file']}" if status["file"] else ""
        print(f"Recording ({status['owner']}, pid {status['pid']}){where}")
    else:
        print("Not recording")
    return EXIT_OK if status["recording"] else EXIT_FAIL


def parser():
    p = argparse.ArgumentParser(
        prog="niricapture-record",
        description="Single-instance wf-recorder screen recording for niri.")
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    def recording_options(sp):
        sp.add_argument("legacy_audio", nargs="?", choices=AUDIO + ("both",),
                        help=argparse.SUPPRESS)
        sp.add_argument("-t", "--target", choices=TARGETS, default="screen",
                        help="focused screen (default), a slurp region, or the focused window's rectangle")
        sp.add_argument("-a", "--audio", choices=AUDIO, default=None,
                        help="system (default sink monitor, default), mic, or none")
        sp.add_argument("-o", "--output", help="record this output (connector name) in screen mode")
        sp.add_argument("--fps", type=int, default=int(os.environ.get("NIRICAPTURE_FPS", "60")))
        sp.add_argument("--codec", default=os.environ.get("NIRICAPTURE_CODEC"),
                        help="FFmpeg encoder passed to wf-recorder, e.g. libx264, h264_vaapi")
        sp.add_argument("--container", choices=CONTAINERS, default="mkv")
        sp.add_argument("--output-dir", help="where to save (default: $NIRICAPTURE_VIDEO_DIR "
                                             "or XDG Videos/Recordings)")
        sp.add_argument("--startup-grace", type=float, default=0.8, help=argparse.SUPPRESS)
        sp.add_argument("-q", "--quiet", action="store_true", help="no desktop notifications")

    recording_options(sub.add_parser("start", help="start recording"))
    recording_options(sub.add_parser("toggle", help="stop if recording, otherwise start"))
    sp = sub.add_parser("stop", help="stop the recording on this display and save it")
    sp.add_argument("-q", "--quiet", action="store_true")
    sp = sub.add_parser("status", help="exit 0 while recording, 1 otherwise")
    sp.add_argument("--json", action="store_true", help="machine-readable status")
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.command in ("start", "toggle"):
        if args.legacy_audio == "both":
            p.error("wf-recorder records one audio source; choose system, mic or none")
        if args.audio is None:
            args.audio = args.legacy_audio or "system"
        if not 1 <= args.fps <= 240:
            p.error("--fps must be between 1 and 240")
        if args.output and args.target != "screen":
            p.error("--output only applies to --target screen")
    handler = {"start": start, "stop": stop, "toggle": toggle, "status": show_status}[args.command]
    if args.command == "status":
        return handler(args)
    with session_lock():
        return handler(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Cancelled:
        sys.exit(EXIT_CANCELLED)
    except RecordError as exc:
        print(f"niricapture-record: {exc}", file=sys.stderr)
        sys.exit(EXIT_FAIL)
    except KeyboardInterrupt:
        sys.exit(EXIT_CANCELLED)
