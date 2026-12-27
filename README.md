# xuexitong-assistant

学习通课表、课程进度、作业与考试截止时间的本地采集模块。单次调用返回统一 JSON，供其它程序接入。

无界面、无交互流程。调用方发一个 HTTP 请求、执行一条命令，或直接 `import` 即可。模块内部完成登录态复用、进入个人空间、遍历课程、抓取作业考试、按剩余时间排序。

## 输出内容

- 课表：学期、周次，每天每节课的名称、教室、节次、起止时间
- 课程：每门课的进度（`54/199`）、百分比、完成状态，附未完成课程名单
- 任务：作业与考试。未过期任务按剩余时间由近及远排序，每条附带 `X天X小时X分钟` 格式的倒计时，页面没标截止时间的未完成任务也归在这一组（排在最后）；已过期任务单独分组；已完成又没有截止时间的任务归第三组
- 缺少「作业考试」页签的课程不会中断整次调用，记录在 `skipped_courses` 中并说明原因

覆盖范围为课程任务中心的「作业考试」。章节测验、讨论、签到不在实现范围内。

## 调用方式

### HTTP 接口

```powershell
学习通任务总结.exe            # 默认 serve，监听 127.0.0.1:8765
学习通任务总结.exe serve --lan # 监听 0.0.0.0，同一局域网内的设备可访问
```

| 请求 | 行为 |
| --- | --- |
| `POST/GET /api/fetch` | 主入口。重新完整采集一次，返回课表、课程、任务全部内容 |
| `/api/fetch?only=tasks&status=unexpired` | 仅返回未过期任务，同样重新采集 |
| `/api/fetch?cache=1` | 读取上次结果，不重新采集 |
| `GET /api/tasks?status=unexpired\|expired\|unknown\|all` | 任务列表；加 `&fresh=1` 强制重新采集 |
| `GET /api/courses` | 课程列表与未完成门数 |
| `GET /api/timetable` | 课表 |
| `GET /health` | 运行状态：是否采集中、上次完成时间、上次错误 |

```python
import urllib.request, json
data = json.loads(urllib.request.urlopen("http://127.0.0.1:8765/api/fetch").read())
```

### 命令行

```powershell
学习通任务总结.exe fetch > result.json        # stdout 仅输出 JSON
学习通任务总结.exe fetch --only tasks --status unexpired
学习通任务总结.exe fetch --cache              # 输出上次结果
```

### Python 调用

```python
from xuexitong import fetch_all, fetch_tasks

data = fetch_all()                # 完整采集
todo = fetch_tasks("unexpired")   # 未过期任务，已排序
```

`fetch_*` 默认 `cache=False`，每次调用重新采集；传入 `cache=True` 读取上次结果。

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

字段约定：`tasks.unexpired` 已按 `remaining_seconds` 升序排列；过期任务的 `remaining_seconds` 为负值，`deadline` 仍然保留。并发请求 `/api/fetch` 时只执行一次采集，其余请求等待并共用同一结果。

## 登录与登录态

首次使用需完成一次登录：执行 `学习通任务总结.exe login`，或直接调用 `/api/fetch`，模块会打开 Edge 停留在登录页等待扫码。登录态保存在 `.profile\`，后续调用无窗口运行。登录态失效时，下一次调用重新打开浏览器等待登录，完成后继续执行剩余流程。

## 安装

免 Python 环境：从 Release 下载 `xuexitong-assistant-win-x64.zip`，解压后运行 `学习通任务总结.exe`。该包由 PyInstaller 构建，内置 Playwright 驱动，运行依赖本机已安装 Edge。

从源码运行：

```powershell
python -m pip install playwright segno
python run.py                # 启动接口服务
python run.py fetch          # 采集一次并输出 JSON
python run.py login          # 仅登录
python run.py sync           # 采集一次并写入 data/summary.json 与看板
python run.py show           # 打印上次结果
```

自行打包：`pyinstaller 学习通任务总结.spec`。浏览器通过 `channel="msedge"` 调用系统 Edge，无需额外执行 `playwright install`。

## 目录结构

```
xuexitong\            模块源码
  __init__.py         fetch_all / fetch_tasks / fetch_courses / fetch_timetable
  browser.py          持久登录、静默 Edge、进入个人空间
  scraper.py          课表 / 课程 / 作业考试 页面解析
  collector.py        汇总、排序、倒计时计算
  server.py           HTTP 接口层
  report.py           HTML 看板生成（可选）
run.py                命令行入口
调用示例.py           基于标准库的调用示例
tools\                调试脚本：页面探针、截图、mock 数据
使用说明.txt          面向非开发使用者的操作说明
data\summary.json     最近一次采集结果（运行时生成）
data\dashboard.html   看板（运行时生成）
.profile\             登录态（运行时生成）
```

`data\`、`.profile\`、`build\`、`dist\` 均由 `.gitignore` 排除，不入版本库。

## 已知限制

- 解析依赖页面结构，平台改版后需同步更新选择器
- 进度与剩余时间取自任务中心展示值，不做二次核算
- 覆盖范围限于「作业考试」任务点，其它任务形式不处理
- `.profile\` 保存账号登录态（Cookie），属敏感数据，不应提交至版本库或对外分发
- 设计用途为本人账号的数据访问

## License

MIT
