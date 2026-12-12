#!/usr/bin/env bash
# Export a transparent-background HyperFrames caption composition to:
#   1) Apple ProRes 4444 (.mov with alpha) for PR / Final Cut / DaVinci / Jianying
#   2) WebM VP9 Alpha (.webm with alpha) for web & lightweight overlay workflows
#
# Usage:
#   bash export_alpha_overlay.sh <project_dir> <output_prefix> [fps]

set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: bash export_alpha_overlay.sh <project_dir> <output_prefix> [fps]" >&2
  exit 1
fi

PROJECT_DIR="$1"
OUT_PREFIX="$2"
FPS="${3:-30}"

HF_BIN="${HYPERFRAMES_BIN:-npx hyperframes}"

echo "[1/3] Validating HyperFrames composition..."
$HF_BIN check "$PROJECT_DIR"

echo "[2/3] Rendering Apple ProRes 4444 (.mov with native Alpha)..."
$HF_BIN render "$PROJECT_DIR" -o "${OUT_PREFIX}_prores4444.mov" --fps "$FPS" --format mov

echo "[3/3] Rendering WebM VP9 (.webm with native Alpha)..."
$HF_BIN render "$PROJECT_DIR" -o "${OUT_PREFIX}_alpha.webm" --fps "$FPS" --format webm

echo "DONE:"
ls -lh "${OUT_PREFIX}_prores4444.mov" "${OUT_PREFIX}_alpha.webm"
