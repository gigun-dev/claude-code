#!/usr/bin/env python3
"""arm64/arm64e の Mach-O を、Ghidra なしで引く。値は unslid の仮想番地。fat なら arm64e、なければ arm64 を読む。

machoq.py BIN fn ADDR...          番地を含む関数の先頭と大きさ
machoq.py BIN fns all              全関数の先頭を 1 行に 1 つ出す(DecompileList.java の @ファイル用)
machoq.py BIN stubs all            本体内のスタブの番地と名前を 1 行に 1 つ出す(NameStubs.java 用)
machoq.py BIN str REGEX           文字列 → 番地と参照元の関数(large / small string とも)
machoq.py BIN sel REGEX           セレクタ → 呼び出し元の関数(objc_stubs 経由)
machoq.py BIN callers ADDR|名前...  bl / b の飛び先(取り込み関数は名前の正規表現) → 呼び出し元の関数
machoq.py BIN ptrs ADDR...        データ上のポインタと rel32(vtable、witness table、async function pointer)
machoq.py BIN calls ADDR          関数の中の呼び出しと文字列を順に出す
"""
import bisect, re, struct, sys, collections

class M:
    def __init__(s, path):
        s.d = d = open(path, 'rb').read()
        if struct.unpack_from('>I', d)[0] == 0xcafebabe:
            arch = [struct.unpack_from('>5I', d, 8 + 20 * i) for i in range(struct.unpack_from('>I', d, 4)[0])]
            arch = sorted((x for x in arch if x[0] == 0x100000c), key=lambda x: x[1] & 0xff)
            if arch: s.d = d = d[arch[-1][2]:arch[-1][2] + arch[-1][3]]
        if struct.unpack_from('<2I', d) != (0xfeedfacf, 0x100000c): sys.exit('arm64 の Mach-O ではない')
        s.seg, s.sec, s.hdr, starts, p = [], {}, {}, None, 32
        for _ in range(struct.unpack_from('<I', d, 16)[0]):
            c, n = struct.unpack_from('<II', d, p)
            if c == 0x19:
                va, vs, fo, fs = struct.unpack_from('<4Q', d, p + 24)
                s.seg.append((va, fs, fo, d[p+8:p+24].rstrip(b'\0').decode()))
                for i in range(struct.unpack_from('<I', d, p + 64)[0]):
                    q = p + 72 + 80 * i
                    a, z, o = struct.unpack_from('<QQI', d, q + 32)
                    n2 = d[q:q+16].rstrip(b'\0').decode(); s.sec[n2] = (a, z, o); s.hdr[n2] = q
            if c == 2: sym = struct.unpack_from('<4I', d, p + 8)
            if c == 0xb: ind, = struct.unpack_from('<I', d, p + 56)
            if c == 0x26: starts = struct.unpack_from('<II', d, p + 8)
            p += n
        s.base = next(v for v, _, _, n in s.seg if n == '__TEXT')
        s.fs, a, i = [], s.base, starts[0]
        while i < sum(starts):
            v = sh = 0
            while True:
                b = d[i]; i += 1; v |= (b & 127) << sh; sh += 7
                if b < 128: break
            if not v: break
            a += v; s.fs.append(a)
        s.imp = {}
        for name in s.sec.keys() & {'__auth_stubs', '__stubs'}:
            a, z, _ = s.sec[name]
            first, size = struct.unpack_from('<2I', d, s.hdr[name] + 68)
            for i in range(z // size):
                k, = struct.unpack_from('<I', d, ind + 4 * (first + i))
                if k < sym[1]:
                    q = sym[2] + struct.unpack_from('<I', d, sym[0] + 16 * k)[0]
                    s.imp[a + size * i] = d[q:d.index(b'\0', q)].decode()
        s.sel = {}
        if '__objc_stubs' in s.sec:
            a, z, _ = s.sec['__objc_stubs']
            for t in range(a, a + z, 32):
                w = struct.unpack('<2I', s.rd(t, 8))
                r = s.adrp(w[0], t) + ((w[1] >> 10 & 0xfff) << 3)
                s.sel[t] = s.cstr(s.ptr(r))
    def rd(s, a, n):
        for v, z, o, _ in s.seg:
            if v <= a < v + z: return s.d[o+a-v:o+a-v+n]
        return b''
    def cstr(s, a, n=400):
        return s.rd(a, n).split(b'\0')[0].decode('utf8', 'replace')
    def ptr(s, a):
        r = s.rd(a, 8)
        if len(r) < 8: return 0
        v = struct.unpack('<Q', r)[0]
        if any(x <= v < x + z for x, z, _, _ in s.seg): return v
        return s.base + (v & 0xffffffff)
    @staticmethod
    def adrp(w, pc):
        i = (w >> 5 & 0x7ffff) << 2 | w >> 29 & 3
        return (pc & ~0xfff) + ((i - (1 << 21) if i >> 20 else i) << 12)
    def fn(s, a):
        i = bisect.bisect_right(s.fs, a) - 1
        return s.fs[i] if i >= 0 else 0
    def end(s, f):
        i = bisect.bisect_right(s.fs, f)
        a, z, _ = s.sec['__text']
        return s.fs[i] if i < len(s.fs) else a + z
    def scan(s, lo=None, hi=None):
        """(番地, 種別, 値) を返す。種別は call / ref / small"""
        a, z, o = s.sec['__text']; lo = lo or a; hi = hi or a + z
        words = struct.unpack_from('<%dI' % ((hi - lo) // 4), s.d, o + lo - a)
        pg, im, k = {}, {}, bisect.bisect_right(s.fs, lo)
        nxt = s.fs[k] if k < len(s.fs) else hi
        for n, w in enumerate(words):
            pc = lo + n * 4
            if pc >= nxt:
                pg, im = {}, {}; k += 1; nxt = s.fs[k] if k < len(s.fs) else hi
            r = w & 31
            if w & 0x7c000000 == 0x14000000:
                i = w & 0x3ffffff
                yield pc, 'call', pc + ((i - (1 << 26) if i >> 25 else i) << 2)
                if w >> 31:
                    for x in range(18): pg.pop(x, None); im.pop(x, None)
            elif w & 0x9f000000 == 0x90000000: pg[r] = s.adrp(w, pc); im.pop(r, None)
            elif w & 0xff800000 == 0x91000000:
                b = w >> 5 & 31
                if b in pg: yield pc, 'ref', pg[b] + ((w >> 10 & 0xfff) << (12 if w >> 22 & 1 else 0))
                im.pop(r, None)
                if r != b: pg.pop(r, None)
            elif w & 0xffc00000 == 0xf9400000 and w >> 5 & 31 in pg:
                yield pc, 'ref', pg[w >> 5 & 31] + ((w >> 10 & 0xfff) << 3)
                pg.pop(r, None); im.pop(r, None)
            elif w & 0x7f800000 in (0x52800000, 0x72800000, 0x12800000):
                h = (w >> 21 & 3) * 16; v = (w >> 5 & 0xffff) << h; op = w & 0x7f800000
                if op == 0x72800000: im[r] = im.get(r, 0) & ~(0xffff << h) | v
                else: im[r] = v if op == 0x52800000 else ~v & (2**64 - 1)
                pg.pop(r, None)
                t = im[r] >> 56
                if w >> 31 and h == 48 and t >> 4 in (0xe, 0xa) and t & 15:
                    # 下位 8 バイトを作る命令は後に来ることもあるので、組にする相手は後段で選ぶ
                    yield pc, 'small', (im[r], [im.get(r - 1), im.get(r + 1)] + [v for q, v in im.items() if abs(q - r) > 1])
    @staticmethod
    def small(v):
        hi, los = v; n = hi >> 56 & 15
        for lo in los:
            if lo is None: continue
            b = struct.pack('<QQ', lo, hi & (1 << 56) - 1)
            try: t = b[:n].decode('utf8')
            except UnicodeDecodeError: continue
            if t.isprintable() and not any(b[n:]): return t

def main():
    if len(sys.argv) < 4: sys.exit(__doc__)
    m, cmd, args = M(sys.argv[1]), sys.argv[2], sys.argv[3:]
    out = collections.defaultdict(set)
    if cmd == 'fn':
        for a in args:
            f = m.fn(int(a, 16)); print(a, hex(f), m.end(f) - f)
    elif cmd == 'fns':
        a, z, _ = m.sec['__text']
        print(*(hex(f) for f in m.fs if a <= f < a + z), sep='\n')
    elif cmd == 'stubs':
        for a, n in sorted(m.imp.items() | {(a, '_objc_msgSend$' + n) for a, n in m.sel.items() if n}): print(hex(a), n)
    elif cmd == 'str':
        rx = re.compile(args[0]); at = {}
        for n in ('__cstring', '__oslogstring'):
            if n in m.sec:
                a, z, o = m.sec[n]
                for x in re.finditer(rb'[^\0]+', m.d[o:o+z]):
                    t = x.group().decode('utf8', 'replace')
                    if rx.search(t): at[a + x.start()] = t
        for pc, k, v in m.scan():
            if k == 'ref':
                if v in at: out[v, at[v]].add(m.fn(pc))
            elif k == 'small':
                t = m.small(v)
                if t and rx.search(t): out[0, t].add(m.fn(pc))
        for t in at: out[t, at[t]]
        for (a, t), f in sorted(out.items()): print(hex(a) if a else 'small', repr(t[:160]), *map(hex, sorted(f)))
    elif cmd in ('sel', 'callers'):
        want = {a: n for a, n in m.sel.items() if re.search(args[0], n)} if cmd == 'sel' else {int(a, 16): a for a in args if a.startswith('0x')} | {k: n for a in args if not a.startswith('0x') for k, n in m.imp.items() if re.search(a, n)}
        for pc, k, v in m.scan():
            if k == 'call' and v in want: out[want[v]].add(m.fn(pc))
        for n in want.values(): print(n, *map(hex, sorted(out[n])))
    elif cmd == 'ptrs':
        want = {int(a, 16) for a in args}
        for v, z, o, n in m.seg:
            if n == '__LINKEDIT': continue
            for i in range(0, z - 3, 4):
                r, = struct.unpack_from('<i', m.d, o + i)
                if v + i + r in want and m.sec['__text'][0] + m.sec['__text'][1] <= v + i or r and v + i + r in want and v + i < m.sec['__text'][0]: print(hex(v + i + r), 'rel32', n, hex(v + i))
                if n.startswith('__DATA') or n.startswith('__AUTH'):
                    if i % 8 == 0 and i + 8 <= z and m.ptr(v + i) in want: print(hex(m.ptr(v + i)), 'ptr', n, hex(v + i))
    elif cmd == 'calls':
        f = m.fn(int(args[0], 16))
        for pc, k, v in m.scan(f, m.end(f)):
            if k == 'small':
                t = m.small(v)
                if t: print(hex(pc), 'small', repr(t))
            elif k == 'call' and not f <= v < m.end(f): print(hex(pc), 'call', '-[' + m.sel[v] + ']' if v in m.sel else m.imp.get(v, hex(v)))
            elif k == 'ref':
                c = any(n in m.sec and m.sec[n][0] <= v < sum(m.sec[n][:2]) for n in ('__cstring', '__oslogstring'))
                if c and len(m.cstr(v)) > 3 and m.rd(v - 1, 1) == b'\0': print(hex(pc), 'str', repr(m.cstr(v)[:140]))
    else: sys.exit(__doc__)
main()
