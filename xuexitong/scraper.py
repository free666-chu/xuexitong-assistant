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


# 新版课表页地址（空间页里「课表」应用的入口）
KB_SCHEDULE_URL = "https://kb.chaoxing.com/res/pc/curriculum/schedule.html"


def _extract_s_hash(page: Page) -> str:
    """从空间页 HTML 里提取 SSO 参数 s（32 位 hex），用于访问课表页。"""
    try:
        html = page.content()
        m = re.search(r"s=([0-9a-fA-F]{32})", html)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


# 新版课表页（kb.chaoxing.com/res/pc/curriculum/schedule.html）解析：返回 JSON 字符串
TIMETABLE_JS_NEW = r"""
() => {
  const result = { semester: '', week: '', days: [], periods: [], blocks: [] };
  const bodyText = document.body.innerText || '';
  const sm = bodyText.match(/(\d{4}-\d{4})\s*第?\s*([0-9一二三四五六七八九十]+)\s*学期/);
  if (sm) result.semester = sm[1] + ' 第' + sm[2] + '学期';
  const wm = bodyText.match(/第\s*(\d+)\s*周/);
  if (wm) result.week = wm[1];

  const head = document.querySelector('#scheduleHead');
  if (head) {
    const weeks = Array.from(head.querySelectorAll('th .week'));
    const dates = Array.from(head.querySelectorAll('th .weekdate'));
    weeks.forEach((w, i) => {
      result.days.push({
        weekday: (w.innerText || '').trim(),
        date: dates[i] ? (dates[i].innerText || '').trim() : ''
      });
    });
  }

  const tbl = document.querySelector('#scheduleTable');
  if (tbl) {
    const rows = Array.from(tbl.querySelectorAll('tbody tr'));
    rows.forEach(tr => {
      const idxEl = tr.querySelector('.sIndex');
      const idx = (idxEl ? (idxEl.innerText || '') : '').trim();
      if (!/^\d+$/.test(idx)) return;
      const times = Array.from(tr.querySelectorAll('.stime')).map(e => (e.innerText || '').trim());
      const period = parseInt(idx, 10);
      result.periods.push({ period, start: times[0] || '', end: times[1] || '' });
      const cells = Array.from(tr.querySelectorAll('td')).filter(td => {
        const cls = td.className || '';
        return /(^|\s)col[1-7](\s|$)/.test(cls);
      });
      cells.forEach((td, ci) => {
        const rowspan = td.getAttribute('rowspan');
        const span = rowspan ? parseInt(rowspan, 10) : 1;
        const raw = (td.innerText || '').replace(/\s+/g, ' ').trim();
        if (!raw || raw.indexOf('@') < 0) return;
        const at = raw.indexOf('@');
        const name = raw.slice(0, at).trim();
        const room = raw.slice(at + 1).trim();
        if (!name && !room) return;
        result.blocks.push({ day: ci + 1, period, span, name, room });
      });
    });
  }
  return JSON.stringify(result);
}
"""


