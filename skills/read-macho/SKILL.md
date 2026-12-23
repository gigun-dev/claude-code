---
name: read-macho
description: Apple の Mach-O(Swift / ObjC、arm64 / arm64e)を、文字列・セレクタ・番地から関数を絞って読む手順と道具。'バイナリを読んで'、'逆コンパイル'、'REA して'、'純正アプリの実装を調べて'、'IPSW' と頼まれたときに、REA の reverse-engineer-anything と合わせて使う。
metadata:
  version: 0.1.0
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
2. 絞った関数だけを `-noanalysis` で逆コンパイルする。2 回目からは `-import <本体>` を `-process <本体のファイル名> -readOnly` に替える。

   ```sh
   ghidra-analyzeHeadless <既存の dir> <名前> -import <本体> -noanalysis \
     -scriptPath <skill>/scripts -postScript DecompileList.java <既存の出力先> 0x…
   ```

   プロジェクトの `<既存の dir>` は、`.` で始まる名前を含まないパスに置く。Ghidra は `~/.local` の下などを開けない。

3. 結論に使う分岐、定数、呼び出し元は逆アセンブルで検算する。
4. 全関数が要るのは横断検索のときだけ。`machoq.py <本体> fns all > <一覧>` で番地を出し、手順 2 の `0x…` の代わりに `@<一覧>` を渡して裏で流す。既にある出力は飛ばすので、中断後は同じコマンドで続く。型や引数の推定を良くしたいときは REA の `decompile-all` を使う。全体解析が先に走り、大きい本体では 1 時間で終わらないことがある。

## 間違えやすい所

- 15 バイト以下の Swift の文字列は `mov`/`movk` の即値に入り、`strings` に出ない。`machoq.py str` は `small` として出す。
- Swift の large string のポインタは本体の 0x20 手前だが、命令は本体の番地を作ってから引く。0x20 手前の番地で参照元を探すと、隣の文字列を拾う。
- `small` の結果は候補として扱う。`csel` で文字列を選ぶ箇所では、別々の文字列の前半と後半がつながることがある。
- 直接の `bl` がない関数は、async function pointer、vtable、witness table から呼ばれる。`machoq.py ptrs` で探す。
- Xcode の DeviceSupport にある dylib は、呼び出し先が共有キャッシュ側にあり名前が出ない。文字列の確認だけに使う。
- 逆コンパイル結果では、Swift の第 3 戻り値、ゼロの代入、分岐が消えることがある。`Removing unreachable block` が出た関数は特に確かめる。
- `ipsw extract --remote --files --ranged` の `--pattern` は `^` で固定する。固定しないと全ファイルを走査する。標準アプリは `/private/var/staged_system_apps/` にある。
- REA の起動制限(既定 330 秒)で切れたら `ghidra.startup_timeout_ms` を延ばす。クライアント側の制限で切れるなら CLI で流す。

## 報告

記述ごとに **確定**(コードか定数を直接読んだ)、**推論**、**未解決** を分け、番地を添える。静的解析だけなら、実際の動作と照合していないことを書く。
