"""skills/read-macho の cache_stub_names.py が、共有キャッシュのスタブの形ごとに飛び先を求めることを確かめる。"""
import importlib.util
import pathlib
import struct
import tempfile
import unittest

TOOL = pathlib.Path(__file__).resolve().parents[2] / "skills/read-macho/scripts/cache_stub_names.py"
spec = importlib.util.spec_from_file_location("cache_stub_names", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

BASE, STUBS, DATA = 0x180000000, 0x190000000, 0x1A0000000
TARGET, SELECTOR = 0x180404560, 0x1F6278123


def page(op, reg, at, to):
    n = ((to >> 12) - (at >> 12)) & 0x1FFFFF if op == 0x90000000 else (to - at) & 0x1FFFFF
    return op | (n & 3) << 29 | (n >> 2) << 5 | reg


def add(reg, to):
    return 0x91000000 | (to & 0xFFF) << 10 | reg << 5 | reg


def branch(at, to):
    return 0x14000000 | (to - at) // 4 & 0x3FFFFFF


def cache_file(va, body, head=0x400, subs=()):
    data = bytearray(head) + body
    data[:15] = b"dyld_v1  arm64e"
    struct.pack_into("<II", data, 16, 0x200, 1)
    struct.pack_into("<QQQII", data, 0x200, va, len(data), 0, 5, 5)
    struct.pack_into("<II", data, 0x188, 0x240, len(subs))
    for i, (start, suffix) in enumerate(subs):
        struct.pack_into("<16xQ32s", data, 0x240 + 56 * i, start - BASE, suffix)
    return bytes(data)


class CacheStubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a = STUBS + 0x400
        words = {
            "direct": [page(0x90000000, 16, a, TARGET), add(16, TARGET), 0xD61F0200, 0xD4200020],
            # adr の結果から 0x80 << 21 を引く
            "far": [page(0x10000000, 16, a + 16, a + 0x40), 0xD2800011 | 0x80 << 5, 0xCB115610, 0xD61F0200],
            "pointer": [page(0x90000000, 17, a + 32, DATA + 0x400), add(17, DATA + 0x400), 0xF9400230, 0xD71F0A11],
            "absent": [page(0x90000000, 17, a + 48, DATA + 0x90000), add(17, DATA + 0x90000), 0xF9400230, 0xD71F0A11],
            "selector": [page(0x90000000, 1, a + 64, SELECTOR), add(1, SELECTOR), branch(a + 72, a), 0xD4200020],
            "function": [0xD503237F, 0xD65F03C0, 0, 0],
        }
        cls.at = {name: a + 16 * i for i, name in enumerate(words)}
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            name = tool.CACHE
            subs = [(STUBS, b".01"), (DATA, b".02.dylddata")]
            (root / name).write_bytes(cache_file(BASE, b"", subs=subs))
            (root / f"{name}.01").write_bytes(cache_file(STUBS, struct.pack("<24I", *sum(words.values(), []))))
            pointer = 0x8014 << 48 | TARGET - BASE
            (root / f"{name}.02.dylddata").write_bytes(cache_file(DATA, struct.pack("<Q", pointer)))
            cls.cache = tool.Cache(root)

    def test_each_stub_form_leads_to_its_target(self):
        self.assertEqual(self.cache.follow(self.at["direct"]), (TARGET, "code"))
        self.assertEqual(self.cache.follow(self.at["pointer"]), (TARGET, "code"))
        self.assertEqual(self.cache.follow(self.at["selector"]), (SELECTOR, "sel"))
        self.assertEqual(self.cache.follow(self.at["far"]), (STUBS + 0x440 - (0x80 << 21), "code"))

    def test_ordinary_code_is_its_own_target(self):
        self.assertEqual(self.cache.follow(self.at["function"]), (self.at["function"], "code"))

    def test_absent_subcache_is_reported_by_suffix(self):
        va, kind = self.cache.follow(self.at["absent"])
        self.assertEqual((va, kind), (DATA + 0x90000, "missing"))
        self.assertEqual(self.cache.suffix(va), ".02.dylddata")


if __name__ == "__main__":
    unittest.main()
