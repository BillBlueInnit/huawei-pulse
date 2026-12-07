"""Run from any directory: python tests/restart_smoke.py [--docker]. No Huawei traffic."""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]


def local_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_ready(url):
    for _ in range(120):
        try:
            with urllib.request.urlopen(url + "/healthz", timeout=1) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(.25)
    raise RuntimeError("Test service did not become healthy")


@contextmanager
def local(root, port, password):
    env = os.environ | {"DATA_DIR": str(root), "ADMIN_PASSWORD": password,
                        "POLL_INTERVAL_SECONDS":"900", "PUBLIC_SVG":"0", "FIRST_HOURS":"2"}
    cmd = [sys.executable,"-m","uvicorn","fixture_server:app","--app-dir","tests","--port",str(port),
           "--host","127.0.0.1","--no-access-log"]
    def start():
        return subprocess.Popen(cmd,cwd=ROOT,env=env)
    process = start()
    def restart():
        nonlocal process
        process.terminate()
        process.wait(timeout=15)
        process = start()
    try:
        yield restart
    finally:
        process.terminate()
        process.wait(timeout=15)


@contextmanager
def container(root, port, password):
    # Private project, generated password, isolated volume and ephemeral host port.
    for name in ("Dockerfile","requirements.txt","compose.yaml",".dockerignore"):
        shutil.copy2(ROOT/name,root/name)
    shutil.copytree(ROOT/"pulse",root/"pulse",ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT/"tests/fixture_server.py",root/"fixture_server.py")
    (root/".env").write_text(f"ADMIN_PASSWORD={password}\nHOST_PORT={port}\nFIRST_HOURS=2\n")
    (root/"compose.test.yaml").write_text("""services:
  pulse:
    command: [python, -m, uvicorn, fixture_server:app, --app-dir, /fixture, --host, 0.0.0.0, --port, '8080', --no-access-log]
    volumes:
      - ./fixture_server.py:/fixture/fixture_server.py:ro
""")
    project = "pulse-test-" + secrets.token_hex(6)
    cmd = ["docker","compose","-p",project,"-f","compose.yaml","-f","compose.test.yaml"]
    def compose(*args):
        subprocess.run(cmd+list(args),cwd=root,check=True)
    try:
        compose("up","--build","-d")
        compose("exec","-T","pulse","python","-c","import os; assert os.getuid()==10001")
        yield lambda: compose("up","--force-recreate","--no-build","-d")
    finally:
        compose("down","--volumes","--rmi","local")


def smoke(docker):
    password = secrets.token_urlsafe(32)
    auth = base64.b64encode(("admin:"+password).encode()).decode()
    port = local_port()
    url = f"http://127.0.0.1:{port}"
    def api(path, method="GET", data=None):
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url+"/api/"+path, data=body, method=method, headers={
            "Authorization": "Basic "+auth,"Content-Type":"application/json","X-Pulse-Action":"1"})
        with urllib.request.urlopen(req,timeout=10) as r:
            return json.load(r)
    with tempfile.TemporaryDirectory() as tmp:
        with (container if docker else local)(Path(tmp),port,password) as restart:
            wait_ready(url)
            api("settings","PATCH",dict(paused=True,poll_interval_seconds=1800))
            api("session","POST",dict(uid="fixture",accessToken="fictional-at",refreshToken="fictional-rt",
                                     accessTokenExpireTime=int((time.time()+86400)*1000)))
            assert api("sync","POST")["status"] == "ok"
            before = api("status")
            assert before["samples"][0]["bpm"]==74 and before["runs"][0]["requests"]==2
            restart()
            wait_ready(url)
            after = api("status")
            assert before==after and after["session_saved"] and after["paused"]
            assert api("settings")==dict(paused=True,poll_interval_seconds=1800)
            assert api("sync","POST")["status"] in ("ok","unchanged")
            assert len(api("status")["samples"])==1
    print("PASS: persisted session, settings, samples and sync history across service replacement")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--docker",action="store_true")
    smoke(parser.parse_args().docker)

