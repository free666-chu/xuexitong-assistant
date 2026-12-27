from __future__ import annotations

import hashlib
import html
import re
import time
from typing import Any

from . import config

PALETTE = [
    "#2f9e6e", "#e2725b", "#4a90e2", "#3fb0ac", "#c98a2b",
    "#7a6ff0", "#d95f9a", "#5b8def", "#43a047", "#ef6c57",
]


def esc(text: Any) -> str:
    return html.escape("" if text is None else str(text))


def _course_color(name: str, given: str = "") -> str:
    g = (given or "").strip()
    rgb = None
    m = re.match(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)", g)
    if m:
        rgb = tuple(float(x) for x in m.groups())
    elif re.fullmatch(r"#[0-9a-fA-F]{6}", g):
        rgb = tuple(int(g[i:i + 2], 16) for i in (1, 3, 5))
    if rgb:
        r, gg, b = rgb
        lum = (0.299 * r + 0.587 * gg + 0.114 * b) / 255
        if 0.12 < lum < 0.70:
            return f"rgb({int(r)},{int(gg)},{int(b)})"
    digest = hashlib.md5((name or "").encode("utf-8")).hexdigest()
    return PALETTE[int(digest[:6], 16) % len(PALETTE)]


def _period_label(period: int, times: dict) -> str:
    t = times.get(str(period), "")
    return f'<div class="pnum">{period}</div><div class="ptime">{esc(t).replace("-", "<br>")}</div>'


def timetable_fragment(summary: dict) -> str:
    tt = summary.get("timetable") or {}
    days = tt.get("days") or []
    if not days or not any(d.get("courses") for d in days):
        return '<div class="empty">暂无课表数据（可能本周无课，或需要登录后重新抓取）</div>'

    periods = tt.get("periods") or list(range(1, 13))
    times = tt.get("period_times") or {}
    max_period = max(periods)
    max_used = max((int(c.get("end") or 1) for d in days for c in d.get("courses", [])), default=0)
    max_period = min(max_period, max(8, max_used + 1))

    occupied: dict[tuple[int, int], Any] = {}
    for di, day in enumerate(days[:7]):
        for c in day.get("courses", []):
            s = int(c.get("start") or 1)
            e = int(c.get("end") or s)
            s = max(1, min(s, max_period))
            e = max(s, min(e, max_period))
            occupied[(s, di)] = c
            for p in range(s + 1, e + 1):
                occupied[(p, di)] = "skip"

    head = ['<div class="tt-corner" style="grid-row:1;grid-column:1">节次</div>']
    for di, day in enumerate(days[:7]):
        head.append(
            f'<div class="tt-day" style="grid-row:1;grid-column:{di + 2}"><div class="wd">{esc(day.get("weekday"))}</div>'
            f'<div class="dt">{esc(day.get("date"))}</div></div>'
        )

    body = []
    for p in range(1, max_period + 1):
        body.append(f'<div class="tt-time" style="grid-row:{p + 1};grid-column:1">{_period_label(p, times)}</div>')
        for di in range(7):
            key = (p, di)
            val = occupied.get(key)
            if val == "skip":
                continue
            if not val:
                body.append(f'<div class="tt-cell empty-cell" style="grid-row:{p + 1};grid-column:{di + 2}"></div>')
                continue
            span = int(val.get("end") or p) - int(val.get("start") or p) + 1
            color = _course_color(val.get("name", ""), val.get("color", ""))
            room = val.get("room", "")
            body.append(
                f'<div class="tt-cell has-course" style="grid-row:{p + 1} / span {span};grid-column:{di + 2};--c:{esc(color)}">'
                f'<div class="cname">{esc(val.get("name"))}</div>'
                f'<div class="croom">{("@" + esc(room)) if room else ""}</div>'
                f"</div>"
            )

    semester = tt.get("semester") or ""
    week = tt.get("week") or ""
    caption = " ".join(x for x in [semester, f"第{week}周" if week else ""] if x)

    def _span_text(c: dict) -> str:
        st = c.get("start_time") or ""
        et = c.get("end_time") or ""
        if st and et:
            return f"{st}-{et}"
        a = times.get(str(c.get("start")), "")
        b = times.get(str(c.get("end")), "")
        if a and b:
            return f"{a.split('-')[0]}-{b.split('-')[-1]}"
        return ""

    day_cards = []
    for day in days[:7]:
        items = []
        for c in day.get("courses", []):
            color = _course_color(c.get("name", ""), c.get("color", ""))
            room = f'<span class="rm">@{esc(c.get("room"))}</span>' if c.get("room") else ""
            items.append(
                f'<li style="border-left-color:{esc(color)}"><b>{esc(c.get("name"))}</b> '
                f'<span class="rng">{esc(_span_text(c))}</span> {room}</li>'
            )
        if not items:
            items.append('<li class="none">无课</li>')
        day_cards.append(
            f'<div class="tt-daycard"><div class="dh"><span>{esc(day.get("weekday"))}</span>'
            f'<span>{esc(day.get("date"))}</span></div><ul>{"".join(items)}</ul></div>'
        )

    return f"""
    <div class="tt-wrap">
      <div class="tt-caption">{esc(caption)}</div>
      <div class="tt-grid" style="grid-template-columns: 78px repeat(7, minmax(0,1fr));">
        {''.join(head)}
        {''.join(body)}
      </div>
      <div class="tt-list">{''.join(day_cards)}</div>
    </div>"""


