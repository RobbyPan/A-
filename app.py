# -*- coding: utf-8 -*-
"""本地应用：启动后自动判断是否抓取，并直接展示报告。

用法：
    python app.py            # 启动并打开浏览器
    python app.py --no-browser
"""

from __future__ import annotations

import argparse
import gzip
import json
import socket
import threading
import time
import webbrowser
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file

import store
import update
from config import INDICES, MARKET_CLOSE_HOUR, MARKET_CLOSE_MINUTE, OUT_DIR
from trading_calendar import is_trading_day

ROOT = Path(__file__).resolve().parent
UPDATE_LOCK = threading.Lock()
STATUS = {
    "updating": False,
    "message": "",
    "data_date": "",
    "generated_at": "",
}

# 数据落定时间：收盘后至少等到 17:30 才认为当日数据可用
SETTLE_HOUR = 17
SETTLE_MINUTE = 30
# 失败后再次尝试的间隔（秒），避免失败后封死当天窗口
RETRY_INTERVAL = 15 * 60
# 后台检查间隔（秒）
CHECK_INTERVAL = 60

app = Flask(__name__)

# 首页会把历史序列、spark SVG 内联进 HTML，单个页面可达 400KB+。
# 这些文本压缩率极高（gzip 约 18%），加一层响应压缩能显著降低传输与渲染等待。
_GZIP_MIN_BYTES = 1024
_GZIP_RATIO_LIMIT = 0.95  # 压不动就不压
_GZIP_TYPES = (
    "text/html", "text/css", "text/plain",
    "application/javascript", "text/javascript", "application/x-javascript",
    "application/json", "image/svg+xml", "application/xml",
)
# 静态文件压缩缓存：{请求路径: (mtime, gzip 字节)}
_STATIC_GZIP_CACHE: dict[str, tuple[float, bytes]] = {}


@app.after_request
def _gzip_response(resp):
    """对文本类响应做 gzip。

    静态文件（echarts.min.js 有 1MB）走 send_file 直通，这里也要压缩：
    首次读取后按 (路径, mtime) 缓存压缩结果，避免每次请求重复压。
    """
    global _STATIC_GZIP_CACHE
    try:
        if resp.status_code != 200:
            return resp
        if resp.headers.get("Content-Encoding"):
            return resp
        if "gzip" not in (request.headers.get("Accept-Encoding") or "").lower():
            return resp
        ctype = (resp.content_type or "").split(";")[0].strip().lower()
        if not any(ctype == t or ctype.startswith(t) for t in _GZIP_TYPES):
            return resp

        # 静态文件：用 mtime 做缓存键，直接读文件压缩（直通响应的 get_data 不可靠）
        if resp.direct_passthrough:
            path = request.path
            try:
                fp = Path(app.root_path) / path.lstrip("/")
                mtime = fp.stat().st_mtime
            except OSError:
                return resp
            hit = _STATIC_GZIP_CACHE.get(path)
            if hit and hit[0] == mtime:
                packed = hit[1]
            else:
                try:
                    data = fp.read_bytes()
                except OSError:
                    return resp
                if len(data) < _GZIP_MIN_BYTES:
                    return resp
                packed = gzip.compress(data, 6)
                if len(packed) >= len(data) * _GZIP_RATIO_LIMIT:
                    return resp
                _STATIC_GZIP_CACHE[path] = (mtime, packed)
            resp.direct_passthrough = False
            resp.set_data(packed)
        else:
            data = resp.get_data()
            if len(data) < _GZIP_MIN_BYTES:
                return resp
            packed = gzip.compress(data, 6)
            if len(packed) >= len(data) * _GZIP_RATIO_LIMIT:
                return resp
            resp.set_data(packed)

        resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Content-Length"] = str(len(packed))
        vary = resp.headers.get("Vary")
        resp.headers["Vary"] = f"{vary}, Accept-Encoding" if vary else "Accept-Encoding"
        return resp
    except Exception:  # noqa: BLE001 - 压缩失败绝不能影响正常响应
        return resp


def _latest_closed_session(now: datetime) -> date | None:
    """回溯出最近一个“已收盘且数据已落定”的交易日（按真实交易日历）。"""
    settle = dtime(SETTLE_HOUR, SETTLE_MINUTE)
    day = now.date()
    for _ in range(30):
        if is_trading_day(day) and now >= datetime.combine(day, settle):
            return day
        day -= timedelta(days=1)
    return None


