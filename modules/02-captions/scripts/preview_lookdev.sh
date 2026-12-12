#!/usr/bin/env bash
# preview_lookdev.sh — Stage 3「3 秒静帧试妆定调脚本」
# 在渲染完整视频前，毫秒级截取高光帧或生成 A/B 双定制方案对比图，先验字体/字重/留白/情绪再出片！
#
# 模式 1（单工程多高光静帧定妆表）：
#   bash preview_lookdev.sh <project_dir> --at "2.8,6.8,11.5,16.5" [-o <out_dir>]
#
# 模式 2（A/B 双定制创意方案并排 PK 试妆）：
#   bash preview_lookdev.sh --compare <variantA.html> <variantB.html> --at 2.8 --labels "方案A,方案B" -o lookdev_ab.png

set -euo pipefail

resolve_hf_bin() {
  if [[ -n "${HYPERFRAMES_BIN:-}" ]]; then
    echo "$HYPERFRAMES_BIN"
    return
  fi
  if command -v hyperframes >/dev/null 2>&1; then
    echo "hyperframes"
    return
  fi
  local cached
  cached=$(ls -1 "$HOME"/.npm/_npx/*/node_modules/.bin/hyperframes 2>/dev/null | head -n 1 || true)
  if [[ -n "$cached" && -x "$cached" ]]; then
    echo "$cached"
    return
  fi
  echo "npx hyperframes"
}

HF_BIN="$(resolve_hf_bin)"

if [[ $# -lt 1 ]]; then
  echo "Usage:" >&2
  echo "  Mode 1: bash preview_lookdev.sh <project_dir> --at \"2.8,6.8,11.5,16.5\" [-o <out_dir>]" >&2
  echo "  Mode 2: bash preview_lookdev.sh --compare <pathA> <pathB> [--at <sec>] [--labels \"A,B\"] [-o <out.png>]" >&2
  exit 1
fi

if [[ "$1" == "--compare" ]]; then
  shift
  VARIANTS=()
  AT_TIME="2.5"
  LABELS=""
  OUT_PNG="./lookdev_compare.png"

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --at) AT_TIME="$2"; shift 2 ;;
      --labels) LABELS="$2"; shift 2 ;;
      -o|--out) OUT_PNG="$2"; shift 2 ;;
      *) VARIANTS+=("$1"); shift ;;
    esac
  done

  if [[ ${#VARIANTS[@]} -lt 2 ]]; then
    echo "Error: --compare requires at least 2 project dirs or .html files." >&2
    exit 1
  fi

  mkdir -p "$(dirname "$OUT_PNG")"
  CMD=($HF_BIN compare "${VARIANTS[@]}" --at "$AT_TIME" --out "$OUT_PNG")
  if [[ -n "$LABELS" ]]; then
    CMD+=(--labels "$LABELS")
  fi
  echo "[Look-Dev A/B Compare] Rendering bespoke variants at t=${AT_TIME}s..."
  "${CMD[@]}"
  echo "LOOKDEV_COMPARE_READY: $OUT_PNG"
  exit 0
fi

# Mode 1: Single project multi-timestamp Look-Dev sheet
PROJECT_DIR="$1"
shift
AT_TIMES=""
OUT_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --at) AT_TIMES="$2"; shift 2 ;;
    -o|--output) OUT_DIR="$2"; shift 2 ;;
    *) shift ;;
  esac
done

if [[ -z "$OUT_DIR" ]]; then
  OUT_DIR="${PROJECT_DIR%/}/lookdev_preview"
fi
mkdir -p "$OUT_DIR"

echo "[Look-Dev Snapshot] Capturing key frames without full video encode..."
if [[ -n "$AT_TIMES" ]]; then
  $HF_BIN snapshot "$PROJECT_DIR" --at "$AT_TIMES" --no-end -o "$OUT_DIR"
else
  $HF_BIN snapshot "$PROJECT_DIR" --frames 4 -o "$OUT_DIR"
fi

# Stitch individual PNGs into one unified Look-Dev review sheet if multiple stills exist
python3 - "$OUT_DIR" <<'PY'
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

out_dir = Path(sys.argv[1])
pngs = sorted([
    p for p in out_dir.glob("*.png")
    if p.name not in ("lookdev_sheet.png", "contact-sheet.png", "sheet.png")
])
if not pngs:
    print("No PNG frames found to stitch.", file=sys.stderr)
    sys.exit(0)

cols = 1 if len(pngs) == 1 else (2 if len(pngs) <= 4 else 3)
rows = math.ceil(len(pngs) / cols)
tw, th = 960, 540
pad = 12
label_h = 30
sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * (th + label_h) + (rows + 1) * pad), (12, 14, 18))
draw = ImageDraw.Draw(sheet)
font = ImageFont.load_default()

for idx, p in enumerate(pngs):
    r, c = divmod(idx, cols)
    x = pad + c * (tw + pad)
    y = pad + r * (th + label_h + pad)
    with Image.open(p) as im:
        sheet.paste(im.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS), (x, y))
    draw.rectangle([x, y + th, x + tw, y + th + label_h], fill=(22, 24, 30))
    draw.text((x + 12, y + th + 9), f"LOOK-DEV #{idx + 1:02d}  |  {p.name}", fill=(238, 232, 220), font=font)

sheet_path = out_dir / "lookdev_sheet.png"
sheet.save(sheet_path)
print(f"LOOKDEV_SHEET_READY: {sheet_path}")
PY
