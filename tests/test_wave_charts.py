# -*- coding: utf-8 -*-
"""波浪形态图模块：五张图能生成、对比表与结论自洽。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import wave_charts  # noqa: E402


class WaveChartsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.result = wave_charts.generate(out_root=Path(cls.tmp.name), quiet=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_five_images_written(self):
        self.assertEqual(len(self.result["files"]), 5)
        base = Path(self.tmp.name) / self.result["set_id"]
        for key, name in self.result["files"].items():
            path = base / name
            self.assertTrue(path.exists(), msg=key)
            self.assertGreater(path.stat().st_size, 50_000, msg=key)

    def test_rows_cover_five_indexes(self):
        rows = self.result["rows"]
        self.assertEqual([r["key"] for r in rows], ["sh", "hs300", "chinext", "star50", "csi1000"])
        for r in rows:
            self.assertLess(r["a_low"], r["high"], msg=r["key"])
            self.assertTrue(0.0 < r["retrace"] < 1.0, msg=r["key"])
            self.assertLessEqual(r["c_price"], r["a_low"] + 1e-6, msg=r["key"])
            self.assertIsNotNone(r["pe_pct"], msg=r["key"])

    def test_conclusions_four_items(self):
        items = self.result["conclusions"]
        self.assertEqual(len(items), 4)
        for it in items:
            self.assertTrue(it["title"])
            self.assertGreater(len(it["body"]), 20)

    def test_probabilities_sum_to_100(self):
        for key, cf in wave_charts.build_configs(wave_charts.as_of()).items():
            total = sum(float(cf["scen"][k]["prob"].rstrip("%")) for k in (1, 2, 3, 4))
            self.assertAlmostEqual(total, 100.0, places=1, msg=key)

    def test_set_id_is_data_date(self):
        self.assertEqual(self.result["set_id"], self.result["as_of"])
        self.assertEqual(len(self.result["set_id"]), 10)

    def test_alerts_quiet_when_structure_intact(self):
        alerts, level = wave_charts.structure_alerts(self.result["rows"])
        self.assertEqual(alerts, [])
        self.assertEqual(level, "ok")
        self.assertTrue(wave_charts.OK_ALERT_TEXT)

    def test_alert_above_high_is_danger(self):
        rows = [dict(self.result["rows"][0])]
        rows[0]["now"] = rows[0]["high"] * 1.02
        alerts, level = wave_charts.structure_alerts(rows)
        self.assertEqual(level, "danger")
        self.assertIn("上破浪⑤", alerts[0]["text"])

    def test_alert_below_a_low_is_danger(self):
        rows = [dict(self.result["rows"][1])]
        rows[0]["now"] = rows[0]["a_low"] * 0.98
        alerts, level = wave_charts.structure_alerts(rows)
        self.assertEqual(level, "danger")
        self.assertIn("跌破 A 浪底", alerts[0]["text"])

    def test_alert_near_boundary_is_warn(self):
        rows = [dict(self.result["rows"][0])]
        rows[0]["now"] = rows[0]["a_low"] * 1.01
        alerts, level = wave_charts.structure_alerts(rows)
        self.assertEqual(level, "warn")
        self.assertEqual(alerts[0]["kind"], "near_low")


if __name__ == "__main__":
    unittest.main()