def scrape_timetable(page: Page) -> dict[str, Any]:
    # 新版课表已从空间首页移到 kb.chaoxing.com 的 schedule 页，先导航过去
    s = _extract_s_hash(page)
    url = KB_SCHEDULE_URL + (f"?s={s}" if s else "")
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
    except Exception as exc:  # noqa: BLE001
        log(f"课表页打开失败：{exc}")

    raw = None
    for _ in range(3):
        try:
            raw = page.evaluate(TIMETABLE_JS_NEW)
        except Exception as exc:
            log(f"课表解析异常：{exc}")
            raw = None
        if isinstance(raw, str) and raw.strip():
            break
        page.wait_for_timeout(1500)

    if not isinstance(raw, str) or not raw.strip():
        save_debug(page, "timetable_failed")
        screenshot(page, "timetable_failed")
        return {"semester": "", "week": "", "days": [], "blocks": []}

    try:
        data = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        log(f"课表 JSON 解析失败：{exc}")
        return {"semester": "", "week": "", "days": [], "blocks": []}

    periods = data.get("periods") or []
    period_times = {str(p["period"]): f'{p["start"]}-{p["end"]}' for p in periods if p.get("period")}

    days = []
    for d in (data.get("days") or [])[:7]:
        days.append({"weekday": d.get("weekday", ""), "date": d.get("date", ""), "courses": []})

    for b in data.get("blocks", []):
        di = (b.get("day") or 1) - 1
        if di < 0 or di >= len(days):
            continue
        p0 = int(b.get("period") or 1)
        span = int(b.get("span") or 1)
        p1 = p0 + span - 1
        start_time = (period_times.get(str(p0), "").split("-") + [""])[0]
        end_time = (period_times.get(str(p1), "").split("-") + [""])[-1]
        days[di]["courses"].append(
            {
                "name": b.get("name", ""),
                "room": b.get("room", ""),
                "color": "",
                "start": p0,
                "end": p1,
                "start_time": start_time,
                "end_time": end_time,
            }
        )

    for d in days:
        d["courses"].sort(key=lambda c: c["start"])

    return {
        "semester": data.get("semester", ""),
        "week": data.get("week", ""),
        "days": days,
        "periods": [p["period"] for p in periods if p.get("period")] or list(range(1, 13)),
        "period_times": period_times,
        "blocks_count": len(data.get("blocks", [])),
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


# 新版学习通（fanyav3）课程入口链接模板
COURSE_ENTRY_URL = (
    "https://mooc1-2.chaoxing.com/mooc-ans/visit/stucoursemiddle"
    "?courseid={courseid}&clazzid={clazzid}&vc=1&cpi={cpi}&ismooc2=1&v=2"
)

# 从新版课程列表页（visit/interaction）提取课程链接
COURSES_JS_NEW = r"""
() => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href]')) {
    const href = a.href || '';
    const m = href.match(/courseid=(\d+)/i);
    const c = href.match(/clazzid=(\d+)/i);
    const p = href.match(/cpi=(\d+)/i);
    if (!m || !c) continue;
    const key = m[1] + '_' + c[1];
    if (seen.has(key)) continue;
    const name = (a.innerText || '').trim().split('\n')[0].trim();
    if (!name || name.length > 40) continue;
    seen.add(key);
    out.push({ name, courseid: m[1], clazzid: c[1], cpi: p ? p[1] : '', href });
  }
  return out;
}
"""


def scrape_courses(page: Page) -> list[dict[str, Any]]:
    """新版学习通：课程列表优先走接口（返回带 cpi 的新课程入口链接）。"""
    courses = _courses_from_api(page)
    if courses:
        return courses

    # 兜底：从课程列表页抓新链接
    try:
        page.goto("https://mooc1-2.chaoxing.com/visit/interaction", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        cards = page.evaluate(COURSES_JS_NEW) or []
    except Exception:
        cards = []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in cards:
        name = (card.get("name") or "").strip()
        cid = str(card.get("courseid") or "")
        clz = str(card.get("clazzid") or "")
        key = f"{cid}_{clz}"
        if not name or key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "name": name,
                "courseid": cid,
                "clazzid": clz,
                "cpi": card.get("cpi") or "",
                "href": card.get("href") or "",
                "progress": "",
                "percent": None,
                "teacher": "",
                "raw": "",
            }
        )
    return out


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
        log(f"课程接口失败：{exc}")
        return []

    out = []
    for ch in data.get("channelList", []) or []:
        content = ch.get("content") or {}
        clazzid = content.get("id") or ch.get("clazzid")
        cpi = ch.get("cpi") or content.get("cpi") or ""
        course = content.get("course") or {}
        for c in course.get("data", []) or []:
            cid = c.get("id")
            if not cid:
                continue
            out.append(
                {
                    "name": c.get("name", ""),
                    "courseid": cid,
                    "clazzid": clazzid,
                    "cpi": cpi,
                    "href": COURSE_ENTRY_URL.format(courseid=cid, clazzid=clazzid, cpi=cpi),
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


def _find_frame(page: Page, keyword: str):
    for fr in page.frames:
        if keyword in (fr.url or ""):
            return fr
    return None


def _wait_frame(page: Page, keyword: str, timeout: int = 12):
    deadline = time.time() + timeout
    while time.time() < deadline:
        fr = _find_frame(page, keyword)
        if fr is not None:
            return fr
        page.wait_for_timeout(500)
    return None


def _click_text_in(frame_or_page, text: str, *, exact: bool = False, timeout: int = 5000) -> bool:
    try:
        loc = frame_or_page.get_by_text(text, exact=exact).first
        if loc.count():
            loc.click(timeout=timeout)
            return True
    except Exception:
        pass
    return False


def parse_remaining(text: str) -> int | None:
    """把「剩余X天Y小时Z分钟」解析成秒数。"""
    if not text:
        return None
    m = re.search(r"剩余\s*(\d+)\s*天\s*(\d+)\s*小时\s*(\d+)\s*分钟", text)
    if m:
        return int(m.group(1)) * 86400 + int(m.group(2)) * 3600 + int(m.group(3)) * 60
    m = re.search(r"剩余\s*(\d+)\s*小时\s*(\d+)\s*分钟", text)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60
    m = re.search(r"剩余\s*(\d+)\s*天\s*(\d+)\s*小时", text)
    if m:
        return int(m.group(1)) * 86400 + int(m.group(2)) * 3600
    m = re.search(r"剩余\s*(\d+)\s*小时", text)
    if m:
        return int(m.group(1)) * 3600
    m = re.search(r"剩余\s*(\d+)\s*分钟", text)
    if m:
        return int(m.group(1)) * 60
    return None


# 从新版 work/list（作业）与 exam-list（考试）iframe 提取条目
EXTRACT_TASKS_JS = r"""
() => {
  const out = [];
  const seen = new Set();
  for (const rc of document.querySelectorAll('div.right-content')) {
    const t = (rc.querySelector('.overHidden2') || {}).innerText || '';
    const s = (rc.querySelector('.status') || {}).innerText || '';
    const container = rc.parentElement || rc;
    const norm = (container.innerText || '').replace(/\s+/g, ' ');
    const m = norm.match(/剩余[^,;，；。]{0,25}/);
    const title = t.trim();
    if (!title) continue;
    const key = title + '|' + s.trim();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ title, status: s.trim(), remaining: m ? m[0].trim() : '' });
  }
  return out;
}
"""


def _extract_tasks(frame, type_name: str, now: float) -> list[dict[str, Any]]:
    try:
        items = frame.evaluate(EXTRACT_TASKS_JS) or []
    except Exception:
        items = []
    tasks: list[dict[str, Any]] = []
    for it in items:
        title = (it.get("title") or "").strip()
        status = (it.get("status") or "").strip()
        remaining_text = (it.get("remaining") or "").strip()
        if not title:
            continue
        remaining_sec = parse_remaining(remaining_text)
        done = bool(status) and status not in ("未交", "未完成", "未开始", "去完成")
        if remaining_sec is not None:
            deadline_ts = now + remaining_sec
        elif not done and status != "未开始":
            # 未交但没有剩余时间 = 已过期的作业/考试
            deadline_ts = now - 1
        else:
            deadline_ts = None
        tasks.append(
            {
                "title": title,
                "type": type_name,
                "status": status,
                "done": done,
                "deadline_text": remaining_text,
                "deadline_ts": deadline_ts,
            }
        )
    return tasks


def scrape_course_tasks(page: Page, course: dict[str, Any]) -> dict[str, Any]:
    href = course.get("href") or ""
    result = {"course": course["name"], "tab_found": False, "tasks": [], "note": ""}
    if not href:
        result["note"] = "缺少课程链接"
        return result

    # 1) 打开新版课程入口
    try:
        page.goto(href, wait_until="domcontentloaded")
    except Exception as exc:
        result["note"] = f"打开课程失败：{exc}"
        return result
    page.wait_for_timeout(6000)

    # 2) 登录失效检测
    try:
        for fr in page.frames:
            if "passport" in (fr.url or ""):
                result["note"] = "登录已失效：课程页跳转到 passport 登录，请重新登录学习通"
                save_debug(page, f"course_{course.get('courseid')}_passport")
                return result
    except Exception:
        pass

    # 3) 在课程门户 iframe 里点「回到旧版」，切回经典课程页
    portal = _wait_frame(page, "studentCourse", timeout=10)
    if portal is None:
        result["note"] = "未找到课程门户 iframe（可能登录失效或页面结构变化）"
        save_debug(page, f"course_{course.get('courseid')}_no_portal")
        return result
    if not _click_text_in(portal, "回到旧版"):
        result["note"] = "未找到「回到旧版」按钮"
        return result
    page.wait_for_timeout(6000)

    result["tab_found"] = True
    now = time.time()

    # 4) 作业
    try:
        _click_text_in(page, "作业", exact=True)
        wf = _wait_frame(page, "work/list", timeout=10)
        if wf is not None:
            for it in _extract_tasks(wf, "作业", now):
                it.update({"course": course["name"], "courseid": course.get("courseid")})
                result["tasks"].append(it)
            save_debug(page, f"course_{course.get('courseid')}_tasks")
    except Exception as exc:  # noqa: BLE001
        log(f"  《{course.get('name')}》作业抓取异常：{exc}")

    # 5) 考试
    try:
        _click_text_in(page, "考试", exact=True)
        ef = _wait_frame(page, "exam-list", timeout=10)
        if ef is not None:
            for it in _extract_tasks(ef, "考试", now):
                it.update({"course": course["name"], "courseid": course.get("courseid")})
                result["tasks"].append(it)
    except Exception as exc:  # noqa: BLE001
        log(f"  《{course.get('name')}》考试抓取异常：{exc}")

    if not result["tasks"]:
        result["note"] = "作业/考试列表为空"
    return result
