#!/usr/bin/env python3
"""
analyze_footage.py — 电影美学 AI 视频剪辑 Skill（movie-style-video-skill · modules/02-captions · v0.9.1）
Stage 1 读片体检与智能风格路由引擎：
支持输入任意视频 (.mp4/.mov/.mkv/.webm) 或单张画面 (.jpg/.png/.webp)，自动完成：
1. ffprobe 读取分辨率、帧率、时长与音轨信息；
2. 镜头切点检测 + 剪辑节奏能量评估（contemplative-slow / cinematic-steady / kinetic-fast）；
3. 单帧物理视觉诊断：
   - 明暗光影基调（dark-chiaroscuro / moody-cinema / balanced-natural / bright-airy）
   - 画面原生主色板取色（Top 4 HEX）+ 冷暖色温 + HSV 色彩饱和度判定
   - 3×3 视觉平静度 / 负空间留白热区扫描 + 构图空间线索（horizon-sky-calm / side-negative-space / center-subject-strong / minimal-open-canvas）
   - 底部 L1 口播安全区亮度诊断（自动锁定柔白或深墨）
4. 智能风格路由推荐（接通 138 帧终审定稿基因库：47 帧 6 大母流派 #001-#047 + 27 帧食贫道 2026 #048-#074 + 54 帧好莱坞预告片 #075-#128 + 10 帧华语顶级影视 #129-#138）：
   - 全片锁定唯一「主世界观基因 + 1 个高潮 L3 变体 + 统一 L1 底盘」（杜绝菜市场乱炖）
   - 逐镜按画面物理特征输出 Top 3 适配风格编号、参考板路径与落地理由
5. 生成带时间码、原生色条与推荐风格标签的《读片接触表》(contact_sheet.png) 及 footage_profile.json。
"""

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageStat

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}

MODULE_ROOT = Path(__file__).resolve().parents[1]
BUILTIN_BOARDS_DIR = MODULE_ROOT / "references" / "boards"
DEFAULT_CUSTOM_BOARDS_DIR = MODULE_ROOT / "references" / "custom-boards"
REF_MODES = ("prefer-custom", "custom-only", "builtin-only")

ZONE_NAMES = [
    "top-left", "top-center", "top-right",
    "mid-left", "center", "mid-right",
    "bottom-left", "bottom-center", "bottom-right",
]

