"""Windows controller for the local, single-instance 品研 workspace."""
import http.client
import importlib
import json
import msvcrt
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
RUN = ROOT / "reports" / ".launcher"
LOG = RUN / "service.log"
GUI = ROOT / ".venv" / "Scripts" / "pythonw.exe"
URL = "http://127.0.0.1:8765"
SHORTCUT = "品研工作台.lnk"


def check():
    if not GUI.is_file():
        raise RuntimeError("缺少 .venv\\Scripts\\pythonw.exe，请修复 Python 虚拟环境")
    for module in ("fastapi", "uvicorn", "DrissionPage", "openpyxl", "openai", "dotenv"):
        try:
            importlib.import_module(module)
        except Exception as exc:
            raise RuntimeError(f"{module} 无法加载，请执行 .venv\\Scripts\\python.exe -m pip install -r requirements.txt") from exc
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").is_file() or not any((dist / "assets").glob("*.js")):
        raise RuntimeError("前端未构建，请运行 npm.cmd --prefix frontend ci 及 npm.cmd --prefix frontend run build")
    from amazon_competitor.scraping.collection import default_chrome_path
    if not default_chrome_path():
        print("提示：未找到 Chrome，网页采集可能不可用")
    if not (ROOT / "config" / ".env").is_file():
        print("提示：未找到 config/.env，AI 功能需要另行配置")
    print("Python 依赖、前端文件和运行目录检查通过")


def request(path):
    conn = http.client.HTTPConnection("127.0.0.1", 8765, timeout=2)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status == 200:
            return json.loads(response.read(65536))
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        conn.close()


def occupied():
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", 8765)) == 0


def instance():
    try:
        ident = (RUN / "instance").read_text().strip()
    except FileNotFoundError:
        return None
    if len(ident) == 32 and ident.isalnum() and request("/api/launcher/status") == {"id": ident}:
        return ident


def serve(ident):
    import uvicorn
    from amazon_competitor.web import create_app

    app = create_app()
    service = app.state.research_service
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8765,
                                           proxy_headers=False, access_log=False))

    @app.get("/api/launcher/status")
    def status():
        return {"id": ident}

    marker = RUN / "instance"
    stop_file = RUN / ("stop-" + ident)
    busy_file = RUN / ("busy-" + ident)

    def watch():
        locks = [service.monitor.checking, service.monitor.writing,
                 service.collection_lock, service.analysis_lock]
        while not server.should_exit:
            time.sleep(.25)
            if not stop_file.exists():
                continue
            acquired = []
            for lock in locks:
                if not lock.acquire(False):
                    for held in acquired:
                        held.release()
                    stop_file.unlink(missing_ok=True)
                    busy_file.touch()
                    break
                acquired.append(lock)
            else:
                stop_file.unlink(missing_ok=True)
                server.should_exit = True
                return

    marker.write_text(ident)
    threading.Thread(target=watch, daemon=True).start()
    try:
        server.run()
    finally:
        if marker.read_text().strip() == ident:
            marker.unlink(missing_ok=True)


def stop():
    if not occupied():
        print("品研服务未运行")
        return
    ident = instance()
    if not ident:
        raise RuntimeError("8765 已被其他服务或手动启动的进程占用，未停止任何进程")
    busy = RUN / ("busy-" + ident)
    busy.unlink(missing_ok=True)
    flag = RUN / ("stop-" + ident)
    flag.touch()
    for _ in range(100):
        time.sleep(.2)
        if busy.exists():
            busy.unlink(missing_ok=True)
            raise RuntimeError("正在采集、监控或分析，请等待完成后再停止或重启")
        if not occupied() and not (RUN / "instance").exists():
            print("品研服务已停止")
            return
    flag.unlink(missing_ok=True)
    raise RuntimeError("停止超时，未强制结束进程，请检查服务日志")


def start(silent):
    if not occupied():
        check()
        ident = uuid4().hex
        child = subprocess.Popen([str(GUI), "-X", "utf8", str(Path(__file__).resolve()), "serve", ident],
                                 cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(150):
            if child.poll() is not None:
                raise RuntimeError("后台启动失败，请查看日志")
            if instance() == ident:
                break
            time.sleep(.3)
        else:
            raise RuntimeError("服务未在预期时间内就绪，请检查日志")
    elif not instance():
        raise RuntimeError("端口 8765 已被占用。若为手动运行的品研，请先在原终端按 Ctrl+C")
    else:
        print("已复用运行中的服务")
    print("工作台已就绪", URL)
    if not silent:
        os.startfile(URL)


def startup(action):
    # A user-level shortcut avoids admin rights and does not launch a browser at sign-in.
    script = r"""
$ErrorActionPreference='Stop'
$path=Join-Path ([Environment]::GetFolderPath('Startup')) $env:PY_LINK
$ws=New-Object -ComObject WScript.Shell
$lnk=$ws.CreateShortcut($path)
$exists=Test-Path -LiteralPath $path
if ($exists -and ($lnk.TargetPath -ne $env:PY_GUI -or $lnk.Arguments -ne $env:PY_ARGS)) {
    throw 'Existing shortcut belongs to a different installation.'
}
if ($env:PY_MODE -eq 'enable') {
    $lnk.TargetPath=$env:PY_GUI
    $lnk.Arguments=$env:PY_ARGS
    $lnk.WorkingDirectory=$env:PY_ROOT
    $lnk.Description='Pinyan local workspace'
    $lnk.Save()
} elseif ($env:PY_MODE -eq 'disable' -and $exists) {
    Remove-Item -LiteralPath $path
}
if (Test-Path -LiteralPath $path) { 'on' } else { 'off' }
"""
    env = dict(os.environ, PY_LINK=SHORTCUT, PY_ROOT=str(ROOT), PY_GUI=str(GUI),
               PY_ARGS=f'-X utf8 "{Path(__file__).resolve()}" login', PY_MODE=action)
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            env=env, capture_output=True, timeout=30,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError("无法管理启动目录，请确认权限及同名快捷方式是否属于本项目")
    print("当前用户登录自启" + ("已开启" if result.stdout.strip() == b"on" else "已关闭"))


def main(action):
    if action == "serve":
        serve(sys.argv[2])
        return
    with (RUN / "controller.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError("其他启动或停止操作进行中，请稍候") from None
        if action in ("enable", "check", "restart"):
            check()
        if action in ("enable", "disable", "check"):
            startup(action)
            if action == "check":
                print("服务状态", "后台运行中" if instance() else "端口被占用" if occupied() else "未启动")
                print("日志文件", LOG)
            return
        if action in ("stop", "restart"):
            stop()
        if action in ("start", "restart", "login"):
            start(action == "login")
        elif action != "stop":
            raise RuntimeError("请使用项目目录中的中文启动脚本")


if __name__ == "__main__":
    os.chdir(ROOT)
    RUN.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or sys.argv[1:2] in (["serve"], ["login"]):
        sys.stdout = sys.stderr = LOG.open("a", encoding="utf-8", buffering=1)
        print(time.strftime("%Y-%m-%d %H:%M:%S"), sys.argv[1])
    try:
        main(sys.argv[1] if len(sys.argv) > 1 else "check")
    except Exception as error:
        print("操作未完成", error, "\n日志位置", LOG)
        sys.exit(1)

