from __future__ import annotations

import datetime as dt
import json
import time
from typing import Any

from playwright.sync_api import Page

from . import config, scraper
from .browser import Session, ensure_session, log

PROFILE_JS = r"""
() => {
  const out = { name: '', school: '' };
  const body = document.body.innerText || '';
  const sm = body.match(/([^\s\n]{2,40}\((?:本科生院|研究生院|学院|学校)\)(?:\(学生\))?)/);
  if (sm) out.school = sm[1];
  const cands = [];
  for (const el of document.querySelectorAll('[class*=name],[class*=Name],[class*=user],[class*=nick]')) {
    const t = (el.innerText || '').trim();
    if (!t || t.length > 12) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 10 || r.height < 8) continue;
    if (out.school && out.school.includes(t)) continue;
    cands.push(t);
  }
  const count = {};
  for (const c of cands) count[c] = (count[c] || 0) + 1;
  const keys = Object.keys(count).sort((a, b) => count[b] - count[a]);
  for (const k of keys) {
    if (/^[\u4e00-\u9fa5]{2,6}$/.test(k)) { out.name = k; break; }
  }
  return out;
}
"""


def fmt_duration(seconds: float) -> str:
    seconds = abs(int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    return f"{days}天{hours}小时{minutes}分钟"


def _fmt_ts(ts: float | None) -> str:
    if not ts:
        return ""
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def build_summary(profile: dict, timetable: dict, courses: list[dict], task_results: list[dict]) -> dict[str, Any]:
    now = time.time()
    tasks_all: list[dict] = []
    skipped: list[dict] = []
    for res in task_results:
        if not res.get("tab_found"):
            skipped.append({"course": res.get("course"), "reason": res.get("note") or "无作业考试选项"})
            continue
        for t in res.get("tasks", []):
            ts = t.get("deadline_ts")
            left = (ts - now) if ts else None
            tasks_all.append(
                {
                    **t,
                    "deadline": _fmt_ts(ts),
                    "remaining_seconds": left,
                    "expired": (left is not None and left < 0),
                }
            )

    unexpired = [t for t in tasks_all if (t["deadline_ts"] is None and not t.get("done")) or (t["deadline_ts"] and t["deadline_ts"] >= now)]
    expired = [t for t in tasks_all if t["deadline_ts"] and t["deadline_ts"] < now]
    unknown = [t for t in tasks_all if t["deadline_ts"] is None and t.get("done")]

    unexpired.sort(key=lambda t: t["deadline_ts"] if t["deadline_ts"] is not None else float("inf"))
    expired.sort(key=lambda t: t["deadline_ts"], reverse=True)

    for t in unexpired + expired + unknown:
        t["remaining_text"] = fmt_duration(t["remaining_seconds"]) if t["remaining_seconds"] is not None else "无截止时间"

    unfinished_courses = []
    for c in courses:
        pct = c.get("percent")
        finished = pct is not None and pct >= 100
        c["finished"] = finished
        if not finished:
            unfinished_courses.append(c)

    return {
        "generated_at": _fmt_ts(now),
        "generated_ts": now,
        "profile": profile,
        "timetable": timetable,
        "courses": courses,
        "courses_summary": {
            "total": len(courses),
            "finished": len(courses) - len(unfinished_courses),
            "unfinished": len(unfinished_courses),
            "unfinished_names": [c["name"] for c in unfinished_courses],
        },
        "tasks": {
            "unexpired": unexpired,
            "expired": expired,
            "unknown": unknown,
            "summary": {
                "total": len(tasks_all),
                "unexpired": len(unexpired),
                "expired": len(expired),
                "unknown": len(unknown),
            },
        },
        "skipped_courses": skipped,
    }


def collect(headed: bool = False, login_timeout: int | None = None, keep_open: bool = False) -> dict[str, Any]:
    """登录 → 课表 → 课程 → 作业考试，返回汇总数据（同时写入 summary.json）。"""
    session: Session = ensure_session(force_headed=headed, login_timeout=login_timeout)
    try:
        page = session.page
        try:
            page.goto(config.SPACE_URL, wait_until="domcontentloaded")
        except Exception:
            pass
        page.wait_for_timeout(3000)
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        for tip in ("我知道了", "以后再说", "关闭"):
            try:
                loc = page.get_by_text(tip, exact=True).first
                if loc.count() and loc.is_visible():
                    loc.click(timeout=1500)
            except Exception:
                pass

        try:
            profile = page.evaluate(PROFILE_JS)
        except Exception:
            profile = {"name": "", "school": ""}
        if not profile.get("name") or not profile.get("school"):
            try:
                import re as _re

                body = page.inner_text("body")
                m = _re.search(r"([^\s\n]{2,40}\((?:本科生院|研究生院)\)(?:\(学生\))?)", body)
                if m and not profile.get("school"):
                    profile["school"] = m.group(1)
            except Exception:
                pass
        log(f"当前用户：{profile.get('name') or '未知'} / {profile.get('school') or '未知'}")

        try:
            timetable = scraper.scrape_timetable(page)
        except Exception as exc:
            log(f"课表抓取失败：{exc}")
            timetable = {"semester": "", "week": "", "days": [], "blocks_count": 0}
        log(f"课表：{len(timetable.get('days') or [])} 天，{timetable.get('blocks_count', 0)} 个课程块")

        try:
            courses = scraper.scrape_courses(page)
        except Exception as exc:
            log(f"课程抓取失败：{exc}")
            courses = []
        log(f"课程：{len(courses)} 门")

        task_results = []
        for i, c in enumerate(courses, 1):
            log(f"[{i}/{len(courses)}] 抓取《{c.get('name')}》作业考试……")
            try:
                task_results.append(scraper.scrape_course_tasks(page, c))
            except Exception as exc:
                log(f"  《{c.get('name')}》抓取异常：{exc}")
                task_results.append({"course": c.get("name"), "tab_found": False, "tasks": [], "note": f"抓取异常：{exc}"})

        summary = build_summary(profile, timetable, courses, task_results)
        config.SUMMARY_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"已写入 {config.SUMMARY_JSON}")
        return summary
    finally:
        if not keep_open:
            session.close()


def load_summary() -> dict[str, Any] | None:
    if not config.SUMMARY_JSON.exists():
        return None
    try:
        return json.loads(config.SUMMARY_JSON.read_text(encoding="utf-8"))
    except Exception:
        return None