def _fetch_decision():
    """返回 (是否抓取, 提示, 目标交易日)。"""
    state = store.load_state()
    now = datetime.now()
    target = _latest_closed_session(now)
    if target is None:
        return False, "无法确定最近交易日，展示已有数据", None

    target_iso = target.isoformat()
    covered = store.count_codes_on(target_iso)
    if covered >= len(INDICES):
        return False, f"本地已有 {target_iso} 完整数据，直接展示", target_iso
    # covered > 0 表示只有部分指数更新到目标日，继续抓取补齐，不整批跳过

    if state.get("last_attempt_date") == target_iso:
        attempted = state.get("last_attempt_at")
        if attempted:
            try:
                elapsed = (now - datetime.fromisoformat(attempted)).total_seconds()
            except ValueError:
                elapsed = RETRY_INTERVAL
            if elapsed < RETRY_INTERVAL:
                wait = max(1, int((RETRY_INTERVAL - elapsed) / 60))
                return False, f"{target_iso} 抓取未成功，约 {wait} 分钟后重试", target_iso
    return True, f"正在抓取 {target_iso} 收盘数据", target_iso


def _minute(value: str) -> str:
    """统一到分钟精度，避免和页面 meta 的格式（%Y-%m-%d %H:%M）不一致。"""
    return value[:16] if value else ""


def _sync_status(result: dict | None = None):
    """优先用报告里的 generated_at，而不是每次更新写入的 state.updated_at。

    两者精度不同（分钟 vs 秒），曾经导致前端比较永远不相等、页面无限刷新。
    """
    state = store.load_state()
    data_date = (result or {}).get("as_of")
    generated_at = (result or {}).get("generated_at")
    if not data_date or not generated_at:
        try:
            payload = json.loads((OUT_DIR / "latest.json").read_text(encoding="utf-8"))
            data_date = data_date or payload.get("as_of")
            generated_at = generated_at or payload.get("generated_at")
        except (OSError, ValueError):
            pass
    STATUS["data_date"] = data_date or state.get("last_data_date") or ""
    STATUS["generated_at"] = _minute(generated_at or state.get("updated_at") or "")


def auto_update():
    """后台循环：每分钟判断一次是否该抓取，跨过 17:30 也能自动补上。"""
    while True:
        with UPDATE_LOCK:
            target = None
            try:
                need, reason, target = _fetch_decision()
                STATUS["message"] = reason
                if need:
                    STATUS["updating"] = True
                    result = update.run_update(quiet=True, expected_date=target)
                    if result.get("ok"):
                        STATUS["message"] = f"更新完成：数据日期 {result['as_of']}"
                        _sync_status(result)
                    elif result.get("stale"):
                        STATUS["message"] = result.get("notice") or "目标日数据尚未更新，展示最近交易日数据"
                        _sync_status(result)
                    else:
                        STATUS["message"] = "更新未完成：" + result.get("error", "未知错误")
                        if not result.get("stale"):
                            _mark_failure(target, result.get("error", ""))
                else:
                    _sync_status()
            except Exception as exc:  # noqa: BLE001
                STATUS["message"] = f"更新失败：{exc}"
                if target:
                    _mark_failure(target, str(exc))
            finally:
                STATUS["updating"] = False
        time.sleep(CHECK_INTERVAL)


def _mark_failure(target: str | None, error: str) -> None:
    """失败也留标记，避免后台每分钟重试；15 分钟后仍会自动补。"""
    if not target:
        return
    store.save_state({
        "last_attempt_date": target,
        "last_attempt_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_error": error or "抓取失败",
    })


