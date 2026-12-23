"""skills/read-macho の NameStubs.java で付けた名前が、逆コンパイル結果に出ることを確かめる。"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[2] / "skills/read-macho/scripts"
GHIDRA = shutil.which("ghidra-analyzeHeadless")
# far_call は本体の 64MB 先を呼ぶ。共有キャッシュから取り出した dylib が外のスタブを呼ぶ形と同じ
SOURCE = """
#import <Foundation/Foundation.h>
__attribute__((noinline)) id selector(NSMutableArray *a) { [a removeLastObject]; return [a lastObject]; }
__asm__(".globl _far_call\\n.p2align 2\\n_far_call:\\nstp x29, x30, [sp, #-16]!\\n.inst 0x95000000\\nldp x29, x30, [sp], #16\\nret\\n");
int main(void) { return selector([NSMutableArray array]) != nil; }
"""


def run(*args):
    return subprocess.run([str(a) for a in args], check=True, capture_output=True, text=True).stdout


@unittest.skipUnless(sys.platform == "darwin" and GHIDRA, "macOS と ghidra-analyzeHeadless が要る")
class NameStubsTest(unittest.TestCase):
    def test_stub_names_reach_the_decompiled_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp).resolve()
            (root / "project").mkdir()
            (root / "out").mkdir()
            (root / "t.m").write_text(SOURCE)
            binary = root / "t"
            run("/usr/bin/xcrun", "clang", "-arch", "arm64", "-O1", "-fobjc-arc", "-framework", "Foundation", root / "t.m", "-o", binary)
            at = {m[2]: int(m[1], 16) for m in re.finditer(r"^(\w+) T _(selector|far_call)$", run("/usr/bin/nm", binary), re.M)}
            listed = run(sys.executable, "-I", SCRIPTS / "machoq.py", binary, "stubs", "all")
            self.assertRegex(listed, r"0x\w+ _objc_msgSend\$removeLastObject\n")
            (root / "names").write_text(f"{listed}{at['far_call'] + 4 + (1 << 26):#x} _outside_target\n")
            log = run(
                GHIDRA, root / "project", "p", "-import", binary, "-noanalysis", "-scriptPath", SCRIPTS,
                "-postScript", "NameStubs.java", root / "names",
                "-postScript", "DecompileList.java", root / "out", hex(at["selector"]), hex(at["far_call"]),
            )
            self.assertIn("written 2 failed 0", log)
            self.assertIn("removeLastObject", (root / "out" / f"{at['selector']:#x}.c").read_text())
            self.assertIn("_outside_target", (root / "out" / f"{at['far_call']:#x}.c").read_text())


if __name__ == "__main__":
    unittest.main()
