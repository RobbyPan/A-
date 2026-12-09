# -*- coding: utf-8 -*-
"""首页国家队提示与国家队页横幅使用同一套放量标准。"""

import unittest

from guojia_dui import _status_text
from render import _guojia_home_alerts


class HomeGuojiaAlertTests(unittest.TestCase):
    def test_share_proxy_does_not_alert_when_volume_is_calm(self):
        payload = {
            "summary": {
                "status": "疑似净申购（份额估算）",
                "share_flow_yi": 215.84,
                "alert_count": 0,
                "watch_count": 0,
                "basket_anomaly": "正常",
            },
            "alerts": [],
        }
        self.assertEqual(_guojia_home_alerts(payload), [])

    def test_volume_spike_still_alerts(self):
        payload = {
            "summary": {
                "alert_count": 1,
                "watch_count": 0,
                "basket_anomaly": "正常",
            },
            "alerts": [{"code": "510300", "name": "沪深300ETF", "anomaly": "异常放量"}],
        }
        alerts = _guojia_home_alerts(payload)
        self.assertEqual(len(alerts), 1)
        self.assertIn("异常放量", alerts[0][1])
        self.assertIn("510300", alerts[0][0])

    def test_status_follows_volume_not_share_proxy(self):
        text = _status_text({"异常放量": 0, "放量观察": 0}, 0.81, share_flow=2.1584e10)
        self.assertNotIn("净申购", text)
        self.assertEqual(text, "成交平静")


if __name__ == "__main__":
    unittest.main()
