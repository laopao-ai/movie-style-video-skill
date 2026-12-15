"""Tests for user custom reference discovery, visual DNA extraction, and director integration."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import analyze_footage as af


class CustomReferenceSupport(unittest.TestCase):
    def _make_image(self, path: Path, color=(20, 40, 80), size=(320, 180)) -> Path:
        Image.new("RGB", size, color).save(path)
        return path

    def test_collect_custom_references_modes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            custom_dir = root / "custom-boards"
            custom_dir.mkdir()
            cli_dir = root / "cli-refs"
            cli_dir.mkdir()

            f_board = self._make_image(custom_dir / "我的复古片头.png", (180, 120, 40))
            f_cli = self._make_image(cli_dir / "临时赛博参考.jpg", (15, 25, 45))

            refs, builtins = af.collect_custom_references(
                [str(f_cli)], custom_boards_dir=custom_dir, ref_mode="prefer-custom"
            )
            self.assertEqual([r["source"] for r in refs], ["cli", "custom-boards"])
            self.assertEqual([Path(r["path"]) for r in refs], [f_cli.resolve(), f_board.resolve()])
            self.assertGreaterEqual(len(builtins), 16)
            self.assertEqual(len(refs[0]["nativePalette"]), 1)

            refs_only, _ = af.collect_custom_references(
                [str(cli_dir)], custom_boards_dir=custom_dir, ref_mode="custom-only"
            )
            self.assertEqual(len(refs_only), 2)

            refs_builtin, _ = af.collect_custom_references(
                [str(f_cli)], custom_boards_dir=custom_dir, ref_mode="builtin-only"
            )
            self.assertEqual(refs_builtin, [])

    def test_analyze_footage_cli_with_custom_refs_and_sheet(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_img = self._make_image(root / "footage.jpg", (30, 35, 45), (640, 360))
            ref_img = self._make_image(root / "my_style_ref.png", (210, 160, 60), (640, 360))
            out_dir = root / "out_prefer"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "analyze_footage.py"),
                    str(src_img),
                    "-o",
                    str(out_dir),
                    "--custom-refs",
                    str(ref_img),
                    "--ref-mode",
                    "custom-only",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
            )
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["referenceLibrary"]["mode"], "custom-only")
            self.assertEqual(payload["referenceLibrary"]["customCount"], 1)
            self.assertEqual(payload["referenceLibrary"]["customNames"], ["my_style_ref.png"])

            sheet = Path(payload["referenceLibrary"]["customSheet"])
            self.assertTrue(sheet.is_file())
            self.assertGreater(sheet.stat().st_size, 0)

            profile = json.loads((out_dir / "footage_profile.json").read_text(encoding="utf-8"))
            self.assertFalse(profile["referenceLibrary"]["builtinEnabled"])
            self.assertEqual(profile["filmWorldviewRecommendation"]["boards"], [str(ref_img.resolve())])

    def test_custom_only_without_any_refs_fails_clearly(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_img = self._make_image(root / "footage.jpg")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "analyze_footage.py"),
                    str(src_img),
                    "-o",
                    str(root / "out"),
                    "--ref-mode",
                    "custom-only",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("--ref-mode=custom-only", proc.stderr)

    def test_director_prepare_passes_custom_refs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "sample.mp4"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x161a24:s=320x180:d=2:r=24",
                    "-pix_fmt", "yuv420p", str(video),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            ref_img = self._make_image(root / "channel_signature.png", (190, 50, 45), (640, 360))
            work = root / "work"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "director.py"),
                    "prepare",
                    str(video),
                    "-o",
                    str(work),
                    "--no-asr",
                    "--custom-refs",
                    str(ref_img),
                    "--ref-mode",
                    "prefer-custom",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                check=True,
            )
            intake = json.loads(proc.stdout)
            self.assertEqual(intake["referenceMode"], "prefer-custom")
            self.assertEqual(intake["customRefCount"], 1)
            self.assertEqual(intake["customRefs"], [str(ref_img.resolve())])
            self.assertTrue(Path(intake["customRefSheet"]).is_file())

            plan = json.loads((work / "director_plan.json").read_text(encoding="utf-8"))
            self.assertEqual(plan["referenceMode"], "prefer-custom")
            self.assertEqual(plan["referenceSources"], [str(ref_img.resolve())])


if __name__ == "__main__":
    unittest.main()
