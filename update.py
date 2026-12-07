# -*- coding: utf-8 -*-
"""一键更新：抓取 → 计算 → 写入历史库 → 生成 HTML / CSV / JSON。

命令行用法：
    python update.py
"""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

import store
from compute import compute_history, compute_index
from config import INDICES, OUT_DIR
from data_fetch import fetch_index_bundle
from render import render

# 指数接口并行度：过高易被限流，过低仍接近串行
INDEX_FETCH_WORKERS = 4


def _snapshot_row(rec: dict) -> dict:
    return {key: rec.get(key) for key in store.COLUMNS}


def _fetch_one_index(item: dict) -> tuple[dict, object, object, str, str | None]:
    pe_df, pb_df, bundle_status, bundle_err = fetch_index_bundle(item["code"])
    return item, pe_df, pb_df, bundle_status, bundle_err


def run_update(quiet: bool = False, expected_date: str | None = None) -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    store.init_db()
    started = datetime.now()
    items: list[dict] = []
    failed: list[str] = []
    history_rows: list[dict] = []
    close_map: dict[str, pd.DataFrame] = {}

    if not quiet:
        print("=" * 76)
        print("A股宽基指数估值温度 · 更新")
        print(f"开始时间：{started:%Y-%m-%d %H:%M:%S}")
        print("=" * 76)

    legacy_rebuild = store.needs_full_history_rebuild()
    extend_rebuild = store.needs_history_extend()
    full_rebuild = legacy_rebuild or extend_rebuild
    if full_rebuild and not quiet:
        if legacy_rebuild:
            print("[提示] 检测到旧阶段标签，本轮全量回填历史快照")
        if extend_rebuild:
            print("[提示] 快照保留窗口已加长，本轮全量回填历史快照")

    # 全量回填长历史快照更耗时，放宽整轮截止时间
    deadline = started + timedelta(seconds=900 if full_rebuild else 180)
    index_list = sorted(INDICES, key=lambda x: x.get("order", 999))
    fetched: list[tuple] = []

    with ThreadPoolExecutor(max_workers=INDEX_FETCH_WORKERS) as pool:
        futs = {pool.submit(_fetch_one_index, item): item for item in index_list}
        for fut in as_completed(futs):
            if datetime.now() > deadline:
                for pending in futs:
                    pending.cancel()
                failed.append("整体抓取超时，本轮提前结束")
                if not quiet:
                    print("[超时] 整体抓取超时，本轮提前结束")
                break
            item = futs[fut]
            name, code = item["name"], item["code"]
            try:
                fetched.append(fut.result())
            except Exception as exc:  # noqa: BLE001
                failed.append(f"{name} ({code}): {exc}")
                if not quiet:
                    print(f"[跳过] {name:<6s} {code:<11s} {exc}")

    fetched.sort(key=lambda row: row[0].get("order", 999))
    for item, pe_df, pb_df, bundle_status, bundle_err in fetched:
        name, code = item["name"], item["code"]
        try:
            close_map[code] = pe_df
            errors = [bundle_err] if bundle_err else []
            rec = compute_index(
                item, pe_df, pb_df, bundle_status, bundle_status, errors
            )
            items.append(rec)

            # 增量补缺失交易日；旧标签或保留窗口加长时全量回填
            since = None if full_rebuild else store.max_date_for_code(code)
            history_rows.extend(compute_history(item, pe_df, pb_df, since=since))
            history_rows.append(_snapshot_row(rec))

            if not quiet:
                print(
                    f"[OK]   {name:<6s} {code:<11s} "
                    f"温度 {rec['temp']:5.1f}  "
                    f"PE分位 {rec['pe_pct']:5.1f}%  PB分位 {rec['pb_pct']:5.1f}%  "
                    f"偏离120 {rec['dev120']:6.2f}%  {rec['stage']}"
                    + ("  [缓存]" if rec["source_status"] == "cache" else "")
                )
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name} ({code}): {exc}")
            if not quiet:
                print(f"[跳过] {name:<6s} {code:<11s} {exc}")

    index_seconds = (datetime.now() - started).total_seconds()
    print(f"[阶段] 指数估值 {index_seconds:.1f}s", flush=True)
    modules, module_timings = _refresh_full_modules(quiet)
    timings = {"indices": round(index_seconds, 2), **module_timings}
    timings["total"] = round((datetime.now() - started).total_seconds(), 2)
    print(f"[阶段] 合计 {timings['total']:.1f}s", flush=True)

    if not items:
        message = "全部指数都失败了，请检查网络或 data/raw 缓存。"
        if not quiet:
            print("\n" + message)
        return {
            "ok": False,
            "error": message,
            "failed": failed,
            "modules": modules,
            "timings": timings,
        }

    as_of = max(it["date"] for it in items)
    lagging = sorted(it["name"] for it in items if it["date"] < as_of)

    # 日期校验：目标交易日可能还没更新。此时仍用最新可得数据生成报告，
    # 页面注明“目标日尚未更新”，但不把目标日记成成功，后台会继续重试。
    # 部分指数滞后时同样继续重试，只把滞后的指数列出来，不整批丢弃。
    is_stale = bool(expected_date and (as_of != expected_date or lagging))
    notice = ""
    if expected_date and as_of != expected_date:
        notice = (
            f"目标交易日 {expected_date} 的数据源尚未更新，"
            f"当前展示本地最近交易日 {as_of} 的数据；后台会自动重试。"
        )
    elif is_stale:
        names = "、".join(lagging[:8]) + ("等" if len(lagging) > 8 else "")
        notice = (
            f"数据日期 {as_of}；{len(lagging)} 个指数仍为上一交易日数据（{names}），"
            f"后台会自动补齐。"
        )
    if is_stale and not quiet:
        print(f"[未完成] {notice}")

    store.upsert_snapshots(history_rows)
    store.prune(as_of)

    for it in items:
        it["stale"] = bool(it["date"] < as_of or it["source_status"] == "cache")

    today = datetime.now().strftime("%Y-%m-%d")
    if as_of < today and not quiet:
        print(f"[提示] 数据源最新日期为 {as_of}，可能尚未更新今日数据；可在收盘后稍晚再运行。")

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    html_text = render(items, as_of, generated_at, notice)

    html_path = OUT_DIR / "index.html"
    tmp = html_path.with_suffix(".tmp")
    tmp.write_text(html_text, encoding="utf-8")
    tmp.replace(html_path)

    rows = []
    for it in items:
        row = {k: v for k, v in it.items() if k != "spark"}
        rows.append(row)
    df = pd.DataFrame(rows).sort_values("temp", ascending=True)
    df.to_csv(OUT_DIR / "latest.csv", index=False, encoding="utf-8-sig")

    payload = {
        "as_of": as_of,
        "generated_at": generated_at,
        "stale": is_stale,
        "expected": expected_date,
        "notice": notice,
        "count": len(items),
        "failed": failed,
        "items": rows,
    }
    (OUT_DIR / "latest.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    ratio_report = {"pairs": [], "errors": []}
    try:
        from ratio import build_report
        ratio_report = build_report(close_map)
    except Exception as exc:  # noqa: BLE001
        ratio_report = {"pairs": [], "errors": [str(exc)]}
        if not quiet:
            print(f"[提示] 比值监测生成失败：{exc}")

    if is_stale:
        store.save_state({
            "last_attempt_date": expected_date,
            "last_attempt_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_data_date": as_of,
            "last_error": notice,
        })
    else:
        store.save_state({
            "last_attempt_date": expected_date or as_of,
            "last_attempt_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_success_date": as_of,
            "last_data_date": as_of,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "last_error": "",
        })

    low = [it["name"] for it in items if (it.get("temp") or 0) < 30]
    high = [it["name"] for it in items if (it.get("temp") or 0) >= 70]

    if not quiet:
        print("-" * 76)
        print(f"数据日期：{as_of}    指数数量：{len(items)}    耗时：{(datetime.now()-started).seconds}s")
        print(f"低估（<30）：{('、'.join(low) if low else '无')}")
        print(f"高估（≥70）：{('、'.join(high) if high else '无')}")
        print(f"历史快照：{store.available_range()}")
        print(f"比值配对：{len(ratio_report.get('pairs', []))} 组")
        if failed:
            print(f"失败 {len(failed)} 个：")
            for line in failed:
                print("  -", line)
        print(f"报告：{html_path}")
        print("=" * 76)

    return {
        "ok": not is_stale,
        "stale": is_stale,
        "expected": expected_date,
        "notice": notice,
        "as_of": as_of,
        "generated_at": generated_at,
        "count": len(items),
        "failed": failed,
        "low": low,
        "high": high,
        "ratio_pairs": len(ratio_report.get("pairs", [])),
        "ratio_errors": ratio_report.get("errors", []),
        "modules": modules,
        "timings": timings,
        "items": rows,
    }


def _refresh_full_modules(quiet: bool = False) -> tuple[dict, dict]:
    """按 full_modules.FULL_MODULES 注册表统一刷新外围模块（漏登记 = 漏更新）。"""
    from full_modules import FULL_MODULES

    notes: dict = {}
    timings: dict = {}
    for mod in FULL_MODULES:
        key, title, refresh = mod["key"], mod["title"], mod["refresh"]
        t0 = time.perf_counter()
        try:
            notes[key] = refresh(quiet=quiet)
        except Exception as exc:  # noqa: BLE001
            notes[key] = {"ok": False, "error": str(exc)}
            if not quiet:
                print(f"[全量] {title}失败：{exc}")
        elapsed = time.perf_counter() - t0
        timings[key] = round(elapsed, 2)
        print(f"[阶段] {title} {elapsed:.1f}s", flush=True)

    try:
        from config import DATA_DIR

        full_dir = DATA_DIR / "full"
        full_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "timings": timings,
            "modules": notes,
        }
        tmp = full_dir / "meta.tmp"
        tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(full_dir / "meta.json")
    except Exception as exc:  # noqa: BLE001
        if not quiet:
            print(f"[全量] 缓存清单写入失败：{exc}")
    return notes, timings


if __name__ == "__main__":
    result = run_update()
    sys.exit(0 if result.get("ok") else 1)
