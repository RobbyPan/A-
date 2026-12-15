# -*- coding: utf-8 -*-
"""国家队数据层：份额口径、腾讯行情解析、成交额完整度判定。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import guojia_dui as g  # noqa: E402


def _tencent_line(code: str, name: str, price: str, prev: str, vol_lots: str,
                  amt_wan: str, net_assets: str, market: str = "sh") -> str:
    """按 qt.gtimg.cn 真实结构拼一行（88 字段，只填用到的位置）。"""
    f = ["0"] * 88
    f[0], f[1], f[2] = "1", name, code
    f[3], f[4], f[5] = price, prev, price
    f[6] = vol_lots
    f[37] = amt_wan
    f[44] = "1"
    f[72] = net_assets
    return f'v_{market}{code}="' + "~".join(f) + '";'


class TencentQuoteParseTests(unittest.TestCase):
    def test_parses_amount_volume_and_scale(self):
        text = _tencent_line("510300", "沪深300ETF华泰柏瑞", "4.070", "4.067", "8773676", "357615", "59775787700")
        out = g._parse_tencent_quotes(text)
        q = out["510300"]
        # f37 单位是万元 → 元
        self.assertAlmostEqual(q["amount"], 3576150000.0)
        # f6 单位是手 → 份
        self.assertAlmostEqual(q["volume"], 877367600.0)
        self.assertAlmostEqual(q["net_assets"], 59775787700.0)
        self.assertAlmostEqual(q["price"], 4.070)
        self.assertAlmostEqual(q["change_pct"], 0.07, places=2)

    def test_share_uses_net_assets_not_market_cap(self):
        """回归：旧实现用 总市值÷现价，把份额放大 4 倍多（597 亿市值 → 146 亿份）。"""
        text = _tencent_line("510300", "沪深300ETF华泰柏瑞", "4.070", "4.067", "8773676", "357615", "59775787700")
        quotes = g._parse_tencent_quotes(text)
        rows = g._shares_from_quotes(quotes)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        # 597.76 亿元 / 4.07 元 ≈ 146.9 亿份（交易所真实份额量级）
        self.assertAlmostEqual(row["shares"] / 1e8, 146.87, places=1)
        self.assertEqual(row["source"], "fund_scale")

    def test_short_line_is_skipped(self):
        self.assertEqual(g._parse_tencent_quotes('v_sh510300="1~x~510300~4.0";'), {})


class ShareSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.quotes = g._parse_tencent_quotes(
            _tencent_line("510300", "沪深300ETF华泰柏瑞", "4.070", "4.067", "8773676", "357615", "59775787700")
        )

    def test_snapshot_records_asof_trade_date(self):
        rows = g._shares_from_quotes(self.quotes)
        self.assertEqual(rows[0]["date"], "", msg="日期应由调用方按成交日写入，避免日期错位")

    def test_no_rows_when_quote_lacks_scale(self):
        quotes = {"510300": {"price": 4.07, "net_assets": None, "mkt_cap": None}}
        self.assertEqual(g._shares_from_quotes(quotes), [])


class CompletenessTests(unittest.TestCase):
    def test_incomplete_open_day_excluded(self):
        """开盘几分钟写进缓存的「今日」不能被当成完整成交日。"""
        dates = pd.bdate_range("2026-11-01", periods=22).strftime("%Y-%m-%d").tolist()
        amounts = [5.0e10] * len(dates)
        amounts[-1] = 3.0e9  # 最后一根只有 30 亿（开盘残缺）
        grouped = pd.DataFrame({"date": dates, "amount": amounts})
        complete = g._complete_basket_dates(grouped)
        self.assertNotIn(dates[-1], complete)
        self.assertIn(dates[-2], complete)

    def test_normal_day_included(self):
        dates = pd.bdate_range("2026-11-01", periods=5).strftime("%Y-%m-%d").tolist()
        grouped = pd.DataFrame({"date": dates, "amount": [5.0e10, 4.8e10, 5.2e10, 4.9e10, 5.1e10]})
        self.assertEqual(len(g._complete_basket_dates(grouped)), 5)

    def test_quote_sum_flags_missing_codes(self):
        """少抓一只也要能发现，否则篮子合计会被悄悄做小。"""
        full = {it["code"]: {"amount": 1e9} for it in g.ETF_BASKET}
        self.assertEqual(g._missing_quote_codes(full), [])
        partial = dict(full)
        partial.pop("510300")
        self.assertEqual(g._missing_quote_codes(partial), ["510300"])

    def test_quotes_not_usable_when_codes_missing(self):
        hist = pd.DataFrame({"code": ["510300"], "date": ["2026-12-11"], "amount": [5e10]})
        partial = {it["code"]: {"amount": 1e10} for it in g.ETF_BASKET}
        partial.pop("510300")
        self.assertFalse(g._quotes_usable_for_today(partial, hist, "2026-12-11"))


if __name__ == "__main__":
    unittest.main()