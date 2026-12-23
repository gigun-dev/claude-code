// 引数: <出力先> <番地>... または <出力先> @<番地を1行に1つ書いたファイル>。<出力先>/<番地>.c に書き、既にあるものは飛ばす。
// <出力先> が - なら、関数の登録だけをして逆コンパイルしない。
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import java.io.*;
import java.nio.file.*;
import java.util.*;
public class DecompileList extends GhidraScript {
  public void run() throws Exception {
    String[] a = getScriptArgs();
    String out = a[0];
    DecompInterface d = new DecompInterface();
    d.openProgram(currentProgram);
    List<String> list = new ArrayList<>();
    for (int i = 1; i < a.length; i++) {
      if (a[i].startsWith("@")) list.addAll(Files.readAllLines(Paths.get(a[i].substring(1))));
      else list.add(a[i]);
    }
    // 呼び先の名前と戻りの有無を使えるよう、逆コンパイルの前に全部の関数を作る
    for (String x : list) {
      Address ad = toAddr(x);
      new DisassembleCommand(ad, null, true).applyTo(currentProgram, monitor);
      Function f = getFunctionAt(ad);
      if (f == null) new CreateFunctionCmd(ad).applyTo(currentProgram, monitor);
      // 取り込み時に作られた関数は 1 バイトの範囲しか持たず、中の呼び出しがどの関数のものか引けない
      else if (f.getBody().getNumAddresses() == 1) CreateFunctionCmd.fixupFunctionBody(currentProgram, f, monitor);
    }
    if (out.equals("-")) {
      int registered = 0;
      for (String x : list) if (getFunctionAt(toAddr(x)) != null) registered++;
      println("registered " + registered + " of " + list.size());
      return;
    }
    int ok = 0, failed = 0, skipped = 0;
    for (String x : list) {
      monitor.checkCancelled();
      File target = new File(out, x + ".c");
      if (target.exists()) { skipped++; continue; }
      Function f = getFunctionAt(toAddr(x));
      if (f == null) { println("no function at " + x); failed++; continue; }
      DecompileResults r = d.decompileFunction(f, 60, monitor);
      if (!r.decompileCompleted()) { println("failed " + x + " " + r.getErrorMessage()); failed++; continue; }
      try (PrintWriter w = new PrintWriter(target)) { w.print(r.getDecompiledFunction().getC()); }
      ok++;
    }
    println("written " + ok + " failed " + failed + " skipped " + skipped);
  }
}
