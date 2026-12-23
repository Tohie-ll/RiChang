"""本地 HTTP 服务：提供主界面静态文件与 /api/* 接口。

启动：python server.py [--port 8765] [--no-open]
只监听 127.0.0.1。
"""
import argparse
import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse, urlsplit

import crashlog
import deepseek
import paths
import pricing
import usage_tracker

BASE_DIR = paths.resource_dir()
STATIC_DIR = os.path.join(BASE_DIR, "static")
MAX_BODY_BYTES = 16 * 1024

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "RichangTokenController/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _send_file(self, filename):
        name = os.path.basename(filename)
        path = os.path.join(STATIC_DIR, name)
        if not os.path.isfile(path):
            self._send(404, b"Not Found", "text/plain; charset=utf-8")
            return
        ext = os.path.splitext(name)[1].lower()
        ctype = CONTENT_TYPES.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            body = fh.read()
        self._send(200, body, ctype)

    def _read_json_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ValueError("请求体为空或过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ValueError("请求体不是有效的 JSON")
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def _host_trusted(self):
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return False
        if host.startswith("["):
            hostname = host.partition("]")[0] + "]"
        else:
            hostname = host.split(":", 1)[0]
        return hostname in ("127.0.0.1", "localhost", "[::1]")

    def _origin_trusted(self):
        origin = self.headers.get("Origin")
        if origin is not None:
            port = self.server.server_address[1]
            allowed = {f"http://{h}:{port}" for h in ("127.0.0.1", "localhost", "[::1]")}
            return origin.strip().lower() in allowed
        referer = self.headers.get("Referer")
        if referer:
            try:
                parts = urlsplit(referer.strip())
            except ValueError:
                return False
            return parts.scheme in ("http", "https") and (parts.hostname or "").lower() in ("127.0.0.1", "localhost")
        return True

    def _api_access_error(self, write=False, require_json=False):
        """拦截跨站请求与 DNS rebinding：校验 Host、Sec-Fetch-Site、Origin/Referer 与 Content-Type。"""
        if not self._host_trusted():
            return "拒绝访问：Host 不受信任"
        site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if site in ("cross-site", "same-site"):
            return "拒绝跨站请求"
        if write and not self._origin_trusted():
            return "拒绝访问：请求来源不受信任"
        if require_json:
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                return "Content-Type 必须为 application/json"
        return None

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path
        query = parse_qs(parsed.query)

        if route == "/" or route == "/index.html":
            return self._send_file("index.html")
        if route.startswith("/static/"):
            return self._send_file(route[len("/static/"):])

        if route.startswith("/api/"):
            denied = self._api_access_error()
            if denied:
                return self._send_json(403, {"error": denied})

        if route == "/api/summary":
            tier = (query.get("tier") or [pricing.DEFAULT_TIER])[0]
            try:
                return self._send_json(200, usage_tracker.summarize(tier=tier))
            except Exception as exc:  # noqa: BLE001 - 返回给前端展示，避免服务中断
                return self._send_json(500, {"error": f"统计今日用量失败：{exc}"})

        if route == "/api/balance":
            force = (query.get("force") or ["0"])[0] in ("1", "true", "yes")
            try:
                return self._send_json(200, deepseek.fetch_balance(force=force))
            except Exception as exc:  # noqa: BLE001
                return self._send_json(200, {"configured": True, "ok": False, "error": f"查询余额失败：{exc}"})

        if route == "/api/config":
            return self._send_json(200, deepseek.describe_config())

        if route == "/favicon.ico":
            return self._send_file("favicon.svg")

        return self._send_json(404, {"error": "Not Found"})

    def do_HEAD(self):
        return self.do_GET()

    def do_POST(self):
        route = urlparse(self.path).path
        if route != "/api/config":
            return self._send_json(404, {"error": "Not Found"})
        denied = self._api_access_error(write=True, require_json=True)
        if denied:
            return self._send_json(403, {"error": denied})
        try:
            body = self._read_json_body()
            result = deepseek.set_api_key(body.get("api_key", ""))
        except ValueError as exc:
            return self._send_json(400, {"error": str(exc)})
        except OSError as exc:
            return self._send_json(500, {"error": f"保存配置失败：{exc}"})
        return self._send_json(200, result)

    def do_DELETE(self):
        route = urlparse(self.path).path
        if route != "/api/config":
            return self._send_json(404, {"error": "Not Found"})
        denied = self._api_access_error(write=True)
        if denied:
            return self._send_json(403, {"error": denied})
        try:
            result = deepseek.clear_api_key()
        except OSError as exc:
            return self._send_json(500, {"error": f"清除配置失败：{exc}"})
        return self._send_json(200, result)


class LocalHTTPServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        host = client_address[0] if client_address else "?"
        crashlog.log_exception(f"HTTP handler error ({host})")


def main(argv=None):
    crashlog.install("server")
    parser = argparse.ArgumentParser(description="Token 用量控制器：今日 token 用量 / DeepSeek 折算消耗 / DeepSeek 剩余余额")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    parser.add_argument("--no-open", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args(argv)

    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = LocalHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        # 端口已被占用：服务多半已在运行，直接打开主界面即可
        if not args.no_open:
            webbrowser.open(url)
        return 0
    print(f"Token 用量控制器已启动：{url}")
    print("按 Ctrl+C 停止服务。")
    if not args.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
