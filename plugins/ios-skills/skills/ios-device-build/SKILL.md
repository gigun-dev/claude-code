---
name: ios-device-build
description: >-
  Swift/iOSアプリを実機にビルド・インストール・起動する。使用タイミング:
  (1)「実機にビルドして」(2)「iPhoneで動かして」(3)「デバイスにインストールして」(4)「実機で確認して」(5)「実機デプロイ」など実機デバッグが必要な時。xcodebuild
  → devicectl install → devicectl launchの一連のフローを自動化。
compatibility: >-
  macOS + Xcode。接続された iOS 実機と、有効な開発者証明書・プロビジョニングプロファイルが必要。xcodebuild /
  devicectl を使う。Simulator は対象外(ios-simulator を使う)。
---

# iOS実機ビルド

最初に `python3 ../../scripts/ios-host.py probe --mcp` で実行先の能力を確認する。
Linux・リモート Mac・Apple MCP の install/run 経路では
[実行先と経路の選択](../../references/execution.md)を読む。必要な Apple ツールが公開されていれば
その対応スキルを使い、IDE を介さない実行は以下の CLI を使う。Ad Hoc OTA 配布は asc-mcp の担当。

対象を推測せず、プロジェクト・scheme・UDIDを明示して実行する。同じMacに他人の端末と他人の
ビルド成果物が混在している前提で動く。端末が特定できない、または`--dry-run`のplanが依頼と
食い違うなら、その不足を解消する。実行依頼があり plan が一致したら build・install・起動確認まで進める。

## 手順

1. 接続済み実機を列挙し、ユーザーが指定した端末のUDIDを選ぶ。UDIDは`--list-devices`が返した
   実値だけを使う。名前・接続順・`booted`で選ぶと、別個体や他人の作業中の端末へ入る。

   ```bash
   scripts/device_build.sh --list-devices
   ```

2. 外部変更を行う前にplanを確認する。plan段階では実機に触らない。

   ```bash
   scripts/device_build.sh \
     --project ./MyApp.xcodeproj \
     --scheme MyApp \
     --device '<UDID>' \
     --dry-run
   ```

3. 同じ明示引数から`--dry-run`だけ外し、build → install → launchを実行する。
   起動不要なら`--no-launch`、複数app productがあるなら`--bundle-id`を追加する。

4. stdoutの`status`、終了コード、実機上の起動結果を確認する。launch成功はプロセスが起動したことしか
   意味しないので、終了コードだけでE2E成功と判定しない。

スクリプトはstdoutへJSON、stderrへ診断、工程別の終了コードを返す。`--device`は環境変数
`IOS_DEVICE_UDID`でも指定できる。DerivedDataはプロジェクトごとに1つを使い回し、ビルド前に
Productsを空にするので、今回のビルドが作った`.app`だけを入れる。xcodebuildを直接叩いたり
グローバルDerivedDataの`.app`を入れたりすると、古い`.app`を入れて「直った」と報告することになる。
DerivedDataを消して作り直さない。差分ビルドが効かなくなるだけで、古い`.app`は防げている。

詳細なオプションと終了コードは`scripts/device_build.sh --help`を読む。失敗時は
`references/troubleshooting.md`を読む。
