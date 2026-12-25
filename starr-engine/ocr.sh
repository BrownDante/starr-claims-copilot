#!/bin/bash
f="$1"; out=/home/claude/ocr/$(echo "$f" | tr '/' '_').txt
if [[ $f == *.pdf ]]; then t=$(mktemp); pdftoppm -r 200 -gray -png -singlefile "$f" $t; OMP_THREAD_LIMIT=1 tesseract $t.png - --psm 4 2>/dev/null > "$out"; rm -f $t $t.png; else OMP_THREAD_LIMIT=1 tesseract "$f" - --psm 4 2>/dev/null > "$out"; fi
