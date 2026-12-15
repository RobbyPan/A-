# -*- coding: utf-8 -*-
"""首页国家队提示与国家队页横幅使用同一套放量标准。"""

import unittest

from guojia_dui import ANOMALY_ALERT, ANOMALY_WATCH, PCT_ALERT, PCT_WATCH, _anomaly_level, _status_text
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


class AnomalyCaliberTests(unittest.TestCase):
    """分位为主口径：分位高不能被量比「洗白」，量比高也不能单凭它报异常。"""

    def test_high_percentile_with_low_ratio_is_not_normal(self):
        # 2026-11 实测：分位 96%、量比 1.43，旧逻辑取严后仍显示「正常」类矛盾
        level = _anomaly_level(1.43, 96.2)
        self.assertEqual(level, "异常放量")

    def test_percentile_watch_band(self):
        self.assertEqual(_anomaly_level(0.88, PCT_WATCH), "放量观察")
        self.assertEqual(_anomaly_level(0.88, PCT_ALERT), "异常放量")

    def test_ratio_alone_does_not_alert_when_percentile_is_low(self):
        # 量比 2.1× 但成交额只处在历史 40% 分位：不应报异常
        self.assertEqual(_anomaly_level(2.1, 40.0), "正常")

    def test_falls_back_to_ratio_without_percentile(self):
        self.assertEqual(_anomaly_level(ANOMALY_ALERT + 0.1, None), "异常放量")
        self.assertEqual(_anomaly_level(ANOMALY_WATCH + 0.1, None), "放量观察")

    def test_unknown_when_nothing_known(self):
        self.assertEqual(_anomaly_level(None, None), "未知")

    def test_basket_level_drives_status(self):
        # 个股都没报异常，但篮子在异常分位：整体状态应跟着篮子走
        counts = {"异常放量": 0, "放量观察": 0, "缩量": 0, "正常": 14, "未知": 0}
        self.assertEqual(_status_text(counts, 0.78, None, "异常放量"), "篮子异常放量")
        self.assertEqual(_status_text(counts, 0.78, None, "正常"), "成交平静")


if __name__ == "__main__":
    unittest.main()
