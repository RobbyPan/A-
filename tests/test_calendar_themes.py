# -*- coding: utf-8 -*-
"""日历题材模块：月份窗口判定、生肖推算、个股池一致性。"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import calendar_themes as ct  # noqa: E402


class WindowStateTests(unittest.TestCase):
    def test_peak_month(self):
        st = ct._window_state([11, 12, 1], 12, 12)
        self.assertEqual(st["state"], "高潮月")

    def test_sprint_within_two_months_of_peak(self):
        st = ct._window_state([11, 12, 1], 12, 11)
        self.assertEqual(st["state"], "冲刺期")
        self.assertIn("1 个月后", st["label"])

    def test_in_window_far_from_peak(self):
        # 3 月对 7 月高潮：窗口内但离高潮 4 个月，属「窗口内」
        st = ct._window_state([3, 4, 5, 6, 7, 8], 7, 3)
        self.assertEqual(st["state"], "窗口内")
        # 3 月对 5 月高潮只有 2 个月，应升级为「冲刺期」
        st2 = ct._window_state([3, 4, 5, 6, 7, 8], 5, 3)
        self.assertEqual(st2["state"], "冲刺期")

    def test_approaching(self):
        st = ct._window_state([3, 4], 3, 2)
        self.assertEqual(st["state"], "即将进入")

    def test_passed(self):
        st = ct._window_state([6, 7, 8], 7, 12)
        self.assertEqual(st["state"], "已过窗口")

    def test_wraps_across_year(self):
        """12 月看待 1 月窗口，应为冲刺期而非「已过」。"""
        st = ct._window_state([12, 1, 2], 2, 12)
        self.assertEqual(st["state"], "冲刺期")


class ZodiacTests(unittest.TestCase):
    def test_known_years(self):
        self.assertEqual(ct.zodiac_for_year(2020), "鼠")
        self.assertEqual(ct.zodiac_for_year(2023), "兔")
        self.assertEqual(ct.zodiac_for_year(2024), "龙")
        self.assertEqual(ct.zodiac_for_year(2025), "蛇")
        self.assertEqual(ct.zodiac_for_year(2026), "马")
        self.assertEqual(ct.zodiac_for_year(2027), "羊")

    def test_cycle_length(self):
        self.assertEqual(ct.zodiac_for_year(2026), ct.zodiac_for_year(2038))

    def test_every_animal_has_entry(self):
        for animal in ct.ZODIAC_ANIMALS:
            self.assertIn(animal, ct.ZODIAC_SOULS, msg=animal)

    def test_goat_pool_has_clear_leader(self):
        """羊年辨识度最高的应是「三羊马」（三羊开泰）。"""
        self.assertIn("001317", ct.ZODIAC_SOULS["羊"]["codes"])


class SpringFestivalTests(unittest.TestCase):
    def test_days_positive_before(self):
        days, sf = ct._days_to_spring_festival(date(2026, 12, 14))
        self.assertIsNotNone(days)
        self.assertGreater(days, 0)
        self.assertEqual(sf, "2027-02-06")

    def test_days_negative_after(self):
        days, _ = ct._days_to_spring_festival(date(2026, 6, 1))
        self.assertGreater(days, 0, msg="6 月时应指向次年 2 月，天数为正")


class ThemePoolTests(unittest.TestCase):
    def test_no_duplicate_theme_keys(self):
        keys = [t["key"] for t in ct.THEMES]
        self.assertEqual(len(keys), len(set(keys)))

    def test_months_in_range(self):
        for t in ct.THEMES:
            for m in t["months"]:
                self.assertTrue(1 <= m <= 12, msg=f"{t['key']} 月份越界: {m}")

    def test_peak_inside_window(self):
        for t in ct.THEMES:
            self.assertIn(t["peak"], t["months"], msg=f"{t['key']} peak 不在窗口内")

    def test_confidence_valid(self):
        for t in ct.THEMES:
            self.assertIn(t["confidence"], ("高", "中", "低"), msg=t["key"])

    def test_codes_are_six_digits(self):
        for t in ct.THEMES:
            for s in t.get("stocks") or []:
                code = str(s["code"])
                self.assertEqual(len(code), 6, msg=f"{t['key']}:{code}")
                self.assertTrue(code.isdigit(), msg=f"{t['key']}:{code}")

    def test_stocks_marked_observe_only(self):
        """ST 类题材必须带 observe_only，避免被当成推荐。"""
        for t in ct.THEMES:
            if "ST" in t["theme"]:
                self.assertTrue(t.get("observe_only"), msg=t["key"])

    def test_documented_pitfalls_present(self):
        """会话里纠正过的两个常识要留在模块里。"""
        auto = next(t for t in ct.THEMES if t["key"] == "auto")
        self.assertNotIn(6, auto["months"], msg="汽车不应包含 6 月（车市淡季）")
        self.assertNotIn(7, auto["months"], msg="汽车不应包含 7 月（车市淡季）")
        self.assertIn(7, next(t for t in ct.THEMES if t["key"] == "water")["months"])

    def test_every_theme_has_stocks_unless_zodiac(self):
        for t in ct.THEMES:
            if t["key"] == "zodiac":
                continue
            self.assertTrue(t.get("stocks"), msg=f"{t['key']} 没有个股")


class RankingTests(unittest.TestCase):
    def test_peak_ranks_before_passed(self):
        peak = {"key": "a", "confidence": "低", "window": {"state": "高潮月"}}
        passed = {"key": "b", "confidence": "高", "window": {"state": "已过窗口"}}
        self.assertLess(ct._rank_key(peak), ct._rank_key(passed))

    def test_observe_only_sinks_same_state(self):
        normal = {"key": "a", "confidence": "中", "window": {"state": "高潮月"}}
        observe = {"key": "b", "confidence": "中", "window": {"state": "高潮月"}, "observe_only": True}
        self.assertLess(ct._rank_key(normal), ct._rank_key(observe))


class MonthSwitchTests(unittest.TestCase):
    """月份切换：题材/个股不变，窗口状态按所选月重算。"""

    def _payload(self):
        themes = [
            {"key": "a", "theme": "A", "months": [12, 1], "peak": 12, "confidence": "高",
             "stocks": [], "data_grade": "B", "window": {}},
            {"key": "b", "theme": "B", "months": [6, 7], "peak": 7, "confidence": "中",
             "stocks": [], "data_grade": "D", "window": {}},
        ]
        return {
            "month": 12, "month_label": "12 月", "today": "2026-12-14",
            "next_zodiac": "羊", "days_to_spring_festival": 54,
            "themes": themes, "banner": {}, "source_note": "", "disclaimer": "",
        }

    def test_december_peak(self):
        v = ct.view_for_month(self._payload(), 12)
        a = next(t for t in v["themes"] if t["key"] == "a")
        self.assertEqual(a["window"]["state"], "高潮月")
        self.assertTrue(v["is_current_month"])

    def test_june_flips_states(self):
        v = ct.view_for_month(self._payload(), 6)
        a = next(t for t in v["themes"] if t["key"] == "a")
        b = next(t for t in v["themes"] if t["key"] == "b")
        self.assertEqual(a["window"]["state"], "已过窗口")
        self.assertIn(b["window"]["state"], ("窗口内", "冲刺期", "高潮月"))
        self.assertEqual(v["month"], 6)
        self.assertEqual(v["month_label"], "6 月")
        self.assertFalse(v["is_current_month"])

    def test_preview_banner_marked(self):
        v = ct.view_for_month(self._payload(), 6)
        self.assertIn("预览", v["banner"]["sub"])

    def test_month_clamped(self):
        v = ct.view_for_month(self._payload(), 99)
        self.assertEqual(v["month"], 12)
        v2 = ct.view_for_month(self._payload(), 0)
        self.assertEqual(v2["month"], 1)

    def test_does_not_mutate_source(self):
        p = self._payload()
        before = p["themes"][0]["window"]
        ct.view_for_month(p, 6)
        self.assertEqual(p["themes"][0]["window"], before, msg="预览不应改动缓存对象")


if __name__ == "__main__":
    unittest.main()