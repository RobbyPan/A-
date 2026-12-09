# -*- coding: utf-8 -*-
"""美股主题模块单测（不依赖外网）。"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import us_themes


FAKE_SINA = (
    'var hq_str_gb_qqq="Invesco QQQ Trust,500.12,1.25,2026-12-09 16:00:00,6.18,498.00,501.00,499.00,12000000";\n'
    'var hq_str_gb_spy="SPDR S&P 500,600.00,-0.50,2026-12-09 16:00:00,-3.00,601.00,602.00,599.00,9000000";\n'
)


class UsThemesTests(unittest.TestCase):
    def test_parse_sina_batch(self):
        class Resp:
            text = FAKE_SINA
            encoding = "utf-8"

            def raise_for_status(self):
                return None

        with patch.object(us_themes, "_session") as sess:
            sess.return_value.get.return_value = Resp()
            out = us_themes.fetch_sina_quotes(["QQQ", "SPY"])
        self.assertIn("QQQ", out)
        self.assertEqual(out["QQQ"]["change_pct"], 1.25)
        self.assertEqual(out["QQQ"]["date"], "2026-12-09")
        self.assertAlmostEqual(out["SPY"]["close"], 600.0)

    def test_build_payload_uses_quotes(self):
        fake = {
            t["symbol"]: {
                "close": 100.0 + i,
                "change_pct": 1.0 if i % 2 == 0 else -1.0,
                "prev_close": 99.0,
                "date": "2026-12-09",
                "time": "2026-12-09 16:00:00",
                "source": "sina",
            }
            for i, t in enumerate(us_themes.THEMES)
        }
        with patch.object(us_themes, "fetch_sina_quotes", return_value=fake):
            with patch.object(us_themes, "save_payload_cache"):
                payload = us_themes.build_payload(force=True)
        self.assertEqual(payload["ok_count"], len(us_themes.THEMES))
        self.assertEqual(payload["as_of"], "2026-12-09")
        self.assertTrue(payload["best"])
        self.assertTrue(payload["groups"])


if __name__ == "__main__":
    unittest.main()
