"""Exercise v0.9 decisions, including genre changes, proof and approval semantics."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from caption_policy import FUNCTIONS, GENRES, LAYOUTS, LEVELS, infer_genre, suggest
from director import compile_plan, audit, build, dump


class Policy(unittest.TestCase):
    def setUp(self):
        self.meta=dict(width=1280,height=720,durationSec=5,hasAudio=False)
        self.blank=dict(start=0,end=5,evidence="画面已交代操作",reason="保护手部动作",action="hold")
        self.plan=dict(version="0.9.0", genre="tutorial", genreReason="演示操作",theme="编辑",
                       visualDirection="克制",audioReview="none",dialogue=[],decisions=[self.blank])
        self.caption=dict(self.blank,action="L2",function="关键词",emphasis="中",text="副本",
                          kind="creative",source="镜头中有两份文档",anchor="右侧",style="偏暖",motion="静置",
                          alternative="只用原画",x=70,y=50,size=4,ink="#ffffff",font="sans-serif")

    def test_registry_and_routes(self):
        self.assertEqual(len(FUNCTIONS),40)
        self.assertEqual(len(set(spec["group"] for spec in FUNCTIONS.values())),8)
        self.assertEqual(len(set(GENRES)-{"other"}),12)
        for profile in GENRES.values():
            self.assertTrue(set(profile["priorities"]) <= FUNCTIONS.keys())
        self.assertTrue(all(spec["layout"] in LAYOUTS for spec in FUNCTIONS.values()))

    def test_all_functions_compile(self):
        for name,spec in FUNCTIONS.items():
            with self.subTest(name=name):
                if spec["group"]=="语言传达":
                    cue=dict(start=0,end=2,text="这边",original="Here",function=name,emphasis="轻")
                    plan=dict(self.plan,dialogue=[cue],audioReview="verified",audioNote="原句核对")
                else:
                    text="开\n关" if name=="对比" else "文字"
                    plan=dict(self.plan,decisions=[dict(self.caption,function=name,kind="quote",
                                                       verified=True,text=text)])
                self.assertEqual(compile_plan(plan,self.meta)[0]["function"],name)

    def test_same_role_all_emphases(self):
        for level in LEVELS:
            self.plan.update(decisions=[dict(self.caption,emphasis=level)])
            self.assertEqual(compile_plan(self.plan,self.meta)[0]["emphasis"],level)

    def test_no_speech_is_not_a_title(self):
        self.assertEqual(infer_genre([]),"other")
        self.assertEqual(suggest("cinematic",[self.blank],[])["windows"][0]["candidates"],[])
        self.assertEqual(compile_plan(self.plan,self.meta),[])

    def test_time_and_context(self):
        cues=[dict(start=0,end=2,text="点击这里的按钮"),dict(start=3,end=4,text="下一站抵达")]
        self.assertEqual(infer_genre(cues),"tutorial")
        w=suggest("tutorial",[dict(self.blank,end=2),dict(self.blank,start=2,genre="travel")],cues)["windows"]
        self.assertEqual(w[0]["candidates"][0]["function"],"操作步骤")
        self.assertEqual(w[1]["candidates"][0]["function"],"行程及进度")
        self.assertEqual(w[1]["candidates"][0]["cueStart"],3)

    def test_factual_and_personal_guard(self):
        for role in ("地点","历史背景","内心独白","文学引文","资料来源","演职员及鸣谢","日记式"):
            with self.subTest(name=role), self.assertRaises(ValueError):
                compile_plan(dict(self.plan,decisions=[dict(self.caption,function=role)]),self.meta)

    def test_translation_needs_original(self):
        cue=dict(start=0,end=3,text="你好",function="多语言翻译",emphasis="轻")
        plan=dict(self.plan,dialogue=[cue],audioReview="verified",audioNote="测试")
        with self.assertRaises(ValueError):
            compile_plan(plan,self.meta)
        cue.update(original="Hello")
        self.assertEqual(compile_plan(plan,self.meta)[0]["layout"],"双语")

    def test_invalid_role_track_and_highlight(self):
        for change in (dict(function="口播"),dict(function="未知"),dict(effect="随机"),
                       dict(layout="不存在"),dict(highlight="没有这个词")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_plan(dict(self.plan,decisions=[dict(self.caption,**change)]),self.meta)

    def test_parallel_keyword_warning_and_emphasis(self):
        from contextlib import redirect_stderr
        from io import StringIO
        line = dict(start=0,end=3,text="先做副本",function="旁白",emphasis="强")
        plan = dict(self.plan,decisions=[self.caption],dialogue=[line],audioReview="verified",audioNote="核对原句")
        log = StringIO()
        with redirect_stderr(log):
            events = compile_plan(plan,self.meta)
        self.assertEqual(len(events),2)
        self.assertIn("双轨文字重复",log.getvalue())
        self.assertEqual(events[0]["weight"],700)

    def test_audit_requires_real_review(self):
        from PIL import Image
        with TemporaryDirectory() as temp:
            root=Path(temp)
            project=root/"overlay"
            args=SimpleNamespace(work=root,project=project)
            dump(root/"director_plan.json",dict(self.plan,decisions=[dict(self.caption,action="L3")]))
            dump(root/"footage_profile.json",dict(meta=self.meta))
            build(args)
            with self.assertRaises(ValueError):
                audit(args)
            sheet=json.loads((project/"review.json").read_text())
            sheet.update(necessity="检查",fit="检查",aesthetics="检查",approved=True,comparisons=["test.png"])
            Image.new("RGB",(2,2)).save(project/"test.png")
            for scores,veto in (([2,2,2,2,0],False),([2,2,1,1,1],False),([2]*5,True)):
                sheet["titles"][0].update(scores=scores,veto=veto)
                dump(project/"review.json",sheet)
                with self.assertRaises(ValueError):
                    audit(args)
            sheet["titles"][0].update(scores=[2,2,2,1,1],veto=False)
            dump(project/"review.json",sheet)
            audit(args)


if __name__=="__main__":
    unittest.main()
