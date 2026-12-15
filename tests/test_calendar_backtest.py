# -*- coding: utf-8 -*-
"""历史窗口验证：月度收益聚合、窗口内外统计、评级。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import calendar_backtest as cb  # noqa: E402


def _df_from_monthly(monthly_pcts: list[tuple[str, float]]) -> pd.DataFrame:
    """按「每月涨跌%」造一段月末收盘序列（日期取该月最后一自然日）。"""
    rows = []
    level = 100.0
    for ym, pct in monthly_pcts:
        level *= 1 + pct / 100.0
        period = pd.Period(ym, freq="M")
        rows.append({"date": period.to_timestamp(how="end"), "close": level})
    return pd.DataFrame(rows)


class MonthlyReturnsTests(unittest.TestCase):
    def test_basic(self):
        # 第一个月末没有基期，所以 1 月收益落不到样本里；从 2023-12 起造基期
        df = _df_from_monthly(
            [("2023-11", 0.0), ("2023-12", 0.0)]
            + [("2024-01", 10.0), ("2024-02", -5.0), ("2024-03", 20.0)]
            + [(f"2024-{m:02d}", 0.0) for m in range(4, 13)]
            + [(f"2025-{m:02d}", 0.0) for m in (1, 2, 3)]
        )
        rets = cb.monthly_returns(df)
        self.assertTrue(len(rets) >= 12, msg=f"got {len(rets)}")
        # 按 (年,月) 取，避免 1 月跨年重复
        by_ym = {(p.year, p.month): v for p, v in rets.items()}
        self.assertAlmostEqual(by_ym[(2024, 1)], 10.0, places=2)
        self.assertAlmostEqual(by_ym[(2024, 2)], -5.0, places=2)
        self.assertAlmostEqual(by_ym[(2024, 3)], 20.0, places=2)

    def test_too_short_returns_empty(self):
        df = _df_from_monthly([("2024-01", 1.0), ("2024-02", 1.0)])
        self.assertEqual(len(cb.monthly_returns(df)), 0)


class StatsTests(unittest.TestCase):
    def test_stats(self):
        st = cb._stats([1.0, -1.0, 2.0, 3.0])
        self.assertEqual(st["n"], 4)
        self.assertAlmostEqual(st["avg"], 1.25, places=2)
        self.assertAlmostEqual(st["win_rate"], 75.0, places=1)

    def test_empty(self):
        st = cb._stats([])
        self.assertEqual(st["n"], 0)
        self.assertIsNone(st["avg"])


class GradeTests(unittest.TestCase):
    def _st(self, n=100, avg=2.0, wr=65.0):
        return {"n": n, "avg": avg, "win_rate": wr}

    def test_grade_a(self):
        g, _ = cb._grade(self._st(avg=5.0, wr=65.0), self._st(avg=0.0, wr=45.0), 5.0)
        self.assertEqual(g, "A")

    def test_small_sample_is_d(self):
        g, note = cb._grade(self._st(n=5, avg=9.0, wr=90.0), self._st(avg=0.0), 9.0)
        self.assertEqual(g, "D")
        self.assertIn("样本不足", note)

    def test_negative_window_is_d(self):
        """窗口内平均为负，即使「超额」为正也不给好档。"""
        g, note = cb._grade(self._st(avg=-1.0, wr=55.0), self._st(avg=-5.0), 4.0)
        self.assertEqual(g, "D")
        self.assertIn("负", note)

    def test_grade_b(self):
        g, _ = cb._grade(self._st(avg=2.0, wr=55.0), self._st(avg=0.0, wr=45.0), 2.0)
        self.assertEqual(g, "B")

    def test_grade_d_when_no_edge(self):
        g, _ = cb._grade(self._st(avg=1.0, wr=48.0), self._st(avg=1.2, wr=50.0), -0.2)
        self.assertEqual(g, "D")

    def test_missing_baseline(self):
        g, note = cb._grade(self._st(), {"n": 0, "avg": None, "win_rate": None}, None)
        self.assertEqual(g, "D")


class ThemeBacktestTests(unittest.TestCase):
    def test_splits_window_and_outside(self):
        # 1 月总是 +5%，其余为 0 → 1 月窗口应有明显超额
        seq = []
        for year in (2022, 2023, 2024, 2025):
            for m in range(1, 13):
                seq.append((f"{year}-{m:02d}", 5.0 if m == 1 else 0.0))
        df = _df_from_monthly(seq)
        theme = {"key": "t", "months": [1], "peak": 1,
                 "stocks": [{"code": "600000"}]}
        r = cb.theme_backtest(theme, {"600000": df})
        self.assertEqual(r["n_stocks"], 1)
        self.assertGreater(r["in_window"]["n"], 0)
        self.assertGreater(r["outside"]["n"], 0)
        self.assertGreater(r["in_window"]["avg"], r["outside"]["avg"])
        self.assertIsNotNone(r["edge"])

    def test_missing_kline_is_skipped(self):
        theme = {"key": "t", "months": [1], "peak": 1, "stocks": [{"code": "999999"}]}
        r = cb.theme_backtest(theme, {})
        self.assertEqual(r["n_stocks"], 0)
        self.assertEqual(r["in_window"]["n"], 0)

    def test_month_rows_cover_12(self):
        seq = []
        for year in (2023, 2024):
            for m in range(1, 13):
                seq.append((f"{year}-{m:02d}", 1.0))
        df = _df_from_monthly(seq)
        r = cb.theme_backtest({"key": "t", "months": [3], "peak": 3,
                               "stocks": [{"code": "600000"}]}, {"600000": df})
        self.assertEqual(len(r["months"]), 12)
        march = next(x for x in r["months"] if x["month"] == 3)
        self.assertTrue(march["in_window"])


class PeriodChangeTests(unittest.TestCase):
    def _df(self, closes: list[float]) -> pd.DataFrame:
        dates = pd.bdate_range("2024-01-01", periods=len(closes))
        return pd.DataFrame({"date": dates, "close": closes})

    def test_five_day_change(self):
        # 长度 6：closes[-1]=110, closes[-6]=100 → 5 日 +10%
        closes = [100.0, 101.0, 102.0, 103.0, 104.0, 110.0]
        out = cb.period_changes(self._df(closes))
        self.assertAlmostEqual(out[5], 10.0, places=2)

    def test_ten_day(self):
        # 长度 11：closes[-1]=120, closes[-11]=100 → 10 日 +20%
        closes = [100.0] + [105.0] * 9 + [120.0]
        out = cb.period_changes(self._df(closes))
        self.assertAlmostEqual(out[10], 20.0, places=2)

    def test_thirty_day(self):
        # 长度 31：closes[-1]=150, closes[-31]=100 → 30 日 +50%
        closes = [100.0] + [120.0] * 29 + [150.0]
        out = cb.period_changes(self._df(closes))
        self.assertAlmostEqual(out[30], 50.0, places=2)

    def test_insufficient_history_is_none(self):
        out = cb.period_changes(self._df([100.0, 101.0, 102.0]))
        self.assertIsNone(out[5])
        self.assertIsNone(out[10])
        self.assertIsNone(out[30])

    def test_attach_writes_fields(self):
        closes = [100.0] * 30 + [110.0]
        stocks = [{"code": "600000"}]
        cb.attach_period_changes(stocks, {"600000": self._df(closes)})
        self.assertIn("chg_5d", stocks[0])
        self.assertIn("chg_10d", stocks[0])
        self.assertIn("chg_30d", stocks[0])
        # 长度 31 → closes[-31]=100, last=110 → 30 日 +10%
        self.assertAlmostEqual(stocks[0]["chg_30d"], 10.0, places=2)

    def test_attach_missing_quote_is_none(self):
        stocks = [{"code": "999999"}]
        cb.attach_period_changes(stocks, {})
        self.assertIsNone(stocks[0]["chg_5d"])


class ElasticCaliberTests(unittest.TestCase):
    """弹性票口径：只统计 role=弹性 的股票，与全量口径并列。"""

    def _series(self, up_months: set[int], years=(2022, 2023, 2024, 2025)) -> pd.DataFrame:
        seq = []
        for y in years:
            for m in range(1, 13):
                seq.append((f"{y}-{m:02d}", 6.0 if m in up_months else 0.0))
        return _df_from_monthly(seq)

    def test_elastic_excludes_leaders(self):
        # 弹性票 1 月大涨，中军 1 月下跌 → 弹性口径应明显优于全量
        elastic_df = self._series({1})
        leader_df = _df_from_monthly(
            [(f"{y}-{m:02d}", -2.0 if m == 1 else 0.0)
             for y in (2022, 2023, 2024, 2025) for m in range(1, 13)]
        )
        theme = {
            "key": "t", "months": [1], "peak": 1,
            "stocks": [
                {"code": "600001", "role": "弹性"},
                {"code": "600002", "role": "中军"},
            ],
        }
        r = cb.theme_backtest(theme, {"600001": elastic_df, "600002": leader_df})
        el = r["elastic"]
        self.assertEqual(el["n_stocks"], 1)
        self.assertGreater(el["in_window"]["avg"], r["in_window"]["avg"])
        self.assertGreater(el["edge"], 0)

    def test_single_elastic_flagged(self):
        df = self._series({1})
        theme = {"key": "t", "months": [1], "peak": 1,
                 "stocks": [{"code": "600001", "role": "弹性"}]}
        r = cb.theme_backtest(theme, {"600001": df})
        self.assertIn("仅 1 只", r["elastic"]["grade_note"])

    def test_no_elastic_role(self):
        df = self._series({1})
        theme = {"key": "t", "months": [1], "peak": 1,
                 "stocks": [{"code": "600001", "role": "中军"}]}
        r = cb.theme_backtest(theme, {"600001": df})
        self.assertEqual(r["elastic"]["n_stocks"], 0)
        self.assertIsNone(r["elastic"]["edge"])


if __name__ == "__main__":
    unittest.main()