def courses_fragment(summary: dict) -> str:
    courses = summary.get("courses") or []
    if not courses:
        return '<div class="empty">暂未抓取到课程</div>'
    cards = []
    for c in courses:
        pct = c.get("percent")
        pct = 0 if pct is None else int(pct)
        state = "已完成" if c.get("finished") else "未完成"
        klass = "done" if c.get("finished") else "todo"
        cards.append(
            f"""
        <div class="course-card {klass}">
          <div class="course-top">
            <div class="course-name">{esc(c.get('name'))}</div>
            <span class="tag {klass}">{state}</span>
          </div>
          <div class="course-meta">{esc(c.get('teacher') or '')}</div>
          <div class="bar"><i style="width:{max(0, min(100, pct))}%"></i></div>
          <div class="course-foot"><span>{esc(c.get('progress') or '')}</span><span>{pct}%</span></div>
        </div>"""
        )
    return '<div class="course-grid">' + "".join(cards) + "</div>"


def _task_row(t: dict) -> str:
    ts = t.get("deadline_ts") or 0
    left = t.get("remaining_seconds")
    left = 0 if left is None else int(left)
    if left < 0:
        cls, label = "past", "已过期"
    elif left < 86400:
        cls, label = "urgent", "紧急"
    elif left < 3 * 86400:
        cls, label = "soon", "临近"
    else:
        cls, label = "normal", "待完成"
    status = t.get("status") or ("已完成" if t.get("done") else "")
    return f"""
      <div class="task {cls}" data-deadline="{int(ts)}" data-left="{left}">
        <div class="task-left">
          <div class="task-title">{esc(t.get('title'))}</div>
          <div class="task-meta">
            <span class="pill">{esc(t.get('type'))}</span>
            <span class="course">{esc(t.get('course'))}</span>
            {f'<span class="pill ghost">{esc(status)}</span>' if status else ''}
          </div>
        </div>
        <div class="task-right">
          <div class="countdown" data-role="countdown">{esc(t.get('remaining_text'))}</div>
          <div class="deadline">截止 {esc(t.get('deadline') or t.get('deadline_text') or '无')}</div>
          <div class="badge {cls}">{label}</div>
        </div>
      </div>"""


def tasks_fragment(summary: dict) -> str:
    tasks = summary.get("tasks") or {}
    unexpired = tasks.get("unexpired") or []
    expired = tasks.get("expired") or []
    unknown = tasks.get("unknown") or []

    parts = []
    parts.append(f'<h3 class="sub">未过期（{len(unexpired)}）· 按剩余时间由近及远</h3>')
    if unexpired:
        parts.append('<div class="tasks">' + "".join(_task_row(t) for t in unexpired) + "</div>")
    else:
        parts.append('<div class="empty">没有未过期的作业考试，松一口气</div>')

    if unknown:
        parts.append(f'<h3 class="sub">无截止时间（{len(unknown)}）</h3>')
        parts.append('<div class="tasks">' + "".join(_task_row(t) for t in unknown) + "</div>")

    parts.append(f'<h3 class="sub">已过期（{len(expired)}）· 最近过期在前</h3>')
    if expired:
        parts.append('<div class="tasks">' + "".join(_task_row(t) for t in expired) + "</div>")
    else:
        parts.append('<div class="empty">没有已过期的任务</div>')
    return "".join(parts)