GENRE_WORLDVIEWS: Dict[str, Dict[str, Any]] = {
    "business": {
        "worldviewName": "财经商战 · 硬核锋利",
        "primaryL2": ["食贫道 S4 冷峻黑场红白数据精读", "#126 极速车王极宽对决铭牌", "#129 繁花海派Art Deco商战片名"],
        "accentL3": ["#075 华尔街之狼纯金黄底黑粗字硬切", "#087 盗梦空间纯黑猩红", "#078 小丑厚印压迫巨字"],
        "l1Chassis": "食贫道 2026 黄金底盘（44-46px 无框宋体 + 空格代标点 + 双语行内括号轻注）",
        "boards": ["boards/08_食贫道_定制地标与黑场进阶板.jpg", "boards/10_好莱坞预告片A_商业撞色复古潮流.jpg", "boards/15_好莱坞预告片F_动画舞台热血运动.jpg", "boards/16_华语顶级影视_中文定制大字板.jpg"],
        "avoid": ["#080 芭比亮粉", "#120 头脑特工队圆体", "#114 指环王奇幻铭文"],
    },
    "tech": {
        "worldviewName": "硬核科技 · 工业精密",
        "primaryL2": ["#099 米奇17机械翻牌灯箱矩阵", "#089 F1工业速度斜体", "#004/#006 遗落战境/基地极简几何"],
        "accentL3": ["#113 1917实拍嵌巨字镂空", "#092 银翼杀手2049霓虹猩红科技宽体", "#132 流浪地球2宽窄中英猩红狂草"],
        "l1Chassis": "极净无框黑体或细宋体（44px，零弹跳，表格等宽数字）",
        "boards": ["boards/01_建筑理性极简_圣殿板.jpg", "boards/11_好莱坞预告片B_高定艺术谍战科幻.jpg", "boards/14_好莱坞预告片E_史诗战争赛博街头.jpg", "boards/16_华语顶级影视_中文定制大字板.jpg"],
        "avoid": ["#093/#094 西部木刻", "#080 芭比波普", "#121 剪纸民俗"],
    },
    "documentary": {
        "worldviewName": "人文纪实 · 诗意烟火",
        "primaryL2": ["食贫道 S2 超宽裂变(#048) / 洛杉矶·弘大地标融字(#063/#064)", "食贫道 S3 暗部负空间无框直出", "#079 好莱坞往事70s暖黄人名标"],
        "accentL3": ["食贫道 S5 物理前景遮挡+单点暗朱红", "#076 狂暴女神实景纵深穿屏白字", "#131 漫长的季节暖金手写", "#137 长安三万里唐锦书法"],
        "l1Chassis": "食贫道 2026 黄金底盘（44-46px 无框细/中宋体 + 空格代标点）",
        "boards": ["boards/07_食贫道2026_最新十期进化板.jpg", "boards/08_食贫道_定制地标与黑场进阶板.jpg", "boards/09_食贫道_黑场科普与多题材系统板.jpg", "boards/16_华语顶级影视_中文定制大字板.jpg"],
        "avoid": ["#082 故障色差", "#119 8-bit像素", "#075 强营销大黄卡"],
    },
    "mystery": {
        "worldviewName": "商业悬疑 · 暗黑冷峻",
        "primaryL2": ["食贫道 S4 黑场红白科普与核心数据", "#106 寄生虫冷灰水泥宽距字", "#083 极盗车神红光实拍人名标"],
        "accentL3": ["#134 周处除三害黑白粗犷毛笔", "#109/#110 诺斯费拉图哥特", "#093 八恶人暴雪木版+血红数字", "#090 罪人实景斑驳单字"],
        "l1Chassis": "极细无框柔白宋体（42-44px，低饱和静默淡入）",
        "boards": ["boards/05_暗黑材质有机融合_圣殿板.jpg", "boards/13_好莱坞预告片D_恐怖惊悚奥斯卡经典.jpg", "boards/16_华语顶级影视_中文定制大字板.jpg"],
        "avoid": ["#080 芭比亮粉", "#120 彩色光斑圆体", "#097 太空厚金"],
    },
    "arthouse": {
        "worldviewName": "奥斯卡高定 · 东方文艺",
        "primaryL2": ["#084/#085 可怜的东西水彩/水墨极细字", "#112 敦刻尔克冷雾灰绿炭黑字", "#131 漫长的季节复古暖金手写"],
        "accentL3": ["#103 粗野派建筑巨型立柱字", "#107 教父暗古金木偶悬丝衬线", "#086 爱乐之城星云斜体", "#137 长安三万里 / #138 封神青铜金篆"],
        "l1Chassis": "轻盈细宋体（42-44px，75%+ 大呼吸留白）",
        "boards": ["boards/11_好莱坞预告片B_高定艺术谍战科幻.jpg", "boards/13_好莱坞预告片D_恐怖惊悚奥斯卡经典.jpg", "boards/16_华语顶级影视_中文定制大字板.jpg"],
        "avoid": ["#078 强压迫厚印黑字", "#077 废土锈铁", "#119 8-bit像素"],
    },
    "lifestyle": {
        "worldviewName": "轻快生活 · 温暖治愈",
        "primaryL2": ["#120 头脑特工队情绪光斑圆润字", "#100 失控玩家深靛蓝天蓝几何", "#043 瑞士网格骨白海报"],
        "accentL3": ["#080 芭比波普亮粉立体描边", "#122 犬之岛朱红汉字嵌黑框", "#045 纸格编辑部多字体混排"],
        "l1Chassis": "温和极净黑体或细宋体（44px，依底片明暗切换深墨/柔白）",
        "boards": ["boards/06_平面海报高反差大字_圣殿板.jpg", "boards/10_好莱坞预告片A_商业撞色复古潮流.jpg", "boards/15_好莱坞预告片F_动画舞台热血运动.jpg"],
        "avoid": ["#094 漫血猩红", "#077 废土锈铁"],
    },
    "trendy": {
        "worldviewName": "潮流先锋 · 极速燃爆",
        "primaryL2": ["#118 子弹列车东京霓虹日系描边", "#023 X特遣队波普厚阴影 / #024 边缘行者青光", "#128 遁入虚无紫黄速度字"],
        "accentL3": ["#082 蜘蛛侠故障色差涂鸦", "#108 阿基拉满幅血红巨字", "#046 遁入虚无赤焰VOID", "#127 灌篮高手热血白字 / #135/#136 哪吒国潮"],
        "l1Chassis": "干净利落现代无框黑体（44px）",
        "boards": ["boards/03_新粗野先锋潮牌_圣殿板.jpg", "boards/14_好莱坞预告片E_史诗战争赛博街头.jpg", "boards/15_好莱坞预告片F_动画舞台热血运动.jpg", "boards/16_华语顶级影视_中文定制大字板.jpg"],
        "avoid": ["#114 古典奇幻铭文", "#102 幽微黑雾宋体"],
    },
}


