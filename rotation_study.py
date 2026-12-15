# -*- coding: utf-8 -*-
"""研究：大盘反复震荡期是否伴随板块轮动上涨。

=== 研究设计 ===

一、震荡的三种定义（彼此独立，避免单一口径误判）
  D1 箱体宽度法：在 N 日窗口内，（最高-最低)/均价 < 阈值，且价格未创新高/新低
     —— 最贴近直觉的「横盘反复」
  D2 趋势强度法：|N 日累计涨跌幅| / N 日日均绝对振幅 < 阈值
     —— 即「净位移/总路程」很低 = 走了很多路但没走出去
  D3 均线穿越频率法：收盘价在 MA60 上下反复穿越的次数 / 交易日数 高
     —— 「反复」体现在来回穿
  D4 低波动法（对照组）：N 日日收益标准差处于历史低分位

二、轮动的度量
  R1 领涨轮换率：相邻两个月，月度涨幅第一名行业是否更换
  R2 排名变动：行业内月度收益排名的平均绝对变动（0-?），越大越轮动
  R3 收益离散度：当月各行业收益的截面标准差 —— 分化程度
  R4 领涨持续期：某行业连续领涨的月数
  R5 上涨家数占比：当月正收益行业数 / 总行业数

三、核心检验
  震荡期 vs 非震荡期（趋势/单边）的 R1/R2/R3 差异，并做置换检验看是否显著。

四、重要控制
  - 轮动强度天然受「波动率」影响，震荡期通常波动小 → 需要看「轮动是否真的上升」而非「绝对离散度」
  - 因此额外用 R1（领涨是否换人）和 R2（排名变动）这类「相对化」指标，它们对整体波动水平不敏感
"""

from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests

import config

DATA_DIR = config.DATA_DIR
RAW_DIR = DATA_DIR / "raw" / "rotation_study"
OUT_DIR = DATA_DIR / "full"
RESULT_CACHE = OUT_DIR / "rotation_study.json"

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")

# 大盘
MARKET_CODE = "sh000300"
MARKET_NAME = "沪深300"

# 一级行业指数（中证一级 + 中证全指一级 + 国证），只保留能取满 10 年的
SECTORS: dict[str, str] = {
    "000928": "能源",
    "000986": "全指能源",
    "000987": "全指材料",
    "000989": "全指工业",
    "000932": "主要消费",
    "000991": "全指消费",
    "000933": "医药",
    "000992": "全指医药",
    "000934": "金融",
    "000993": "全指金融",
    "000935": "信息",
    "sz399231": "国证农业",
    "sz399232": "国证制造",
    "sz399233": "国证服务",
    "sz399234": "国证优选",
}

DATALEN = 3000

# --- 震荡判定参数 ---
BOX_DAYS = 60          # 箱体观察窗口（交易日）
BOX_WIDTH_MAX = 0.10   # 箱体宽度上限：(max-min)/mean < 10%
EFF_DAYS = 40          # 趋势强度窗口
EFF_RATIO_MAX = 0.22   # 净位移/总路程 < 0.22 视为无趋势
MA_DAYS = 60           # 均线穿越
MA_CROSS_MIN = 4       # 60 日内穿越 MA60 ≥ 4 次
LOWVOL_DAYS = 20
LOWVOL_PCT = 0.30      # 20 日已实现波动处于近 3 年 30% 分位以下


def _sina_daily(symbol: str, datalen: int = DATALEN) -> pd.DataFrame:
    resp = requests.get(
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData",
        params={"symbol": symbol, "scale": 240, "ma": "no", "datalen": datalen},
        headers={"Referer": "https://finance.sina.com.cn/", "User-Agent": USER_AGENT},
        timeout=40,
    )
    resp.raise_for_status()
    rows = resp.json() or []
    df = pd.DataFrame([
        {"date": r["day"], "open": float(r["open"]), "high": float(r["high"]),
         "low": float(r["low"]), "close": float(r["close"])}
        for r in rows
    ])
    df["date"] = pd.to_datetime(df["date"])
    return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)


