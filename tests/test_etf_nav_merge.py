# -*- coding: utf-8 -*-
"""ETF 净值增量合并：新页覆盖同日，更早历史保留。"""

import unittest

import pandas as pd

from etf_scale import _merge_nav


class NavMergeTests(unittest.TestCase):
    def test_keeps_older_history_and_overwrites_same_day(self):
        cached = pd.DataFrame({
            "date": ["2024-01-02", "2024-01-03"],
            "nav": [1.0, 1.1],
        })
        fresh = pd.DataFrame({
            "date": ["2024-01-03", "2024-01-04"],
            "nav": [1.15, 1.2],
        })
        out = _merge_nav(cached, fresh)
        self.assertEqual(list(out["date"].dt.strftime("%Y-%m-%d")), [
            "2024-01-02", "2024-01-03", "2024-01-04",
        ])
        self.assertEqual(list(out["nav"]), [1.0, 1.15, 1.2])


if __name__ == "__main__":
    unittest.main()
