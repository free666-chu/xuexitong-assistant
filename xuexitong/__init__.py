"""学习通任务总结模块 —— 供其它程序直接 import 调用。

最简用法（调用一次 = 自主爬取全部内容）：

    from xuexitong import fetch_all

    data = fetch_all()
    # data 结构：
    # {
    #   "ok": True,
    #   "generated_at": "2026-12-27 16:00",
    #   "profile": {"name": "...", "school": "..."},
    #   "timetable": {"semester": "...", "week": "17", "days": [...], "periods": [...], "period_times": {...}},
    #   "courses_summary": {"total": 8, "finished": 3, "unfinished": 5, "unfinished_names": [...]},
    #   "courses": [{"name": "...", "percent": 27, "progress": "54/199", "finished": False, ...}],
    #   "tasks": {
    #       "unexpired": [{"course": "...", "title": "...", "type": "作业", "deadline": "2026-12-28 23:59",
    #                      "remaining_seconds": 123456, "remaining_text": "1天10小时17分钟", "expired": False}],
    #       "expired": [...],
    #       "unknown": [...]
    #   },
    #   "tasks_summary": {"total": 9, "unexpired": 3, "expired": 5, "unknown": 1},
    #   "skipped_courses": [{"course": "...", "reason": "没有『作业考试』选项"}]
    # }

也可以只拿需要的部分：

    from xuexitong import fetch_tasks, fetch_courses, fetch_timetable
    fetch_tasks("unexpired")   # 未过期任务，按剩余时间由近及远排序
    fetch_tasks("expired")     # 已过期任务
    fetch_courses()            # 课程 + 未完成门数
    fetch_timetable()          # 课表

`fetch_*` 默认 cache=False：每次调用都会重新爬（复用持久登录态，静默无窗口）。
传入 cache=True 则只读上次结果（毫秒级返回）。
"""

from __future__ import annotations

from .collector import build_summary, collect, load_summary

__all__ = [
    "fetch_all",
    "fetch_tasks",
    "fetch_courses",
    "fetch_timetable",
    "get_summary",
    "get_tasks",
    "get_courses",
    "get_timetable",
    "collect_summary",
]


def _envelope(summary: dict, only: str = "all") -> dict:
    out = {
        "ok": True,
        "generated_at": summary.get("generated_at"),
        "generated_ts": summary.get("generated_ts"),
        "profile": summary.get("profile") or {},
    }
    tasks = summary.get("tasks") or {}
    if only in ("all", "timetable"):
        out["timetable"] = summary.get("timetable") or {}
    if only in ("all", "courses"):
        out["courses"] = summary.get("courses") or []
        out["courses_summary"] = summary.get("courses_summary") or {}
    if only in ("all", "tasks"):
        out["tasks"] = {
            "unexpired": tasks.get("unexpired") or [],
            "expired": tasks.get("expired") or [],
            "unknown": tasks.get("unknown") or [],
        }
        out["tasks_summary"] = tasks.get("summary") or {}
    if only == "all":
        out["skipped_courses"] = summary.get("skipped_courses") or []
    return out


def _run(cache: bool = False, headed: bool = False, login_timeout: int | None = None) -> dict:
    if cache:
        data = load_summary()
        if data is not None:
            return data
    return collect(headed=headed, login_timeout=login_timeout)


def fetch_all(cache: bool = False, headed: bool = False, login_timeout: int | None = None) -> dict:
    """完整流程：静默登录（无登录态时弹窗等一次扫码）→ 课表 → 课程 → 作业考试 → 返回统一 JSON。"""
    return _envelope(_run(cache=cache, headed=headed, login_timeout=login_timeout), "all")


def fetch_tasks(status: str = "all", cache: bool = False) -> list | dict:
    """status: all（返回 {'unexpired':[],'expired':[],'unknown':[]}）/ unexpired / expired / unknown"""
    tasks = _run(cache=cache).get("tasks") or {}
    if status == "all":
        return {
            "unexpired": tasks.get("unexpired") or [],
            "expired": tasks.get("expired") or [],
            "unknown": tasks.get("unknown") or [],
        }
    return tasks.get(status) or []


def fetch_courses(cache: bool = False) -> dict:
    data = _run(cache=cache)
    return {"courses": data.get("courses") or [], "courses_summary": data.get("courses_summary") or {}}


def fetch_timetable(cache: bool = False) -> dict:
    return _run(cache=cache).get("timetable") or {}


# ---- 兼容旧名字（只读缓存语义） ----
def collect_summary(headed: bool = False, login_timeout: int | None = None) -> dict:
    return fetch_all(cache=False, headed=headed, login_timeout=login_timeout)


def get_summary(refresh: bool = False) -> dict:
    return fetch_all(cache=not refresh)


def get_tasks(status: str = "unexpired") -> list:
    return _run(cache=True).get("tasks", {}).get(status) or []


def get_timetable() -> dict:
    return _run(cache=True).get("timetable") or {}


def get_courses() -> dict:
    data = _run(cache=True)
    return {"summary": data.get("courses_summary") or {}, "courses": data.get("courses") or []}