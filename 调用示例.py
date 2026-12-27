"""被其它程序调用的最小示例。

前提：已启动模块接口（运行 学习通任务总结.exe / 启动模块.bat / python run.py serve）。
这里只用标准库，任何 Python 程序拷走就能用。
"""

import json
import urllib.request

BASE = "http://127.0.0.1:8765"


def call(path: str, method: str = "GET", timeout: int = 600) -> dict:
    req = urllib.request.Request(BASE + path, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


if __name__ == "__main__":
    # 1) 调用一次 = 模块自主爬取全部内容（课表 + 课程 + 未完成数 + 作业考试任务）
    data = call("/api/fetch")
    print("用户：", data["profile"].get("name"), data["profile"].get("school"))
    print("课表：", data["timetable"].get("semester"), "第", data["timetable"].get("week"), "周")
    print("课程：", data["courses_summary"]["total"], "门，未完成", data["courses_summary"]["unfinished"], "门")
    print("任务：未过期", data["tasks_summary"]["unexpired"], "已过期", data["tasks_summary"]["expired"])

    # 2) 未过期任务，已按剩余时间由近及远排序，倒计时格式「天/小时/分钟」
    for t in data["tasks"]["unexpired"]:
        print(f"  剩 {t['remaining_text']}  《{t['course']}》{t['title']}  截止 {t['deadline']}")

    # 3) 也可以只取某一块（默认 fresh=1 会重新爬，加 fresh=0 用上次结果）
    # call("/api/tasks?status=expired&fresh=0")
    # call("/api/courses?fresh=0")
    # call("/api/timetable?fresh=0")