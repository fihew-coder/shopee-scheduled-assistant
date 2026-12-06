import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from unittest.mock import patch

import app


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def valid(self):
        return {"timezone":"Asia/Taipei","jobs":[
            {"name":"demo","url":"https://shopee.tw/product-i.1.2",
             "run_at":"2026-12-12T17:00:00+08:00","enabled":True,
             "variant_keywords":["256GB","黑色"],"max_price_twd":1000}
        ]}

    def test_valid_config(self):
        self.write(self.valid())
        tz, jobs, _ = app.load_config(self.path)
        self.assertEqual(str(tz), "Asia/Taipei")
        self.assertEqual(jobs[0].variant_keywords, ("256GB","黑色"))
        self.assertEqual(jobs[0].max_price_twd, 1000)

    def test_reject_non_shopee_url(self):
        data = self.valid()
        data["jobs"][0]["url"] = "https://example.com/"
        self.write(data)
        with self.assertRaises(ValueError):
            app.load_config(self.path)

    def test_reject_nonpositive_price(self):
        data = self.valid()
        data["jobs"][0]["max_price_twd"] = 0
        self.write(data)
        with self.assertRaises(ValueError):
            app.load_config(self.path)

    def test_reject_duplicate_names(self):
        data = self.valid()
        data["jobs"].append(dict(data["jobs"][0]))
        self.write(data)
        with self.assertRaises(ValueError):
            app.load_config(self.path)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.tz = ZoneInfo("Asia/Taipei")
        self.job = app.Job("demo","https://shopee.tw/product-i.1.2",
            datetime(2026,12,12,17,0,tzinfo=self.tz),True,(),1000)

    def test_due_within_grace(self):
        due, missed = app.due_jobs([self.job], datetime(2026,12,12,17,1,tzinfo=self.tz), {}, {})
        self.assertEqual(due, [self.job])
        self.assertEqual(missed, [])

    def test_missed_after_grace(self):
        due, missed = app.due_jobs([self.job], datetime(2026,12,12,17,3,tzinfo=self.tz), {}, {})
        self.assertEqual(due, [])
        self.assertEqual(missed, [self.job])

    def test_completed_is_not_repeated(self):
        due, missed = app.due_jobs([self.job], datetime(2026,12,12,17,0,tzinfo=self.tz),
                                    {self.job.key: {"opened_at":"x"}}, {})
        self.assertEqual(due, [])
        self.assertEqual(missed, [])

    def test_disabled_job_is_ignored(self):
        disabled = app.Job("off",self.job.url,self.job.run_at,False,(),None)
        due, missed = app.due_jobs([disabled], datetime(2026,12,12,17,0,tzinfo=self.tz), {}, {})
        self.assertEqual(due, [])
        self.assertEqual(missed, [])

    def test_state_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "state.json"
            state = {"completed": {self.job.key: {"opened_at":"x"}}, "missed": {}}
            app.write_state(state, p)
            self.assertEqual(app.read_state(p), state)

    @patch("app.shutil.which", return_value="/usr/bin/google-chrome")
    @patch("app.subprocess.Popen")
    def test_dry_run_never_launches_browser(self, popen, which):
        self.assertTrue(app.launch_chrome("/tmp/profile", self.job.url, dry_run=True))
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)