def run_cmd(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def probe_video(path: Path) -> Dict[str, Any]:
    res = run_cmd([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {res.stderr.strip()}")
    data = json.loads(res.stdout)
    vstream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    astream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not vstream:
        raise RuntimeError("No video stream found.")
    fps_str = vstream.get("avg_frame_rate") or vstream.get("r_frame_rate") or "30/1"
    if "/" in fps_str:
        num, den = fps_str.split("/")
        fps = round(float(num) / max(float(den), 1.0), 3)
    else:
        fps = float(fps_str)
    duration = float(vstream.get("duration") or data.get("format", {}).get("duration") or 0.0)
    rotation = next((int(v["rotation"]) for v in vstream.get("side_data_list", []) if "rotation" in v), 0)
    width, height = int(vstream.get("width", 0)), int(vstream.get("height", 0))
    if rotation % 180 == 90:
        width, height = height, width
    return {
        "mediaType": "video",
        "width": width, "height": height, "rotation": rotation,
        "fps": fps,
        "durationSec": round(duration, 3),
        "pixFmt": vstream.get("pix_fmt", "unknown"),
        "hasAudio": astream is not None,
        "audioCodec": astream.get("codec_name") if astream else None,
    }


def scene_boundaries(path: Path, duration: float, threshold: float) -> List[float]:
    """Return all candidate boundaries, independent of preview sampling."""
    cmd = [
        "ffmpeg", "-hide_banner", "-i", str(path),
        "-an", "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ]
    res = run_cmd(cmd)
    if res.returncode:
        raise RuntimeError(res.stderr[-600:])
    cuts = [0.0]
    for match in re.finditer(r"pts_time:([0-9]+\.?[0-9]*)", res.stderr):
        t = float(match.group(1))
        if t - cuts[-1] >= 0.12 and t < duration - 0.08:
            cuts.append(t)

    return cuts + [duration]


def sample_spans(boundaries, max_frames):
    cuts, duration = boundaries[:-1], boundaries[-1]
    raw_cut_count = len(cuts) - 1
    spans: List[Tuple[float, float, float]] = []
    if len(cuts) >= 2:
        for i in range(len(boundaries) - 1):
            start, end = round(boundaries[i], 2), round(boundaries[i + 1], 2)
            rep = start + (end - start) * 0.5
            spans.append((start, round(rep, 2), end))
    else:
        count = min(max(4, max_frames), max(2, int(math.ceil(duration / 4.0))))
        count = min(count, max_frames)
        step = duration / max(count, 1)
        for i in range(count):
            start = round(i * step, 2)
            end = round(min(duration, (i + 1) * step), 2)
            rep = round(start + (end - start) * 0.5, 2)
            spans.append((start, rep, end))

    if len(spans) > max_frames:
        step = len(spans) / max_frames
        spans = [spans[int(i * step)] for i in range(max_frames)]

    return spans, raw_cut_count


def extract_video_frames(path: Path, spans: List[Tuple[float, float, float]], frames_dir: Path) -> List[Tuple[float, float, float, Path]]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    results: List[Tuple[float, float, float, Path]] = []
    for idx, (s0, rep, s1) in enumerate(spans, 1):
        out_png = frames_dir / f"shot_{idx:02d}_t{rep:06.2f}s.png"
        res = run_cmd([
            "ffmpeg", "-y", "-ss", f"{rep:.3f}", "-i", str(path),
            "-frames:v", "1", "-q:v", "2", str(out_png),
        ])
        if res.returncode == 0 and out_png.exists():
            results.append((s0, rep, s1, out_png))
    return results


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def classify_spatial_cue(zones: List[Dict[str, Any]]) -> str:
    zmap = {z["zone"]: z for z in zones}
    top_avg = (zmap["top-left"]["edgeEnergy"] + zmap["top-center"]["edgeEnergy"] + zmap["top-right"]["edgeEnergy"]) / 3.0
    left_avg = (zmap["top-left"]["edgeEnergy"] + zmap["mid-left"]["edgeEnergy"]) / 2.0
    right_avg = (zmap["top-right"]["edgeEnergy"] + zmap["mid-right"]["edgeEnergy"]) / 2.0
    center_e = zmap["center"]["edgeEnergy"]
    all_avg = sum(z["edgeEnergy"] for z in zones) / len(zones)

    if all_avg < 12.0:
        return "minimal-open-canvas"
    if top_avg < center_e * 0.78 and top_avg < 18.0:
        return "horizon-sky-calm"
    if min(left_avg, right_avg) < center_e * 0.72:
        return "side-negative-space"
    if center_e > max(left_avg, right_avg) * 1.15:
        return "center-subject-strong"
    return "balanced-full-frame"


def route_shot_styles(
    mood: str, temp: str, sat_level: str, spatial_cue: str, contrast_std: float, pacing: str
) -> List[Dict[str, str]]:
    """Map physical telemetry of one shot to concrete styles from the 138-frame curated library."""
    recs: List[Dict[str, str]] = []

    # 1. Spatial-structure driven match (借物生字优先)
    if spatial_cue == "horizon-sky-calm":
        recs.append({
            "styleId": "食贫道 S2 超宽裂变(#048) / 洛杉矶地标融字(#063) / 硅谷窄体(#053)",
            "board": "boards/07_食贫道2026_最新十期进化板.jpg",
            "reason": "画面上方天空/地平线极平静，极适合顺地平线铺开超宽裂变地标、棕榈/建筑共生字标或窄体光显巨字",
        })
        recs.append({
            "styleId": "#076 狂暴女神 3D 纵深穿屏白字 / #027 GTA6实体巨字 / #109 诺斯费拉图雪山哥特",
            "board": "boards/10_好莱坞预告片A_商业撞色复古潮流.jpg",
            "reason": "辽阔空间留白天然适合预告片纵深推拉大字、实体巨字或高反差哥特山岳落字，建立宏大开场张力",
        })
    elif spatial_cue == "side-negative-space":
        recs.append({
            "styleId": "食贫道 S3 暗部负空间无框直出(#049/#051)",
            "board": "boards/07_食贫道2026_最新十期进化板.jpg",
            "reason": "左右单侧存在干净负空间，直接无框打高对比品名/概念或竖排白字，彻底去气泡感",
        })
        recs.append({
            "styleId": "#079 好莱坞往事暖黄人名标 / #083 极盗车神红光实拍人名标",
            "board": "boards/10_好莱坞预告片A_商业撞色复古潮流.jpg",
            "reason": "人物/主体偏一侧，另一侧负空间天然适配电影预告片式实拍人名标",
        })
    elif spatial_cue == "center-subject-strong":
        recs.append({
            "styleId": "食贫道 S5 / 流派03 人物前景抠像遮挡穿字(#017/#019)",
            "board": "boards/03_新粗野先锋潮牌_圣殿板.jpg",
            "reason": "中央主体突出且两侧可避让，适合运行 subject_cutout.swift 让巨字退居人物背后拉满景深",
        })
        recs.append({
            "styleId": "#090 罪人景深斑驳单字 / #083 极盗车神红光侧置人名标 / #024 边缘行者青光环绕",
            "board": "boards/11_好莱坞预告片B_高定艺术谍战科幻.jpg",
            "reason": "保留人物脸部与中央主体零遮挡，将主标锚定在侧方负空间、四周环绕或景深纵深层",
        })
    elif spatial_cue == "minimal-open-canvas":
        if mood == "bright-airy":
            recs.append({
                "styleId": "#122 犬之岛纯白朱红嵌黑框 / #043 瑞士网格骨白海报 / #045 纸格多字体混排",
                "board": "boards/06_平面海报高反差大字_圣殿板.jpg",
                "reason": "明亮极净画布最契合纯白朱红平面章回卡或骨白瑞士网格大字，呼吸留白质感拉满",
            })
        elif mood == "dark-chiaroscuro":
            recs.append({
                "styleId": "#088 碟中谍7暖金耀斑 / #129 繁花Art Deco / #138 封神青铜金篆 / #042 龙之家族古金" if temp == "warm-amber" else "#099 米奇17机械翻牌 / #132 流浪地球2猩红狂草 / #004 遗落战境耀斑 / #006 基地古金几何",
                "board": "boards/16_华语顶级影视_中文定制大字板.jpg",
                "reason": "极净纯暗画布天然适合华语顶级定制主片名、光学耀斑、金属几何或食贫道冷峻黑场精读",
            })
        else:
            recs.append({
                "styleId": "#112 敦刻尔克冷雾炭黑 / #005 安多粗野混凝土蚀刻 / #003 沙丘2日蚀几何",
                "board": "boards/01_建筑理性极简_圣殿板.jpg",
                "reason": "整帧画面视觉极净，适合极简几何大字或建筑肌理蚀刻，放大高级留白质感",
            })

    # 2. Lighting + color temperature + saturation match
    if mood == "dark-chiaroscuro":
        if temp == "cool-slate":
            recs.append({
                "styleId": "#092 银翼杀手2049霓虹猩红 / #116 创战纪双轨激光 / #133 流浪地球2深空狂草 / #110 诺斯费拉图刀锋哥特",
                "board": "boards/11_好莱坞预告片B_高定艺术谍战科幻.jpg",
                "reason": "冷暗高对比底片天然契合硬核科幻宽体、冷青激光、刀锋哥特或深空中文狂草大字",
            })
        elif temp == "warm-amber":
            recs.append({
                "styleId": "#088 碟中谍7暖金耀斑 / #107 教父暗古金悬丝 / #129 繁花流金镂空 / #138 封神青铜金篆",
                "board": "boards/16_华语顶级影视_中文定制大字板.jpg",
                "reason": "暗部暖金/暖红底色与流金织锦、青铜金篆、光学耀斑、暗古金定制衬线浑然一体",
            })
        else:
            recs.append({
                "styleId": "#087 盗梦猩红 / #099 米奇17机械翻牌 / #134 周处除三害黑白毛笔 / #046 遁入虚无赤焰VOID",
                "board": "boards/12_好莱坞预告片C_西部科幻喜剧.jpg",
                "reason": "深暗中性底片最能托住单点猩红、赤焰雕塑、粗犷白墨毛笔或机械翻牌微光",
            })
    elif mood == "bright-airy":
        recs.append({
            "styleId": "#122 犬之岛纯白朱红嵌黑框 / #093 八恶人雪底木版粗黑 / #043 瑞士骨白海报",
            "board": "boards/15_好莱坞预告片F_动画舞台热血运动.jpg",
            "reason": "明亮高调画面忌硬塞厚重黑框，改用高对比朱红/纯黑平面章回卡更高级",
        })
    elif sat_level == "vivid-pop":
        recs.append({
            "styleId": "#118 子弹列车东京霓虹 / #108 阿基拉满幅血红 / #135 哪吒朱红国潮 / #023 X特遣队波普厚阴影",
            "board": "boards/14_好莱坞预告片E_史诗战争赛博街头.jpg",
            "reason": "高饱和艳丽色彩画面适合霓虹描边、波普立体字、满幅血红压迫或国潮立体字标",
        })
    elif mood == "moody-cinema":
        recs.append({
            "styleId": "#103 粗野派建筑立柱 / #106 寄生虫水泥宽距 / #113 1917实拍嵌字镂空 / #137 长安三万里唐锦书法",
            "board": "boards/13_好莱坞预告片D_恐怖惊悚奥斯卡经典.jpg",
            "reason": "中暗电影质感画面最适合建筑理性大字、东方锦绣手书或把实拍流动光影直接嵌进字形镂空",
        })

    # 3. High-pacing kinetic punch suggestion
    if pacing == "kinetic-fast" or contrast_std > 62:
        recs.append({
            "styleId": "#075 华尔街纯金黄硬切 / #078 小丑厚印压迫 / #127 灌篮高手热血白字",
            "board": "boards/10_好莱坞预告片A_商业撞色复古潮流.jpg",
            "reason": "快节奏或强反差段落适合 0 帧硬切高反差爆冲卡，瞬间拉爆情绪峰值",
        })

    # Deduplicate while preserving priority order (Top 3)
    seen = set()
    unique: List[Dict[str, str]] = []
    for r in recs:
        if r["styleId"] not in seen:
            seen.add(r["styleId"])
            unique.append(r)
        if len(unique) >= 3:
            break
    return unique


def infer_worldview(shots: List[Dict[str, Any]], pacing: str, genre: str) -> Dict[str, Any]:
    """Lock ONE coherent whole-film worldview so the video never turns into a messy collage."""
    if genre != "auto" and genre in GENRE_WORLDVIEWS:
        chosen = GENRE_WORLDVIEWS[genre].copy()
        chosen["matchedBy"] = f"explicit --genre={genre}"
        return chosen

    avg_luma = sum(s["avgLuma"] for s in shots) / max(len(shots), 1)
    avg_sat = sum(s["avgSaturation"] for s in shots) / max(len(shots), 1)
    cool_cnt = sum(1 for s in shots if s["colorTemperature"] == "cool-slate")
    warm_cnt = sum(1 for s in shots if s["colorTemperature"] == "warm-amber")

    if avg_luma >= 155 and avg_sat >= 65:
        key = "lifestyle"
    elif avg_luma < 72 and cool_cnt >= len(shots) / 2:
        key = "tech" if pacing == "kinetic-fast" else "mystery"
    elif avg_sat >= 92 and pacing == "kinetic-fast":
        key = "trendy"
    elif avg_luma < 95 and warm_cnt >= len(shots) / 2:
        key = "business" if pacing == "kinetic-fast" else "documentary"
    elif pacing == "contemplative-slow":
        key = "arthouse"
    else:
        key = "documentary"

    chosen = GENRE_WORLDVIEWS[key].copy()
    chosen["matchedBy"] = f"auto-visual-inference (avgLuma={avg_luma:.1f}, avgSat={avg_sat:.1f}, pacing={pacing})"
    chosen["inferredGenre"] = key
    return chosen


def analyze_single_frame(
    img_path: Path, timestamp: float, shot_idx: int, pacing: str,
    shot_start: float = 0.0, shot_end: float = 0.0
) -> Dict[str, Any]:
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        small = rgb.resize((360, max(1, int(360 * h / w))), Image.Resampling.BILINEAR)
        sw, sh = small.size
        gray = small.convert("L")
        hsv = small.convert("HSV")
        edges = gray.filter(ImageFilter.FIND_EDGES)

        overall_luma = ImageStat.Stat(gray).mean[0]
        overall_std = ImageStat.Stat(gray).stddev[0]
        avg_sat = ImageStat.Stat(hsv).mean[1]

        if overall_luma < 48:
            mood = "dark-chiaroscuro"
        elif overall_luma < 95:
            mood = "moody-cinema"
        elif overall_luma < 175:
            mood = "balanced-natural"
        else:
            mood = "bright-airy"

        if avg_sat < 42:
            sat_level = "desaturated-film"
        elif avg_sat < 95:
            sat_level = "balanced-color"
        else:
            sat_level = "vivid-pop"

        r_mean, _g_mean, b_mean = ImageStat.Stat(small).mean
        warmth = r_mean - b_mean
        if warmth > 14:
            temp = "warm-amber"
        elif warmth < -12:
            temp = "cool-slate"
        else:
            temp = "neutral-film"

        quant = small.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
        palette_raw = quant.getpalette() or []
        color_counts = sorted(quant.getcolors() or [], reverse=True)
        palette_hex: List[str] = []
        for _cnt, pal_idx in color_counts[:4]:
            base = pal_idx * 3
            if base + 2 < len(palette_raw):
                c = (palette_raw[base], palette_raw[base + 1], palette_raw[base + 2])
                palette_hex.append(rgb_to_hex(c))

        zones: List[Dict[str, Any]] = []
        cw, ch = sw // 3, sh // 3
        for row in range(3):
            for col in range(3):
                box = (col * cw, row * ch, (col + 1) * cw if col < 2 else sw, (row + 1) * ch if row < 2 else sh)
                z_luma = ImageStat.Stat(gray.crop(box)).mean[0]
                z_edge = ImageStat.Stat(edges.crop(box)).mean[0]
                zones.append({
                    "zone": ZONE_NAMES[row * 3 + col],
                    "luma": round(z_luma, 1),
                    "edgeEnergy": round(z_edge, 1),
                })

        calmest = sorted(zones, key=lambda z: z["edgeEnergy"])[:2]
        spatial_cue = classify_spatial_cue(zones)

        l1_box = (int(sw * 0.12), int(sh * 0.82), int(sw * 0.88), int(sh * 0.96))
        l1_luma = round(ImageStat.Stat(gray.crop(l1_box)).mean[0], 1)
        l1_ink = "dark-ink (#161614)" if l1_luma >= 158 else "soft-white (#F7F5F0)"

        shot_recs = route_shot_styles(mood, temp, sat_level, spatial_cue, overall_std, pacing)

        return {
            "shotIndex": shot_idx,
            "shotStartSec": round(shot_start, 2),
            "shotEndSec": round(shot_end, 2),
            "shotDurationSec": round(max(0.0, shot_end - shot_start), 2),
            "timestampSec": timestamp,
            "framePath": str(img_path),
            "resolution": [w, h],
            "lightingMood": mood,
            "colorTemperature": temp,
            "saturationLevel": sat_level,
            "avgSaturation": round(avg_sat, 1),
            "avgLuma": round(overall_luma, 1),
            "contrastStd": round(overall_std, 1),
            "spatialCue": spatial_cue,
            "nativePalette": palette_hex,
            "calmNegativeZones": [z["zone"] for z in calmest],
            "bottomL1Luma": l1_luma,
            "recommendedL1Ink": l1_ink,
            "recommendedStyles": shot_recs,
            "gridTelemetry": zones,
        }


def analyze_reference_image(img_path: Path, source: str) -> Dict[str, Any]:
    """Extract visual DNA (luma, color temp, saturation, top palette) from a user reference image."""
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        small = rgb.resize((360, max(1, int(360 * h / w))), Image.Resampling.BILINEAR)
        gray = small.convert("L")
        hsv = small.convert("HSV")

        overall_luma = ImageStat.Stat(gray).mean[0]
        overall_std = ImageStat.Stat(gray).stddev[0]
        avg_sat = ImageStat.Stat(hsv).mean[1]

        if overall_luma < 48:
            mood = "dark-chiaroscuro"
        elif overall_luma < 95:
            mood = "moody-cinema"
        elif overall_luma < 175:
            mood = "balanced-natural"
        else:
            mood = "bright-airy"

        if avg_sat < 42:
            sat_level = "desaturated-film"
        elif avg_sat < 95:
            sat_level = "balanced-color"
        else:
            sat_level = "vivid-pop"

        r_mean, _g_mean, b_mean = ImageStat.Stat(small).mean
        warmth = r_mean - b_mean
        if warmth > 14:
            temp = "warm-amber"
        elif warmth < -12:
            temp = "cool-slate"
        else:
            temp = "neutral-film"

        quant = small.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
        palette_raw = quant.getpalette() or []
        color_counts = sorted(quant.getcolors() or [], reverse=True)
        palette_hex: List[str] = []
        for _cnt, pal_idx in color_counts[:4]:
            base = pal_idx * 3
            if base + 2 < len(palette_raw):
                c = (palette_raw[base], palette_raw[base + 1], palette_raw[base + 2])
                palette_hex.append(rgb_to_hex(c))

        return {
            "name": img_path.name,
            "path": str(img_path),
            "source": source,
            "resolution": [w, h],
            "lightingMood": mood,
            "colorTemperature": temp,
            "saturationLevel": sat_level,
            "avgLuma": round(overall_luma, 1),
            "contrastStd": round(overall_std, 1),
            "nativePalette": palette_hex,
        }


def collect_custom_references(
    cli_refs: List[str],
    custom_boards_dir: Path = DEFAULT_CUSTOM_BOARDS_DIR,
    ref_mode: str = "prefer-custom",
) -> Tuple[List[Dict[str, Any]], List[Path]]:
    """Discover custom reference images from CLI arguments and references/custom-boards/."""
    builtin_boards = sorted(
        p for p in BUILTIN_BOARDS_DIR.iterdir()
        if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in IMAGE_EXTS
    ) if BUILTIN_BOARDS_DIR.is_dir() else []

    if ref_mode == "builtin-only":
        return [], builtin_boards

    candidates: List[Tuple[Path, str]] = []
    seen: set = set()

    def add_path(target: Path, source: str, explicit: bool) -> None:
        resolved = target.expanduser().resolve()
        if not resolved.exists():
            if explicit:
                raise FileNotFoundError(f"Custom reference not found: {resolved}")
            return
        if resolved.is_dir():
            for child in sorted(resolved.iterdir()):
                if child.is_file() and not child.name.startswith(".") and child.suffix.lower() in IMAGE_EXTS:
                    key = str(child.resolve())
                    if key not in seen:
                        seen.add(key)
                        candidates.append((child.resolve(), source))
        elif resolved.is_file():
            if resolved.suffix.lower() not in IMAGE_EXTS:
                if explicit:
                    raise ValueError(f"Unsupported custom reference image format: {resolved.name}")
                return
            key = str(resolved)
            if key not in seen:
                seen.add(key)
                candidates.append((resolved, source))

    for raw in cli_refs:
        add_path(Path(raw), "cli", explicit=True)

    if custom_boards_dir.is_dir():
        add_path(custom_boards_dir, "custom-boards", explicit=False)

    analyzed = [analyze_reference_image(path, source) for path, source in candidates]
    return analyzed, builtin_boards


def build_custom_refs_sheet(custom_refs: List[Dict[str, Any]], out_path: Path) -> None:
    """Build a visual contact sheet of user-supplied custom reference images."""
    if not custom_refs:
        return
    cols = 1 if len(custom_refs) == 1 else (2 if len(custom_refs) <= 4 else 3)
    rows = math.ceil(len(custom_refs) / cols)
    tile_w, tile_h = 640, 360
    bar_h = 68
    pad = 16
    sheet_w = cols * tile_w + (cols + 1) * pad
    sheet_h = rows * (tile_h + bar_h) + (rows + 1) * pad + 60

    canvas = Image.new("RGB", (sheet_w, sheet_h), (14, 15, 20))
    draw = ImageDraw.Draw(canvas)
    font_sm = ImageFont.load_default()

    draw.text(
        (pad, 14),
        f"USER CUSTOM REFERENCE BOARD  |  {len(custom_refs)} REF(S)  |  PERSONAL AESTHETIC ANCHOR",
        fill=(245, 224, 178),
        font=font_sm,
    )
    draw.text(
        (pad, 34),
        "PRIORITY: Study typography silhouette, hierarchy, texture & palette from these user refs first.",
        fill=(172, 180, 196),
        font=font_sm,
    )

    for idx, ref in enumerate(custom_refs):
        r, c = divmod(idx, cols)
        x0 = pad + c * (tile_w + pad)
        y0 = 60 + pad + r * (tile_h + bar_h + pad)
        with Image.open(ref["path"]) as im:
            thumb = im.convert("RGB")
            thumb.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (x0 + (tile_w - thumb.width) // 2, y0 + (tile_h - thumb.height) // 2))

        draw.rectangle([x0, y0 + tile_h, x0 + tile_w, y0 + tile_h + bar_h], fill=(22, 24, 32))
        safe_name = ref["name"].encode("ascii", "replace").decode("ascii")
        draw.text(
            (x0 + 10, y0 + tile_h + 8),
            f"REF #{idx + 1:02d} [{ref['source']}] {safe_name[:44]}",
            fill=(244, 238, 226),
            font=font_sm,
        )
        draw.text(
            (x0 + 10, y0 + tile_h + 26),
            f"{ref['lightingMood']} / {ref['colorTemperature']} / {ref['saturationLevel']}  |  Luma {ref['avgLuma']}",
            fill=(182, 188, 200),
            font=font_sm,
        )
        sx = x0 + 10
        for hx in ref["nativePalette"]:
            rgb_tuple = tuple(int(hx[i:i+2], 16) for i in (1, 3, 5))
            draw.rectangle([sx, y0 + tile_h + 44, sx + 22, y0 + tile_h + 58], fill=rgb_tuple, outline=(80, 84, 94))
            draw.text((sx + 26, y0 + tile_h + 46), hx, fill=(195, 198, 206), font=font_sm)
            sx += 86

    canvas.save(out_path, quality=92)


def build_reference_library_info(
    custom_refs: List[Dict[str, Any]],
    builtin_boards: List[Path],
    ref_mode: str,
    custom_sheet_path: Path = None,
) -> Dict[str, Any]:
    if ref_mode == "custom-only":
        guidance = (
            "用户指定仅使用个人参考图（custom-only）：请先打开 custom_references_sheet.png 及原参考图，"
            "提取其字体骨相、留白比例、材质工艺与色板气质，打造 100% 专属视觉，不套用内置 16 张参考板。"
        )
    elif custom_refs:
        guidance = (
            f"检测到 {len(custom_refs)} 张用户自定义参考图：请优先打开 custom_references_sheet.png 及原参考图锚定专属审美，"
            "内置 16 张参考板仅作版式与技法补充。"
        )
    else:
        guidance = (
            f"当前使用内置 {len(builtin_boards)} 张精选参考板（references/boards/）。"
            "如需沉淀专属个人审美，可将喜爱的参考图放入 references/custom-boards/ 或通过 --custom-refs 传入。"
        )

    return {
        "mode": ref_mode,
        "customBoardsDir": str(DEFAULT_CUSTOM_BOARDS_DIR),
        "customCount": len(custom_refs),
        "customSheetPath": str(custom_sheet_path) if custom_sheet_path else None,
        "customReferences": custom_refs,
        "builtinBoardsDir": str(BUILTIN_BOARDS_DIR),
        "builtinBoardCount": len(builtin_boards),
        "builtinEnabled": ref_mode != "custom-only",
        "guidance": guidance,
    }


def build_contact_sheet(shots: List[Dict[str, Any]], worldview: Dict[str, Any], out_path: Path) -> None:
    if not shots:
        return
    cols = 2 if len(shots) <= 4 else (3 if len(shots) <= 9 else 4)
    rows = math.ceil(len(shots) / cols)
    tile_w, tile_h = 640, 360
    bar_h = 72
    pad = 16
    sheet_w = cols * tile_w + (cols + 1) * pad
    sheet_h = rows * (tile_h + bar_h) + (rows + 1) * pad + 64

    canvas = Image.new("RGB", (sheet_w, sheet_h), (11, 13, 18))
    draw = ImageDraw.Draw(canvas)
    font_sm = ImageFont.load_default()

    draw.text(
        (pad, 14),
        f"MOVIE-STYLE CAPTION DIRECTOR CONTACT SHEET (v0.9.1)  |  {len(shots)} SHOTS  |  138-FRAME ROUTING ENGINE",
        fill=(238, 232, 220),
        font=font_sm,
    )
    draw.text(
        (pad, 34),
        f"WORLDVIEW LOCK: {worldview.get('matchedBy', '')}",
        fill=(164, 174, 190),
        font=font_sm,
    )

    for idx, shot in enumerate(shots):
        r, c = divmod(idx, cols)
        x0 = pad + c * (tile_w + pad)
        y0 = 64 + pad + r * (tile_h + bar_h + pad)
        with Image.open(shot["framePath"]) as im:
            thumb = im.convert("RGB")
            thumb.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
            canvas.paste(thumb, (x0+(tile_w-thumb.width)//2, y0+(tile_h-thumb.height)//2))

        draw.rectangle([x0, y0 + tile_h, x0 + tile_w, y0 + tile_h + bar_h], fill=(20, 23, 30))
        label = (
            f"#{shot['shotIndex']:02d}  t={shot['timestampSec']:.2f}s  "
            f"|  {shot['lightingMood']} / {shot['colorTemperature']} / {shot['saturationLevel']}"
        )
        draw.text((x0 + 10, y0 + tile_h + 8), label, fill=(242, 236, 224), font=font_sm)
        draw.text(
            (x0 + 10, y0 + tile_h + 26),
            f"Spatial: {shot['spatialCue']}  |  Calm: {', '.join(shot['calmNegativeZones'])}  |  L1: {shot['recommendedL1Ink']}",
            fill=(182, 188, 200),
            font=font_sm,
        )
        draw.text((x0 + 10, y0 + tile_h + 46), "Native Palette:", fill=(148, 154, 166), font=font_sm)

        sx = x0 + 110
        for hx in shot["nativePalette"]:
            rgb_tuple = tuple(int(hx[i:i+2], 16) for i in (1, 3, 5))
            draw.rectangle([sx, y0 + tile_h + 44, sx + 22, y0 + tile_h + 60], fill=rgb_tuple, outline=(80, 84, 94))
            draw.text((sx + 26, y0 + tile_h + 46), hx, fill=(195, 198, 206), font=font_sm)
            sx += 86

    canvas.save(out_path, quality=92)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze raw footage/image and route optimal cinema caption styles.")
    parser.add_argument("input_media", help="Path to source video (.mp4/.mov) or image (.jpg/.png)")
    parser.add_argument("-o", "--out-dir", help="Output directory for frames, contact_sheet.png & footage_profile.json")
    parser.add_argument("--max-frames", type=int, default=12, help="Max representative frames to sample (default: 12)")
    parser.add_argument("--scene-threshold", type=float, default=0.32, help="FFmpeg scene cut threshold (default: 0.32)")
    parser.add_argument(
        "--genre",
        choices=["auto", "business", "tech", "documentary", "mystery", "arthouse", "lifestyle", "trendy"],
        default="auto",
        help="Optional content genre hint to lock whole-film worldview (default: auto)",
    )
    parser.add_argument(
        "--custom-refs",
        action="extend",
        nargs="+",
        default=[],
        help="Optional user reference image file(s) or directory to anchor personal aesthetic",
    )
    parser.add_argument(
        "--ref-mode",
        choices=list(REF_MODES),
        default="prefer-custom",
        help="Reference priority: prefer-custom (default), custom-only, or builtin-only",
    )
    args = parser.parse_args()

    if args.max_frames < 1:
        parser.error("--max-frames must be positive")
    try:
        custom_refs, builtin_boards = collect_custom_references(args.custom_refs, ref_mode=args.ref_mode)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    if args.ref_mode == "custom-only" and not custom_refs:
        print(
            f"Error: --ref-mode=custom-only requires at least one reference image via --custom-refs "
            f"or inside {DEFAULT_CUSTOM_BOARDS_DIR}",
            file=sys.stderr,
        )
        sys.exit(1)
    src = Path(args.input_media).expanduser().resolve()
    if not src.exists():
        print(f"Error: input not found: {src}", file=sys.stderr)
        sys.exit(1)

    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else (src.parent / f"{src.stem}_footage_analysis")
    frames_dir = out_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)

    ext = src.suffix.lower()
    raw_cuts = 0
    if ext in IMAGE_EXTS:
        with Image.open(src) as im:
            w, h = im.size
        meta = {"mediaType": "image", "width": w, "height": h, "fps": 0, "durationSec": 0.0, "hasAudio": False}
        frames_dir.mkdir(parents=True, exist_ok=True)
        dst_frame = frames_dir / "shot_01_t000.00s.png"
        Image.open(src).convert("RGB").save(dst_frame)
        extracted = [(0.0, 0.0, 0.0, dst_frame)]
        pacing = "cinematic-steady"
    elif ext in VIDEO_EXTS:
        meta = probe_video(src)
        boundaries = scene_boundaries(src, meta["durationSec"], args.scene_threshold)
        meta["boundariesSec"] = [round(t, 3) for t in boundaries]
        spans, raw_cuts = sample_spans(boundaries, args.max_frames)
        extracted = extract_video_frames(src, spans, frames_dir)
        cuts_per_min = (raw_cuts / max(meta["durationSec"], 1.0)) * 60.0
        if cuts_per_min >= 20.0:
            pacing = "kinetic-fast"
        elif cuts_per_min >= 6.0:
            pacing = "cinematic-steady"
        else:
            pacing = "contemplative-slow"
        meta["detectedSceneCuts"] = raw_cuts
        meta["cutsPerMinute"] = round(cuts_per_min, 1)
    else:
        print(f"Error: unsupported media extension: {ext}", file=sys.stderr)
        sys.exit(1)

    if not extracted:
        sys.exit("Could not extract representative frames")
    shots = [
        analyze_single_frame(fp, rep, idx, pacing, shot_start=s0, shot_end=s1)
        for idx, (s0, rep, s1, fp) in enumerate(extracted, 1)
    ]
    worldview = infer_worldview(shots, pacing, args.genre)
    custom_sheet_path = None
    if custom_refs:
        custom_sheet_path = out_dir / "custom_references_sheet.png"
        build_custom_refs_sheet(custom_refs, custom_sheet_path)
        worldview["customBoards"] = [ref["path"] for ref in custom_refs]
        if args.ref_mode == "custom-only":
            worldview["worldviewName"] = "用户专属参考驱动（Custom Aesthetic）"
            worldview["boards"] = [ref["path"] for ref in custom_refs]
    ref_library = build_reference_library_info(custom_refs, builtin_boards, args.ref_mode, custom_sheet_path)

    sheet_path = out_dir / "contact_sheet.png"
    build_contact_sheet(shots, worldview, sheet_path)

    profile = {
        "sourcePath": str(src),
        "meta": meta,
        "pacingEnergy": pacing,
        "filmWorldviewRecommendation": worldview,
        "referenceLibrary": ref_library,
        "contactSheetPath": str(sheet_path),
        "shotCount": len(shots),
        "shots": shots,
    }
    profile_path = out_dir / "footage_profile.json"
    profile_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "ok": True,
        "shotCount": len(shots),
        "pacingEnergy": pacing,
        "worldviewLock": {
            "name": worldview["worldviewName"],
            "matchedBy": worldview["matchedBy"],
            "primaryL2": worldview["primaryL2"],
            "accentL3": worldview["accentL3"],
            "l1Chassis": worldview["l1Chassis"],
            "avoid": worldview["avoid"],
        },
        "referenceLibrary": {
            "mode": ref_library["mode"],
            "customCount": ref_library["customCount"],
            "customSheet": ref_library["customSheetPath"],
            "customNames": [r["name"] for r in custom_refs],
            "builtinBoardCount": ref_library["builtinBoardCount"],
            "guidance": ref_library["guidance"],
        },
        "contactSheet": str(sheet_path),
        "profileJson": str(profile_path),
        "summary": [
            {
                "shot": s["shotIndex"],
                "t": s["timestampSec"],
                "mood": s["lightingMood"],
                "temp": s["colorTemperature"],
                "sat": s["saturationLevel"],
                "spatial": s["spatialCue"],
                "calmZones": s["calmNegativeZones"],
                "palette": s["nativePalette"],
                "l1Ink": s["recommendedL1Ink"],
                "topMatch": s["recommendedStyles"][0]["styleId"] if s["recommendedStyles"] else "",
            }
            for s in shots
        ],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
