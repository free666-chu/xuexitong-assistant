"""对外接口层：把「学习通任务总结」暴露成任何程序都能调用的 HTTP 模块。

调用约定（其它程序只需要这一条）：
    POST /api/fetch      或   GET /api/fetch
    → 模块自己完成：静默复用已保存的登录态（失效则弹窗等扫码）→ 抓课表 → 抓课程
      → 逐门课抓作业考试 → 排序计算剩余时间 → 返回一个完整的 JSON

其它可选参数：
    ?only=timetable | courses | tasks   只返回其中一块
    ?status=unexpired | expired | all   仅 /api/tasks 有效
    ?cache=1                            只读上次结果，不重新爬
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import config
from .collector import collect, load_summary

_crawl_lock = threading.Lock()
_state = {
    "running": False,
    "last_error": "",
    "last_done": "",
    "last_done_ts": 0.0,
    "last_duration": None,
    "calls": 0,
}


def _log(msg: str) -> None:
    print(f"[学习通] {msg}", flush=True)


def crawl_once(wait_seconds: float = 0.0) -> dict:
    """执行一次完整爬取；并发调用会共享同一次爬取结果。

    wait_seconds 用于并发合并：等锁期间如果别人已经爬完，直接返回那次结果。
    """
    started = time.time()
    acquired = _crawl_lock.acquire(timeout=300)
    if not acquired:
        raise TimeoutError("另一次爬取正在进行且等待超时")
    try:
        if wait_seconds and _state["last_done_ts"] >= started - wait_seconds and _state["last_done_ts"] > started:
            cached = load_summary()
            if cached:
                return cached
        if wait_seconds and _state["last_done_ts"] >= started:
            cached = load_summary()
            if cached:
                return cached

        _state["running"] = True
        _state["last_error"] = ""
        t0 = time.time()
        try:
            summary = collect()
            try:
                from . import report

                report.render_all(summary)
            except Exception:
                pass
            _state["last_done"] = summary.get("generated_at", "")
            _state["last_done_ts"] = time.time()
            _state["last_duration"] = round(time.time() - t0, 1)
            return summary
        except Exception as exc:  # noqa: BLE001
            _state["last_error"] = f"{exc}"
            traceback.print_exc()
            raise
        finally:
            _state["running"] = False
    finally:
        _crawl_lock.release()


def _snapshot(fresh: bool) -> dict:
    """取数据：fresh=True 一定重新爬；否则用缓存，没有缓存则爬一次。"""
    if fresh:
        return crawl_once(wait_seconds=1)
    cached = load_summary()
    if cached:
        return cached
    return crawl_once()


def _project(summary: dict, only: str, status: str, fields: str) -> dict:
    """按调用方要求裁剪返回结构，始终保持统一信封（信封格式对所有接口一致）。"""
    out = {
        "ok": True,
        "generated_at": summary.get("generated_at"),
        "generated_ts": summary.get("generated_ts"),
        "profile": summary.get("profile") or {},
    }

    if only in ("", "all", "timetable"):
        if only in ("", "all"):
            out["timetable"] = summary.get("timetable") or {}
    if only in ("", "all", "courses"):
        cs = summary.get("courses_summary") or {}
        out["courses"] = summary.get("courses") or []
        out["courses_summary"] = cs
    if only in ("", "all", "tasks"):
        tasks = summary.get("tasks") or {}
        if only == "tasks" and status and status != "all":
            out["tasks"] = tasks.get(status) or []
            out["tasks_summary"] = tasks.get("summary") or {}
        else:
            out["tasks"] = {
                "unexpired": tasks.get("unexpired") or [],
                "expired": tasks.get("expired") or [],
                "unknown": tasks.get("unknown") or [],
            }
            out["tasks_summary"] = tasks.get("summary") or {}
    if only == "timetable":
        out = {
            "ok": True,
            "generated_at": summary.get("generated_at"),
            "profile": summary.get("profile") or {},
            "timetable": summary.get("timetable") or {},
        }
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "XueXiTongModule/2.0"

    def log_message(self, fmt, *args):  # 调用日志静默，不污染调用方输出
        return

    def _send(self, obj, code=200, ctype="application/json; charset=utf-8"):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    # -------------------------------------------------- 统一入口
    def _handle(self, method: str):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path.rstrip("/") or "/"

        def arg(name: str, default: str = "") -> str:
            return (q.get(name) or [default])[0]

        if path in ("/health", "/api/health"):
            self._send(
                {
                    "ok": True,
                    "module": "xuexitong",
                    "version": "2.0",
                    "running": _state["running"],
                    "last_done": _state["last_done"],
                    "last_error": _state["last_error"],
                    "last_duration": _state["last_duration"],
                    "calls": _state["calls"],
                }
            )
            return

        if path in ("/api/fetch", "/api/all", "/api/summary", "/fetch", "/summary"):
            only = arg("only")
            status = arg("status", "all")
            cache = arg("cache") in ("1", "true", "yes")
            _state["calls"] += 1
            try:
                summary = _snapshot(fresh=not cache)
            except Exception as exc:  # noqa: BLE001
                self._send({"ok": False, "error": str(exc), "state": {k: _state[k] for k in ("last_error",)}}, 500)
                return
            self._send(_project(summary, only, status, ""))
            return

        if path in ("/api/timetable", "/timetable"):
            fresh = arg("fresh") in ("1", "true", "yes")
            summary = _snapshot(fresh=fresh)
            self._send({"ok": True, "generated_at": summary.get("generated_at"), "timetable": summary.get("timetable") or {}})
            return

        if path in ("/api/courses", "/courses"):
            fresh = arg("fresh") in ("1", "true", "yes")
            summary = _snapshot(fresh=fresh)
            self._send(
                {
                    "ok": True,
                    "generated_at": summary.get("generated_at"),
                    "courses_summary": summary.get("courses_summary") or {},
                    "courses": summary.get("courses") or [],
                }
            )
            return

        if path in ("/api/tasks", "/tasks"):
            fresh = arg("fresh") in ("1", "true", "yes")
            status = arg("status", "all")
            summary = _snapshot(fresh=fresh)
            tasks = summary.get("tasks") or {}
            if status == "all":
                data = {
                    "unexpired": tasks.get("unexpired") or [],
                    "expired": tasks.get("expired") or [],
                    "unknown": tasks.get("unknown") or [],
                }
            else:
                data = tasks.get(status) or []
            self._send(
                {
                    "ok": True,
                    "generated_at": summary.get("generated_at"),
                    "count": len(data) if isinstance(data, list) else sum(len(v) for v in data.values()),
                    "tasks_summary": tasks.get("summary") or {},
                    "tasks": data,
                }
            )
            return

        # 页面（可选，给浏览器直接看）
        if path in ("/", "/index.html", "/dashboard"):
            self._send_file(config.DASHBOARD_HTML, "text/html; charset=utf-8")
            return
        if path in ("/课表", "/timetable.html"):
            self._send_file(config.TIMETABLE_HTML, "text/html; charset=utf-8")
            return

        self._send(
            {
                "ok": False,
                "error": "unknown path",
                "try": ["GET /api/fetch", "GET /api/tasks?status=unexpired", "GET /api/courses", "GET /api/timetable", "GET /health"],
            },
            404,
        )

    def _send_file(self, path, ctype):
        try:
            data = open(path, "rb").read()
        except FileNotFoundError:
            self._send({"ok": False, "error": "页面尚未生成，调用一次 /api/fetch 即可"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


def _lan_ips() -> list[str]:
    import socket

    ips: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith("127.") or ip in ips:
                continue
            ips.append(ip)
    except Exception:
        pass
    if not ips:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ips.append(s.getsockname()[0])
            s.close()
        except Exception:
            pass
    return ips


def serve(port: int | None = None, open_browser: bool = False, lan: bool = False) -> None:
    port = port or config.DEFAULT_PORT
    host = "0.0.0.0" if lan else "127.0.0.1"
    httpd = ThreadingHTTPServer((host, port), Handler)
    _log(f"模块接口已启动：http://127.0.0.1:{port}/api/fetch")
    _log(f"调用一次 /api/fetch 即自动爬取课表+课程+作业考试全部内容")
    if lan:
        for ip in _lan_ips():
            _log(f"手机/其它设备调用地址：http://{ip}:{port}/api/fetch")
            break
    if open_browser:
        try:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{port}/")
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()