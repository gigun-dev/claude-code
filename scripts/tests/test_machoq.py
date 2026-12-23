"""skills/read-macho の machoq.py を、手元でコンパイルした Mach-O で確かめる。"""
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parents[2] / "skills/read-macho/scripts/machoq.py"
SOURCE = """
import Foundation
@inline(never) func shortLabel(_ s: String) { print(s) }
@inline(never) public func targetLong() { shortLabel("a long literal that lives in cstring") }
@inline(never) public func targetShort() { shortLabel("tiny.label") }
@inline(never) public func targetSelector() { NSUserDefaults_sync() }
@inline(never) func NSUserDefaults_sync() { UserDefaults.standard.removeObject(forKey: "k") }
@inline(never) public func untouched() { shortLabel("literal of 17 to 31 bytes") }
@inline(never) public func neighbour() { shortLabel("its neighbour 32 bytes later") }
targetLong(); targetShort(); targetSelector(); untouched(); neighbour()
"""


@unittest.skipUnless(sys.platform == "darwin", "Mach-O を作る Swift compiler が要る")
class MachoqTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(cls.tmp.name)
        (root / "main.swift").write_text(SOURCE)
        thin = []
        for arch in ("arm64", "x86_64"):
            out = root / arch
            subprocess.run(
                ["/usr/bin/xcrun", "swiftc", "-O", "-module-name", "main", "-target", f"{arch}-apple-macos14", str(root / "main.swift"), "-o", str(out)],
                check=True, capture_output=True, text=True,
            )
            thin.append(str(out))
        cls.binary = thin[0]
        cls.fat = str(root / "fat")
        subprocess.run(["/usr/bin/lipo", "-create", *thin, "-output", cls.fat], check=True)
        names = subprocess.run(["/usr/bin/nm", cls.binary], check=True, capture_output=True, text=True).stdout
        cls.address = {m[2]: hex(int(m[1], 16)) for m in re.finditer(r"^(\w+) [Tt] _\$s4main\d+(\w+)yyF$", names, re.M)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def query(self, *args, binary=None):
        return subprocess.run(
            [sys.executable, "-I", str(TOOL), binary or self.binary, *args], check=True, capture_output=True, text=True
        ).stdout

    def test_large_string_names_only_the_function_that_uses_it(self):
        out = self.query("str", "^a long literal")
        self.assertIn(self.address["targetLong"], out)
        self.assertNotIn(self.address["untouched"], out)

    def test_neighbouring_string_is_not_attributed_to_the_wrong_function(self):
        out = self.query("str", "^(literal of 17|its neighbour)")
        found = {line.split("'")[1]: (int(line.split()[0], 16), line.split("'")[2].split()) for line in out.splitlines()}
        first, second = found["literal of 17 to 31 bytes"], found["its neighbour 32 bytes later"]
        self.assertEqual(second[0] - first[0], 32)
        self.assertEqual(first[1], [self.address["untouched"]])
        self.assertEqual(second[1], [self.address["neighbour"]])

    def test_small_string_is_recovered_from_immediates(self):
        out = self.query("str", r"^tiny\.label$")
        self.assertRegex(out, r"^small 'tiny\.label'")
        self.assertIn(self.address["targetShort"], out)

    def test_selector_has_a_caller(self):
        self.assertRegex(self.query("sel", "^removeObjectForKey:$"), r"^removeObjectForKey: 0x")
        self.assertEqual(self.query("sel", "^neverSent:$"), "")

    def test_import_callers_and_function_lookup(self):
        self.assertRegex(self.query("callers", "^_swift_release$|^_objc_release"), r" 0x")
        start = self.address["targetLong"]
        self.assertEqual(self.query("fn", hex(int(start, 16) + 4)).split()[1], start)

    def test_function_list_covers_every_swift_function(self):
        listed = self.query("fns", "all").split()
        self.assertLessEqual(set(self.address.values()), set(listed))
        self.assertEqual(len(listed), len(set(listed)))

    def test_fat_binary_uses_the_arm64_slice(self):
        self.assertEqual(self.query("str", "^a long literal", binary=self.fat), self.query("str", "^a long literal"))


if __name__ == "__main__":
    unittest.main()
