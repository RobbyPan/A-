# -*- coding: utf-8 -*-
"""「接力式轮动」的度量与验证。

=== 用户给出的定义（关键）===
不是「轮动上涨」（要求总收益为正），而是**轮流坐庄**：
  · 20 个交易日的震荡里，前 5 天 A 板块涨、B 小跌；
  · 后 5 天 B 涨两天、A 小幅回调；
  · 再后 5 天 C 又涨两天、A 回调结束继续涨。
特征：① 一个窗口内多数板块**都轮到过**领涨；② 领涨权**频繁交接**；
      ③ 没轮到时只是「小跌」，不是被彻底甩下；④ 回调后还能「续涨」。

=== 对应可量化指标（全部用日频，因为要抓「涨两天」这种节奏）===
K1 轮动覆盖度  Coverage：窗口内至少当过 1 天「当日涨幅第一」的板块数 / 板块总数
     -> 直接回答「不同板块是否都会轮到」
K2 领涨权交接数 Handoff：窗口内「日内第一名」换人的次数
     -> 直接回答「是否频繁接力」
K3 领涨持续中位数 RunLen：每次「同一板块连续当第一」的平均/中位天数
     -> 「涨两天」应该体现为 run length ≈ 2
K4 板块轮流性 Rotation：把窗口切成 k 段（每段 5 天），统计「各段的冠军板块是否互不相同」
K5 落后追赶度 Rebound：窗口内「前 1/3 时间落后」的板块，在「后 1/3 时间」的平均相对收益
     -> 检验「回调后还能续涨 / 会被轮到」
K6 最大落后惩罚 MaxLag：窗口内任意板块相对中位数的最大累计落后
     -> 检验「没轮到时只是小跌，没被甩下」
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import config
import rotation_study as rs

DATA_DIR = config.DATA_DIR
OUT_DIR = DATA_DIR / "full"
CACHE = OUT_DIR / "rotation_relay.json"

WINDOW = 20  # 默认滚动窗口（交易日）
SEGMENTS = 4  # 每个窗口切成 4 段（每段 5 天）


def _daily_rel(sectors: pd.DataFrame) -> pd.DataFrame:
    """日频相对收益：各板块当日涨幅（%）。"""
    return sectors.pct_change() * 100


def _relay_metrics(rel: pd.DataFrame) -> dict:
    """对一个窗口（行=日，列=板块）计算接力式轮动指标。"""
    rel = rel.dropna(how="all")
    if len(rel) < 5:
        return {}
    valid = rel.dropna(axis=1, how="any")
    if valid.shape[1] < 4:
        valid = rel.dropna(axis=1, thresh=int(len(rel) * 0.8))
    if valid.shape[1] < 4:
        return {}

    n_days, n_sec = valid.shape
    daily_rank = valid.rank(axis=1, ascending=False)
    leader = daily_rank.idxmin(axis=1)  # 当日第一

    # K1 覆盖度：当过第一的板块数
    covered = leader.nunique()
    coverage = covered / n_sec * 100

    # K2 交接数 & K3 连续长度
    runs = []
    cur, cnt = None, 0
    for v in leader:
        if v == cur:
            cnt += 1
        else:
            if cur is not None:
                runs.append(cnt)
            cur, cnt = v, 1
    if cur is not None:
        runs.append(cnt)
    handoff = max(0, len(runs) - 1)
    run_med = float(np.median(runs)) if runs else None
    run_mean = float(np.mean(runs)) if runs else None

    # K4 分段冠军轮换：切成 SEGMENTS 段，各段累计收益冠军是否互不相同
    seg_len = max(1, n_days // SEGMENTS)
    seg_champs = []
    for s in range(SEGMENTS):
        part = valid.iloc[s * seg_len:(s + 1) * seg_len] if s < SEGMENTS - 1 else valid.iloc[s * seg_len:]
        if len(part) < 1:
            continue
        cum = (1 + part / 100).prod() - 1
        seg_champs.append(cum.idxmax())
    seg_unique = len(set(seg_champs)) / len(seg_champs) * 100 if seg_champs else None

    # K5 落后追赶度：前 1/3 累亏的板块，后 1/3 的相对收益
    cut = max(1, n_days // 3)
    first = (1 + valid.iloc[:cut] / 100).prod() - 1
    last = (1 + valid.iloc[-cut:] / 100).prod() - 1
    laggards = first.nsmallest(max(2, n_sec // 3)).index
    rebound = float(last.reindex(laggards).mean()) if len(laggards) else None

    # K6 最大落后惩罚：任一板块相对横截面中位数的最大累计落后
    cum_rel = (1 + valid / 100).prod() - 1
    med_cum = cum_rel.median()
    max_lag = float((cum_rel - med_cum).min())

    # 补充：日间「涨跌互现」程度——有多少天是「有板块涨、有板块跌」
    mixed_days = int(((valid.max(axis=1) > 0) & (valid.min(axis=1) < 0)).sum())

    return {
        "n_days": n_days,
        "n_sectors": n_sec,
        "coverage": round(coverage, 1),          # K1
        "handoff": handoff,                        # K2
        "handoff_per_day": round(handoff / n_days, 3),
        "run_median": run_med,                     # K3
        "run_mean": round(run_mean, 2) if run_mean else None,
        "seg_unique": round(seg_unique, 1) if seg_unique is not None else None,  # K4
        "seg_champs": seg_champs,
        "rebound": round(rebound, 2) if rebound is not None else None,           # K5
        "max_lag": round(max_lag, 2),              # K6
        "mixed_day_ratio": round(mixed_days / n_days * 100, 1),
    }


def rolling_relay(sectors: pd.DataFrame, window: int = WINDOW, step: int = 1) -> pd.DataFrame:
    """滚动窗口计算接力指标。"""
    rel = _daily_rel(sectors)
    out = []
    for i in range(window, len(rel) + 1, step):
        sub = rel.iloc[i - window:i]
        m = _relay_metrics(sub)
        if not m:
            continue
        m["end_date"] = rel.index[i - 1]
        out.append(m)
    df = pd.DataFrame(out)
    if len(df):
        df = df.set_index("end_date")
    return df


def regime_labels(mk: pd.DataFrame) -> pd.DataFrame:
    cls = rs.classify(mk)
    return cls


def analyze() -> dict:
    mk, sec = rs.load_klines()
    sec = sec.reindex(mk["date"]).ffill()
    sec.index = pd.to_datetime(mk["date"].values)
    sec = sec.dropna(how="all")

    relay = rolling_relay(sec, WINDOW, step=1)
    cls = rs.classify(mk).set_index("date")

    # 把「窗口结束日」对应的口径状态打上
    for nm in ("D1_box", "D2_notrend", "D3_oscillate", "D4_lowvol"):
        relay[nm] = cls[nm].reindex(relay.index).values
    relay["box_width"] = cls["box_width"].reindex(relay.index).values
    relay["efficiency"] = cls["efficiency"].reindex(relay.index).values

    # 用「窗口内大多数交易日满足」定义该窗口的震荡属性
    wy = relay.copy()
    # 需要一个窗口级判定：直接取窗口末日状态（简化）+ 用 box_width 阈值
    wy["is_box"] = wy["box_width"] < rs.BOX_WIDTH_MAX
    wy["is_notrend"] = wy["efficiency"] < rs.EFF_RATIO_MAX

    def stat(col: str, mask: pd.Series) -> dict:
        a = wy.loc[mask, col].dropna()
        b = wy.loc[~mask, col].dropna()
        return {
            "in_mean": round(float(a.mean()), 2) if len(a) else None,
            "out_mean": round(float(b.mean()), 2) if len(b) else None,
            "in_n": int(len(a)),
            "out_n": int(len(b)),
            "p": rs._perm_test(a.tolist(), b.tolist()) if len(a) >= 4 and len(b) >= 4 else None,
        }

    metrics = ("coverage", "handoff_per_day", "run_median", "seg_unique",
               "rebound", "max_lag", "mixed_day_ratio")
    result = {}
    for nm, label in (("is_box", "箱体震荡（曲体宽<10%）"),
                      ("is_notrend", "无趋势（效率<0.22）")):
        result[nm] = {
            "label": label,
            "n_in": int(wy[nm].sum()),
            "n_out": int((~wy[nm]).sum()),
            "metrics": {m: stat(m, wy[nm]) for m in metrics},
        }

    # 当前窗口
    cur = relay.iloc[-1].to_dict()
    cur["start_date"] = str(relay.index[-1] - pd.Timedelta(days=0))

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "window": WINDOW,
        "segments": SEGMENTS,
        "n_sectors": int(sec.shape[1]),
        "sectors": list(sec.columns),
        "relay_span": {"start": str(relay.index[0].date()), "end": str(relay.index[-1].date()),
                       "n": int(len(relay))},
        "result": result,
        "current": cur,
        "rolling": relay.reset_index().assign(
            end_date=lambda d: d["end_date"].dt.strftime("%Y-%m-%d")
        ).to_dict(orient="records"),
    }


def save(obj: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    r = analyze()
    save(r)
    print(f"窗口={r['window']} 日，板块 {r['n_sectors']} 个，滚动样本 {r['relay_span']}")
    print()
    for nm, blk in r["result"].items():
        print(f"=== {blk['label']}  震荡窗口 {blk['n_in']} / 其他 {blk['n_out']} ===")
        for m, s in blk["metrics"].items():
            p = f"p={s['p']}" if s["p"] is not None else ""
            print(f"  {m:<18s} 震荡={s['in_mean']}  其他={s['out_mean']}  {p}")
        print()
    print("=== 当前窗口（截至最新交易日）===")
    for k in ("n_days", "n_sectors", "coverage", "handoff", "handoff_per_day",
              "run_median", "seg_unique", "rebound", "max_lag", "mixed_day_ratio"):
        print(f"  {k:<18s} {r['current'].get(k)}")
    print(f"  seg_champs = {r['current'].get('seg_champs')}")