---
name: read-macho
description: Apple の Mach-O(Swift / ObjC、arm64 / arm64e)を、文字列・セレクタ・番地から関数を絞って読む手順と道具。'バイナリを読んで'、'逆コンパイル'、'REA して'、'純正アプリの実装を調べて'、'IPSW' と頼まれたときに使う。Apple の Mach-O ではこちらから始め、関数の深掘りを REA の reverse-engineer-anything に渡す。
metadata:
  version: 0.3.0
---

# Mach-O の読み方

`<skill>` はこの SKILL.md があるディレクトリの絶対パス。

## 置き場所

- 対象と結果は `~/.local/share/reverse-engineering/<対象>/<OS-版-ビルド-機種>/` に置く。最初にそこの README を見て、済んだ解析をやり直さない。
- README に本体の SHA-256、取り直しのコマンド、番地付きの所見、未確認の点を書く。番地は版が変わると使えない。
- Apple や他社のバイナリ、逆アセンブル、逆コンパイル結果をリポジトリに入れない。
- 新しく分かった読み方はこの skill に足す。対象固有の所見は対象の README に書く。

## 順序

1. `python3 -I <skill>/scripts/machoq.py <本体> str|sel|callers|ptrs …` で関数を絞る。使い方は引数なしで出る。
2. スタブに名前を付け、全関数を Ghidra のプロジェクトに登録する。`-` は登録だけで、逆コンパイルしない。

   ```sh
   python3 -I <skill>/scripts/machoq.py <本体> fns all > <一覧>
   python3 -I <skill>/scripts/machoq.py <本体> stubs all > <名前>
   ghidra-analyzeHeadless <既存の dir> <プロジェクト> -import <本体> -noanalysis \
     -scriptPath <skill>/scripts -postScript NameStubs.java <名前> -postScript DecompileList.java - @<一覧>
   ```

   プロジェクトの `<既存の dir>` は、`.` で始まる名前を含まないパスに置く。Ghidra は `~/.local` の下などを開けない。

3. 絞った関数を REA で読む。呼び出し元、呼び出し先、参照、Evidence ID が付く。`<版>` は REA の skill に書かれた版を使う。

   ```sh
   REA_GHIDRA_PROJECT_PATH=<既存の dir>/<プロジェクト>.gpr REA_GHIDRA_PROGRAM_NAME=<本体のファイル名> \
     with-ghidra npx -y rea-agents@<版> function <本体> 0x… --detail complete --provider ghidra --json
   ```

   コードだけまとめて欲しいときは、手順 2 の `-import <本体>` を `-process <本体のファイル名>` に、`-` を `<既存の出力先>` に替え、`0x…` か `@<一覧>` を渡す。既にある出力は飛ばすので、中断後は同じコマンドで続く。

4. 結論に使う分岐、定数、呼び出し元は逆アセンブルで検算する。

## 共有キャッシュの dylib

`ipsw dyld extract` で取り出した dylib は、外部の呼び出しがキャッシュ側のスタブを指し、名前が出ない(`--stubs` は番地が 0 になる)。`machoq.py stubs all` の代わりに、次で作った一覧を手順 2 の `<名前>` に渡す。

1. `fetch-dyld-cache.sh <IPSW の URL> <作業先> -` で先頭ファイルだけを取る。
2. `python3 -I <skill>/scripts/cache_stub_names.py <作業先> <dylib の dir> <DeviceSupport の arm64e/Symbols> <名前>` を流す。
3. 「足りない分割ファイル」に出た拡張子を呼び出しの多い順に取り、2 に戻る。名前の付いた割合が足りれば止める。

- dylib の取り出しにはキャッシュ全体(約 7GB)が要る。同じキャッシュが手元にある間に、名前の一覧まで作る。
- DeviceSupport は本体と同じビルドのものを使う。`clean-storage` が消すので、一覧を作り終えるまで掃除しない。
- 一覧ができるまで、取ったキャッシュを消さない。

## REA に渡すときの制約

- REA が見つけるのは登録済みの関数だけ。一覧を絞って登録すると、呼び出し元も欠ける。
- `callers` が空でも、呼ばれないとは言えない。間接呼び出しは `machoq.py ptrs` で探す。
- プロジェクトは写しを読み取り専用で開くので、名前や注釈を書き込めない。型や引数の推定を良くしたいとき、注釈を残したいときは、環境変数なしで REA に全体解析させる。大きい本体では 1 時間で終わらないことがある。
- MCP の REA で開くには、この 2 つの環境変数を付けて MCP サーバーを起動し直す。1 つの本体に固定されるので、普段は上の CLI を使う。

## 間違えやすい所

- 15 バイト以下の Swift の文字列は `mov`/`movk` の即値に入り、`strings` に出ない。`machoq.py str` は `small` として出す。
- Swift の large string のポインタは本体の 0x20 手前だが、命令は本体の番地を作ってから引く。0x20 手前の番地で参照元を探すと、隣の文字列を拾う。
- `small` の結果は候補として扱う。`csel` で文字列を選ぶ箇所では、別々の文字列の前半と後半がつながることがある。
- 直接の `bl` がない関数は、async function pointer、vtable、witness table から呼ばれる。`machoq.py ptrs` で探す。
- `ptrs` が `__DATA` のポインタだけを返す関数は、クラスの vtable にあることが多い。表を前へたどり、メタクラスを指す語(クラスの先頭)を見つける。関数の載る番地との差がスロットで、`ldr xN, [xN, #スロット]` の後の `blr` が呼び出し箇所になる。同じ値のスロットは他のクラスにもあるので、レシーバーの型を確かめる。
- SwiftUI の `body` の呼び出し元は、準拠の記録から型を求め、その型の記述子かメタデータを使う関数を探す。
- Xcode の DeviceSupport にある dylib は、呼び出し先が共有キャッシュ側にあり名前が出ない。文字列の確認と、番地から名前を引くのに使う。
- 逆コンパイル結果では、Swift の第 3 戻り値、ゼロの代入、分岐が消えることがある。`Removing unreachable block` が出た関数は特に確かめる。
- `ipsw extract --remote --files --ranged` の `--pattern` は `^` で固定する。固定しないと全ファイルを走査する。標準アプリは `/private/var/staged_system_apps/` にある。
- REA の起動制限(既定 330 秒)で切れたら `ghidra.startup_timeout_ms` を延ばす。クライアント側の制限で切れるなら CLI で流す。
- OS の版による分岐(`isPlatformVersionAtLeast` など)を必ず確かめる。今の OS では通らない側の画面や動作を、仕様として読まない。
- 前の版の逆コンパイル結果を使い回すと、呼び先、文字列、定数の番地がずれていることがある。結論は対象の版の逆アセンブルで確かめる。
- 画面は、複数の画面で使われる共通の部品(枠、行、見出し)から読む。寸法と余白は部品側にあることが多い。

## 自分の実装と比べる判定

- 「同じ」とするのは、分岐ごとに自分のコードの対応する行を挙げられるときだけ。呼び先と、失敗、途中の変更、繰り返しの分岐まで読む。挙げられない分岐があれば未確定にする。
- 関数、API、機能の名前が一致しても、同じとする根拠にしない。寸法、定数、順序、条件を比べる。
- 見た目と、標準部品に任せた動きは、静的解析だけで言い切らない。両方を動かして比べるか、未確認と書く。

## 報告

記述ごとに **確定**(コードか定数を直接読んだ)、**推論**、**未解決** を分け、番地と、REA で読んだものは Evidence ID を添える。静的解析だけなら、実際の動作と照合していないことを書く。
