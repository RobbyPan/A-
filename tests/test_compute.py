# -*- coding: utf-8 -*-
"""stage_of / 分位 / 温度分区最小单测。"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compute import _rank_pct, stage_of, zone_of  # noqa: E402
from config import TEMP_HIGH, TEMP_LOW, TREND_DEADBAND  # noqa: E402


class RankPctTests(unittest.TestCase):
    def test_empty(self):
        self.assertTrue(math.isnan(_rank_pct([], 1)))

    def test_percentile(self):
        values = [1, 2, 3, 4, 5]
        self.assertAlmostEqual(_rank_pct(values, 3), 60.0)
        self.assertAlmostEqual(_rank_pct(values, 5), 100.0)
        self.assertAlmostEqual(_rank_pct(values, 1), 20.0)


class ZoneTests(unittest.TestCase):
    def test_zones(self):
        self.assertEqual(zone_of(TEMP_LOW - 0.1), "低估")
        self.assertEqual(zone_of((TEMP_LOW + TEMP_HIGH) / 2), "正常")
        self.assertEqual(zone_of(TEMP_HIGH), "高估")


class StageTests(unittest.TestCase):
    def test_missing_dev(self):
        self.assertEqual(stage_of(50, None), "数据不足")
        self.assertEqual(stage_of(50, float("nan")), "数据不足")

    def test_deadband(self):
        self.assertEqual(stage_of(20, 0.0), "震荡期")
        self.assertEqual(stage_of(50, TREND_DEADBAND * 0.5), "震荡期")
        self.assertEqual(stage_of(80, -TREND_DEADBAND * 0.5), "震荡期")

    def test_low_temp(self):
        self.assertEqual(stage_of(20, -2.0), "低估期")
        self.assertEqual(stage_of(20, 2.0), "复苏期")

    def test_mid_temp(self):
        self.assertEqual(stage_of(50, 2.0), "牛市期")
        self.assertEqual(stage_of(50, -2.0), "调整期")

    def test_high_temp(self):
        self.assertEqual(stage_of(80, 2.0), "高估期")
        self.assertEqual(stage_of(80, -2.0), "回撤期")

    def test_legacy_down_gone(self):
        self.assertNotEqual(stage_of(50, -2.0), "下跌期")
        self.assertNotEqual(stage_of(80, -2.0), "下跌期")


if __name__ == "__main__":
    unittest.main()
