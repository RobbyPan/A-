# -*- coding: utf-8 -*-
"""统一全量刷新注册表：新增外围页必须登记，防止只做点开抓取。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from full_modules import FULL_MODULES, REQUIRED_FULL_KEYS  # noqa: E402


class FullModulesRegistryTests(unittest.TestCase):
    def test_required_keys_registered(self):
        keys = [m["key"] for m in FULL_MODULES]
        self.assertEqual(tuple(keys), REQUIRED_FULL_KEYS)

    def test_each_has_refresh_callable(self):
        for mod in FULL_MODULES:
            self.assertTrue(callable(mod["refresh"]), msg=mod["key"])
            self.assertTrue(mod["title"], msg=mod["key"])

    def test_refresh_full_exported(self):
        import avg_price
        import calendar_themes
        import etf_scale
        import fed
        import guojia_dui
        import high_div
        import us_themes
        import wave_charts

        for mod in (avg_price, guojia_dui, etf_scale, fed, us_themes, high_div,
                    calendar_themes, wave_charts):
            self.assertTrue(callable(getattr(mod, "refresh_full", None)), msg=mod.__name__)


if __name__ == "__main__":
    unittest.main()
