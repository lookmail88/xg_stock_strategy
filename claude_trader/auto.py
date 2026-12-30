"""Mac 自动运行：launchd 每 5 分钟调用一次 tick，按美东时间执行到点的任务。

  install / uninstall / status / tick

只有存在 ~/.claude_trader/SUBMIT 时才真正下单，否则只列出订单。
"""
import contextlib
import fcntl
import getpass
import io
import os
import plistlib
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("CLAUDE_TRADER_HOME", Path.home() / ".claude_trader"))
APP, REPO, LOG = HOME / "app", HOME / "repo", HOME / "auto.log"
LABEL = "com.claude-trader.auto"
PLIST = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
FILES = {"trader.py": HERE / "trader.py", "auto.py": HERE / "auto.py",
         "generate_report.py": HERE.parent / "report/generate_report.py"}

sys.path[:0] = [str(HERE), str(HERE.parent / "report")]
sys.dont_write_bytecode = True
import generate_report  # noqa: E402
import trader  # noqa: E402


def run(*cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd[:3])} 失败：{r.stderr.strip()[:300]}")
    return r.stdout.strip()


def load_keys():
    for var, service in (("APCA_API_KEY_ID", "alpaca-paper-key"),
                         ("APCA_API_SECRET_KEY", "alpaca-paper-secret")):
        if not os.environ.get(var):
            r = subprocess.run(["security", "find-generic-password", "-a",
                                getpass.getuser(), "-s", service, "-w"],
                               capture_output=True, text=True, timeout=30)
            if r.returncode or not r.stdout.strip():
                raise RuntimeError(f"钥匙串里读不到 {service}")
            os.environ[var] = r.stdout.strip()


def notify(msg):
    """出错时弹出 Mac 通知，每小时最多一次。"""
    mark = HOME / "last_notify"
    if mark.exists() and time.time() - mark.stat().st_mtime < 3600:
        return
    mark.touch()
    with contextlib.suppress(Exception):
        subprocess.run(["osascript", "-e", "on run argv", "-e",
                        'display notification (item 1 of argv) with title "Claude 交易程序"',
                        "-e", "end run", msg[:200]], timeout=10, capture_output=True)


def once(name, day):
    """每天只需成功一次的任务标记。"""
    return HOME / "done" / f"{day}-{name}"


def due(tr):
    """当前应执行的任务。protect 在盘中反复执行，持续确认止损单存在。"""
    now, day, jobs = tr.now, tr.today, []
    mode = "submit" if tr.submit else "dry"
    if day in tr.sessions:
        op, cl = tr.at(day, "open"), tr.at(day, "close")
        if (op - timedelta(minutes=30) <= now < op - timedelta(minutes=3)
                and tr.read_plan() and not once(f"open-{mode}", day).exists()):
            jobs.append("open")
        if op + timedelta(minutes=5) <= now < cl:
            if cl - now <= timedelta(minutes=20):
                jobs.append("preclose")
            jobs.append("protect")
        if now >= cl + timedelta(minutes=10) and not once("report", day).exists():
            jobs.append("report")
    T = tr.last_complete()
    if (now >= tr.at(T, "close") + timedelta(minutes=30)
            and now < tr.at(tr.next_session(T), "open") - timedelta(minutes=5)
            and not once("plan", T).exists()):
        jobs.append("plan")
    return jobs


def sync_repo():
    """独立克隆，只用于读取财报日期和提交日报，不碰你的工作目录。"""
    run("git", "fetch", "-q", "origin", "main", cwd=REPO)
    run("git", "reset", "-q", "--hard", "origin/main", cwd=REPO)


def push_report(day):
    sync_repo()
    out = REPO / "report"
    if generate_report.main(out_dir=out):
        raise RuntimeError("日报生成失败")
    name = f"report/{day}-claude.md"
    run("git", "add", name, cwd=REPO)
    if run("git", "status", "--porcelain", "--", name, cwd=REPO):
        run("git", "commit", "-q", "-m", f"Claude 交易日报 {day}", "--", name, cwd=REPO)
        run("git", "push", "-q", "origin", "HEAD:main", cwd=REPO)
    print(f"日报已推送：{name}")


