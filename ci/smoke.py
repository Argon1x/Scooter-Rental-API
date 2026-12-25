import base64
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


def test_packaged_server(tmp_path):
    archive = Path(__file__).resolve().parents[1] / "dist" / "scooter-rental.pyz"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    http = build_opener(ProxyHandler({}))

    def request(method, path, body=None, auth=None):
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
        data = json.dumps(body).encode() if body is not None else None
        req = Request(base + path, data=data, headers=headers, method=method)
        try:
            result = http.open(req, timeout=3)
        except HTTPError as exc:
            result = exc
        with result:
            return result.status, json.loads(result.read())

    with (tmp_path / "server.log").open("w+") as log:
        proc = subprocess.Popen(
            [sys.executable, "-I", "-S", str(archive)], cwd=tmp_path,
            env={**os.environ, "PORT": str(port)}, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    if request("GET", "/ping") == (200, {"message": "pong"}):
                        break
                except (OSError, URLError):
                    pass
                time.sleep(0.1)
            else:
                log.seek(0)
                raise AssertionError("Server did not start:\n" + log.read())
            assert request("GET", "/api/users/me")[0] == 401
            subprocess.run(
                [sys.executable, "-I", "-S", str(archive), "accounts", "admin", "release-admin",
                 "--name", "Admin", "--password-env", "PACKAGE_ADMIN_PASSWORD"],
                cwd=tmp_path, env={**os.environ, "PACKAGE_ADMIN_PASSWORD": "LocalAdminPass-42"},
                check=True, timeout=30,
            )
            assert request("GET", "/api/users/me", auth="release-admin:LocalAdminPass-42")[1]["role"] == "admin"
            status, new = request("POST", "/api/users", {"name": "Test", "login": "package-test", "password": "PackagePass-42"})
            assert status == 201
            status, own = request("GET", "/api/users/me", auth="package-test:PackagePass-42")
            assert status == 200 and own["id"] == new["id"]
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
