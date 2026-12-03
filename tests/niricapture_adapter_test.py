"""Exercise the public launcher with fake niri, grim and Qt child processes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "scripts/niricapture.py"
DECODE = os.getenv("NIRICAPTURE_PROTOCOL_CHECK")
MOCK = r'''
import json, os, pathlib, subprocess, sys
from PIL import Image

tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
out = pathlib.Path(os.environ["MOCK_RESULT"])
layout = {
    "DP-1": {"name": "DP-1", "logical": {"x": -3, "y": 0, "width": 3, "height": 2, "scale": 1.0}},
    "DP-2": {"name": "DP-2", "logical": {"x": 0, "y": 0, "width": 4, "height": 2, "scale": 1.5}},
    "DP-3": {"name": "DP-3", "logical": None},
}
if tool == "niri":
    if args == ["msg", "--json", "outputs"]:
        print(json.dumps(layout))
    elif args == ["msg", "--json", "focused-output"]:
        print(json.dumps(layout["DP-2"]))
    else:
        out.write_text(json.dumps({"niri_args": args}))
elif tool == "grim":
    if os.environ.get("BAD_GRIM"):
        sys.stderr.write("capture is blocked")
        sys.exit(1)
    name = args[args.index("-o") + 1]
    size = (6, 3) if name == "DP-2" else (3, 2)
    with out.with_suffix(".grim").open("a") as log:
        log.write(json.dumps(args) + "\n")
    Image.new("RGBA", size, (7, 33, 89, 255)).save(sys.stdout.buffer, format="PNG")
else:
    session = pathlib.Path(args[1])
    if os.environ.get("NIRICAPTURE_PROTOCOL_CHECK"):
        subprocess.run([os.environ["NIRICAPTURE_PROTOCOL_CHECK"], str(session)], check=True)
    assert os.environ["QT_QPA_PLATFORM"] == "wayland"
    assert os.environ["HYPRCAPTURE_NIRI"] == "1"
    assert session.stat().st_mode & 0o777 == 0o600
    data = json.loads(session.read_text())
    for monitor in data["monitors"]:
        artifact = pathlib.Path(monitor["artifactPath"])
        assert artifact.read_bytes() == bytes([7, 33, 89, 255]) * monitor["artifactWidth"] * monitor["artifactHeight"]
        assert artifact.stat().st_mode & 0o777 == 0o600
    out.write_text(json.dumps({"ui_args": args, "session": data, "scratch": str(session.parent)}))
'''


class Adapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.out = self.base / "result.json"
        for tool in ("niri", "grim", "hyprcapture-ui"):
            target = self.base / tool
            target.write_text(f"#!{sys.executable}\n" + MOCK)
            target.chmod(0o700)
        self.env = dict(os.environ, TMPDIR=str(self.base), NIRI_SOCKET="mock.sock", WAYLAND_DISPLAY="mock-0",
                        MOCK_RESULT=str(self.out), PATH=f"{self.base}:{os.environ.get('PATH', '')}")
        if DECODE:
            self.env["NIRICAPTURE_PROTOCOL_CHECK"] = DECODE

    def invoke(self, *args, env=None):
        return subprocess.run([sys.executable, str(ADAPTER), *args], env=self.env if env is None else env,
                              capture_output=True, text=True, timeout=10)

    def result(self, *args):
        proc = self.invoke(*args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(self.out.read_text())
        if "scratch" in result:
            self.assertFalse(Path(result["scratch"]).exists())
        return result

    def test_region_mixed_scale_and_negative_origin(self):
        result = self.result("region", "--save-dir", "/tmp/Example folder")
        session = result["session"]
        left, right = session["monitors"]
        self.assertEqual(left["geometry"]["x"], -3)
        self.assertEqual(right["scale"], 1.5)
        self.assertTrue(right["focused"])
        self.assertTrue(session["defaults"]["inPlaceEditToolbar"])
        self.assertEqual(session["defaults"]["saveDir"], "/tmp/Example folder")
        self.assertNotIn("--quick", result["ui_args"])

    def test_quick_screen_uses_only_focused_output(self):
        result = self.result("screen", "--cursor")
        self.assertEqual([m["name"] for m in result["session"]["monitors"]], ["DP-2"])
        self.assertIn("--quick", result["ui_args"])
        self.assertIn("-c", json.loads(self.out.with_suffix(".grim").read_text()))

    def test_quick_all(self):
        result = self.result("screen", "--all")
        self.assertEqual(len(result["session"]["monitors"]), 2)
        self.assertEqual(result["session"]["defaults"]["fullscreenScope"], "all")

    def test_screen_named_output(self):
        result = self.result("screen", "--output", "DP-1")
        self.assertEqual([m["name"] for m in result["session"]["monitors"]], ["DP-1"])
        self.assertTrue(result["session"]["monitors"][0]["focused"])

    def test_unknown_output_is_rejected(self):
        proc = self.invoke("screen", "--output", "DP-3")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no active niri output", proc.stderr)
        self.assertFalse(self.out.exists())

    def test_record_is_delegated_to_niricapture_record(self):
        recorder = self.base / "niricapture-record"
        recorder.write_text(f"#!{sys.executable}\nimport json,os,sys\n"
                            "open(os.environ['MOCK_RESULT'],'w').write(json.dumps(sys.argv[1:]))\n")
        recorder.chmod(0o700)
        proc = self.invoke("record", "toggle", "--target", "region")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(self.out.read_text()), ["toggle", "--target", "region"])

    def test_window_uses_niri_native_action(self):
        result = self.result("window")
        self.assertEqual(result["niri_args"], ["msg", "action", "screenshot-window", "--show-pointer=false"])

    def test_failed_capture_leaves_no_artifacts_or_ui(self):
        proc = self.invoke("region", env=dict(self.env, BAD_GRIM="1"))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("capture is blocked", proc.stderr)
        self.assertFalse(self.out.exists())
        self.assertFalse(list((self.base / f"hyprcapture-{os.geteuid()}").iterdir()))

    def test_runtime_symlink_is_rejected(self):
        (self.base / f"hyprcapture-{os.geteuid()}").symlink_to(self.base)
        proc = self.invoke("region")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unsafe capture scratch directory", proc.stderr)

    def test_missing_wayland_is_rejected(self):
        env = dict(self.env)
        del env["WAYLAND_DISPLAY"]
        proc = self.invoke(env=env)
        self.assertIn("within a niri Wayland session", proc.stderr)
        self.assertNotEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
