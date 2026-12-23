// 引数: <名前の一覧(1 行に「番地 名前」)>。呼び出し先のスタブに名前を付ける。本体の外なら、その番地にブロックを作る。DecompileList.java より前に -postScript で渡す。
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.mem.*;
import ghidra.program.model.symbol.SourceType;
import java.nio.file.*;
import java.util.*;
public class NameStubs extends GhidraScript {
  static final long PAGE = 0x4000;
  public void run() throws Exception {
    // 本体の __TEXT にある bl / b の飛び先だけを対象にする。一覧は全 dylib 分なので、全部入れると無関係な番地で埋まる
    Map<Long, String> names = new HashMap<>();
    for (String l : Files.readAllLines(Paths.get(getScriptArgs()[0]))) {
      int i = l.indexOf(' ');
      names.put(Long.parseUnsignedLong(l.substring(2, i), 16), l.substring(i + 1));
    }
    Memory mem = currentProgram.getMemory();
    TreeSet<Long> used = new TreeSet<>();
    for (MemoryBlock b : mem.getBlocks()) {
      if (!b.isExecute() || !b.isInitialized()) continue;
      byte[] d = new byte[(int) b.getSize()];
      b.getBytes(b.getStart(), d);
      long a = b.getStart().getOffset();
      for (int o = 0; o + 3 < d.length; o += 4) {
        int w = (d[o] & 255) | (d[o + 1] & 255) << 8 | (d[o + 2] & 255) << 16 | (d[o + 3] & 255) << 24;
        if ((w & 0x7c000000) != 0x14000000) continue;
        long t = a + o + ((long) (w << 6) >> 6) * 4;
        if (names.containsKey(t)) used.add(t);
      }
    }
    TreeSet<Long> pages = new TreeSet<>();
    for (long t : used) if (!mem.contains(toAddr(t))) pages.add(t & -PAGE);
    for (long p : pages)
      if (!mem.intersects(toAddr(p), toAddr(p + PAGE - 1)))
        mem.createUninitializedBlock("stub_" + Long.toHexString(p), toAddr(p), PAGE, false).setPermissions(true, false, true);
    int ok = 0;
    for (long t : used) {
      Address ad = toAddr(t);
      if (!mem.contains(ad)) continue;
      if (getFunctionAt(ad) != null) { ok++; continue; }
      currentProgram.getFunctionManager().createFunction(names.get(t), ad, new AddressSet(ad), SourceType.IMPORTED);
      ok++;
    }
    println("named " + ok + " of " + used.size());
  }
}
