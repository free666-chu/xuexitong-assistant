# xuexitong-assistant

把学习通的课表、课程进度、作业和考试截止时间，抓成一份 JSON 交给你的程序。

它没有界面。调用一次，它自己复用登录态、进个人空间、翻完所有课程、把作业考试按截止时间排好，返回结构化数据。我写它是因为不想每天早上挨个点页面看还剩几天，顺手就把它做成能给别的程序调用的形状。

## 输出什么

- 课表：学期、周次，每天每节课的名称、教室、节次、起止时间
- 课程：每门课的进度（`54/199`）、百分比、学完没有，另附还没学完的课程名单
- 任务：作业和考试。未过期的按剩余时间从近到远排，每条带 `X天X小时X分钟`；已过期的单独一组；页面没写截止时间的进第三组
- 某门课没有「作业考试」页签，不会让整次调用失败，会写进 `skipped_courses` 说明原因

章节测验、讨论、签到这些没做，我用不上。

## 三种调用方式

### HTTP

```powershell
学习通任务总结.exe            # 默认 serve，监听 127.0.0.1:8765
学习通任务总结.exe serve --lan # 监听 0.0.0.0，同一 Wi-Fi 下的手机也能调
```

| 请求 | 行为 |
| --- | --- |
| `POST/GET /api/fetch` | 主入口，重新完整爬一次，返回全部内容 |
| `/api/fetch?only=tasks&status=unexpired` | 只要未过期任务，仍然重爬 |
| `/api/fetch?cache=1` | 读上次结果，不重爬，毫秒级 |
| `GET /api/tasks?status=unexpired\|expired\|unknown\|all` | 任务；加 `&fresh=1` 强制重爬 |
| `GET /api/courses` | 课程列表 + 未完成门数 |
| `GET /api/timetable` | 课表 |
| `GET /health` | 是否在爬、上次完成时间、上次错误 |

```python
import urllib.request, json
data = json.loads(urllib.request.urlopen("http://127.0.0.1:8765/api/fetch").read())
```

### 命令行

```powershell
学习通任务总结.exe fetch > result.json        # stdout 只有纯 JSON
学习通任务总结.exe fetch --only tasks --status unexpired
学习通任务总结.exe fetch --cache              # 只输出上次结果
```

### Python

```python
from xuexitong import fetch_all, fetch_tasks

data = fetch_all()                # 完整爬一次
todo = fetch_tasks("unexpired")   # 未过期，已排好序
```

`fetch_*` 默认 `cache=False`，每次都会重爬；传 `cache=True` 直接读上次结果。

## 返回结构

```json
{
  "ok": true,
  "generated_at": "2026-12-27 16:00:12",
  "profile": {"name": "…", "school": "…"},
  "timetable": {"semester": "2026-2027 第1学期", "week": "17", "blocks_count": 9,
                "days": [{"weekday": "周一", "date": "12-21",
                          "courses": [{"name": "高等数学A1", "room": "东教一北203",
                                       "start": 1, "end": 2, "start_time": "08:00", "end_time": "09:45"}]}]},
  "courses": [{"name": "大数据实时计算实训", "percent": 27, "progress": "54/199", "finished": false}],
  "courses_summary": {"total": 8, "finished": 3, "unfinished": 5, "unfinished_names": ["…"]},
  "tasks": {
    "unexpired": [{"course": "高等数学A1", "title": "第5章 测验", "type": "考试", "status": "未交",
                   "deadline": "2026-12-28 23:59", "deadline_ts": 1798473540.0,
                   "remaining_seconds": 71928, "remaining_text": "0天19小时58分钟", "expired": false}],
    "expired": [],
    "unknown": []
  },
  "tasks_summary": {"total": 9, "unexpired": 3, "expired": 5, "unknown": 1},
  "skipped_courses": [{"course": "体育1", "reason": "该课程没有『作业考试』选项，已跳过"}]
}
```

几个约定：`tasks.unexpired` 已按 `remaining_seconds` 升序排好；过期任务的 `remaining_seconds` 是负数，`deadline` 照样给。

并发打 `/api/fetch` 只会真正爬一次，其余请求等前一个结束，共用结果。

## 登录

第一次要登一次：`学习通任务总结.exe login`，或者什么都不做直接调 `/api/fetch`，它会自己弹 Edge 停在登录页等你扫码。登录态存在 `.profile\`，之后调用全程无窗口。哪天掉登录了，下一次调用会再弹一次，你扫完它接着把剩下的流程跑完——不用从头来。

## 装起来

免装 Python：从 Release 下 `xuexitong-assistant-win-x64.zip`，解压后双击 `学习通任务总结.exe`。这是 PyInstaller 打的包，自带 Playwright 驱动，只要求机器上装了 Edge。

从源码跑：

```powershell
python -m pip install playwright segno
python run.py                # 启动接口服务
python run.py fetch          # 爬一次，输出 JSON
python run.py login          # 只登录
python run.py sync           # 爬一次并写 data/summary.json + 看板
python run.py show           # 打印上次结果
```

自己打包用 `pyinstaller 学习通任务总结.spec`。浏览器走 `channel="msedge"`，所以不需要另外 `playwright install`。

## 目录

```
xuexitong\            源码
  __init__.py         fetch_all / fetch_tasks / fetch_courses / fetch_timetable
  browser.py          持久登录、静默 Edge、进个人空间
  scraper.py          课表 / 课程 / 作业考试 页面解析
  collector.py        汇总、排序、倒计时
  server.py           HTTP 接口层
  report.py           顺便生成 HTML 看板（可选）
run.py                命令行入口
调用示例.py           只用标准库的调用示例
tools\                调试用的探针、截图、mock 脚本
使用说明.txt          给不写代码的使用者看的版本
data\summary.json     最近一次结果（自己生成，不进仓库）
data\dashboard.html   看板（自己生成）
.profile\             登录态（自己生成，别外传）
```

## 已知限制

- 全靠页面结构，学习通改版就可能要改选择器
- 数字照抄任务中心，平台自己算错它也跟着错
- 只覆盖「作业考试」，章节测验之外的作业形式（讨论、互评、签到）不处理
- 抓取依赖真实登录态。`.profile\` 里就是你的 Cookie，别提交、别发给别人
- 只适合在自己账号上用

## License

MIT
