# skills — plugin で包まずに配る skill

skill だけでできたものは plugin にせず、dotfiles の agent-skills-nix がこのディレクトリを
読んで Claude Code・Codex・agy へ直接置く(ADR 0007)。ここに置くのは、このリポジトリが
正本を持つものだけ。pre-push はリポジトリの CI と重なるので廃止した。上流がある skill は dotfiles 側で上流を直接固定して読む。

| skill | 正本 | 備考 |
|---|---|---|
| [`japanese-tech-writing`](japanese-tech-writing/SKILL.md) | k16shikano 氏の [gist](https://gist.github.com/k16shikano/fd287c3133457c4fd8f5601d34aa817d)(raw revision `8f2d57610a73efc97d743c9b0b0ecb1002e09fa4`)の逐語の複製 | Unlicense。ローカルで編集しない。更新は上流から取り直して丸ごと入れ替える |
| [`clear-explanation`](clear-explanation/SKILL.md) | このリポジトリ | 説明資料(発表スライド、台本、解説文)の構成と載せる要素の基準。2026-12-21 のゼミ発表資料づくりで出た指摘と、説明技術の書籍の要点から作った |
| [`read-macho`](read-macho/SKILL.md) | このリポジトリ | Apple の Mach-O を読む手順と、関数を絞る道具。こちらで関数を絞って Ghidra のプロジェクトに登録し、REA がそれを開いて参照関係と Evidence を受け持つ。バイナリと解析結果は置かない |