def load_klines(force: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """返回 (market_df, sectors_df)。sectors_df: index=date, columns=行业名。"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    mk_path = RAW_DIR / "market.csv"
    sec_path = RAW_DIR / "sectors.csv"

    if not force and mk_path.exists() and sec_path.exists():
        mk = pd.read_csv(mk_path, parse_dates=["date"])
        sec = pd.read_csv(sec_path, parse_dates=["index"]).set_index("index")
        if len(mk) > 2000 and len(sec) > 2000:
            return mk, sec

    mk = _sina_daily(MARKET_CODE)
    mk.to_csv(mk_path, index=False, encoding="utf-8")

    cols: dict[str, pd.Series] = {}
    for code, name in SECTORS.items():
        sym = code if code.startswith("sz") else "sh" + code
        try:
            df = _sina_daily(sym)
            cols[name] = df.set_index("date")["close"]
        except Exception:  # noqa: BLE001
            continue
    sec = pd.DataFrame(cols).sort_index()
    sec.index.name = "index"
    sec = sec.dropna(how="all")
    sec.to_csv(sec_path, encoding="utf-8")
    return mk, sec


# ---------------- 震荡判定 ----------------


def _rolling_box_width(mk: pd.DataFrame, days: int = BOX_DAYS) -> pd.Series:
    hi = mk["close"].rolling(days).max()
    lo = mk["close"].rolling(days).min()
    mid = mk["close"].rolling(days).mean()
    return (hi - lo) / mid


def _rolling_efficiency(mk: pd.DataFrame, days: int = EFF_DAYS) -> pd.Series:
    """净位移 / 总路程。1=完美单边，0=原地打转。"""
    net = mk["close"].diff(days).abs()
    path = mk["close"].diff().abs().rolling(days).sum()
    return net / path.replace(0, np.nan)


def _ma_cross_count(mk: pd.DataFrame, days: int = MA_DAYS) -> pd.Series:
    ma = mk["close"].rolling(days).mean()
    above = (mk["close"] > ma).astype(int)
    flip = above.diff().abs().fillna(0)
    return flip.rolling(days).sum()


def _realized_vol(mk: pd.DataFrame, days: int = LOWVOL_DAYS) -> pd.Series:
    ret = mk["close"].pct_change()
    return ret.rolling(days).std() * math.sqrt(244) * 100


def classify(mk: pd.DataFrame) -> pd.DataFrame:
    """给每个交易日打上 4 种口径的标签。"""
    out = mk[["date", "close"]].copy()

    width = _rolling_box_width(mk)
    out["box_width"] = width
    out["D1_box"] = (width < BOX_WIDTH_MAX)

    eff = _rolling_efficiency(mk)
    out["efficiency"] = eff
    out["D2_notrend"] = (eff < EFF_RATIO_MAX)

    crosses = _ma_cross_count(mk)
    out["ma_cross"] = crosses
    out["D3_oscillate"] = (crosses >= MA_CROSS_MIN)

    vol = _realized_vol(mk)
    out["vol"] = vol
    # 近 3 年（约 750 日）滚动分位
    out["vol_pct"] = vol.rolling(750, min_periods=250).rank(pct=True) * 100
    out["D4_lowvol"] = (out["vol_pct"] < LOWVOL_PCT * 100)

    return out


# ---------------- 轮动度量 ----------------


def monthly_rank(sectors: pd.DataFrame) -> pd.DataFrame:
    """每月的行业收益与当月横截面排名（1=最强）。"""
    me = sectors.resample("ME").last()
    ret = me.pct_change() * 100
    rank = ret.rank(axis=1, ascending=False)
    return ret, rank


def rotation_metrics(ret: pd.DataFrame, rank: pd.DataFrame) -> pd.DataFrame:
    """逐月计算轮动指标。"""
    rows = []
    prev_leader = None
    prev_rank = None
    for ts, row in ret.iterrows():
        r = row.dropna()
        if len(r) < 6:
            continue
        rk = rank.loc[ts].dropna()
        leader = r.idxmax()
        # R1 领涨轮换
        changed = None if prev_leader is None else int(leader != prev_leader)
        # R2 排名变动（平均绝对名次变化）
        common = None
        if prev_rank is not None:
            common = rk.reindex(prev_rank.index).dropna()
            prev_c = prev_rank.reindex(common.index).dropna()
            common = common.reindex(prev_c.index)
            rank_move = float((common - prev_c).abs().mean()) if len(common) else None
        else:
            rank_move = None
        rows.append({
            "month": ts.strftime("%Y-%m"),
            "leader": leader,
            "leader_ret": round(float(r.max()), 2),
            "loser_ret": round(float(r.min()), 2),
            "spread": round(float(r.max() - r.min()), 2),   # R3 首尾差
            "dispersion": round(float(r.std()), 2),          # R3' 截面标准差
            "up_ratio": round(float((r > 0).mean() * 100), 1),  # R5
            "n_sectors": int(len(r)),
            "leader_changed": changed,
            "rank_move": round(rank_move, 2) if rank_move is not None else None,
        })
        prev_leader = leader
        prev_rank = rk
    return pd.DataFrame(rows)


def leader_streak(rot: pd.DataFrame) -> pd.DataFrame:
    """领涨持续月数：连续同一行业领涨的长度。"""
    rot = rot.copy()
    streak = []
    cur, n = None, 0
    for leader in rot["leader"]:
        if leader == cur:
            n += 1
        else:
            cur, n = leader, 1
        streak.append(n)
    rot["leader_streak"] = streak
    return rot


# ---------------- 主分析 ----------------


def _month_regime(mk: pd.DataFrame, flags: pd.Series) -> pd.DataFrame:
    """把日频标签聚合成月频：该月有多少比例的交易日落在该口径下。"""
    tmp = pd.DataFrame({"date": mk["date"], "flag": flags.astype(float)})
    tmp = tmp.dropna()
    g = tmp.set_index("date")["flag"].resample("ME").mean()
    return (g * 100).rename("pct")


def analyze() -> dict:
    mk, sec = load_klines()
    cls = classify(mk)

    # 行业指数可能与大盘差几天，对齐
    sec = sec.reindex(cls["date"]).ffill()
    ret, rank = monthly_rank(sec)
    rot = rotation_metrics(ret, rank)
    rot = leader_streak(rot)

    month_key = pd.to_datetime(rot["month"] + "-01") + pd.offsets.MonthEnd(0)

    regimes: dict[str, pd.Series] = {}
    for name in ("D1_box", "D2_notrend", "D3_oscillate", "D4_lowvol"):
        s = _month_regime(mk, cls[name])
        s.index = s.index.to_period("M").to_timestamp("M")
        regimes[name] = s.reindex(month_key).values

    for name, vals in regimes.items():
        rot[name] = vals

    results = {}
    for name, label in (
        ("D1_box", "D1 箱体宽度<10%（60日）"),
        ("D2_notrend", "D2 趋势强度<0.22（40日）"),
        ("D3_oscillate", "D3 MA60 穿越≥4次（60日）"),
        ("D4_lowvol", "D4 低波动（对照）"),
    ):
        pct = rot[name]
        # 该月 >60% 交易日满足 → 记为「震荡月」
        mask = pct >= 60
        if mask.sum() < 6 or (~mask).sum() < 6:
            results[name] = {"label": label, "error": "样本不足", "n_in": int(mask.sum())}
            continue
        a = rot[mask]
        b = rot[~mask]
        results[name] = {
            "label": label,
            "n_in": int(len(a)),
            "n_out": int(len(b)),
            "in": {
                "leader_change_rate": round(float(a["leader_changed"].dropna().mean() * 100), 1),
                "rank_move": round(float(a["rank_move"].dropna().mean()), 2),
                "dispersion": round(float(a["dispersion"].mean()), 2),
                "spread": round(float(a["spread"].mean()), 2),
                "up_ratio": round(float(a["up_ratio"].mean()), 1),
                "streak": round(float(a["leader_streak"].mean()), 2),
                "leader_ret": round(float(a["leader_ret"].mean()), 2),
                "market_ret": round(float(rot.loc[mask].get("market_ret", pd.Series([0])).mean()), 2)
                if "market_ret" in rot else None,
            },
            "out": {
                "leader_change_rate": round(float(b["leader_changed"].dropna().mean() * 100), 1),
                "rank_move": round(float(b["rank_move"].dropna().mean()), 2),
                "dispersion": round(float(b["dispersion"].mean()), 2),
                "spread": round(float(b["spread"].mean()), 2),
                "up_ratio": round(float(b["up_ratio"].mean()), 1),
                "streak": round(float(b["leader_streak"].mean()), 2),
                "leader_ret": round(float(b["leader_ret"].mean()), 2),
            },
        }
        # 置换检验：leader_changed / rank_move 的组间差异
        for metric in ("leader_changed", "rank_move", "dispersion", "spread", "up_ratio"):
            results[name][f"p_{metric}"] = _perm_test(
                a[metric].dropna().tolist(), b[metric].dropna().tolist()
            )

    # 震荡区间（连续段）
    intervals = {}
    for name in ("D1_box", "D2_notrend", "D3_oscillate"):
        intervals[name] = _runs(rot, name, threshold=60)

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "market": MARKET_NAME,
        "span": {"start": str(cls["date"].iloc[0].date()), "end": str(cls["date"].iloc[-1].date()),
                 "days": int(len(cls))},
        "n_sectors": int(sec.shape[1]),
        "sectors": list(sec.columns),
        "params": {
            "box_days": BOX_DAYS, "box_width_max": BOX_WIDTH_MAX,
            "eff_days": EFF_DAYS, "eff_ratio_max": EFF_RATIO_MAX,
            "ma_days": MA_DAYS, "ma_cross_min": MA_CROSS_MIN,
            "lowvol_pct": LOWVOL_PCT,
            "month_threshold_pct": 60,
        },
        "results": results,
        "intervals": intervals,
        "monthly": rot.to_dict(orient="records"),
    }


def _perm_test(a: list[float], b: list[float], n_perm: int = 5000) -> float | None:
    """两样本均值差的置换检验（双侧）。"""
    if len(a) < 4 or len(b) < 4:
        return None
    a_arr, b_arr = np.array(a, dtype=float), np.array(b, dtype=float)
    obs = a_arr.mean() - b_arr.mean()
    pool = np.concatenate([a_arr, b_arr])
    n_a = len(a_arr)
    rng = np.random.default_rng(42)
    cnt = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        diff = pool[:n_a].mean() - pool[n_a:].mean()
        if abs(diff) >= abs(obs):
            cnt += 1
    return round((cnt + 1) / (n_perm + 1), 4)


def _runs(rot: pd.DataFrame, col: str, threshold: float = 60) -> list[dict]:
    """把「月内 ≥threshold% 交易日满足」的连续月份合成区间。"""
    out = []
    cur = None
    for _, row in rot.iterrows():
        hit = (row.get(col) or 0) >= threshold
        if hit:
            if cur is None:
                cur = {"start": row["month"], "end": row["month"], "months": 1}
            else:
                cur["end"] = row["month"]
                cur["months"] += 1
        else:
            if cur:
                out.append(cur)
                cur = None
    if cur:
        out.append(cur)
    return [x for x in out if x["months"] >= 2]


def save(result: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RESULT_CACHE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    r = analyze()
    save(r)
    print(json.dumps({k: v for k, v in r.items() if k != "monthly"}, ensure_ascii=False, indent=2)[:6000])