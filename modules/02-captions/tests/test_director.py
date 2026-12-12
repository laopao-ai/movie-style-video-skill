"""Run with python3 -B -m unittest discover -s modules/02-captions/tests."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from director import compile_plan
from chinese_subtitle_prep import parse_srt_vtt, split_semantic_chunks


class Decisions(unittest.TestCase):
    def setUp(self):
        self.meta = dict(durationSec=6, hasAudio=False)
        self.shot = dict(start=0, end=6, evidence="界面完整展示操作", reason="让观众看光标", action="hold")
        self.plan = dict(theme="操作演示", visualDirection="延续界面", audioReview="none",
                         dialogue=[], decisions=[self.shot])

    def test_blank_can_win(self):
        self.assertEqual(compile_plan(self.plan, self.meta), [])

    def test_hold_keeps_dialogue(self):
        self.meta["hasAudio"] = True
        self.plan.update(audioReview="verified",audioNote="核对原话",
                         dialogue=[dict(start=1,end=3,text="先别松手")])
        self.assertEqual(compile_plan(self.plan, self.meta)[0]["tier"], "L1")
        self.plan["audioReview"] = "pending"
        with self.assertRaises(ValueError):
            compile_plan(self.plan, self.meta)

    def test_unverified_title(self):
        self.shot.update(action="L2", kind="fact", text="第 2 步", source="原片步骤标记",
                         alternative="留白缺少步骤", anchor="侧栏", motion="与点击同步",
                         style="紧凑黑体", x=25,y=30,size=5,font="sans-serif",ink="#222")
        with self.assertRaises(ValueError):
            compile_plan(self.plan,self.meta)
        self.shot.update(verified=True)
        self.assertEqual(compile_plan(self.plan,self.meta)[0]["tier"],"L2")

    def test_uncovered_range(self):
        self.shot["end"] = 4
        with self.assertRaises(ValueError):
            compile_plan(self.plan,self.meta)

    def test_long_line(self):
        text = "没有标点的超长口播片段"*8
        parts = split_semantic_chunks(text)
        self.assertEqual("".join(parts),text)
        self.assertLessEqual(max(map(len,parts)),18)

    def test_timestamp_and_number(self):
        cue = parse_srt_vtt("1\n00:00:02,000 --> 00:00:02,200\n不是1,500元。",18)[0]
        self.assertEqual((cue["end"],cue["text"]), (2.2,"不是1,500元"))


if __name__ == "__main__":
    unittest.main()