BASE_CSS = """
:root{--blue:#2b4acb;--blue2:#5a7bfa;--bg:#f4f6fb;--line:#e6eaf5;--text:#1c2333;--muted:#7b849b;}
*{box-sizing:border-box;}
body{margin:0;background:var(--bg);color:var(--text);font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif;}
a{color:var(--blue2);text-decoration:none;}
.wrap{max-width:1240px;margin:0 auto;padding:26px 22px 60px;}
.hero{background:linear-gradient(120deg,#2b4acb,#5a7bfa 60%,#7f9cff);color:#fff;border-radius:18px;padding:22px 26px;display:flex;justify-content:space-between;align-items:center;gap:16px;box-shadow:0 10px 26px rgba(43,74,203,.18);}
.hero h1{margin:0 0 6px;font-size:21px;letter-spacing:.5px;}
.hero .who{font-size:13px;opacity:.9;}
.hero .stamp{font-size:12px;opacity:.85;text-align:right;line-height:1.7;}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:18px 0 8px;}
.stat{background:#fff;border-radius:14px;padding:16px 18px;border:1px solid var(--line);}
.stat .k{font-size:12px;color:var(--muted);}
.stat .v{font-size:26px;font-weight:700;margin-top:6px;}
.stat.warn .v{color:#e05a3a;}
.stat.ok .v{color:#2f9e6e;}
section{margin-top:22px;}
h2{font-size:17px;margin:0 0 12px;display:flex;align-items:center;gap:8px;}
h2 .dot{width:8px;height:8px;border-radius:50%;background:var(--blue2);display:inline-block;}
h3.sub{font-size:13px;color:var(--muted);font-weight:600;margin:16px 0 10px;}
.card{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px;}
.empty{background:#fff;border:1px dashed var(--line);border-radius:12px;padding:18px;color:var(--muted);font-size:13px;text-align:center;}
.hint{font-size:12.5px;color:var(--muted);margin:-4px 0 12px;}
.tt-wrap{overflow-x:auto;}
.tt-caption{font-size:12px;color:var(--muted);margin-bottom:8px;}
.tt-grid{display:grid;gap:4px;min-width:840px;grid-auto-rows:minmax(44px,auto);}
.tt-corner,.tt-day{background:#eef2fd;border-radius:8px;padding:8px 4px;text-align:center;font-size:12px;color:#3b4a70;}
.tt-day .wd{font-weight:700;}
.tt-day .dt{font-size:11px;color:#8b95ad;margin-top:2px;}
.tt-time{background:#f7f9ff;border-radius:8px;padding:4px;text-align:center;font-size:11px;color:var(--muted);}
.tt-time .pnum{font-weight:700;color:#4a5a80;font-size:12px;}
.tt-cell{background:#fbfcff;border-radius:8px;min-height:44px;border:1px solid #f0f3fb;}
.tt-cell.has-course{background:var(--c);border:none;color:#fff;padding:6px 7px;display:flex;flex-direction:column;justify-content:center;box-shadow:0 3px 10px rgba(0,0,0,.08);}
.tt-cell .cname{font-size:12px;font-weight:700;line-height:1.35;}
.tt-cell .croom{font-size:10.5px;opacity:.92;margin-top:3px;}
.course-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(258px,1fr));gap:12px;}
.course-card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 15px;}
.course-card.todo{border-left:4px solid #e5a13a;}
.course-card.done{border-left:4px solid #2f9e6e;}
.course-top{display:flex;justify-content:space-between;gap:8px;align-items:flex-start;}
.course-name{font-size:14px;font-weight:700;line-height:1.4;}
.tag{font-size:11px;padding:2px 8px;border-radius:20px;white-space:nowrap;}
.tag.todo{background:#fff4e2;color:#b8791b;}
.tag.done{background:#e8f7f0;color:#237a55;}
.course-meta{font-size:12px;color:var(--muted);margin:6px 0 10px;min-height:16px;}
.bar{height:6px;background:#eef1f8;border-radius:4px;overflow:hidden;}
.bar i{display:block;height:100%;background:linear-gradient(90deg,#5a7bfa,#2b4acb);}
.course-card.done .bar i{background:linear-gradient(90deg,#3fc08a,#2f9e6e);}
.course-foot{display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted);margin-top:6px;}
.tasks{display:flex;flex-direction:column;gap:10px;}
.task{background:#fff;border:1px solid var(--line);border-radius:14px;padding:13px 16px;display:flex;justify-content:space-between;gap:16px;align-items:center;}
.task.urgent{border-left:4px solid #e0483a;background:#fffafa;}
.task.soon{border-left:4px solid #e59a2b;}
.task.normal{border-left:4px solid #4a90e2;}
.task.past{border-left:4px solid #b9c0cf;background:#fbfbfd;opacity:.92;}
.task-title{font-size:14px;font-weight:700;line-height:1.4;}
.task-meta{display:flex;gap:8px;flex-wrap:wrap;margin-top:6px;font-size:11.5px;color:var(--muted);align-items:center;}
.pill{background:#eef2fd;color:#43548a;border-radius:20px;padding:2px 8px;}
.pill.ghost{background:#f4f5f9;color:#79839b;}
.task-right{text-align:right;min-width:186px;}
.countdown{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:.3px;}
.task.urgent .countdown{color:#d8412f;}
.task.soon .countdown{color:#d1861c;}
.task.normal .countdown{color:#2b4acb;}
.task.past .countdown{color:#98a0b3;font-size:14px;font-weight:600;}
.deadline{font-size:11.5px;color:var(--muted);margin-top:3px;}
.badge{display:inline-block;font-size:10.5px;border-radius:20px;padding:1px 8px;margin-top:5px;}
.badge.urgent{background:#fdecea;color:#c63728;}
.badge.soon{background:#fff5e3;color:#b8791b;}
.badge.normal{background:#eef2fd;color:#3f5aa6;}
.badge.past{background:#f1f2f6;color:#8b93a6;}
.foot{margin-top:28px;font-size:11.5px;color:#9aa3b7;text-align:center;line-height:1.8;}
.btn{border:none;border-radius:10px;padding:8px 16px;font-size:13px;background:#fff;color:var(--blue);cursor:pointer;font-weight:600;}
.btn:active{transform:translateY(1px);}
@media (max-width:820px){.stats{grid-template-columns:repeat(2,1fr);}.task{flex-direction:column;align-items:flex-start;}.task-right{text-align:left;}}
.mobile-nav{display:none;position:sticky;top:0;z-index:20;gap:8px;padding:8px 0;margin:10px 0 2px;background:rgba(244,246,251,.94);backdrop-filter:blur(8px);}
.mobile-nav a{flex:1;text-align:center;background:#fff;border:1px solid var(--line);border-radius:10px;padding:9px 0;font-size:13px;color:#3b4a70;font-weight:600;}
.scroll-tip{display:none;font-size:11.5px;color:#9aa3b7;margin-bottom:6px;}
.tt-list{display:none;}
.tt-daycard{background:#fbfcff;border:1px solid #eef1f9;border-radius:12px;padding:10px 12px;}
.tt-daycard .dh{font-size:12px;color:#5a6480;font-weight:700;margin-bottom:6px;display:flex;justify-content:space-between;}
.tt-daycard ul{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:6px;}
.tt-daycard li{font-size:12.5px;color:#2b3450;line-height:1.5;padding-left:8px;border-left:3px solid #4a90e2;}
.tt-daycard li .rng{color:#4a5a80;font-variant-numeric:tabular-nums;margin-left:4px;}
.tt-daycard li .rm{color:#8b95ad;font-size:11.5px;margin-left:6px;}
.tt-daycard li.none{color:#aab2c4;border-left-color:#e6eaf5;}
@media (max-width:760px){
  .wrap{padding:14px 12px 44px;}
  .hero{flex-direction:column;align-items:flex-start;gap:8px;padding:16px 18px;border-radius:14px;}
  .hero h1{font-size:18px;}
  .hero .stamp{text-align:left;font-size:11px;}
  .stats{gap:10px;margin:12px 0 4px;}
  .stat{padding:12px 14px;border-radius:12px;}
  .stat .k{font-size:11px;}
  .stat .v{font-size:22px;margin-top:4px;}
  h2{font-size:15px;}
  section{margin-top:16px;}
  .mobile-nav{display:flex;}
  .scroll-tip{display:none;}
  .tt-grid{display:none;}
  .tt-list{display:flex;flex-direction:column;gap:8px;}
  .course-grid{grid-template-columns:1fr;}
  .task{padding:12px 13px;border-radius:12px;gap:10px;}
  .task-title{font-size:13.5px;}
  .task-right{width:100%;display:flex;align-items:baseline;justify-content:space-between;gap:10px;flex-wrap:wrap;}
  .countdown{font-size:16px;}
  .deadline{font-size:11px;}
  .foot{font-size:11px;}
}
"""

