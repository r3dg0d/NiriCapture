"""Lifecycle tests for niricapture-record with fake systemd, niri and wf-recorder.

The fakes run a real background process named `wf-recorder`, so start, stop,
toggle, duplicate prevention, external-recorder detection and cleanup are
exercised against actual processes, signals and /proc, without a compositor.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/niricapture_record.py"

# A fake wf-recorder: writes its file, runs until SIGINT/SIGTERM, then
# "finalises" it. FAKE_WF_FAIL makes it exit at once like a bad codec would.
FAKE_WF = r'''
import ctypes, json, os, signal, sys, time
# Interpreter wrappers can exec under another name; look like the real thing.
ctypes.CDLL(None).prctl(15, b"wf-recorder", 0, 0, 0)  # PR_SET_NAME
args = sys.argv[1:]
with open(os.environ["MOCK_DIR"] + "/wf-args.jsonl", "a") as f:
    f.write(json.dumps(args) + "\n")
if os.environ.get("FAKE_WF_FAIL"):
    sys.exit(1)
out = args[args.index("--file") + 1]
open(out, "w").write("recording\n")
def done(*_):
    open(out, "a").write("finalised\n")
    sys.exit(0)
signal.signal(signal.SIGINT, done)
signal.signal(signal.SIGTERM, done)
while True:
    time.sleep(0.05)
'''

# systemd-run / systemctl backed by a state file holding the unit's PID.
FAKE_SYSTEMD_RUN = r'''
import json, os, subprocess, sys
state = os.environ["MOCK_DIR"] + "/unit.pid"
args = sys.argv[1:]
cut = args.index("--")
opts, cmd = args[:cut], args[cut + 1:]
if os.path.exists(state):
    try:
        os.kill(int(open(state).read()), 0)
        sys.stderr.write("Unit already exists\n"); sys.exit(1)
    except ProcessLookupError:
        pass
env = dict(os.environ)
for o in opts:
    if o.startswith("--setenv="):
        k, v = o[len("--setenv="):].split("=", 1); env[k] = v
p = subprocess.Popen(cmd, env=env, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
open(state, "w").write(str(p.pid))
open(os.environ["MOCK_DIR"] + "/systemd-run.json", "w").write(json.dumps(opts))
'''

FAKE_SYSTEMCTL = r'''
import os, signal, sys, time
state = os.environ["MOCK_DIR"] + "/unit.pid"
def alive():
    try:
        pid = int(open(state).read())
        with open(f"/proc/{pid}/stat") as f:   # a zombie counts as gone
            if f.read().rsplit(")", 1)[-1].split()[0] == "Z":
                return 0
        return pid
    except (OSError, ValueError):
        return 0
args = sys.argv[1:]
if "show" in args:
    pid = alive()
    print("active" if pid else "inactive"); print(pid); sys.exit(0)
if "stop" in args:
    pid = alive()
    if pid:
        os.kill(pid, signal.SIGINT)
        for _ in range(100):
            if not alive(): break
            time.sleep(0.05)
    try: os.unlink(state)
    except OSError: pass
    sys.exit(0)
sys.exit(1)
'''

FAKE_NIRI = r'''
import json, os, sys
args = sys.argv[1:]
outputs = {"DP-1": {"name": "DP-1", "logical": {"x": 0, "y": 0, "width": 2000, "height": 1000, "scale": 1.0}},
           "HDMI-A-1": {"name": "HDMI-A-1", "logical": {"x": 2000, "y": 0, "width": 1920, "height": 1080, "scale": 1.0}}}
if args[-1] == "focused-output":
    print(json.dumps(outputs["HDMI-A-1"]))
elif args[-1] == "outputs":
    print(json.dumps(outputs))
elif args[-1] == "workspaces":
    print(json.dumps([{"id": 7, "output": "HDMI-A-1"}]))
elif args[-1] == "focused-window":
    pos = None if os.environ.get("NO_WINDOW_POS") else [100.0, 50.0]
    print(json.dumps({"id": 1, "workspace_id": 7, "layout": {
        "tile_pos_in_workspace_view": pos, "window_size": [800, 600],
        "window_offset_in_tile": [4.0, 4.0]}}))
'''

FAKE_SIMPLE = {
    "slurp": "import os,sys\nif os.environ.get('SLURP_CANCEL'): sys.exit(1)\nprint('10,20 300x200')\n",
    "pactl": "import sys\nprint('alsa_output.test' if sys.argv[1]=='get-default-sink' else 'alsa_input.mic')\n",
    "notify-send": "import sys\n",
}


class RecorderLifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        runtime = self.dir / "run"
        runtime.mkdir(mode=0o700)
        fakes = {"wf-recorder": FAKE_WF, "systemd-run": FAKE_SYSTEMD_RUN,
                 "systemctl": FAKE_SYSTEMCTL, "niri": FAKE_NIRI, **FAKE_SIMPLE}
        for name, body in fakes.items():
            path = self.bin / name
            path.write_text(f"#!{sys.executable}\n{body}")
            path.chmod(0o700)
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ.get('PATH', '')}",
                        MOCK_DIR=str(self.dir), XDG_RUNTIME_DIR=str(runtime),
                        WAYLAND_DISPLAY="wayland-test-niricapture",
                        NIRI_SOCKET=str(runtime / "niri.sock"),
                        NIRICAPTURE_VIDEO_DIR=str(self.dir / "videos"))
        self.env.pop("NIRICAPTURE_CODEC", None)
        self.external = []
        self.addCleanup(self.kill_leftovers)

    def kill_leftovers(self):
        state = self.dir / "unit.pid"
        if state.exists():
            try:
                os.kill(int(state.read_text()), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass
        for proc in self.external:
            proc.kill()
            proc.wait()

    def run_cli(self, *args, env=None):
        argv = [sys.executable, str(SCRIPT), *args]
        if args[0] in ("start", "toggle"):
            argv.append("--quiet")
        return subprocess.run(argv, capture_output=True, text=True,
                              env=env or self.env, timeout=20)

    def wf_calls(self):
        log = self.dir / "wf-args.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def status(self):
        result = self.run_cli("status", "--json")
        return result.returncode, json.loads(result.stdout)

    def videos(self):
        return sorted((self.dir / "videos").glob("niricapture-*.mkv"))

    def start_external(self, env, name):
        proc = subprocess.Popen([str(self.bin / "wf-recorder"), "--file", str(self.dir / name)], env=env)
        self.external.append(proc)
        time.sleep(0.4)
        return proc

    # ── tests ───────────────────────────────────────────────────────────────

    def test_start_records_focused_screen_with_system_audio(self):
        result = self.run_cli("start")
        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.wf_calls()[-1]
        self.assertEqual(args[args.index("--output") + 1], "HDMI-A-1")
        self.assertIn("--audio=alsa_output.test.monitor", args)
        self.assertEqual(args[args.index("--framerate") + 1], "60")
        opts = json.loads((self.dir / "systemd-run.json").read_text())
        self.assertIn("--unit=niricapture-recording.service", opts)
        self.assertIn("--property=KillSignal=SIGINT", opts)
        code, status = self.status()
        self.assertEqual(code, 0)
        self.assertEqual(status["owner"], "niricapture")
        self.assertEqual(status["target"], "screen")
        self.assertTrue(status["file"].endswith(".mkv"))

    def test_duplicate_start_is_refused(self):
        self.assertEqual(self.run_cli("start").returncode, 0)
        again = self.run_cli("start")
        self.assertEqual(again.returncode, 1)
        self.assertIn("already recording", again.stderr)
        self.assertEqual(len(self.wf_calls()), 1)

    def test_stop_finalises_and_leaves_no_process(self):
        self.assertEqual(self.run_cli("start").returncode, 0)
        pid = self.status()[1]["pid"]
        result = self.run_cli("stop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Saved", result.stdout)
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertEqual(self.videos()[0].read_text(), "recording\nfinalised\n")
        self.assertEqual(self.status()[0], 1)

    def test_repeated_toggle_alternates_without_extra_recorders(self):
        for cycle in range(3):
            self.assertEqual(self.run_cli("toggle").returncode, 0)
            self.assertEqual(self.status()[0], 0, f"cycle {cycle}: should be recording")
            self.assertEqual(self.run_cli("toggle").returncode, 0)
            self.assertEqual(self.status()[0], 1, f"cycle {cycle}: should be stopped")
            time.sleep(1.05)  # file names have one-second resolution
        self.assertEqual(len(self.wf_calls()), 3)
        files = self.videos()
        self.assertEqual(len(files), 3)
        self.assertTrue(all(f.read_text().endswith("finalised\n") for f in files))

    def test_concurrent_toggles_start_one_recorder(self):
        procs = [subprocess.Popen([sys.executable, str(SCRIPT), "toggle", "--quiet"], env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(2)]
        codes = sorted(p.wait(timeout=20) for p in procs)
        # The lock serialises them: one starts, the other stops it again.
        self.assertEqual(codes, [0, 0])
        self.assertEqual(len(self.wf_calls()), 1)
        self.assertEqual(self.status()[0], 1)

    def test_stop_when_idle_fails_cleanly(self):
        result = self.run_cli("stop")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Not recording", result.stderr)

    def test_startup_failure_is_reported(self):
        result = self.run_cli("start", env=dict(self.env, FAKE_WF_FAIL="1"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("exited during startup", result.stderr)
        self.assertEqual(self.status()[0], 1)

    def test_recovers_after_recorder_crash(self):
        self.assertEqual(self.run_cli("start").returncode, 0)
        os.kill(self.status()[1]["pid"], signal.SIGKILL)
        time.sleep(0.3)
        self.assertEqual(self.status()[0], 1)
        self.assertEqual(self.run_cli("start").returncode, 0)
        self.assertEqual(self.run_cli("stop").returncode, 0)

    def test_region_uses_slurp_geometry(self):
        self.assertEqual(self.run_cli("start", "--target", "region", "--audio", "none").returncode, 0)
        args = self.wf_calls()[-1]
        self.assertEqual(args[args.index("--geometry") + 1], "10,20 300x200")
        self.assertFalse(any(a.startswith("--audio") for a in args))

    def test_region_cancel_starts_nothing(self):
        result = self.run_cli("start", "--target", "region", env=dict(self.env, SLURP_CANCEL="1"))
        self.assertEqual(result.returncode, 130)
        self.assertEqual(self.wf_calls(), [])

    def test_window_rectangle_from_niri_layout(self):
        self.assertEqual(self.run_cli("start", "--target", "window", "-a", "mic").returncode, 0)
        args = self.wf_calls()[-1]
        # output x 2000 + tile 100 + offset 4; y 0 + 50 + 4.
        self.assertEqual(args[args.index("--geometry") + 1], "2104,54 800x600")
        self.assertIn("--audio=alsa_input.mic", args)

    def test_window_without_position_is_an_error(self):
        result = self.run_cli("start", "--target", "window", env=dict(self.env, NO_WINDOW_POS="1"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("floating windows", result.stderr)

    def test_external_recorder_is_seen_and_stopped(self):
        # A shell such as iNiR running its own wf-recorder on this display.
        proc = self.start_external(self.env, "external.mkv")
        code, status = self.status()
        self.assertEqual((code, status["owner"]), (0, "external"))
        self.assertEqual(self.run_cli("start").returncode, 1)
        self.assertEqual(self.run_cli("toggle").returncode, 0)
        self.assertEqual(proc.wait(timeout=5), 0)
        self.assertTrue((self.dir / "external.mkv").read_text().endswith("finalised\n"))
        self.assertEqual(self.status()[0], 1)

    def test_other_display_is_ignored(self):
        self.start_external(dict(self.env, WAYLAND_DISPLAY="wayland-someone-else"), "other.mkv")
        self.assertEqual(self.status()[0], 1)

    def test_both_audio_is_rejected(self):
        result = self.run_cli("start", "both")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(self.wf_calls(), [])

    def test_requires_niri_session(self):
        env = dict(self.env)
        env.pop("NIRI_SOCKET")
        result = self.run_cli("start", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("niri Wayland session", result.stderr)


if __name__ == "__main__":
    unittest.main()
