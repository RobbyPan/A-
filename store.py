# -*- coding: utf-8 -*-
"""SQLite 历史快照与每日抓取状态。"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from config import DATA_DIR, HISTORY_YEARS

DB_PATH = DATA_DIR / "history.db"
STATE_PATH = DATA_DIR / "state.json"

COLUMNS = [
    "date", "code", "name", "close", "pe", "pb", "pe_pct", "pb_pct", "temp",
    "ma15", "dev15", "ma30", "dev30", "ma60", "dev60", "ma120", "dev120",
    "stage", "window_label",
]

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS snapshots (
    date TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    close REAL,
    pe REAL,
    pb REAL,
    pe_pct REAL,
    pb_pct REAL,
    temp REAL,
    ma15 REAL,
    dev15 REAL,
    ma30 REAL,
    dev30 REAL,
    ma60 REAL,
    dev60 REAL,
    ma120 REAL,
    dev120 REAL,
    stage TEXT,
    window_label TEXT,
    PRIMARY KEY (date, code)
);
CREATE INDEX IF NOT EXISTS idx_snapshots_code_date ON snapshots(code, date);
CREATE INDEX IF NOT EXISTS idx_snapshots_date ON snapshots(date);
"""


def _connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(_SCHEMA)


def upsert_snapshots(rows: list[dict]) -> int:
    if not rows:
        return 0
    placeholders = ",".join(["?"] * len(COLUMNS))
    sql = (
        f"INSERT OR REPLACE INTO snapshots ({','.join(COLUMNS)}) "
        f"VALUES ({placeholders})"
    )
    values = [tuple(row.get(c) for c in COLUMNS) for row in rows]
    with _connect() as conn:
        conn.executemany(sql, values)
    return len(values)


def count_for_code(code: str) -> int:
    with _connect() as conn:
        return int(conn.execute(
            "SELECT COUNT(*) FROM snapshots WHERE code = ?", (code,)
        ).fetchone()[0])


def has_date(day: str) -> bool:
    """该交易日是否已有本地快照。"""
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM snapshots WHERE date = ? LIMIT 1", (day,)
        ).fetchone()
    return row is not None


def count_codes_on(day: str) -> int:
    """该交易日已有多少个不同指数的数据。"""
    with _connect() as conn:
        row = conn.execute(
            "SELECT COUNT(DISTINCT code) FROM snapshots WHERE date = ?", (day,)
        ).fetchone()
    return int(row[0] or 0)


def max_date_for_code(code: str) -> str | None:
    """某指数本地快照的最新日期。"""
    with _connect() as conn:
        row = conn.execute(
            "SELECT MAX(date) AS max_date FROM snapshots WHERE code = ?", (code,)
        ).fetchone()
    return row["max_date"] if row and row["max_date"] else None


def needs_full_history_rebuild() -> bool:
    """旧阶段名仍在库中时，下一次更新应全量回填以刷新标签。"""
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM snapshots WHERE stage = '下跌期' LIMIT 1"
        ).fetchone()
    return row is not None


def needs_history_extend() -> bool:
    """本地最早快照明显晚于保留窗口起点时，需要全量回填以补齐更早年份。"""
    avail = available_range()
    min_date = avail.get("min_date")
    if not min_date:
        return True
    # 允许约两个月误差，避免差几天就反复全量回填
    cutoff = date.today() - timedelta(days=int(365.25 * HISTORY_YEARS) - 60)
    return date.fromisoformat(min_date) > cutoff


def query_snapshots(code: str, start: str | None = None,
                    end: str | None = None) -> list[dict]:
    sql = "SELECT * FROM snapshots WHERE code = ?"
    params: list[str] = [code]
    if start:
        sql += " AND date >= ?"
        params.append(start)
    if end:
        sql += " AND date <= ?"
        params.append(end)
    sql += " ORDER BY date ASC"
    with _connect() as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def available_range(code: str | None = None) -> dict:
    sql = "SELECT MIN(date) AS min_date, MAX(date) AS max_date, COUNT(*) AS count FROM snapshots"
    params: tuple = ()
    if code:
        sql += " WHERE code = ?"
        params = (code,)
    with _connect() as conn:
        row = conn.execute(sql, params).fetchone()
    return {
        "min_date": row["min_date"],
        "max_date": row["max_date"],
        "count": int(row["count"] or 0),
    }


def cleanup(start: str, end: str) -> int:
    with _connect() as conn:
        cur = conn.execute(
            "DELETE FROM snapshots WHERE date >= ? AND date <= ?", (start, end)
        )
        deleted = cur.rowcount
    return int(deleted or 0)


def prune(as_of: str | None = None) -> int:
    """只保留最近 HISTORY_YEARS 年。"""
    anchor = date.fromisoformat(as_of) if as_of else date.today()
    cutoff = (anchor - timedelta(days=int(365.25 * HISTORY_YEARS))).isoformat()
    with _connect() as conn:
        cur = conn.execute("DELETE FROM snapshots WHERE date < ?", (cutoff,))
        deleted = cur.rowcount
    return int(deleted or 0)


def load_state() -> dict:
    if not STATE_PATH.exists():
        return {}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(updates: dict) -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    state = load_state()
    state.update(updates)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_PATH)
    return state


def mark_attempt(data_date: str, error: str = "") -> None:
    save_state({
        "last_attempt_date": date.today().isoformat(),
        "last_data_date": data_date,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_error": error,
    })
