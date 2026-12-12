#!/usr/bin/env python3
"""Compare exact source frames with the transparent overlay at the same time."""
import argparse
from io import BytesIO
import json
import math
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("project", type=Path)
    p.add_argument("--at", required=True, help="Comma-separated times in seconds")
    p.add_argument("-o", "--output", required=True, type=Path)
    args = p.parse_args()
    profile = json.loads((args.work/"footage_profile.json").read_text())
    times = [float(t) for t in args.at.split(",")]
    if not all(math.isfinite(t) and 0 <= t < profile["meta"]["durationSec"] for t in times):
        p.error("时间点超出原片")
    if not shutil.which("hyperframes"):
        p.error("需要 hyperframes 可执行文件")
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        p.error("请指定空目录")
    for idx, t in enumerate(times, 1):
        with TemporaryDirectory() as tmp:
            subprocess.run(["hyperframes", "snapshot", str(args.project.resolve()), "--at",
                            str(t), "--no-end", "-o", tmp], check=True)
            [png] = Path(tmp).glob("frame*.png")
            overlay = Image.open(png)
            if "A" not in overlay.getbands() or overlay.getchannel("A").getextrema()[0] == 255:
                p.error("此功能需要透明工程。全画幅工程请直接对照原片与实渲帧。")
            frame = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(t), "-i",
                        profile["sourcePath"], "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"])
            src = Image.open(BytesIO(frame)).convert("RGBA")
            if src.size != overlay.size:
                p.error("原片与字幕画布尺寸不一致，请检查旋转元数据和分辨率")
            live = Image.alpha_composite(src, overlay.convert("RGBA"))
            key = f"{idx:03d}_{t:.3f}s"
            live.convert("RGB").save(args.output/f"{key}_full.png")
            src.thumbnail((840, 720))
            live.thumbnail((840, 720))
            w,h = src.size
            sheet = Image.new("RGB", (2*w+12, h+32), "#171717")
            draw = ImageDraw.Draw(sheet)
            for x, name, im in [(0,"SOURCE",src),(w+12,"OVERLAY",live)]:
                draw.text((x+10,9), f"{name}    {t:.3f}s", fill="white")
                sheet.paste(im, (x,32))
            sheet.save(args.output/f"{key}_compare.jpg", quality=94)


if __name__ == "__main__":
    main()
