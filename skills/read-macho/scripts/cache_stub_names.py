#!/usr/bin/env python3
"""共有キャッシュから取り出した dylib が、外部を呼ぶときの番地に名前を付ける。

cache_stub_names.py CACHE DYLIBS SYMBOLS OUT

CACHE    dyld_shared_cache_arm64e と分割ファイルを置いたディレクトリ。全部は要らない
DYLIBS   ipsw dyld extract で取り出した dylib のディレクトリ
SYMBOLS  同じビルドの DeviceSupport の arm64e/Symbols
OUT      「番地 名前」の一覧。NameStubs.java に渡す

先頭ファイル(拡張子なし)だけで始めてよい。足りない分割ファイルを呼び出し数の多い順に出すので、取って流し直す。
"""
import bisect, collections, mmap, os, pathlib, re, struct, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

CACHE = 'dyld_shared_cache_arm64e'


def signed(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


class Cache:
    def __init__(self, root):
        self.maps, self.have = [], set()
        for path in root.glob(CACHE + '*'):
            with open(path, 'rb') as f:
                data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            if data[:4] != b'dyld': continue
            self.have.add(path.name[len(CACHE):])
            at, count = struct.unpack_from('<II', data, 16)
            for i in range(count):
                va, size, off = struct.unpack_from('<QQQ', data, at + 32 * i)
                self.maps.append((va, size, off, data))
            if path.name == CACHE: head, self.base = data, struct.unpack_from('<Q', data, at)[0]
        if '' not in self.have: sys.exit(f'{root} に {CACHE} が無い')
        self.maps.sort(key=lambda m: m[0])
        at, count = struct.unpack_from('<II', head, 0x188)
        self.subs = [(self.base, '')]
        for i in range(count):
            e = head[at + 56 * i:at + 56 * i + 56]
            self.subs.append((self.base + struct.unpack_from('<Q', e, 16)[0], e[24:].split(b'\0')[0].decode()))
        self.subs.sort()

    def read(self, va, fmt):
        i = bisect.bisect_right(self.maps, va, key=lambda m: m[0]) - 1
        if i < 0: return None
        start, size, off, data = self.maps[i]
        if va + struct.calcsize(fmt) > start + size: return None
        return struct.unpack_from(fmt, data, off + va - start)[0]

    def suffix(self, va):
        return self.subs[max(0, bisect.bisect_right(self.subs, va, key=lambda s: s[0]) - 1)][1]

    def follow(self, va):
        """スタブをたどり (番地, 種別) を返す。種別は code / sel(番地はセレクタの文字列) / missing(番地の分割ファイルが無い)"""
        for _ in range(8):
            a = self.read(va, '<I')
            if a is None: return va, 'code'
            b, c = self.read(va + 4, '<I') or 0, self.read(va + 8, '<I') or 0
            if a & 0xfc000000 == 0x14000000:
                va += signed(a & 0x3ffffff, 26) * 4
                continue
            rel = signed((a >> 5 & 0x7ffff) << 2 | a >> 29 & 3, 21)
            # adr x16; mov x17, #n; sub x16, x16, x17, lsl #21; br x16
            if a & 0x9f00001f == 0x10000010 and b & 0xffe0001f == 0xd2800011 and c == 0xcb115610:
                va += rel - ((b >> 5 & 0xffff) << 21)
                continue
            if a & 0x9f000000 != 0x90000000 or b & 0xffc00000 != 0x91000000 or not a & 31 == b & 31 == b >> 5 & 31: return va, 'code'
            to = (va & ~0xfff) + (rel << 12) + (b >> 10 & 0xfff)
            if a & 31 == 1 and c & 0xfc000000 == 0x14000000: return to, 'sel'
            if a & 31 == 16 and c == 0xd61f0200:
                va = to
                continue
            # add x17; ldr x16, [x17]; braa x16, x17
            if a & 31 == 17 and c == 0xf9400230:
                p = self.read(to, '<Q')
                if p is None: return to, 'missing'
                va = self.base + (p & 0x3ffffffff) if p >> 34 else p
                continue
            return va, 'code'
        return va, 'code'


def segments(path):
    with open(path, 'rb') as f:
        head = f.read(32)
        if len(head) < 32 or struct.unpack_from('<2I', head) != (0xfeedfacf, 0x100000c): return []
        count, size = struct.unpack_from('<II', head, 16)
        cmds = f.read(size)
    out, p = [], 0
    for _ in range(count):
        c, n = struct.unpack_from('<II', cmds, p)
        if c == 0x19:
            va, vsize, off, fsize = struct.unpack_from('<4Q', cmds, p + 24)
            out.append((cmds[p + 8:p + 24].rstrip(b'\0'), va, vsize, off, fsize))
            for i in range(struct.unpack_from('<I', cmds, p + 64)[0]):
                q = p + 72 + 80 * i
                a, z, o = struct.unpack_from('<QQI', cmds, q + 32)
                if cmds[q:q + 16].rstrip(b'\0') == b'__text': out.append((b'__text', a, z, o, z))
        p += n
    return out


def outside_calls(path):
    seg = {s[0]: s for s in segments(path)}
    if b'__text' not in seg: return []
    _, lo, size, _, _ = seg[b'__TEXT']
    _, va, n, off, _ = seg[b'__text']
    with open(path, 'rb') as f:
        f.seek(off)
        words = struct.unpack('<%dI' % (n // 4), f.read(n & ~3))
    out = []
    for i, w in enumerate(words):
        if w & 0x7c000000 == 0x14000000:
            to = va + 4 * i + signed(w & 0x3ffffff, 26) * 4
            if not lo <= to < lo + size: out.append(to)
    return out


class Symbols:
    def __init__(self, root):
        self.segs = sorted(
            (va, va + fsize, off, name, p)
            for d, _, files in os.walk(root) for f in files if not os.path.islink(p := os.path.join(d, f))
            for name, va, _, off, fsize in segments(p) if name not in (b'__text', b'__LINKEDIT')
        )
        self.starts = [s[0] for s in self.segs]

    def where(self, va):
        i = bisect.bisect_right(self.starts, va) - 1
        # libobjc の __OBJC_RO(百 MB 超)の途中に、他の dylib の小さい区画が挟まることがある
        while i >= 0 and va - self.starts[i] < 1 << 29:
            if va < self.segs[i][1]: return self.segs[i]
            i -= 1
        return None

    def selector(self, va):
        s = self.where(va)
        if not s: return None
        with open(s[4], 'rb') as f:
            f.seek(s[2] + va - s[0])
            t = f.read(1024).split(b'\0')[0]
        return '_objc_msgSend$' + t.decode() if re.fullmatch(rb'[\x21-\x7e]+', t) else None

    def functions(self, wanted):
        def names(path):
            return subprocess.run(['/usr/bin/nm', '-n', path], capture_output=True, text=True).stdout
        found = {}
        with ThreadPoolExecutor(4) as pool:
            for text in pool.map(names, {s[4] for va in wanted if (s := self.where(va))}):
                for line in text.splitlines():
                    va, kind, name = (line.split(' ', 2) + ['', ''])[:3]
                    if va and int(va, 16) in wanted and (int(va, 16) not in found or kind.isupper()): found[int(va, 16)] = name
        return found


def main():
    if len(sys.argv) != 5: sys.exit(__doc__)
    cache, symbols = Cache(pathlib.Path(sys.argv[1])), Symbols(sys.argv[3])
    calls = collections.Counter()
    for path in pathlib.Path(sys.argv[2]).rglob('*'):
        if path.is_file() and not path.is_symlink(): calls.update(outside_calls(path))
    to = {va: cache.follow(va) for va in calls}
    names = symbols.functions({t for t, k in to.values() if k == 'code'})
    names |= {t: n for t, k in to.values() if k == 'sel' and (n := symbols.selector(t))}
    lack = collections.Counter()
    with open(sys.argv[4], 'w') as out:
        for va, (t, k) in sorted(to.items()):
            if k != 'missing' and t in names: out.write(f'{va:#x} {names[t]}\n')
            elif cache.suffix(t) not in cache.have and (k == 'missing' or not symbols.where(t)): lack[cache.suffix(t)] += calls[va]
    done = sum(n for va, n in calls.items() if to[va][1] != 'missing' and to[va][0] in names)
    print(f'外部の呼び出し {calls.total()} か所のうち {done} か所に名前が付いた')
    if lack: print('足りない分割ファイル(名前の無い呼び出しの数):', *(f'{s.lstrip(".")}({n})' for s, n in lack.most_common()))


if __name__ == '__main__': main()
