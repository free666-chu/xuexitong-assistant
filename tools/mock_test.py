from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from xuexitong.collector import build_summary, fmt_duration  # noqa: E402
from xuexitong.report import render_dashboard, render_timetable  # noqa: E402
from xuexitong.scraper import parse_deadline  # noqa: E402

now = time.time()
days = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
dates = ["12-21", "12-22", "12-23", "12-24", "12-25", "12-26", "12-27"]
sample = {
    0: [("高等数学A1", "东教一北203", 1, 2, "#2f9e6e")],
    1: [("大学英语1（基础）", "东教D203", 1, 2, "#e2725b"), ("高级语言程序设计", "逸夫楼401", 3, 4, "#4a90e2")],
    2: [("高等数学A1", "东教一北203", 3, 4, "#2f9e6e")],
    3: [("数据库原理", "无", 5, 6, "#4a90e2"), ("线性代数A", "东教一南106", 5, 6, "#c98a2b")],
    4: [("高等数学A1", "东教一北203", 1, 2, "#2f9e6e"), ("高级语言程序设计", "逸夫楼401", 5, 6, "#4a90e2"),
        ("体育1", "东区运动场", 5, 6, "#d95f9a")],
}
timetable = {
    "semester": "2026-2027 第1学期",
    "week": "17",
    "days": [
        {"weekday": days[i], "date": dates[i], "courses": [
            {"name": c[0], "room": c[1], "start": c[2], "end": c[3], "color": c[4], "start_time": "08:00", "end_time": "09:35"}
            for c in sample.get(i, [])
        ]}
        for i in range(7)
    ],
    "periods": list(range(1, 13)),
    "period_times": {str(i): f"{8 + (i - 1) // 2}:00-{8 + (i - 1) // 2}:45" for i in range(1, 13)},
    "blocks_count": sum(len(v) for v in sample.values()),
}

courses = [
    {"name": "体育1", "teacher": "王栋梅", "progress": "56/56", "percent": 100},
    {"name": "高级程序设计课程设计", "teacher": "程泽凯", "progress": "56/56", "percent": 100},
    {"name": "大数据实时计算实训", "teacher": "杨辉", "progress": "54/199", "percent": 27},
    {"name": "Python开发实训", "teacher": "李霞", "progress": "1/23", "percent": 4},
    {"name": "微专业：数据库", "teacher": "", "progress": "10/199", "percent": 5},
    {"name": "数据库原理", "teacher": "", "progress": "1/1", "percent": 100},
    {"name": "大学英语1（基础）", "teacher": "", "progress": "2/37", "percent": 5},
    {"name": "思想道德与法治", "teacher": "", "progress": "0/10", "percent": 0},
]

task_results = [
    {"course": "高等数学A1", "tab_found": True, "tasks": [
        {"course": "高等数学A1", "title": "第5章 测验", "type": "考试", "status": "未交", "done": False,
         "deadline_text": "12月28日 23:59", "deadline_ts": now + 3600 * 20},
        {"course": "高等数学A1", "title": "作业3 函数与极限", "type": "作业", "status": "已完成", "done": True,
         "deadline_text": "12月25日 08:01", "deadline_ts": now - 3600 * 26},
        {"course": "高等数学A1", "title": "期中考试", "type": "考试", "status": "", "done": False,
         "deadline_text": "01月11日 00:00", "deadline_ts": now + 86400 * 15},
    ]},
    {"course": "Python开发实训", "tab_found": True, "tasks": [
        {"course": "Python开发实训", "title": "实训报告二", "type": "作业", "status": "未交", "done": False,
         "deadline_text": "12月27日 20:30", "deadline_ts": now + 3600 * 3},
    ]},
    {"course": "体育1", "tab_found": False, "note": "该课程没有『作业考试』选项，已跳过", "tasks": []},
]

profile = {"name": "示例同学", "school": "示例大学"}
summary = build_summary(profile, timetable, courses, task_results)
import json as _json  # noqa: E402

from xuexitong import config as _config  # noqa: E402

_config.SUMMARY_JSON.write_text(_json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print("deadline parse:", parse_deadline("12月28日 23:59"), parse_deadline("01月11日 00:00"))
print("fmt:", fmt_duration(3725), fmt_duration(90000))
print("tasks:", summary["tasks"]["summary"], "courses:", summary["courses_summary"])
p1 = render_dashboard(summary)
p2 = render_timetable(summary)
print("dashboard ->", p1)
print("timetable ->", p2)
