"""python -m unittest discover -s tests   (from demo/)"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from horse_demo import render
from horse_demo.locks import FileLock, shared_lock
from horse_demo.pipeline import Ctx, find_scenes, run_job
from horse_demo.product import ContractError, load

DEMO = Path(__file__).resolve().parents[1]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for name in ("demo-en", "demo-zh"):
            shutil.copytree(DEMO / "products" / name, self.tmp / name, ignore=shutil.ignore_patterns("data"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ctx(self, name="demo-en"):
        return Ctx(load(self.tmp / name), self.tmp / "shared")


class Contract(Base):
    def test_both_products_load(self):
        for name in ("demo-en", "demo-zh"):
            p = load(self.tmp / name)
            self.assertEqual(p.path, (self.tmp / name).resolve())

    def test_structured_key_in_overrides_rejected(self):
        f = self.tmp / "demo-en" / "product.toml"
        f.write_text(f.read_text(encoding="utf-8") + 'POST_SLOTS = "06:00"\n', encoding="utf-8")
        with self.assertRaises(ContractError):
            load(self.tmp / "demo-en")

    def test_core_version_checked(self):
        f = self.tmp / "demo-en" / "product.toml"
        f.write_text(f.read_text(encoding="utf-8").replace(">=1.0,<2.0", ">=2.0"), encoding="utf-8")
        with self.assertRaises(ContractError):
            load(self.tmp / "demo-en")

    def test_owner_settings_win(self):
        (self.tmp / "demo-en" / "data").mkdir()
        (self.tmp / "demo-en" / "data" / "settings.json").write_text('{"MIN_SCENES": 5}')
        self.assertEqual(load(self.tmp / "demo-en").get("MIN_SCENES"), 5)


class Lang(Base):
    def test_zh_tokens_are_characters(self):
        L = load(self.tmp / "demo-zh").lang
        self.assertEqual(L.norm("好久不见, OK!"), ["好", "久", "不", "见", "ok"])
        self.assertEqual(L.phrase_size("小菜一碟"), 4)

    def test_width_check_raises(self):
        spec = load(self.tmp / "demo-en").layout
        with self.assertRaises(render.TextTooWide):
            render.layout({"phrase_lines": ["x" * 40], "meaning": "m"}, spec)


class Pipeline(Base):
    def test_full_cycle_makes_and_posts_clips(self):
        for name in ("demo-en", "demo-zh"):
            cx = self.ctx(name)
            for job in ("library", "phrases", "produce", "publish"):
                self.assertEqual(run_job(cx, job), 0, job)
            self.assertGreater(cx.db.val("SELECT COUNT(*) FROM words"), 500)
            self.assertGreaterEqual(cx.db.val("SELECT COUNT(*) FROM clips WHERE status IN ('stock','posted')"), 1)
            self.assertEqual(cx.db.val("SELECT COUNT(*) FROM posts"), 1)
            self.assertEqual(cx.db.val("SELECT COUNT(*) FROM phrases WHERE status='producing'"), 0)

    def test_scene_search_matches_token_sequence(self):
        cx = self.ctx()
        run_job(cx, "library")
        hits = find_scenes(cx, "piece of cake")
        self.assertTrue(hits)
        self.assertEqual(len({h["video_id"] for h in hits}), len(hits))      # one scene per video

    def test_wrong_page_turns_posting_off(self):
        f = self.tmp / "demo-en" / "product.toml"
        f.write_text(f.read_text(encoding="utf-8").replace('token_page_id = "100000000000001"',
                                                            'token_page_id = "999"'), encoding="utf-8")
        cx = self.ctx()
        run_job(cx, "publish")
        self.assertFalse(cx.db.flag("posting_enabled"))
        self.assertEqual(cx.db.val("SELECT COUNT(*) FROM posts"), 0)

    def test_budget_stops_ai_without_failing(self):
        cx = self.ctx()
        cx.ai.daily_tokens = 10
        run_job(cx, "library")
        self.assertEqual(run_job(cx, "phrases"), 0)
        self.assertEqual(cx.db.val("SELECT COUNT(*) FROM phrases"), 0)
        self.assertEqual(cx.db.q1("SELECT state FROM dept_status WHERE dept='creative'")["state"], "waiting")

    def test_three_failures_stop_department(self):
        cx = self.ctx()
        (cx.p.path / "sources" / "corpus.txt").unlink()           # library job will crash
        for _ in range(3):
            self.assertEqual(run_job(cx, "library"), 1)
        self.assertTrue(cx.db.flag("stopped_library"))
        self.assertEqual(run_job(cx, "library"), 0)              # skipped while stopped


class Locks(Base):
    def test_file_lock_blocks_second_run(self):
        a, b = FileLock(self.tmp / "x.lock"), FileLock(self.tmp / "x.lock")
        self.assertTrue(a.acquire())
        self.assertFalse(b.acquire())
        a.release()
        self.assertTrue(b.acquire())

    def test_stale_lock_taken_over(self):
        f = self.tmp / "y.lock"
        f.write_text(json.dumps({"pid": 999999, "t": 0}))
        self.assertTrue(FileLock(f).acquire())

    def test_shared_lock_releases(self):
        with shared_lock(self.tmp / "gpu.lock"):
            self.assertTrue((self.tmp / "gpu.lock").exists())
        self.assertFalse((self.tmp / "gpu.lock").exists())


if __name__ == "__main__":
    unittest.main()
