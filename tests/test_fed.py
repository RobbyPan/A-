# -*- coding: utf-8 -*-
"""美联储模块：日历、FedWatch 近似、目标利率网格。"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fed import (  # noqa: E402
    _action_from_dist,
    _bucket_probs_from_implied,
    _parse_fedwatch_text,
    _parse_month_label,
    compute_fedwatch,
    fomc_calendar,
    infer_current_target,
)


class CalendarTests(unittest.TestCase):
    def test_next_meeting_after_known_day(self):
        cal = fomc_calendar(today=date(2026, 12, 7))
        self.assertEqual(cal["next_meeting"], "2026-12-09")
        next_rows = [m for m in cal["meetings"] if m["status"] == "next"]
        self.assertEqual(len(next_rows), 1)
        self.assertTrue(next_rows[0]["sep"])

    def test_past_marked(self):
        cal = fomc_calendar(today=date(2026, 12, 10))
        self.assertNotEqual(cal["next_meeting"], "2026-12-09")


class MonthParseTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(_parse_month_label("DEC 26"), date(2026, 12, 1))
        self.assertEqual(_parse_month_label("JAN 2027"), date(2027, 1, 1))
        self.assertIsNone(_parse_month_label("TOTAL"))


class ProbTests(unittest.TestCase):
    def test_hold_when_implied_equals_current(self):
        dist = _bucket_probs_from_implied(4.00, 4.00)
        action = _action_from_dist(4.00, dist)
        hold = next(a for a in action["actions"] if a["key"] == "hold")
        self.assertGreater(hold["probability"], 90)

    def test_cut_bias(self):
        dist = _bucket_probs_from_implied(4.00, 3.80)
        action = _action_from_dist(4.00, dist)
        cut = next(a for a in action["actions"] if a["key"] == "cut25")
        self.assertGreater(cut["probability"], 50)

    def test_compute_with_fake_contracts(self):
        contracts = [
            {"month": "DEC 26", "month_date": "2026-12-01", "settle": 96.15, "implied_rate": 3.85},
            {"month": "JAN 27", "month_date": "2027-01-01", "settle": 96.20, "implied_rate": 3.80},
        ]
        fw = compute_fedwatch(contracts, current_upper=4.00, meetings=[date(2026, 12, 9)])
        self.assertEqual(len(fw["meetings"]), 1)
        self.assertTrue(fw["meetings"][0]["actions"])


class TargetTests(unittest.TestCase):
    def test_grid(self):
        t = infer_current_target([{"key": "fed_rate", "actual": 4.1}])
        self.assertEqual(t["upper"], 4.25)
        self.assertEqual(t["lower"], 4.00)

    def test_fallback(self):
        t = infer_current_target([])
        self.assertEqual(t["source"], "fallback")


class Jin10ParseTests(unittest.TestCase):
    def test_parse_hike_flash(self):
        text = (
            "据CME“美联储观察”：美联储12月加息25个基点的概率为96.6%，"
            "加息50个基点的概率为3.4%。美联储到明年1月累计加息25个基点的概32.3%，"
            "累计加息50个基点的概率为65.5%，累计加息75个基点的概率为2.3%。"
        )
        fw = _parse_fedwatch_text(text, current_upper=4.00, meetings=[date(2026, 12, 9), date(2027, 1, 28)])
        self.assertIsNotNone(fw)
        row = fw["meetings"][0]
        acts = {a["key"]: a["probability"] for a in row["actions"]}
        self.assertGreater(acts["hike25"], 90)
        self.assertEqual(row["scenario"], "加息 25bp")


if __name__ == "__main__":
    unittest.main()