COUNTDOWN_JS = """
(function(){
  function two(n){return n<10?'0'+n:''+n;}
  function fmt(sec){
    sec = Math.max(0, Math.floor(sec));
    var d = Math.floor(sec/86400), h = Math.floor(sec%86400/3600), m = Math.floor(sec%3600/60);
    return d+'天'+h+'小时'+m+'分钟';
  }
  function tick(){
    var now = Date.now()/1000;
    document.querySelectorAll('.task[data-deadline]').forEach(function(el){
      var ts = parseFloat(el.getAttribute('data-deadline'));
      if (!ts) return;
      var left = ts - now;
      var cd = el.querySelector('[data-role=countdown]');
      if (!cd) return;
      if (left < 0) {
        cd.textContent = '已过期 ' + fmt(-left);
        el.classList.remove('urgent','soon','normal');
        el.classList.add('past');
        var b = el.querySelector('.badge');
        if (b){ b.className='badge past'; b.textContent='已过期'; }
      } else {
        cd.textContent = fmt(left);
      }
    });
  }
  tick();
  setInterval(tick, 20000);
})();
"""


def render_dashboard(summary: dict) -> str:
    profile = summary.get("profile") or {}
    cs = summary.get("courses_summary") or {}
    ts = (summary.get("tasks") or {}).get("summary") or {}
    skipped = summary.get("skipped_courses") or []

    skip_html = ""
    if skipped:
        items = "".join(
            f'<div class="skip-item"><b>{esc(s.get("course"))}</b> — {esc(s.get("reason"))}</div>' for s in skipped
        )
        skip_html = f"""
        <section>
          <h2><span class="dot"></span>已跳过的课程（{len(skipped)}）</h2>
          <div class="card skip-list">{items}</div>
        </section>"""

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#2b4acb">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="学习通任务">
<meta name="format-detection" content="telephone=no">
<link rel="manifest" href="/manifest.webmanifest">
<title>学习通任务总结</title>
<style>{BASE_CSS}
.skip-list{{font-size:12.5px;color:#5a6480;line-height:2;}}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div>
      <h1>学习通 · 任务总结</h1>
      <div class="who">{esc(profile.get('name') or '未识别用户')} · {esc(profile.get('school') or '')}</div>
    </div>
    <div class="stamp">
      数据时间：{esc(summary.get('generated_at'))}<br>
      <span id="live"></span>
    </div>
  </div>

  <nav class="mobile-nav">
    <a href="#tt">课表</a><a href="#courses">课程</a><a href="#tasks">任务</a>
  </nav>

  <div class="stats">
    <div class="stat"><div class="k">课程总数</div><div class="v">{cs.get('total', 0)}</div></div>
    <div class="stat warn"><div class="k">未完成课程</div><div class="v">{cs.get('unfinished', 0)}</div></div>
    <div class="stat warn"><div class="k">未过期任务</div><div class="v">{ts.get('unexpired', 0)}</div></div>
    <div class="stat"><div class="k">已过期任务</div><div class="v">{ts.get('expired', 0)}</div></div>
  </div>

  <section id="tt">
    <h2><span class="dot"></span>我的课表</h2>
    <div class="scroll-tip">← 左右滑动查看整周 →</div>
    <div class="card">{timetable_fragment(summary)}</div>
  </section>

  <section id="courses">
    <h2><span class="dot"></span>课程完成情况</h2>
    <div class="hint">共 {cs.get('total', 0)} 门课，已完成 {cs.get('finished', 0)} 门，未完成 {cs.get('unfinished', 0)} 门</div>
    {courses_fragment(summary)}
  </section>

  <section id="tasks">
    <h2><span class="dot"></span>作业 / 考试任务</h2>
    <div class="card">{tasks_fragment(summary)}</div>
  </section>
  {skip_html}

  <div class="foot">
    由本地「学习通任务总结模块」生成 · 数据保存在 data/summary.json<br>
    倒计时每 20 秒自动刷新，页面可直接双击打开随时查看
  </div>
</div>
<script>{COUNTDOWN_JS}
document.getElementById('live').textContent = '页面加载于 ' + new Date().toLocaleString('zh-CN');
</script>
</body>
</html>"""
    config.DASHBOARD_HTML.write_text(page, encoding="utf-8")
    return str(config.DASHBOARD_HTML)


def render_timetable(summary: dict) -> str:
    profile = summary.get("profile") or {}
    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#2b4acb">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="我的课程表">
<title>我的课程表</title>
<style>{BASE_CSS}
body{{background:#eef2fa;}}
.wrap{{max-width:1180px;}}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div>
      <h1>我的课程表</h1>
      <div class="who">{esc(profile.get('name') or '')} · {esc(profile.get('school') or '')}</div>
    </div>
    <div class="stamp">更新：{esc(summary.get('generated_at'))}</div>
  </div>
  <section>
    <div class="scroll-tip">← 左右滑动查看整周 →</div>
    <div class="card">{timetable_fragment(summary)}</div>
  </section>
</div>
</body>
</html>"""
    config.TIMETABLE_HTML.write_text(page, encoding="utf-8")
    return str(config.TIMETABLE_HTML)


def render_all(summary: dict) -> dict[str, str]:
    return {"dashboard": render_dashboard(summary), "timetable": render_timetable(summary)}
