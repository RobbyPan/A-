# -*- coding: utf-8 -*-
"""高股息分档买点：规则与 payload 组装。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import high_div  # noqa: E402


class HighDivLogicTests(unittest.TestCase):
    def test_parse_cash_per_share(self):
        self.assertAlmostEqual(high_div.parse_cash_per_share("10派20.00元(含税)"), 2.0)
        self.assertAlmostEqual(high_div.parse_cash_per_share("10派1.689元(含税,扣税后1.5201元)"), 0.1689)
        self.assertIsNone(high_div.parse_cash_per_share("不分配"))

    def test_pick_dividend_year_prefers_annual(self):
        divs = [
            {"report_date": "2025-06-30", "cash": 0.3},
            {"report_date": "2025-12-31", "cash": 0.22},
            {"report_date": "2024-12-31", "cash": 0.2},
        ]
        year, dps = high_div.pick_dividend_year(divs)
        self.assertEqual(year, "2025")
        self.assertAlmostEqual(dps, 0.52)

    def test_buy_prices_steady(self):
        b1, b2, b3, red = high_div.buy_prices(3.0, "稳健型")
        self.assertAlmostEqual(b1, 3.0 / 0.045, places=3)
        self.assertAlmostEqual(b2, 3.0 / 0.055, places=3)
        self.assertAlmostEqual(b3, 3.0 / 0.065, places=3)
        self.assertAlmostEqual(red, 3.0 / 0.03, places=3)

    def test_classify_tiers_and_avoid(self):
        # 格力式：dps=3, price≈39.75 → 稳健买三≈46.15, 买二≈54.55, 买一≈66.67 → 到3档
        sig, tier, _ = high_div.classify_signal(
            price=39.75, yield_pct=7.55, buy1=66.667, buy2=54.545, buy3=46.154,
            profit_yoy=-10.0, payout=80.0,
        )
        self.assertEqual(sig, "已到3档")
        self.assertEqual(tier, 3)

        sig, tier, note = high_div.classify_signal(
            price=10.0, yield_pct=8.0, buy1=12.0, buy2=10.0, buy3=8.0,
            profit_yoy=-40.0, payout=50.0,
        )
        self.assertEqual(sig, "回避")
        self.assertIn("利润崩", note)

        sig, tier, note = high_div.classify_signal(
            price=10.0, yield_pct=12.0, buy1=12.0, buy2=10.0, buy3=8.0,
            profit_yoy=5.0, payout=120.0,
        )
        self.assertEqual(sig, "回避")
        self.assertIn("超付", note)

    def test_build_payload_mocked(self):
        fake_quotes = {
            "000651": {"name": "格力电器", "price": 39.75, "change_pct": 1.5, "date": "2026-12-11"},
            "601229": {"name": "上海银行", "price": 8.41, "change_pct": -0.5, "date": "2026-12-11"},
        }
        fake_market = {
            "index_name": "沪深300",
            "as_of": "2026-12-11",
            "close": 3990.0,
            "ma200": 4549.0,
            "bias_pct": -12.3,
            "slope_pct": -1.53,
            "from_high_pct": -31.3,
            "regime": "熊市",
        }

        def fake_fund(code: str) -> dict:
            if code == "000651":
                return {
                    "code": code,
                    "div_year": "2025",
                    "dps": 3.0,
                    "dividends": [],
                    "finance": {"profit_yoy": -19.5, "eps_annual": 3.8},
                    "error": "",
                }
            return {
                "code": code,
                "div_year": "2025",
                "dps": 0.52,
                "dividends": [],
                "finance": {"profit_yoy": -24.5, "eps_annual": 1.2},
                "error": "",
            }

        with patch.object(high_div, "UNIVERSE", [
            {"code": "000651", "name": "格力电器", "type": "稳健型", "rating": "AA"},
            {"code": "601229", "name": "上海银行", "type": "稳健型", "rating": "A"},
        ]):
            with patch.object(high_div, "fetch_sina_quotes", return_value=fake_quotes):
                with patch.object(high_div, "fetch_hs300_context", return_value=fake_market):
                    with patch.object(high_div, "_fetch_stock_fundamentals", side_effect=fake_fund):
                        with patch.object(high_div, "save_payload_cache"):
                            payload = high_div.build_payload(force=True)

        self.assertEqual(payload["ok_count"], 2)
        self.assertEqual(payload["market"]["regime"], "熊市")
        gree = next(x for x in payload["items"] if x["code"] == "000651")
        self.assertEqual(gree["signal"], "已到3档")
        self.assertAlmostEqual(gree["yield_pct"], 7.55, places=2)


if __name__ == "__main__":
    unittest.main()
