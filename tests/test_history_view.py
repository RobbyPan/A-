# -*- coding: utf-8 -*-
"""历史页：时间范围筛选、图表/表格数据源分离、精度分层。"""

from __future__ import annotations

import re
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import history_view as H  # noqa: E402


class RangePresetTests(unittest.TestCase):
    def test_presets_cover_expected_keys(self):
        for key in ("1y", "3y", "5y", "10y", "all"):
            self.assertIn(key, H.RANGE_PRESETS)
            self.assertIn(key, H.RANGE_LABELS)

    def test_default_is_one_year(self):
        """默认必须是近 1 年，否则表格会有几千行。"""
        self.assertEqual(H.DEFAULT_RANGE, "1y")
        self.assertEqual(H.RANGE_PRESETS["1y"], 1)

    def test_all_means_unbounded(self):
        self.assertIsNone(H.RANGE_PRESETS["all"])


class ResolveRangeTests(unittest.TestCase):
    """_resolve_range 的返回值顺序与优先级。"""

    def _call(self, start=None, end=None, rng=None):
        return H._resolve_range("000300.SH", start, end, rng)

    def test_returns_six_values(self):
        got = self._call()
        self.assertEqual(len(got), 6)

    def test_default_range_is_one_year(self):
        start_day, end_day, _min, _max, _av, used = self._call()
        self.assertEqual(used, "1y")
        # 约 365 天（允许闰年偏差）
        self.assertLessEqual(abs((end_day - start_day).days - 365), 2)

    def test_explicit_range_5y(self):
        start_day, end_day, _min, _max, _av, used = self._call(rng="5y")
        self.assertEqual(used, "5y")
        self.assertLessEqual(abs((end_day - start_day).days - int(365.25 * 5)), 3)

    def test_range_all_returns_full_window(self):
        start_day, end_day, min_day, _max, _av, used = self._call(rng="all")
        self.assertEqual(used, "all")
        self.assertEqual(start_day, min_day)

    def test_custom_dates_override_range(self):
        start_day, end_day, _min, _max, _av, used = self._call(
            "2024-01-01", "2024-06-30", "all"
        )
        self.assertEqual(used, "")
        self.assertEqual(start_day.isoformat(), "2024-01-01")
        self.assertEqual(end_day.isoformat(), "2024-06-30")

    def test_unknown_range_falls_back_to_default(self):
        _s, _e, _mn, _mx, _av, used = self._call(rng="bogus")
        self.assertEqual(used, "1y")

    def test_reversed_dates_are_swapped(self):
        start_day, end_day, _mn, _mx, _av, _u = self._call("2024-12-31", "2024-01-01")
        self.assertLess(start_day, end_day)

    def test_result_within_available_window(self):
        start_day, end_day, min_day, max_day, _av, _u = self._call(rng="all")
        self.assertGreaterEqual(start_day, min_day)
        self.assertLessEqual(end_day, max_day)


class ChartPayloadTests(unittest.TestCase):
    """图表数据：完整历史 + 1 位小数精度。"""

    def _rows(self):
        return [
            {"date": "2024-01-02", "temp": 47.734, "pe_pct": 55.678, "pb_pct": 31.111,
             "stage": "调整期"},
            {"date": "2024-01-03", "temp": None, "pe_pct": 56.001, "pb_pct": 31.5,
             "stage": "震荡期"},
        ]

    def test_precision_is_one_decimal(self):
        p = H._chart_payload(self._rows())
        self.assertEqual(p["temps"][0], 47.7)
        self.assertEqual(p["pe_pct"][0], 55.7)
        self.assertEqual(p["pb_pct"][0], 31.1)

    def test_none_preserved(self):
        p = H._chart_payload(self._rows())
        self.assertIsNone(p["temps"][1])

    def test_has_all_series(self):
        p = H._chart_payload(self._rows())
        for k in ("dates", "temps", "pe_pct", "pb_pct", "stages", "temp_low", "temp_high"):
            self.assertIn(k, p)

    def test_dates_align_with_series(self):
        p = H._chart_payload(self._rows())
        n = len(p["dates"])
        for k in ("temps", "pe_pct", "pb_pct", "stages"):
            self.assertEqual(len(p[k]), n, msg=k)


class StageClassTests(unittest.TestCase):
    """阶段 -> 短 class 映射（供表格圆点用，避免内联 style）。"""

    def test_all_stages_mapped(self):
        from config import STAGE_COLORS
        for stage in STAGE_COLORS:
            self.assertIn(stage, H._STAGE_CLASS, msg=stage)

    def test_classes_are_short(self):
        for cls in H._STAGE_CLASS.values():
            self.assertRegex(cls, r"^s[0-7]$")

    def test_classes_unique(self):
        vals = list(H._STAGE_CLASS.values())
        self.assertEqual(len(vals), len(set(vals)))

    def test_dot_css_matches_stage_colors(self):
        from config import STAGE_COLORS
        for stage, cls in H._STAGE_CLASS.items():
            self.assertIn(f".dot.{cls}{{background:{STAGE_COLORS[stage]}}}", H._DOT_CSS,
                          msg=stage)

    def test_dot_css_injected_into_history_css(self):
        """_DOT_CSS 必须真的拼进 HISTORY_CSS（曾因普通字符串未求值而失效）。"""
        self.assertIn(".dot.s0{background:", H.HISTORY_CSS)


class KpiGridTests(unittest.TestCase):
    """KPI 卡片数必须与共享 .kpi-grid 的列数匹配，否则右侧留白。"""

    def test_history_has_five_stat_cards(self):
        """共享 .kpi-grid 是固定 5 列，历史页必须给满 5 个卡片。"""
        src = (ROOT / "history_view.py").read_text(encoding="utf-8")
        # 只数 <section class="kpi-grid history-kpi"> 到 </section> 之间的卡片
        m = re.search(r'<section class="kpi-grid history-kpi">([\s\S]*?)</section>', src)
        self.assertIsNotNone(m, msg="未找到历史页 KPI section")
        self.assertEqual(m.group(1).count('class="stat"'), 5)

    def test_grid_uses_auto_fit_fallback(self):
        """即使以后增删卡片，auto-fit 也应避免留白。"""
        src = (ROOT / "history_view.py").read_text(encoding="utf-8")
        self.assertIn(".kpi-grid.history-kpi{grid-template-columns:repeat(auto-fit", src)

    def test_shared_grid_is_five_columns(self):
        import render
        self.assertIn("repeat(5,minmax(0,1fr))", render.get_main_css(),
                      msg="共享 kpi-grid 若改为其它列数，本测试需同步更新")

    def test_last_card_label_switchable(self):
        """第5卡标签需按「是否全库最新」动态切换，避免历史区间被误读。"""
        src = (ROOT / "history_view.py").read_text(encoding="utf-8")
        self.assertIn('last_label = "最新" if last_is_latest else "区间末"', src)


if __name__ == "__main__":
    unittest.main()