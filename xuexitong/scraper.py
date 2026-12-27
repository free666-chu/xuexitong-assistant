from __future__ import annotations

import json
import re
import time
from typing import Any

from playwright.sync_api import Page

from . import config
from .browser import log

# ---------------------------------------------------------------- 通用工具


def save_debug(page: Page, name: str, text: str | None = None) -> None:
    try:
        if text is None:
            text = page.content()
        path = config.DEBUG_DIR / f"{name}.html"
        path.write_text(text, encoding="utf-8", errors="ignore")
    except Exception:
        pass


def screenshot(page: Page, name: str) -> None:
    try:
        page.screenshot(path=str(config.DEBUG_DIR / f"{name}.png"), full_page=False)
    except Exception:
        pass


def click_by_text(page: Page, label: str, min_x: int = 0, max_x: int = 10000, timeout: int = 8, mode: str = "exact") -> bool:
    """按可见文本点击页面元素（取区域内第一个命中项）。mode: exact / startswith / contains"""
    js = """([label, minX, maxX, mode]) => {
        const norm = s => (s || '').replace(/\\s+/g, '');
        const target = norm(label);
        for (const el of document.querySelectorAll('a,div,li,span,p,button,td')) {
            const t = norm(el.innerText);
            if (!t) continue;
            let hit = false;
            if (mode === 'contains') hit = t.includes(target);
            else if (mode === 'startswith') hit = t.startsWith(target);
            else hit = t === target;
            if (!hit) continue;
            if (t.length > target.length + 8) continue;
            const r = el.getBoundingClientRect();
            if (r.width < 16 || r.height < 8) continue;
            if (r.x < minX || r.x > maxX) continue;
            if (r.y < 60) continue;
            return {x: r.x + r.width / 2, y: r.y + r.height / 2};
        }
        return null;
    }"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            box = page.evaluate(js, [label, min_x, max_x, mode])
        except Exception:
            box = None
        if box:
            try:
                page.mouse.click(box["x"], box["y"])
                return True
            except Exception:
                pass
        page.wait_for_timeout(600)
    return False


def scroll_main(page: Page, times: int = 3) -> None:
    """滚动主内容区，触发懒加载列表。"""
    js = """() => {
        const all = Array.from(document.querySelectorAll('div,ul,section'));
        let best = null, bestArea = 0;
        for (const el of all) {
            const st = getComputedStyle(el);
            if (!/(auto|scroll)/.test(st.overflowY)) continue;
            if (el.scrollHeight - el.clientHeight < 40) continue;
            const r = el.getBoundingClientRect();
            const area = r.width * r.height;
            if (area > bestArea) { bestArea = area; best = el; }
        }
        if (best) { best.scrollTop = best.scrollHeight; return true; }
        window.scrollTo(0, document.body.scrollHeight);
        return false;
    }"""
    for _ in range(times):
        try:
            page.evaluate(js)
        except Exception:
            pass
        page.wait_for_timeout(700)


def wait_any_text(page: Page, texts: list[str], timeout: int = 20) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            body = page.inner_text("body")
        except Exception:
            body = ""
        if any(t in body for t in texts):
            return True
        page.wait_for_timeout(600)
    return False


# ---------------------------------------------------------------- 个人空间 / 课表

TIMETABLE_JS = r"""
() => {
  const norm = s => (s || '').replace(/\u00a0/g, ' ').replace(/[ \t]+/g, ' ').trim();
  const DAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
  const out = { headers: [], rows: [], blocks: [], semester: '', week: '', raw: '' };
  const bodyText = document.body.innerText || '';
  out.raw = bodyText.slice(0, 4000);

  const sm = bodyText.match(/(\d{4}-\d{4})\s*学年\s*第?\s*([0-9一二三四五六七八九十]+)\s*学期/);
  if (sm) out.semester = sm[1] + ' 第' + sm[2] + '学期';
  const wm = bodyText.match(/第\s*(\d+)\s*周/);
  if (wm) out.week = wm[1];

  for (const el of document.querySelectorAll('div,th,td,span,li,a')) {
    if (el.children.length > 3) continue;
    const t = norm(el.innerText);
    const m = t.match(/^(周一|周二|周三|周四|周五|周六|周日)\s*(\d{1,2}-\d{1,2})?$/);
    if (!m) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 30 || r.height < 12 || r.width > 260) continue;
    out.headers.push({ day: m[1], date: m[2] || '', x: Math.round(r.x + r.width / 2), y: Math.round(r.y), w: Math.round(r.width) });
  }
  out.headers.sort((a, b) => a.x - b.x);

  for (const el of document.querySelectorAll('div,td,li,span')) {
    if (el.children.length > 3) continue;
    const t = norm(el.innerText).replace(/\n/g, ' ');
    const m = t.match(/^(\d{1,2})\s+(\d{2}:\d{2})\s+(\d{2}:\d{2})$/);
    if (!m) continue;
    const r = el.getBoundingClientRect();
    if (r.height < 12) continue;
    out.rows.push({ period: parseInt(m[1], 10), start: m[2], end: m[3], top: Math.round(r.top), bottom: Math.round(r.bottom) });
  }
  out.rows.sort((a, b) => a.period - b.period);

  const seen = new Set();
  for (const el of document.querySelectorAll('div,li,a,td,span')) {
    const raw = el.innerText || '';
    if (!raw.includes('@')) continue;
    const t = norm(raw);
    if (t.length > 90) continue;
    let childHas = false;
    for (const ch of el.children) {
      if ((ch.innerText || '').includes('@')) { childHas = true; break; }
    }
    if (childHas) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 40 || r.height < 20) continue;
    if (r.top < 60) continue;
    let bg = '';
    let box = el;
    for (let i = 0; i < 5 && box; i++) {
      const c = getComputedStyle(box).backgroundColor || '';
      if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') { bg = c; break; }
      box = box.parentElement;
    }
    const key = t + '|' + Math.round(r.x) + '|' + Math.round(r.top);
    if (seen.has(key)) continue;
    seen.add(key);
    const idx = t.indexOf('@');
    let name = t.slice(0, idx).trim();
    let room = t.slice(idx + 1).trim();
    const parts = t.split('@');
    if (parts.length > 1) { name = parts[0].trim(); room = parts[1].trim(); }
    out.blocks.push({
      text: t, name: name, room: room, bg: bg,
      x: Math.round(r.x + r.width / 2), top: Math.round(r.top), bottom: Math.round(r.bottom),
      w: Math.round(r.width), h: Math.round(r.height),
    });
  }
  return out;
}
"""


def scrape_timetable(page: Page) -> dict[str, Any]:
    for _ in range(3):
        try:
            data = page.evaluate(TIMETABLE_JS)
        except Exception as exc:
            log(f"课表解析异常：{exc}")
            data = None
        if data and data.get("blocks"):
            break
        page.wait_for_timeout(1500)
    else:
        save_debug(page, "timetable_failed")
        screenshot(page, "timetable_failed")
        return {"semester": "", "week": "", "days": [], "blocks": []}

    headers = data.get("headers") or []
    if not headers:
        headers = [{"day": d, "date": "", "x": 0} for d in ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]]

    rows = data.get("rows") or []
    xs = [h["x"] for h in headers]
    days = []
    for i in range(7):
        day_name = headers[i]["day"] if i < len(headers) else f"周{'一二三四五六日'[i]}"
        date = headers[i].get("date", "") if i < len(headers) else ""
        days.append({"weekday": day_name, "date": date, "courses": []})

    def day_index(cx: int) -> int:
        if not xs:
            return 0
        return min(range(len(xs)), key=lambda i: abs(xs[i] - cx))

    def period_span(top: int, bottom: int) -> list[int]:
        if not rows:
            return [0, 0]
        start = None
        end = None
        for r in rows:
            if start is None and top <= r["bottom"] + 6:
                start = r["period"]
            if bottom >= r["top"] - 6:
                end = r["period"]
        start = start or rows[0]["period"]
        end = end or start
        if end < start:
            end = start
        return [start, end]

    for b in data["blocks"]:
        idx = day_index(b["x"])
        span = period_span(b["top"], b["bottom"])
        item = {
            "name": b["name"],
            "room": b["room"],
            "color": b["bg"],
            "start": span[0],
            "end": span[1],
            "start_time": "",
            "end_time": "",
        }
        for r in rows:
            if r["period"] == span[0]:
                item["start_time"] = r["start"]
            if r["period"] == span[1]:
                item["end_time"] = r["end"]
        days[idx]["courses"].append(item)

    for d in days:
        d["courses"].sort(key=lambda c: c["start"])

    periods = sorted({r["period"] for r in rows}) or list(range(1, 13))
    period_times = {}
    for r in rows:
        period_times[str(r["period"])] = f'{r["start"]}-{r["end"]}'

    return {
        "semester": data.get("semester", ""),
        "week": data.get("week", ""),
        "days": days,
        "periods": periods,
        "period_times": period_times,
        "blocks_count": len(data["blocks"]),
    }


# ---------------------------------------------------------------- 课程列表

COURSES_JS = r"""
() => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href]')) {
    const href = a.href || '';
    const m = href.match(/courseid=(\d+)/i);
    const c = href.match(/clazzid=(\d+)/i);
    if (!m || !c) continue;
    const key = m[1] + '_' + c[1];
    if (seen.has(key)) continue;
    let el = a, best = a;
    for (let i = 0; i < 7; i++) {
      if (!el.parentElement) break;
      el = el.parentElement;
      const t = (el.innerText || '').trim();
      if (t.length > 420) break;
      best = el;
    }
    seen.add(key);
    out.push({ courseid: m[1], clazzid: c[1], href: href, text: (best.innerText || '').trim() });
  }
  return out;
}
"""


def _parse_course_text(text: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in (text or "").split("\n") if ln.strip()]
    name = ""
    for ln in lines:
        if re.search(r"任务点进度|开课时间|安徽|大学|老师|教师|学分|学期", ln):
            continue
        if len(ln) >= 2:
            name = ln
            break
    percent = None
    progress = ""
    pm = re.search(r"任务点进度\s*[:：]?\s*(\d+)\s*/\s*(\d+)", text)
    if pm:
        progress = f"{pm.group(1)}/{pm.group(2)}"
        done, total = int(pm.group(1)), int(pm.group(2))
        percent = round(done * 100 / total) if total else 0
    else:
        pm2 = re.search(r"(\d{1,3})\s*%", text)
        if pm2:
            percent = int(pm2.group(1))
    teacher = ""
    tm = re.search(r"(?:教师|老师)\s*[:：]\s*(\S+)", text)
    if tm:
        teacher = tm.group(1)
    return {"name": name, "progress": progress, "percent": percent, "teacher": teacher, "raw": text}


def scrape_courses(page: Page) -> list[dict[str, Any]]:
    clicked = click_by_text(page, "课程", max_x=320)
    if not clicked:
        log("未找到左侧『课程』入口，尝试直接加载课程页")
    page.wait_for_timeout(3500)
    save_debug(page, "courses_page")

    try:
        cards = page.evaluate(COURSES_JS) or []
    except Exception:
        cards = []

    courses: list[dict[str, Any]] = []
    seen_name = set()
    for card in cards:
        info = _parse_course_text(card.get("text", ""))
        name = info["name"]
        if not name or name in seen_name:
            continue
        seen_name.add(name)
        info.update(
            {
                "courseid": card.get("courseid"),
                "clazzid": card.get("clazzid"),
                "href": card.get("href"),
            }
        )
        courses.append(info)

    if not courses:
        courses = _courses_from_api(page)
    return courses


def _courses_from_api(page: Page) -> list[dict[str, Any]]:
    try:
        raw = page.evaluate(
            """async () => {
                const r = await fetch('https://mooc1-api.chaoxing.com/mycourse/backclazzdata?view=json&rss=1', {credentials:'include'});
                return await r.text();
            }"""
        )
        data = json.loads(raw)
    except Exception as exc:
        log(f"课程接口兜底失败：{exc}")
        return []

    out = []
    for ch in data.get("channelList", []) or []:
        content = ch.get("content") or {}
        clazzid = content.get("id") or ch.get("clazzid")
        course = content.get("course") or {}
        for c in course.get("data", []) or []:
            out.append(
                {
                    "name": c.get("name", ""),
                    "courseid": c.get("id"),
                    "clazzid": clazzid,
                    "href": f"https://mooc1.chaoxing.com/mycourse/studentcourse?courseId={c.get('id')}&clazzid={clazzid}",
                    "progress": "",
                    "percent": None,
                    "teacher": c.get("teacherfactor", ""),
                    "raw": "",
                }
            )
    return out


# ---------------------------------------------------------------- 作业 / 考试任务

TASKS_JS = r"""
() => {
  const items = [];
  const boxes = [];
  for (const el of document.querySelectorAll('div,li,section,article,tr,dd')) {
    const t = el.innerText || '';
    if (!t.includes('截止时间')) continue;
    if (t.length > 700) continue;
    let hasInner = false;
    for (const ch of el.children) {
      const ct = ch.innerText || '';
      if (ct.includes('截止时间') && ct.length <= 700) { hasInner = true; break; }
    }
    if (hasInner) continue;
    boxes.push(el);
  }
  const seen = new Set();
  for (const start of boxes) {
    let el = start;
    for (let i = 0; i < 6 && el.parentElement; i++) {
      const p = el.parentElement;
      const pt = p.innerText || '';
      if (pt.length > 700) break;
      if ((pt.match(/截止时间/g) || []).length > 1) break;
      el = p;
    }
    const text = (el.innerText || '').replace(/\u00a0/g, ' ').trim();
    if (!text || seen.has(text)) continue;
    seen.add(text);
    const rm = text.match(/截止时间\s*[:：]\s*([^\n]{2,40})/);
    items.push({ text: text, deadline_text: rm ? rm[1].trim() : '', box: Math.round(el.getBoundingClientRect().top) });
  }
  items.sort((a, b) => a.box - b.box);
  return items;
}
"""

STATUS_WORDS = {
    "未交", "已完成", "待批阅", "未开始", "已过期", "已结束", "已提交", "去完成", "查看详情",
    "未完成", "进行中", "已批阅", "待完成", "重做", "查看", "已完成，待批阅", "答题", "进入考试",
    "签到", "作业", "考试", "测验", "讨论", "任务", "开始答题", "继续答题", "查看成绩",
}


def parse_deadline(text: str, now: float | None = None) -> float | None:
    """把学习通的截止时间文本解析成本地时间戳（秒）。"""
    if not text:
        return None
    text = text.replace(" ", "")
    m = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?\s*(\d{1,2})[:：](\d{2})", text)
    if m:
        y, mo, d, h, mi = (int(x) for x in m.groups())
    else:
        m = re.search(r"(\d{1,2})[月\-/](\d{1,2})日?\s*(\d{1,2})[:：](\d{2})", text)
        if not m:
            return None
        mo, d, h, mi = (int(x) for x in m.groups())
        import datetime as _dt

        now_dt = _dt.datetime.fromtimestamp(now or time.time())
        year = now_dt.year
        try:
            cand = _dt.datetime(year, mo, d, h, mi)
        except ValueError:
            return None
        if (now_dt - cand).days > 60:
            try:
                cand = _dt.datetime(year + 1, mo, d, h, mi)
            except ValueError:
                return None
        y = cand.year
    import datetime as _dt

    try:
        return _dt.datetime(y, mo, d, h, mi).timestamp()
    except ValueError:
        return None


def _guess_title(lines: list[str], deadline_text: str) -> str:
    cands = []
    for ln in lines:
        s = ln.strip()
        if not s or "截止时间" in s:
            continue
        if s in STATUS_WORDS:
            continue
        if re.fullmatch(r"[\d\s:：/\-\.年月日]+", s):
            continue
        if len(s) > 60:
            continue
        cands.append(s)
    if not cands:
        return ""
    cands.sort(key=lambda s: (-len(s),))
    return cands[0]


def _guess_type(text: str) -> str:
    for kw, name in (
        ("考试", "考试"),
        ("作业", "作业"),
        ("签到", "签到"),
        ("测验", "测验"),
        ("讨论", "讨论"),
        ("直播", "直播"),
        ("章节", "章节任务"),
    ):
        if kw in text:
            return name
    return "任务"


def _guess_status(text: str) -> tuple[str, bool]:
    for s in ("已完成，待批阅", "待批阅", "已批阅", "已完成", "已提交", "已交"):
        if s in text:
            return s, True
    for s in ("未交", "未完成", "未开始", "去完成", "开始答题", "继续答题"):
        if s in text:
            return s, False
    return "", False


def scrape_course_tasks(page: Page, course: dict[str, Any]) -> dict[str, Any]:
    href = course.get("href") or ""
    result = {"course": course["name"], "tab_found": False, "tasks": [], "note": ""}
    if not href:
        result["note"] = "缺少课程链接"
        return result

    try:
        page.goto(href, wait_until="domcontentloaded")
    except Exception as exc:
        result["note"] = f"打开课程失败：{exc}"
        return result

    page.wait_for_timeout(2500)
    for sel in ("text=我知道了", "text=知道了", ".popup-close", ".close-btn"):
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=1500)
        except Exception:
            pass

    if not wait_any_text(page, ["任务中心", "作业考试"], timeout=12):
        result["note"] = "未找到任务中心"
        save_debug(page, f"course_{course.get('courseid')}_no_task_center")
        return result

    ok = click_by_text(page, "作业考试", min_x=300, timeout=8, mode="startswith")
    if not ok:
        result["note"] = "该课程没有『作业考试』选项，已跳过"
        return result

    result["tab_found"] = True
    page.wait_for_timeout(2500)
    for _ in range(3):
        items = page.evaluate(TASKS_JS) or []
        if items:
            break
        page.wait_for_timeout(1500)

    scroll_main(page, times=3)
    items = page.evaluate(TASKS_JS) or items

    save_debug(page, f"course_{course.get('courseid')}_tasks")
    screenshot(page, f"course_{course.get('courseid')}_tasks")

    now = time.time()
    for it in items:
        text = it.get("text", "")
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        title = _guess_title(lines, it.get("deadline_text", ""))
        if not title:
            continue
        ts = parse_deadline(it.get("deadline_text") or text, now)
        status, done = _guess_status(text)
        result["tasks"].append(
            {
                "course": course["name"],
                "courseid": course.get("courseid"),
                "title": title,
                "type": _guess_type(text),
                "status": status,
                "done": done,
                "deadline_text": it.get("deadline_text", ""),
                "deadline_ts": ts,
            }
        )

    if not result["tasks"]:
        result["note"] = "作业考试列表为空"
    return result