def tick(make=None, report=push_report, sync=sync_repo):
    HOME.mkdir(parents=True, exist_ok=True)
    (HOME / "done").mkdir(exist_ok=True)
    lock = open(HOME / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0
    submit = (HOME / "SUBMIT").exists()
    make = make or (lambda: trader.Trader(submit=submit,
                                          earnings=REPO / "claude_trader/earnings.csv"))
    buf, bad, jobs = io.StringIO(), [], []
    with contextlib.redirect_stdout(buf):
        try:
            load_keys()
            jobs = due(make())
        except Exception as exc:
            bad.append(f"启动失败：{exc}")
        for job in jobs:
            print(f"--- {job}（{'下单' if submit else '仅列出'}）")
            try:
                if job == "plan":
                    try:
                        sync()
                    except Exception as exc:  # 财报表暂用旧版，不影响计划
                        print(f"财报表同步失败，沿用旧版：{exc}")
                tr = make()
                if job == "report":
                    report(tr.today)
                    once("report", tr.today).touch()
                    continue
                getattr(tr, job)()
                if job == "plan":
                    once("plan", tr.last_complete()).touch()
                if tr.failed:
                    bad.append(f"{job} 有警告，请查看日志")
                elif job == "open":
                    once(f"open-{'submit' if submit else 'dry'}", tr.today).touch()
            except Exception as exc:
                bad.append(f"{job}：{exc}")
                if not isinstance(exc, (trader.TraderError, RuntimeError)):
                    traceback.print_exc(file=buf)
    text = buf.getvalue()
    if text or bad:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now(trader.ET):%Y-%m-%d %H:%M} 美东]\n{text}")
            f.writelines(f"错误：{b}\n" for b in bad)
    if bad:
        notify("；".join(bad))
    return 1 if bad else 0


def keep_awake():
    """交易日前后阻止 Mac 因空闲睡眠（合盖仍会睡眠）。"""
    now = datetime.now(trader.ET)
    if now.weekday() < 5 and 8 <= now.hour < 18 and sys.platform == "darwin":
        subprocess.Popen(["caffeinate", "-i", "-s", "-t", "400"])


def install():
    if sys.platform != "darwin":
        raise RuntimeError("install 只支持 Mac")
    load_keys()
    a = trader.http_api("GET", trader.TRADE_URL + "/account")
    if not a:
        raise RuntimeError("读不到 Alpaca 账户")
    print(f"模拟盘连通，总资产 {float(a['equity']):,.2f}")
    APP.mkdir(parents=True, exist_ok=True)
    for name, src in FILES.items():
        shutil.copy2(src, APP / name)
    origin = run("git", "remote", "get-url", "origin", cwd=HERE)
    if not (REPO / ".git").exists():
        run("git", "clone", "-q", origin, str(REPO))
    sync_repo()
    try:
        run("git", "push", "--dry-run", "origin", "HEAD:main", cwd=REPO)
        print("GitHub 推送权限正常")
    except RuntimeError as exc:
        print(f"警告：日报将无法推送。{exc}")
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(APP / "auto.py"), "tick"],
        "StartInterval": 300, "RunAtLoad": True, "AbandonProcessGroup": True,
        "EnvironmentVariables": {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                 "PYTHONUTF8": "1"},
        "StandardErrorPath": str(HOME / "launchd.err"),
    }))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
    time.sleep(1)
    run("launchctl", "bootstrap", domain, str(PLIST))
    print("已安装，每 5 分钟检查一次。")
    print("下单开关：" + ("已打开" if (HOME / "SUBMIT").exists() else
                      "关闭（只列出订单）。打开：touch ~/.claude_trader/SUBMIT"))


def uninstall():
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"],
                   capture_output=True)
    if PLIST.exists():
        PLIST.unlink()
    print("已停用自动运行。持仓和已挂的止损单不受影响。")


def status():
    r = subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"],
                       capture_output=True)
    print(f"自动运行：{'已启用' if r.returncode == 0 else '未启用'}；"
          f"下单开关：{'开' if (HOME / 'SUBMIT').exists() else '关'}；"
          f"停机：{'是' if (HOME / 'STOP').exists() else '否'}")
    load_keys()
    trader.Trader().status()
    if LOG.exists():
        print("\n最近日志：\n" + "\n".join(
            LOG.read_text(encoding="utf-8").splitlines()[-30:]))


if __name__ == "__main__":
    cmds = {"install": install, "uninstall": uninstall, "status": status, "tick": tick}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    if sys.argv[1] == "tick":
        keep_awake()
    try:
        sys.exit(cmds[sys.argv[1]]() or 0)
    except (RuntimeError, trader.TraderError) as exc:
        sys.exit(f"错误：{exc}")
