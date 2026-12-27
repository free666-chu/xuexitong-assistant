from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from xuexitong import config  # noqa: E402
from xuexitong.collector import load_summary  # noqa: E402

BANNER = """==========================================================
  学习通任务总结模块（可被任意程序调用）
----------------------------------------------------------
  当前命令：{cmd}
  调用方式：
    HTTP   POST/GET http://127.0.0.1:{port}/api/fetch
    JSON   学习通任务总结.exe fetch > result.json
    Python from xuexitong import fetch_all
----------------------------------------------------------
  调用 /api/fetch 即自动完成：静默登录 → 课表 → 课程 → 作业考试
  （首次需扫码登录一次，之后登录态持久保存，全程无窗口）
=========================================================="""


def print_report(summary: dict) -> None:
    prof = summary.get("profile") or {}
    cs = summary.get("courses_summary") or {}
    ts = (summary.get("tasks") or {}).get("summary") or {}
    tt = summary.get("timetable") or {}

    print("=" * 62)
    print(f"学习通任务总结  {prof.get('name', '')}  {prof.get('school', '')}")
    print(f"生成时间：{summary.get('generated_at')}")
    print("=" * 62)
    print(f"课表：{tt.get('semester', '')} 第{tt.get('week', '?')}周，{tt.get('blocks_count', 0)} 个课程块")
    print(f"课程：共 {cs.get('total', 0)} 门，已完成 {cs.get('finished', 0)} 门，未完成 {cs.get('unfinished', 0)} 门")
    if cs.get("unfinished_names"):
        print("        未完成：" + "、".join(cs["unfinished_names"]))
    print(f"任务：未过期 {ts.get('unexpired', 0)} 个，已过期 {ts.get('expired', 0)} 个")

    tasks = summary.get("tasks") or {}
    unexpired = tasks.get("unexpired") or []
    if unexpired:
        print("-" * 62)
        print("待办（由近及远）：")
        for i, t in enumerate(unexpired[:15], 1):
            print(f"  {i:>2}. [{t.get('remaining_text')}] {t.get('course')} - {t.get('title')}  截止 {t.get('deadline')}")
    expired = tasks.get("expired") or []
    if expired:
        print("-" * 62)
        print(f"已过期：{len(expired)} 个")
    print("=" * 62)


def _init_console() -> None:
    if sys.platform == "win32":
        try:
            import os as _os

            _os.system("chcp 65001 >nul")
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    _init_console()
    parser = argparse.ArgumentParser(description="学习通任务总结模块")
    parser.add_argument(
        "command",
        nargs="?",
        default="serve",
        choices=["serve", "fetch", "json", "sync", "login", "show", "open", "mobile", "all"],
        help="serve(默认)=启动HTTP模块接口  fetch/json=爬取并输出JSON  sync=爬取并生成文件  login=只登录",
    )
    parser.add_argument("--headed", action="store_true", help="显示浏览器窗口")
    parser.add_argument("--timeout", type=int, default=None, help="等待登录的秒数")
    parser.add_argument("--port", type=int, default=config.DEFAULT_PORT, help="接口端口（默认 8765）")
    parser.add_argument("--lan", action="store_true", help="监听 0.0.0.0，允许手机/局域网调用")
    parser.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    parser.add_argument("--only", default="all", choices=["all", "timetable", "courses", "tasks"])
    parser.add_argument("--status", default="all", choices=["all", "unexpired", "expired", "unknown"])
    parser.add_argument("--cache", action="store_true", help="fetch 时只读上次缓存，不重新爬")
    args = parser.parse_args(argv)

    cmd = args.command

    if cmd == "login":
        from xuexitong.browser import ensure_session

        session = ensure_session(force_headed=True, login_timeout=args.timeout)
        try:
            print(f"[学习通] 登录成功，会话已保存到 {config.PROFILE_DIR}", flush=True)
        finally:
            session.close()
        return 0

    if cmd == "show":
        summary = load_summary()
        if not summary:
            print("暂无缓存数据，请先执行一次 fetch / serve 调用", file=sys.stderr)
            return 2
        print_report(summary)
        return 0

    if cmd in ("fetch", "json"):
        from xuexitong import fetch_all

        data = fetch_all(cache=args.cache, headed=args.headed, login_timeout=args.timeout)
        if args.only == "timetable":
            out = {"ok": True, "generated_at": data.get("generated_at"), "profile": data.get("profile"), "timetable": data.get("timetable")}
        elif args.only == "courses":
            out = {"ok": True, "generated_at": data.get("generated_at"), "profile": data.get("profile"), "courses_summary": data.get("courses_summary"), "courses": data.get("courses")}
        elif args.only == "tasks":
            tasks = data.get("tasks") or {}
            sel = tasks if args.status == "all" else tasks.get(args.status, [])
            out = {"ok": True, "generated_at": data.get("generated_at"), "profile": data.get("profile"), "tasks_summary": data.get("tasks_summary"), "tasks": sel}
        else:
            out = data
        sys.stdout.write(json.dumps(out, ensure_ascii=False, indent=2))
        sys.stdout.flush()
        return 0

    if cmd == "open":
        webbrowser.open(config.DASHBOARD_HTML.as_uri())
        return 0

    if cmd == "sync":
        from xuexitong import fetch_all
        from xuexitong import report

        summary = fetch_all()
        report.render_all({**summary, "tasks": {**summary.get("tasks", {}), "summary": summary.get("tasks_summary")}})
        print_report(summary)
        return 0

    # serve / mobile / all：暴露 HTTP 模块接口
    from xuexitong.server import serve

    lan = args.lan or cmd == "mobile"
    print(BANNER.format(cmd=cmd, port=args.port), flush=True)
    if cmd == "all":
        from xuexitong import fetch_all

        data = fetch_all()
        print(f"[学习通] 首次爬取完成：{data.get('generated_at')}", flush=True)
    serve(port=args.port, open_browser=False, lan=lan)
    return 0


if __name__ == "__main__":
    frozen = getattr(sys, "frozen", False)
    code = 0
    try:
        code = main()
    except TimeoutError as exc:
        print(f"[学习通] 失败：{exc}", file=sys.stderr)
        code = 3
    except Exception as exc:  # noqa: BLE001
        print(f"[学习通] 失败：{exc}", file=sys.stderr)
        code = 1
    if frozen and len(sys.argv) <= 1:
        try:
            input("\n按回车键关闭…")
        except Exception:
            pass
    raise SystemExit(code)