def _placeholder_page(message: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<meta http-equiv="refresh" content="20"/>
<title>A股宽基指数估值温度 · 等待数据</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#f6f7fb;font-family:"Microsoft YaHei",-apple-system,Segoe UI,sans-serif;color:#1f2937}}
.box{{max-width:560px;padding:36px 40px;background:#fff;border:1px solid #e5e7eb;border-radius:14px;
box-shadow:0 10px 30px rgba(15,23,42,.06);line-height:1.9}}
h1{{font-size:20px;margin:0 0 12px}}
p{{margin:6px 0;color:#4b5563;font-size:14px}}
code{{background:#f3f4f6;padding:2px 6px;border-radius:5px;font-size:13px}}
</style></head><body><div class="box">
<h1>还没有可展示的数据</h1>
<p>{message}</p>
<p>应用会在每个交易日 17:30 之后自动抓取。目标日数据尚未更新时，会自动回退展示最近一个有数据的交易日，并在页面顶部注明。</p>
<p>本页每 20 秒自动检查一次；也可以点击下面的按钮立即重试。</p>
<p><button onclick="this.disabled=true;fetch('/api/refresh',{{method:'POST'}}).then(function(){{location.reload()}}).catch(function(){{location.reload()}})"
style="padding:8px 16px;border-radius:8px;border:1px solid #2563eb;background:#2563eb;color:#fff;font-size:14px;cursor:pointer">立即刷新数据</button></p>
</div></body></html>"""


@app.route("/")
def index():
    path = OUT_DIR / "index.html"
    if not path.exists():
        return _placeholder_page(STATUS.get("message") or "正在等待最近交易日的收盘数据。")
    # 静态首页可能早于导航清单生成；提供时注入当前侧栏，避免新模块没有入口。
    from topnav import inject_topnav

    html = path.read_text(encoding="utf-8")
    return Response(inject_topnav(html, "home"), mimetype="text/html; charset=utf-8")


@app.route("/history")
def history():
    from history_view import render_history_page

    code = request.args.get("code", "000300.SH")
    return render_history_page(
        code,
        request.args.get("start"),
        request.args.get("end"),
        rng=request.args.get("range"),
    )


@app.route("/ratios")
def ratios():
    """旧比值页已并入首页「创业板/中证红利」模块。"""
    from flask import redirect

    return redirect("/#ratio", code=302)


@app.route("/avg-price")
def avg_price():
    from avg_price_view import render_avg_price_page

    period = request.args.get("period", "day")
    return render_avg_price_page(period)


@app.route("/api/avg-price")
def api_avg_price():
    from avg_price import build_payload

    period = request.args.get("period", "day")
    try:
        data = build_payload(period=period, force=False)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/guojia-dui")
def guojia_dui():
    from guojia_dui_view import render_guojia_dui_page

    code = request.args.get("code", "")
    return render_guojia_dui_page(code=code)


@app.route("/etf-scale")
def etf_scale():
    from etf_scale_view import render_etf_scale_page

    code = request.args.get("code", "159915")
    return render_etf_scale_page(code=code)


@app.route("/api/etf-scale")
def api_etf_scale():
    from etf_scale import build_payload

    code = request.args.get("code", "159915")
    force = request.args.get("refresh") in ("1", "true", "yes")
    try:
        data = build_payload(code=code, force=force)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/fed")
def fed():
    from fed_view import render_fed_page

    return render_fed_page()


@app.route("/us-themes")
def us_themes():
    from us_themes_view import render_us_themes_page

    return render_us_themes_page()


@app.route("/api/us-themes")
def api_us_themes():
    """默认读统一缓存；refresh=1 时单独重拉（一般请用 POST /api/refresh）。"""
    from us_themes import build_payload, load_payload_cache

    force = request.args.get("refresh") in ("1", "true", "yes")
    try:
        if force:
            data = build_payload(force=True)
        else:
            data = load_payload_cache()
            if not data:
                data = build_payload(force=False)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/high-div")
def high_div():
    from high_div_view import render_high_div_page

    return render_high_div_page()


@app.route("/api/high-div")
def api_high_div():
    """默认读统一缓存；refresh=1 时单独重拉（一般请用 POST /api/refresh）。"""
    from high_div import build_payload, load_payload_cache

    force = request.args.get("refresh") in ("1", "true", "yes")
    try:
        if force:
            data = build_payload(force=True)
        else:
            data = load_payload_cache()
            if not data:
                data = build_payload(force=False)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/calendar")
def calendar_themes():
    from calendar_themes_view import render_calendar_themes_page

    raw = (request.args.get("month") or "").strip()
    month = None
    if raw.isdigit():
        m = int(raw)
        if 1 <= m <= 12:
            month = m
    return render_calendar_themes_page(month)


@app.route("/wave")
def wave_charts():
    """波浪形态图：上图上证、下 2×2 四指数，点击放大。"""
    from wave_charts_view import render_wave_charts_page

    return render_wave_charts_page(request.args.get("set"))


@app.route("/api/wave/refresh", methods=["POST"])
def api_wave_refresh():
    """只重画五张波浪图（离线读本地行情，约 1 秒）。"""
    from wave_charts import refresh_full

    try:
        return jsonify(refresh_full(quiet=True))
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/wave-img/<set_id>/<fname>")
def wave_image(set_id: str, fname: str):
    """只放行 output/wave/<日期>/xxx.png，避免路径穿越。"""
    import re

    from wave_charts import WAVE_DIR

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", set_id) or not fname.endswith(".png"):
        return jsonify({"ok": False, "error": "参数不合法"}), 400
    base = WAVE_DIR.resolve()
    path = (base / set_id / fname).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        return jsonify({"ok": False, "error": "参数不合法"}), 400
    if not path.exists():
        return jsonify({"ok": False, "error": "图片不存在"}), 404
    resp = send_file(path, mimetype="image/png", max_age=0)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return resp


@app.route("/api/calendar")
def api_calendar_themes():
    """默认读统一缓存；refresh=1 时单独重拉（一般请用 POST /api/refresh）。"""
    from calendar_themes import build_payload, load_payload_cache

    force = request.args.get("refresh") in ("1", "true", "yes")
    try:
        if force:
            data = build_payload(force=True)
        else:
            data = load_payload_cache()
            if not data:
                data = build_payload(force=False)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/fed")
def api_fed():
    """默认读统一缓存；refresh=1 时单独重拉（一般请用 POST /api/refresh）。"""
    from fed import build_payload, load_payload_cache

    force = request.args.get("refresh") in ("1", "true", "yes")
    try:
        if force:
            data = build_payload(force=True)
        else:
            data = load_payload_cache()
            if not data:
                data = build_payload(force=False)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/guojia-dui")
def api_guojia_dui():
    from guojia_dui import load_payload_cache

    data = load_payload_cache()
    if not data:
        return jsonify({"ok": False, "error": "尚无全量缓存，请先在首页刷新数据"}), 404
    return jsonify({"ok": True, "data": data})


@app.route("/api/guojia-dui/kline")
def api_guojia_dui_kline():
    from guojia_dui import fetch_etf_kline

    code = request.args.get("code", "510300")
    period = request.args.get("period", "intraday")
    force = request.args.get("refresh") in ("1", "true", "yes")
    try:
        data = fetch_etf_kline(code=code, period=period, force=force)
        return jsonify({"ok": True, "data": data})
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/status")
def api_status():
    state = store.load_state()
    return jsonify({
        **STATUS,
        "last_attempt_date": state.get("last_attempt_date"),
        "last_data_date": state.get("last_data_date"),
    })


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    global STATUS
    with UPDATE_LOCK:
        STATUS["updating"] = True
        STATUS["message"] = "手动刷新中…"
        try:
            target = _latest_closed_session(datetime.now())
            result = update.run_update(
                quiet=True,
                expected_date=target.isoformat() if target else None,
            )
            if result.get("ok"):
                STATUS["message"] = f"刷新完成：数据日期 {result['as_of']}"
                _sync_status(result)
            elif result.get("stale"):
                STATUS["message"] = result.get("notice") or "目标日数据尚未更新，展示最近交易日数据"
                _sync_status(result)
            else:
                STATUS["message"] = "刷新失败：" + result.get("error", "未知错误")
            return jsonify(result)
        except Exception as exc:  # noqa: BLE001
            STATUS["message"] = f"刷新失败：{exc}"
            return jsonify({"ok": False, "error": str(exc)}), 500
        finally:
            STATUS["updating"] = False


@app.route("/api/cleanup", methods=["POST"])
def api_cleanup():
    start = (request.form.get("start") or "").strip()
    end = (request.form.get("end") or "").strip()
    try:
        date.fromisoformat(start)
        date.fromisoformat(end)
    except ValueError:
        return jsonify({"ok": False, "error": "日期格式应为 YYYY-MM-DD"}), 400
    if start > end:
        start, end = end, start
    deleted = store.cleanup(start, end)
    return jsonify({"ok": True, "deleted": deleted, "start": start, "end": end})


@app.route("/api/history.csv")
def api_history_csv():
    import pandas as pd

    code = request.args.get("code", "000300.SH")
    start = request.args.get("start")
    end = request.args.get("end")
    rows = store.query_snapshots(code, start, end)
    df = pd.DataFrame(rows)
    csv_text = df.to_csv(index=False) if len(df) else "date,code,name\n"
    return Response(
        "\ufeff" + csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="history_{code}.csv"'},
    )


@app.route("/api/onecard")
def api_onecard():
    import importlib

    import onecard as onecard_mod

    try:
        # 开发时改完 onecard.py 不重启也能出新图
        importlib.reload(onecard_mod)
        path = onecard_mod.generate_onecard()
        resp = send_file(path, mimetype="image/png", max_age=0)
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        return resp
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": str(exc)}), 500


@app.route("/api/ratios")
def api_ratios():
    import json

    path = OUT_DIR / "ratios.json"
    if not path.exists():
        return jsonify({"ok": False, "error": "尚无比值数据，请先更新"}), 404
    return jsonify(json.loads(path.read_text(encoding="utf-8")))


def _find_port(start: int) -> int:
    for port in range(start, start + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("没有可用端口")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()

    store.init_db()
    store.prune()          # 启动即清理保留窗口之外的数据，避免只在更新时才裁剪
    _sync_status()

    threading.Thread(target=auto_update, daemon=True).start()

    port = args.port or _find_port(8765)
    url = f"http://127.0.0.1:{port}/"
    print("=" * 70)
    print("A股宽基指数估值温度 · 本地应用")
    print(f"打开地址：{url}")
    print("关闭此窗口即可停止应用。")
    print("=" * 70)
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
