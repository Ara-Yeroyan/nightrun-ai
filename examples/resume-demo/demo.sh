#!/bin/sh
# Interrupt a batch, restart it, and show how much work the checkpoint saved. Takes about 10 seconds.
set -e
cd "$(dirname "$0")"
NR="python3 -I ../../bin/nightrun"
DIR=$(mktemp -d); OUT="$DIR/results.jsonl"

echo "== Run 1: start the 30-item batch, interrupt it partway"
$NR run --monitor --interval 1 --health-log "$DIR/h1.jsonl" --checkpoints "$OUT" --total-items 30 -- python3 batch.py "$OUT" &
sleep 8; kill -INT $!; wait $! 2>/dev/null || true
SAVED=$(wc -l < "$OUT" | tr -d ' ')
echo "   interrupted with $SAVED of 30 items saved"

echo "== Run 2: same command again"
START=$(date +%s)
$NR run --monitor --interval 1 --health-log "$DIR/h2.jsonl" --checkpoints "$OUT" --total-items 30 -- python3 batch.py "$OUT"
echo "   resume took $(( $(date +%s) - START ))s; it skipped $SAVED items (~$(( SAVED / 5 ))s of work not redone)"
rm -rf "$DIR"
