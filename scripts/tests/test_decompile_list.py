"""skills/read-macho の DecompileList.java が、REA で開けるプロジェクトを残すことを確かめる。"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[2] / "skills/read-macho/scripts"
GHIDRA = shutil.which("ghidra-analyzeHeadless")
SOURCE = """
#include <stdio.h>
#include <string.h>
__attribute__((noinline)) int helper(const char *s) { return (int)strlen(s) * 3; }
__attribute__((noinline)) int second(const char *s) { return helper(s) + (int)strlen(s + 1); }
int main(int c, char **v) { printf("%d\\n", helper(v[0]) + second(v[0])); return 0; }
"""
# 保存されたプロジェクトだけを読み、関数ごとの範囲と呼び出し元を出す
INSPECT = """
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
public class Inspect extends GhidraScript {
  public void run() throws Exception {
    for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
      StringBuilder callers = new StringBuilder();
      for (Function c : f.getCallingFunctions(monitor)) callers.append(c.getEntryPoint()).append(",");
      println("FN " + f.getEntryPoint() + " " + f.getBody().getNumAddresses() + " [" + callers + "]");
    }
  }
}
"""


@unittest.skipUnless(sys.platform == "darwin" and GHIDRA, "macOS と ghidra-analyzeHeadless が要る")
class DecompileListTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name).resolve()
        for name in ("project", "out", "inspect"):
            (self.root / name).mkdir()
        (self.root / "inspect/Inspect.java").write_text(INSPECT)
        (self.root / "t.c").write_text(SOURCE)
        self.binary = self.root / "t"
        subprocess.run(
            ["/usr/bin/xcrun", "clang", "-arch", "arm64", "-O1", str(self.root / "t.c"), "-o", str(self.binary)],
            check=True, capture_output=True, text=True,
        )
        names = subprocess.run(["/usr/bin/nm", str(self.binary)], check=True, capture_output=True, text=True).stdout
        self.address = {m[2]: int(m[1], 16) for m in re.finditer(r"^(\w+) T _(helper|second|main)$", names, re.M)}

    def ghidra(self, *args):
        done = subprocess.run(
            [GHIDRA, str(self.root / "project"), "p", *args], check=True, capture_output=True, text=True
        )
        return done.stdout + done.stderr

    def run_script(self, source, out, *names):
        return self.ghidra(
            *source, "-noanalysis", "-scriptPath", str(SCRIPTS), "-postScript", "DecompileList.java", out,
            *(hex(self.address[n]) for n in names),
        )

    def saved(self):
        text = self.ghidra(
            "-process", "t", "-noanalysis", "-readOnly", "-scriptPath", str(self.root / "inspect"), "-postScript", "Inspect.java"
        )
        return {
            int(m[1], 16): (int(m[2]), {int(c, 16) for c in m[3].split(",") if c})
            for m in re.finditer(r"FN ([0-9a-f]+) (\d+) \[([^\]]*)\]", text)
        }

    def test_functions_added_by_a_later_run_stay_in_the_project(self):
        out = self.root / "out"
        self.run_script(["-import", str(self.binary)], str(out), "helper", "main")
        self.assertNotIn(self.address["second"], self.saved())
        registered = self.run_script(["-process", "t"], "-", "second")
        self.assertIn("registered 1 of 1", registered)
        self.assertEqual(
            {p.name for p in out.iterdir()}, {f"{hex(self.address[n])}.c" for n in ("helper", "main")}
        )
        saved = self.saved()
        self.assertGreater(saved[self.address["main"]][0], 4)
        self.assertEqual(saved[self.address["helper"]][1], {self.address["main"], self.address["second"]})


if __name__ == "__main__":
    unittest.main()
