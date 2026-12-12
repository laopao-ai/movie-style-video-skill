#!/usr/bin/env python3
"""
Chinese Cinema Subtitle Preprocessor (Shipindao 2026 Golden Baseline)
- Parses SRT, VTT, or plain Chinese voiceover scripts
- Semantically splits lines to <= 18 Chinese characters per cue
- Applies Shipindao style: removes trailing punctuation & replaces mid-line commas with clean spaces
- Outputs deterministic JSON timeline ready for HyperFrames L1 dialogue tracks
"""

import argparse
import json
import re
import sys
from pathlib import Path

TRAILING_PUNCT = "，。！？、；：,.!?;:…"
INNER_BREAK_RE = re.compile(r"[，、；;：。！？!?]+|(?<![0-9])[:,]|[:,](?![0-9])")


def parse_timestamp(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    return float(ts)


def clean_shipindao_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = text.rstrip(TRAILING_PUNCT)
    # Replace internal commas/pauses with clean Chinese double-space visual pause
    text = re.sub(r"[，、；;]+|(?<![0-9]),|,(?![0-9])", "  ", text)
    text = re.sub(r"[。！？!?]+", "  ", text)
    text = re.sub(r"\s{3,}", "  ", text)
    return text.strip()


def split_semantic_chunks(text: str, max_chars: int = 18) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    if len(clean_shipindao_text(text)) <= max_chars:
        cleaned = clean_shipindao_text(text)
        return [cleaned] if cleaned else []

    clauses = [c.strip() for c in INNER_BREAK_RE.split(text) if c.strip()]
    chunks: list[str] = []
    buf = ""
    for clause in clauses:
        if not buf:
            buf = clause
        elif len(buf) + len(clause) + 2 <= max_chars:
            buf = f"{buf}  {clause}"
        else:
            chunks.append(clean_shipindao_text(buf))
            buf = clause
    if buf:
        chunks.append(clean_shipindao_text(buf))

    final_chunks = []
    for ch in chunks:
        while len(ch) > max_chars:
            target = (len(ch) - 1) // ((len(ch) - 1) // max_chars + 1) + 1
            low = max(1, target - 3)
            candidates = range(low, min(len(ch), max_chars, target + 3) + 1)
            def cost(i):
                if i == len(ch):
                    return 0
                prev, nxt = ch[i-1], ch[i]
                in_token = prev.isascii() and nxt.isascii() and not (prev.isspace() or nxt.isspace())
                penalty = 8 if in_token else 0
                if prev.isspace() or nxt.isspace() or ch[i:].startswith(("因为","所以","但是","如果","然后","我们","其实","直到")):
                    penalty = -5
                return abs(i-target) + penalty
            cut = min(candidates, key=cost)
            final_chunks.append(ch[:cut].strip())
            ch = ch[cut:].strip()
        final_chunks.append(ch)
    return [c for c in final_chunks if c]


def parse_srt_vtt(content: str, max_chars: int) -> list[dict]:
    blocks = re.split(r"\r?\n\r?\n+", content.strip())
    cues: list[dict] = []
    for block in blocks:
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines or lines[0].upper().startswith("WEBVTT"):
            continue
        ts_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if ts_idx is None:
            continue
        start_s, end_s = [p.strip().split(" ")[0] for p in lines[ts_idx].split("-->")]
        t0, t1 = parse_timestamp(start_s), parse_timestamp(end_s)
        raw_text = " ".join(lines[ts_idx + 1 :])
        raw_text = re.sub(r"<[^>]+>", "", raw_text).strip()
        parts = split_semantic_chunks(raw_text, max_chars=max_chars)
        if not parts:
            continue
        total_len = sum(len(p) for p in parts)
        cursor = t0
        dur = t1 - t0
        if dur <= 0:
            raise ValueError(f"Invalid cue {start_s} --> {end_s}")
        for p in parts:
            seg_dur = dur * (len(p) / total_len)
            cues.append({
                "start": round(cursor, 3),
                "duration": round(seg_dur, 3),
                "end": round(cursor + seg_dur, 3),
                "text": p,
                "tier": "L1",
            })
            cursor += seg_dur
    return cues


def parse_plain_script(content: str, max_chars: int, chars_per_sec: float = 4.6) -> list[dict]:
    cues: list[dict] = []
    cursor = 0.4
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for p in split_semantic_chunks(line, max_chars=max_chars):
            dur = max(1.1, round(len(p.replace(" ", "")) / chars_per_sec, 2))
            cues.append({
                "start": round(cursor, 3),
                "duration": dur,
                "end": round(cursor + dur, 3),
                "text": p,
                "tier": "L1",
            })
            cursor += dur + 0.12
    return cues


def main():
    ap = argparse.ArgumentParser(description="Prepare Chinese cinema subtitles (Shipindao style) for HyperFrames")
    ap.add_argument("input", help="Input .srt, .vtt, or .txt Chinese script")
    ap.add_argument("-o", "--output", default="captions.json", help="Output JSON path")
    ap.add_argument("--max-chars", type=int, default=18, help="Max characters per line (default: 18)")
    ap.add_argument("--cps", type=float, default=4.6, help="Reading speed chars/sec for plain .txt scripts")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.exists():
        sys.exit(f"Error: file not found: {src}")

    content = src.read_text(encoding="utf-8-sig")
    timed = src.suffix.lower() in {".srt", ".vtt"} or "-->" in content
    if timed:
        cues = parse_srt_vtt(content, max_chars=args.max_chars)
    else:
        cues = parse_plain_script(content, max_chars=args.max_chars, chars_per_sec=args.cps)

    payload = {
        "timing": "source-intervals-proportional-splits" if timed else "estimated",
        "style": "shipindao-2026-l1",
        "fontFamily": "Songti SC",
        "fontSizePx": 46,
        "safeBottomPx": 84,
        "count": len(cues),
        "cues": cues,
    }
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: wrote {len(cues)} cues -> {args.output}")


if __name__ == "__main__":
    main()
