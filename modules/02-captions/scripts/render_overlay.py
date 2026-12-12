#!/usr/bin/env python3
"""Render a transparent HTML overlay without an HTTP server. CFR SDR MP4 only."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("project", type=Path)
    p.add_argument("-o","--output", type=Path, required=True)
    args = p.parse_args()
    profile = json.loads((args.work/"footage_profile.json").read_text())
    video = profile["sourcePath"]
    stream = json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-show_streams","-of","json",video]))["streams"][0]
    fps = Fraction(stream["avg_frame_rate"])
    if not fps or fps != Fraction(stream["r_frame_rate"]) or stream.get("color_transfer") in ("smpte2084","arib-std-b67"):
        p.error("此备用通道仅适用于固定帧率 SDR 视频")
    if args.output.exists() or args.output.suffix.lower() != ".mp4":
        p.error("请指定新的 MP4 路径")
    total = int(stream.get("nb_frames") or round(profile["meta"]["durationSec"]*fps))
    subprocess.run(["hyperframes","check",str(args.project)], check=True)
    # Keep temporary PNG storage bounded; stream the ordered frames to a single encoder.
    cmd = ["ffmpeg","-v","error","-n","-i",video,"-f","image2pipe","-framerate",str(fps),
           "-vcodec","png","-i","pipe:0","-filter_complex","[0:v:0][1:v]overlay=eof_action=pass[v]",
           "-map","[v]","-map","0:a:0?","-c:v","libx264","-crf","16","-pix_fmt","yuv420p",
           "-c:a","copy" if profile["meta"]["hasAudio"] and profile["meta"].get("audioCodec")=="aac" else "aac",
           "-movflags","+faststart",str(args.output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        try:
            for first in range(0,total,24):
                times = [f"{float(n/fps):.8f}" for n in range(first,min(first+24,total))]
                with TemporaryDirectory() as tmp:
                    subprocess.run(["hyperframes","snapshot",str(args.project),"--at",",".join(times),
                                    "--no-end","-o",tmp],check=True,stdout=subprocess.DEVNULL)
                    files = sorted(Path(tmp).glob("frame-*.png"), key=lambda x:int(x.name.split("-")[1]))
                    if len(files) != len(times):
                        raise RuntimeError("快照数量与计划帧数不符")
                    for path in files:
                        encoder.stdin.write(path.read_bytes())
            encoder.stdin.close()
            if encoder.wait():
                raise RuntimeError("FFmpeg 合成失败")
        except BaseException:
            encoder.kill()
            raise
    print(f"合成 {total} 帧，待解码复核 {args.output}")


if __name__ == "__main__":
    main()
