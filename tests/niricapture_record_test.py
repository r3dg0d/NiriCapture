"""Check that recording is scoped to one unit and uses the portal."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/niricapture-record"


class Recorder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "command.json"
        self.video = self.dir / "video folder"
        self.env = dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}",
                        NIRI_SOCKET="fake.sock", WAYLAND_DISPLAY="fake-0",
                        NIRICAPTURE_VIDEO_DIR=str(self.video), MOCK_LOG=str(self.out))
        for command in ("gpu-screen-recorder", "systemd-run", "systemctl"):
            p = self.dir / command
            p.write_text(f"#!{sys.executable}\n"
                         "import json,os,sys\n"
                         "with open(os.environ['MOCK_LOG'], 'w') as f: json.dump(sys.argv, f)\n")
            p.chmod(0o700)

    def run_script(self, *args):
        return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True,
                              text=True, env=self.env, timeout=5)

    def test_portal_video_with_both_audio_sources(self):
        result = self.run_script("start", "both")
        self.assertEqual(result.returncode, 0, result.stderr)
        command = json.loads(self.out.read_text())
        cut = command.index("--")
        self.assertIn("--unit=niricapture-recording.service", command[:cut])
        self.assertIn("--property=KillSignal=SIGINT", command[:cut])
        self.assertEqual(command[cut + 2:-1], ["-w", "portal", "-f", "60", "-a",
                                               "default_output", "-a", "default_input", "-o"])
        self.assertEqual(Path(command[-1]).parent, self.video)

    def test_stop_only_own_unit(self):
        result = self.run_script("stop")
        self.assertEqual(result.returncode, 0, result.stderr)
        command = json.loads(self.out.read_text())
        self.assertEqual(command[1:], ["--user", "stop", "niricapture-recording.service"])

    def test_rejects_unknown_audio(self):
        self.assertEqual(self.run_script("start", "unknown").returncode, 2)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
