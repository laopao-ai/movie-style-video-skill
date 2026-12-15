#!/usr/bin/env python3
"""Prepare footage evidence; compile an agent-reviewed plan into a subtitle overlay."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

from caption_policy import GENRES, LEGACY, design, suggest, infer_genre
from chinese_subtitle_prep import parse_srt_vtt

HERE = Path(__file__).resolve().parent


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(cmd, log):
    with log.open("w") as fd:
        proc = subprocess.run(cmd, stdout=fd, stderr=subprocess.STDOUT)
    require(proc.returncode == 0, f"执行失败，查看 {log}")


def transcript(args, media, meta, out):
    if args.subs:
        require(args.subs.suffix.lower() in (".srt", ".vtt"), "请提供带时间码的 SRT/VTT")
        return "provided", args.subs
    if not meta["hasAudio"]:
        return "no_audio_stream", None
    if args.no_asr:
        return "listen_required", None
    model = args.model or os.getenv("WHISPER_MODEL")
    if not model:
        model = next((str(p) for p in (
            Path.home()/".cache/whisper-cpp/ggml-large-v3-turbo-q5_0.bin",
            Path.home()/".cache/codex-audio-models/ggml-base.bin") if p.is_file()), None)
    if not model or not Path(model).expanduser().is_file() or not shutil.which("whisper-cli"):
        return "asr_unavailable", None
    wav = out/"audio.wav"
    try:
        run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(media), "-map", "0:a:0",
             "-af", "aresample=async=1:first_pts=0", "-ar", "16000", "-ac", "1",
             "-c:a", "pcm_s16le", str(wav)], out/"audio.log")
        run(["whisper-cli", "-ng", "-m", str(Path(model).expanduser()), "-l", args.language,
             "-osrt", "-of", str(out/"raw"), "-f", str(wav)], out/"asr.log")
        require((out/"raw.srt").exists(), "未生成转写轨")
        return "asr_draft", out/"raw.srt"
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return "asr_failed", None
    finally:
        wav.unlink(missing_ok=True)


def prepare(args):
    media = args.video.resolve(strict=True)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    require(not any(out.iterdir()), "请换一个空工作目录，避免覆盖旧的审片和定稿")
    analyze_cmd = [
        sys.executable, str(HERE/"analyze_footage.py"), str(media), "-o", str(out),
        "--genre", GENRES.get(args.genre, {}).get("visual", args.genre),
        "--max-frames", str(args.samples),
        "--ref-mode", args.ref_mode,
    ]
    if args.custom_refs:
        analyze_cmd.extend(["--custom-refs", *[str(p) for p in args.custom_refs]])
    run(analyze_cmd, out/"analysis.log")
    profile = json.loads((out/"footage_profile.json").read_text())
    meta = profile["meta"]
    ref_lib = profile.get("referenceLibrary", {})
    require(meta["mediaType"] == "video" and meta["durationSec"] > 0, "请提供有效原视频")
    status, subs = transcript(args, media, meta, out)
    cues = parse_srt_vtt(subs.read_text(encoding="utf-8-sig"), 18) if subs else []
    if args.subs:
        require(cues, "指定字幕没有可解析的时间码")
    for cue in cues:
        if status == "asr_draft" and len(cue["text"].strip()) <= 2 and cue["duration"] >= 2:
            print(f"疑似环境声误识别，回听 {cue['start']}–{cue['end']} 秒", file=sys.stderr)
        cue.pop("duration")
        cue.pop("tier")
    bounds = meta["boundariesSec"]
    # Preserve all candidate cuts even when the contact sheet subsamples them.
    windows = []
    for a, b in zip(bounds, bounds[1:]):
        n = max(1, math.ceil((b-a)/8))
        windows.extend([round(a+(b-a)*i/n, 3), round(a+(b-a)*(i+1)/n, 3)] for i in range(n))
    genre = args.genre if args.genre in GENRES else infer_genre(cues)
    for cue in cues:
        cue.update(function="待听辨", emphasis="轻")
    custom_refs = ref_lib.get("customReferences", [])
    plan = dict(version="0.9.0", genre=genre, genreReason="", theme="", visualDirection="",
                referenceMode=ref_lib.get("mode", args.ref_mode),
                referenceSources=[r["path"] for r in custom_refs],
                audioReview="none" if not meta["hasAudio"] and not cues else "pending",
                audioNote="", dialogue=cues, decisions=[
                    dict(start=a, end=b, evidence="", reason="", action="pending") for a,b in windows])
    dump(out/"director_plan.json", plan)
    dump(out/"suggestions.json", suggest(genre, plan["decisions"], cues))
    info = dict(status=status, transcriptSource=str(subs) if subs else None,
                rawCueCount=len(cues), windows=len(windows), previewFrames=len(profile["shots"]),
                duration=meta["durationSec"], work=str(out),
                referenceMode=ref_lib.get("mode", args.ref_mode),
                customRefCount=len(custom_refs),
                customRefSheet=ref_lib.get("customSheetPath"),
                customRefs=[r["path"] for r in custom_refs])
    dump(out/"intake.json", info)
    print(json.dumps(info, ensure_ascii=False))
    if status in ("asr_unavailable", "asr_failed", "listen_required") or (meta["hasAudio"] and not cues):
        print("须另行听辨音轨，不能据此认定无人声。", file=sys.stderr)


def nonempty(obj, keys, label):
    for key in keys.split():
        require(isinstance(obj.get(key), str) and obj[key].strip(), f"{label} 缺少 {key}")


def interval(item, total, label):
    a, b = item.get("start"), item.get("end")
    require(all(type(x) in (int,float) and math.isfinite(x) for x in (a,b))
            and 0 <= a < b <= total, f"{label} 时间越界或时长无效")
    return a, b


def compile_plan(plan, meta):
    modern = plan.get("version") == "0.9.0"
    require(modern or "version" not in plan or plan["version"] == "0.8.0", "未知决策单版本")
    if modern:
        require(plan.get("genre") in GENRES, "未知题材")
        nonempty(plan, "genreReason", "全片")
    total = meta["durationSec"]
    nonempty(plan, "theme visualDirection", "全片")
    voice = plan["audioReview"]
    dialogue = plan["dialogue"]
    require(voice in ("none", "verified", "titles_only"), "请先听辨并校对音轨")
    require((voice == "verified") == bool(dialogue), "口播状态与字幕不符，请核对原声")
    if meta["hasAudio"] or voice != "none":
        nonempty(plan, "audioNote", "听辨记录")
    events = []
    cursor = 0
    for i, line in enumerate(dialogue, 1):
        label = f"L1 #{i}"
        a,b = interval(line, total, label)
        nonempty(line, "text", label)
        require(a >= cursor, f"{label} 与前一条重叠")
        require(len(line["text"]) <= 18 and "\n" not in line["text"], f"{label} 请重新断句")
        if b-a < 0.65 or len(line["text"])/(b-a) > 8:
            print(f"{label} 阅读时间偏短，请回看片段", file=sys.stderr)
        cursor = b
        for key in ("x", "y", "size"):
            if key in line:
                require(type(line[key]) in (int, float) and 0 < line[key] < 100, f"{label} {key} 应为百分比")
        default_weight = {"轻":400,"中":500,"强":700,"主视觉":800}.get(line.get("emphasis"),500) if modern else 500
        weight = line.get("weight", default_weight)
        require(type(weight) is int and 100 <= weight <= 900, f"{label} 字重不合法")
        options = {key:line[key] for key in ("font","size","x","y") if key in line}
        if modern:
            options.update(design(line, True, label))
        events.append(dict(start=a, end=b, text=line["text"], tier="L1", weight=weight,
                           ink=line.get("ink", "#F7F5F0"), **options))
    cursor = 0
    for i, shot in enumerate(plan["decisions"], 1):
        label = f"区间 #{i}"
        a,b = interval(shot, total, label)
        require(abs(a-cursor) < 0.0005, f"{label} 时间轴存在空缺或重叠")
        cursor = b
        nonempty(shot, "evidence reason",label)
        if modern:
            require(shot.get("genre",plan["genre"]) in GENRES, f"{label} 未知题材")
        action = shot["action"]
        require(action in ("hold","L2","L3"), f"{label} 还未决定是否加字")
        if action == "hold":
            require(not shot.get("text"), f"{label} 留白段混入文字")
            continue
        nonempty(shot, "text source anchor motion style alternative", label)
        require(shot.get("kind") in ("fact","quote","creative"), f"{label} 缺少内容类型")
        require(shot.get("kind") == "creative" or shot.get("verified") is True, f"{label} 事实或原话须核对")
        require(all(type(shot.get(k)) in (int,float) and 0 < shot[k] < 100 for k in ("x","y","size")),
                f"{label} 需要位置百分比和相对字号")
        require(shot.get("ink") and shot.get("font"), f"{label} 未设计字色或字体")
        if b-a < 0.8 or len(shot["text"])/(b-a) > 7:
            print(f"{label} 标题可能来不及读完，请复核", file=sys.stderr)
        event = dict(shot, tier=action)
        if modern:
            event.update(design(shot, False, label))
        events.append(event)
    require(abs(cursor-total) < 0.0005, "未覆盖完整素材")
    events.sort(key=lambda e:e["start"])
    if modern:
        # Parallel tracks can be intentional, so warn rather than discarding speech.
        last = {}
        for event in events:
            speech = event["tier"] == "L1"
            other = last.get(not speech)
            if other and other["end"] > event["start"]:
                left, right = ["".join(c["text"].split()) for c in (event,other)]
                if left in right or right in left:
                    print(f'{event["start"]}s 双轨文字重复，优先考虑行内强调', file=sys.stderr)
            last[speech] = event
    return events


def build(args):
    out = args.work.resolve()
    meta = json.loads((out/"footage_profile.json").read_text())["meta"]
    plan = json.loads((out/"director_plan.json").read_text())
    events = compile_plan(plan, meta)
    timeline = dict(duration=meta["durationSec"], width=meta["width"], height=meta["height"], cues=events)
    if plan.get("version") == "0.9.0":
        timeline.update(version="0.9.0", genre=plan["genre"], visualDirection=plan["visualDirection"])
        if plan.get("referenceSources"):
            timeline["referenceSources"] = plan["referenceSources"]
    require(not args.project.exists() or not any(args.project.iterdir()), "请输出到新目录，保留已精修的工程")
    args.project.mkdir(parents=True, exist_ok=True)
    dump(args.project/"timeline.json", timeline)
    if plan.get("version") == "0.9.0":
        dump(args.project/"review.json", review_sheet(timeline))
    if not events:
        print("全片保留原画及原声，无需渲染空轨道")
        return
    html = (HERE.parent/"templates"/"director-overlay.html").read_text()
    for token,key in (("WIDTH","width"),("HEIGHT","height"),("DURATION","duration")):
        html = html.replace("%%"+token+"%%", str(timeline[key]))
    html = html.replace("%%CUES%%",json.dumps(events, ensure_ascii=False).replace("<",r"\u003c"))
    (args.project/"index.html").write_text(html, encoding="utf8")
    print(f"{len(events)} 条字幕已编入透明预演工程。须合成原片审看，重点字需按设计精修。")


def refresh(args):
    plan = json.loads((args.work/"director_plan.json").read_text())
    require(plan.get("genre") in GENRES, "请先填写题材")
    dump(args.work/"suggestions.json", suggest(plan["genre"],plan["decisions"],plan["dialogue"]))


def review_sheet(timeline):
    titles = [dict(index=i, text=c["text"], scores=[], veto=None)
              for i,c in enumerate(timeline["cues"]) if c["tier"]=="L3" or c.get("emphasis")=="主视觉"]
    return dict(necessity="", fit="", aesthetics="", approved=None, comparisons=[], titles=titles)


def audit(args):
    timeline = json.loads((args.project/"timeline.json").read_text())
    review = json.loads((args.project/"review.json").read_text())
    nonempty(review, "necessity fit aesthetics", "复审")
    require(review.get("approved") is True, "请在实际复审并解决问题后确认通过")
    paths = review["comparisons"]
    require(isinstance(paths,list) and (paths or not timeline["cues"]), "缺少实际对照帧")
    for path in paths:
        image = args.project/path
        require(image.is_file() and image.stat().st_size > 0, f"找不到复审帧 {path}")
        from PIL import Image
        with Image.open(image) as frame:
            frame.verify()
    expected = review_sheet(timeline)["titles"]
    require(len(expected)==len(review["titles"]), "主标题审查数量不符")
    for ref, title in zip(expected, review["titles"]):
        require((ref["index"],ref["text"]) == (title["index"],title["text"]), "请重新核对标题")
        scores = title["scores"]
        require(title["veto"] is False and len(scores)==5 and
                all(type(x) is int and x in (1,2) for x in scores) and sum(scores)>=8,
                f"需重新审片 {ref['text']}")
    print("复审记录完整。审美及内容结论由实际审片者负责。")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    start = sub.add_parser("prepare")
    start.add_argument("video", type=Path)
    start.add_argument("-o","--out", type=Path, required=True)
    start.add_argument("--subs", type=Path)
    start.add_argument("--model")
    start.add_argument("--language",default="auto")
    start.add_argument("--genre",default="auto", choices=["auto",*GENRES,*LEGACY])
    start.add_argument("--no-asr",action="store_true")
    start.add_argument("--samples",type=int,default=24)
    start.add_argument("--custom-refs", action="extend", nargs="+", type=Path, default=[])
    start.add_argument("--ref-mode", default="prefer-custom", choices=["prefer-custom", "custom-only", "builtin-only"])
    finish = sub.add_parser("build")
    finish.add_argument("work",type=Path)
    finish.add_argument("-o","--project",type=Path,required=True)
    sub.add_parser("suggest").add_argument("work",type=Path)
    sub.add_parser("audit").add_argument("project",type=Path)
    args = cli.parse_args()
    try:
        {"prepare":prepare,"build":build,"suggest":refresh,"audit":audit}[args.action](args)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
