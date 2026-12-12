"""Single source of truth: the two editable reference tables shipped with the module."""
from pathlib import Path
import re

REFS = Path(__file__).resolve().parents[1] / "references"


def rows(name):
    for line in (REFS / (name + ".md")).read_text(encoding="utf8").splitlines():
        if line.startswith("| ") and not line.startswith(("| 类别 ", "| 题材 ", "| ---")):
            yield [v.strip() for v in line.strip("|").split("|")]


FUNCTIONS = {name: dict(group=group, layout=layout, check=check, guide=guide)
             for group,name,layout,check,guide in rows("caption-functions")}
GENRES = {key: dict(label=name, priorities=order.split("、"), visual=visual, caution=caution)
          for name,key,order,visual,caution in rows("genre-routing")}
LEGACY = ("arthouse", "mystery", "trendy", "lifestyle")
LAYOUTS = ("底行","角标","侧标","居中","竖排","双语","对照","引文","署名","定制")
EFFECTS = ("静置","淡显","遮罩","错落","定制")
LEVELS = ("轻","中","强","主视觉")

# Patterns only flag candidate cues. A match is neither a fact nor a publishable caption.
TRIGGERS = {
    "操作步骤": r"第[一二三四五六七八九十\d]+步|点击|拖[动入]|按住|勾选|双击",
    "注意事项": r"注意|千万别|不要|切记|小心|记得先",
    "画面指示": r"左上角|右下角|这里的|这个按钮|看这里",
    "关键词": r"关键词|重点是|核心是|关键在|关键是",
    "知识解释": r"是指|所谓|也叫|意思是|什么叫",
    "对比": r"对比|相比|而另一个|反观|高于|低于",
    "数据": r"\d[\d,.]*\s*(?:%|％|倍|亿元|万[人元]|美元|毫秒|GB|TB|帧)",
    "资料来源": r"据.{1,12}(?:记载|统计|报道)|来源于|出自|财报显示",
    "时间": r"(?:19|20)\d{2}年|[0-2]?\d[:：][0-5]\d",
    "时间跳跃": r"[一二三四五六七八九十\d]+个?(?:天|周|月|年|小时)[前后]|次日|第二天",
    "行程及进度": r"第[一二三四五六七八九十\d]+天|第\d+公里|已走|下一站|抵达",
    "人物身份": r"我是|这位是|采访的是",
    "地点": r"(?:这里是|来到|到达|抵达|位于)(?=\s*[一-龥A-Za-z]{2,})",
    "章节": r"第[一二三四五六七八九十\d]+[章节篇]|第.{1,3}部分",
    "转场": r"接下来|说完|换个话题|再来看|回到刚才",
    "悬念及反转": r"没想到|出乎意料|反转|结果却",
    "核心观点": r"我认为|我的观点|结论是|这意味着",
    "结尾及后记": r"拍摄结束后|故事的最后|最后总结",
}


def infer_genre(cues):
    """A weak language hint only. Visual palette is not evidence of genre."""
    text = " ".join(c["text"] for c in cues)
    for key, pattern in (
        ("tutorial", r"点击|拖入|按住|勾选|双击|快捷键"),
        ("history", r"公元前|史料|朝代|遗址"),
        ("business", r"财报|营收|市盈率|同比增长"),
        ("travel", r"行程|旅行|徒步|下一站"),
        ("food", r"食材|下锅|出锅|烹饪"),
        ("vlog", r"我的一天|日常记录|今天带大家|日常vlog"),
        ("tech", r"显卡|大模型|处理器|芯片")):
        if re.search(pattern, text, re.I):
            return key
    return "other"


def suggest(genre, windows, cues):
    profile = GENRES[genre]
    hints = []
    first = 0
    for section in windows:
        a, b = section["start"], section["end"]
        local = section.get("genre",genre)
        priorities = GENRES[local]["priorities"]
        while first < len(cues) and cues[first]["end"] <= a:
            first += 1
        words = []
        for j in range(first,len(cues)):
            if cues[j]["start"] >= b:
                break
            words.append(cues[j])
        matches = []
        for line in words:
            for name, pattern in TRIGGERS.items():
                hit = re.search(pattern, line["text"], re.I)
                if hit:
                    matches.append(dict(function=name, signal=hit.group(), check=FUNCTIONS[name]["check"],
                                        cueStart=line["start"], cueEnd=line["end"]))
        matches.sort(key=lambda m: priorities.index(m["function"]) if m["function"] in priorities else 99)
        hints.append(dict(start=a, end=b, genre=local, priorities=priorities, candidates=matches,
                          holdReason="与已听清的对白重复时留白" if words else "没有台词线索，先看画面是否足够"))
    return dict(genreHint=genre, **profile, windows=hints)


def design(cue, speech, label):
    def check(ok, msg):
        if not ok:
            raise ValueError(f"{label} {msg}")
    role = cue.get("function")
    check(role in FUNCTIONS, "请从 40 种功能中选择 function")
    spec = FUNCTIONS[role]
    check((spec["group"] == "语言传达") == speech, "字幕功能与轨道不符")
    layout = cue.get("layout", spec["layout"])
    effect = cue.get("effect","淡显")
    level = cue.get("emphasis")
    check(level in LEVELS and layout in LAYOUTS and effect in EFFECTS, "强调等级、版式或动效无效")
    if spec["check"] in ("原话","自述","事实"):
        check(cue.get("verified") is True and cue.get("kind") in ("fact","quote"),"必须核对事实或原文，不得自拟")
        if spec["check"] == "原话":
            check(cue["kind"] == "quote", "引文须逐字核对")
    if role == "多语言翻译":
        check(isinstance(cue.get("original"),str) and cue["original"].strip(), "翻译缺少原文")
    if layout == "双语":
        check(isinstance(cue.get("original"),str) and cue["original"].strip(), "双语排版缺少原文")
    if layout == "对照":
        check(len(cue["text"].splitlines()) == 2 and all(c.strip() for c in cue["text"].splitlines()),
              "对照排版需用换行分隔两项")
    if "highlight" in cue:
        check(layout not in ("竖排","对照"), "逐字竖排、双栏对照的高亮需要单独定制")
        word = cue["highlight"]
        check(isinstance(word, str) and word.strip() and word in cue["text"], "行内高亮必须来自原文")
    if "weight" in cue:
        check(type(cue["weight"]) is int and 100 <= cue["weight"] <= 900, "字重无效")
    result = dict(function=role, group=spec["group"], emphasis=level, layout=layout, effect=effect)
    for k in ("original","highlight","accent"):
        if k in cue:
            result[k] = cue[k]
    return result
