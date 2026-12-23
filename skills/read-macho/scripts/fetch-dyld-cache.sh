#!/bin/bash
# 使い方: fetch-dyld-cache.sh <IPSW の URL> <作業先> <拡張子>...   例: … /tmp/w - 13 54.dylddata
# 共有キャッシュ(arm64e)の分割ファイルを 1 個ずつ、3 並列で取る。先頭ファイルは - と書く。
# 取得済みは飛ばすので、切れたら同じコマンドで続く。空きが 4GB を切ったら次を始めない。
export U=${1:?IPSW の URL} W=${2:?作業先}
shift 2
[ $# -gt 0 ] || { echo '拡張子を 1 つ以上渡す' >&2; exit 2; }
mkdir -p "$W/log" "$W/part"
one() {
  s=$1; n=dyld_shared_cache_arm64e; [ "$s" = - ] || n=$n.$s
  for t in 1 2 3 4 5 6; do
    [ -f "$W/$n" ] && { echo "$n あり"; return 0; }
    [ "$(df -k "$W" | awk 'END{print $4}')" -gt 4194304 ] || { echo "$n 空き不足"; return 9; }
    ipsw extract --remote --files --ranged --ranged-dmg sys --pattern "^/System/Library/Caches/com\.apple\.dyld/${n//./\\.}\$" \
      -o "$W/part/$s" "$U" > "$W/log/$n.log" 2>&1 &&
      f=$(find "$W/part/$s" -type f -name "$n") && [ -n "$f" ] && mv "$f" "$W/$n"
    [ -f "$W/$n" ] || { echo "$n 失敗 $t: $(tail -1 "$W/log/$n.log")"; sleep 20; }
  done
  [ -f "$W/$n" ]
}
export -f one
printf '%s\n' "$@" | xargs -P 3 -I{} bash -c 'one {}'
