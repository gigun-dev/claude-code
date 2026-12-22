import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/ios-device-build/scripts/device_build.sh"
UDID = "00008140-TEST"

XCRUN = """#!/bin/bash
if [[ "$1 $2 $3" == "devicectl list devices" ]]; then
  cat > "$5" <<'JSON'
{"result": {"devices": [{"connectionProperties": {"pairingState": "paired", "transportType": "wired"},
  "hardwareProperties": {"udid": "%s"}, "deviceProperties": {"name": "Test iPhone"}}]}}
JSON
  exit 0
fi
printf '%%s\\n' "$*" >> "$STUB_LOG"
""" % UDID

# Writes DerivedData the way xcodebuild does: info.plist names the project,
# Products holds the .app unless STUB_NO_APP is set.
XCODEBUILD = """#!/usr/bin/env python3
import os, plistlib, sys
from pathlib import Path
args = sys.argv[1:]
dd = Path(args[args.index("-derivedDataPath") + 1])
project = args[args.index("-project") + 1]
dd.mkdir(parents=True, exist_ok=True)
(dd / "info.plist").write_bytes(plistlib.dumps({"WorkspacePath": project}))
with open(os.environ["STUB_LOG"], "a") as log:
    log.write("build " + str(dd) + "\\n")
if not os.environ.get("STUB_NO_APP"):
    app = dd / "Build/Products/Debug-iphoneos/App.app"
    app.mkdir(parents=True, exist_ok=True)
    (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "dev.example.app"}))
"""


class DeviceBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for name, body in (("xcrun", XCRUN), ("xcodebuild", XCODEBUILD)):
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
        self.cache = self.tmp / "cache"
        self.project = self.make_project("App")
        self.env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
                        IOS_DEVICE_BUILD_CACHE=str(self.cache), STUB_LOG=str(self.tmp / "log"))

    def tearDown(self):
        subprocess.run(["rm", "-rf", str(self.tmp)], check=True)

    def make_project(self, name):
        project = self.tmp / name / f"{name}.xcodeproj"
        project.mkdir(parents=True)
        return project

    def run_build(self, *extra, env=None, project=None):
        return subprocess.run(
            ["bash", str(SCRIPT), "--project", str(project or self.project), "--scheme", "App",
             "--device", UDID, "--no-launch", *extra],
            capture_output=True, text=True, env=env or self.env)

    def test_rebuild_reuses_derived_data_and_never_reports_the_previous_app(self):
        first = self.run_build()
        self.assertEqual(first.returncode, 0, first.stderr)
        derived = json.loads(first.stdout)["derived_data"]
        self.assertTrue(derived.startswith(str(self.cache)))

        stale = self.run_build(env=dict(self.env, STUB_NO_APP="1"))
        self.assertEqual(stale.returncode, 10, stale.stderr)
        self.assertIn("no .app found", stale.stderr)

        again = self.run_build()
        self.assertEqual(json.loads(again.stdout)["derived_data"], derived)
        self.assertEqual([p.name for p in self.cache.iterdir()], [Path(derived).name])
        self.assertFalse((Path(derived) / ".device-build.lock").exists())

    def test_derived_data_of_a_removed_project_is_pruned(self):
        gone = self.make_project("Gone")
        self.assertEqual(self.run_build(project=gone).returncode, 0)
        kept = self.make_project("Kept")
        self.assertEqual(self.run_build(project=kept).returncode, 0)
        subprocess.run(["rm", "-rf", str(gone.parent)], check=True)

        self.assertEqual(self.run_build().returncode, 0)
        names = sorted(p.name.split("-")[0] for p in self.cache.iterdir())
        self.assertEqual(names, ["App", "Kept"])

    def test_explicit_path_that_is_not_derived_data_is_left_alone(self):
        unrelated = self.tmp / "unrelated"
        (unrelated / "Build/Products").mkdir(parents=True)
        result = self.run_build("--derived-data", str(unrelated))
        self.assertEqual(result.returncode, 2)
        self.assertTrue((unrelated / "Build/Products").is_dir())

    def test_concurrent_build_on_the_same_derived_data_is_refused(self):
        derived = self.tmp / "dd"
        (derived / ".device-build.lock").mkdir(parents=True)
        (derived / ".device-build.lock/pid").write_text(str(os.getpid()))
        result = self.run_build("--derived-data", str(derived))
        self.assertEqual(result.returncode, 3)
        self.assertTrue((derived / ".device-build.lock").is_dir())

    def test_dry_run_writes_nothing(self):
        result = self.run_build("--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["derived_data"].startswith(str(self.cache)))
        self.assertFalse(self.cache.exists())


if __name__ == "__main__":
    unittest.main()
