"""Run with python -m studio. No network services or third-party frontend runtime."""
import argparse
import base64
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import urlsplit, parse_qs
import webbrowser

from nls.job import unique_fields
from nls.progress import observer
from nls.render import render
from . import library, recipes

SITE = Path(__file__).with_name("web")
STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/studio.js": ("studio.js", "text/javascript"), "/art.js": ("art.js", "text/javascript")}


class Cancelled(Exception):
    pass


class Queue:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"status": "idle"}

    def current(self):
        with self.lock:
            return dict(self.state)

    def start(self, body):
        with self.lock:
            if self.state["status"] == "running":
                raise ValueError("A render is already in progress")
            key = secrets.token_hex(6)
            self.state = dict(status="running", stage="Validating recipe", id=key,
                              start=time.time(), cancelled=False, ratio=None)
            threading.Thread(target=self.run, args=(body, key), daemon=False).start()
            return dict(self.state)

    def cancel(self, key):
        with self.lock:
            if self.state.get("id") != key or self.state["status"] != "running":
                raise ValueError("This render has already ended")
            if self.state["stage"] != "Finalizing":
                self.state["cancelled"] = True
            return dict(self.state)

    def step(self, stage=None, done=0, total=0):
        with self.lock:
            if self.state["cancelled"]:
                raise Cancelled()
            if stage:
                self.state.update(stage=stage, ratio=done/total if total else None)

    def run(self, body, key):
        token = observer.set(self.step)
        try:
            prefix = "Preview" if body.get("preview") is not None else "Studio"
            name = f"{prefix}-{datetime.now():%Y%m%d-%H%M%S}-{key}"
            job = recipes.compile_job(body["settings"], name, body.get("preview"))
            self.step("Checking local tools")
            render(job)
            outcome = dict(status="done", result=library.identifier(name))
        except Cancelled:
            outcome = dict(status="cancelled")
        except Exception as exc:
            outcome = dict(status="error", error=str(exc)[:500] or "Rendering failed")
        finally:
            observer.reset(token)
        with self.lock:
            self.state.update(outcome)


queue = Queue()


def action(endpoint, body):
    if endpoint == "/api/save":
        return recipes.save(body["settings"])
    if endpoint == "/api/load":
        return recipes.load_saved(body["id"])
    if endpoint == "/api/resolve":
        return {"hz": recipes.resolve(body)[1]}
    if endpoint == "/api/render":
        return queue.start(body)
    if endpoint == "/api/cancel":
        return queue.cancel(body["id"])
    if endpoint == "/api/approve":
        if body.get("confirmed") is not True:
            raise ValueError("Confirm text and internal-use rights first")
        return recipes.approve(body["text"], [base64.b64decode(x, validate=True) for x in body["takes"]],
                               body.get("whispered", False))
    if endpoint == "/api/collections/save":
        return recipes.save_collection(body["name"], body.get("script"), body.get("text"))
    if endpoint == "/api/collections/load":
        return recipes.load_collection(body["id"])
    if endpoint == "/api/script":
        _, data, voice = recipes.approved_script(body["id"])
        return {"text": data.decode(), "voice": voice["provider"]}
    if endpoint == "/api/schedule":
        return recipes.outlook(body["settings"])
    if endpoint == "/api/details":
        return library.details(body["id"])
    if endpoint == "/api/open":
        path, _ = library.lookup(body["id"])
        os.startfile(str(path))
        return {"opened": True}
    raise ValueError("Unknown action")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def allowed(self, write=False):
        host = self.headers.get("Host")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site" and self.path != "/":
            return False
        if write:
            return (self.headers.get("Origin") == "http://"+host and
                    self.headers.get("X-Studio") == "local" and
                    self.headers.get_content_type() == "application/json")
        return True

    def headers_for(self, code, mime, length, **extra):
        self.send_response(code)
        headers = {"Content-Type": mime, "Content-Length": str(length),
                   "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                   "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
                   "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
                   "style-src 'self' 'unsafe-inline'; form-action 'none'; img-src 'self' data:; "
                   "media-src 'self' blob:"}
        for key, value in (headers | extra).items():
            self.send_header(key, value)
        self.end_headers()

    def send_data(self, item, code=200):
        data = json.dumps(item, allow_nan=False).encode()
        self.headers_for(code, "application/json", len(data))
        if self.command != "HEAD":
            self.wfile.write(data)

    def stream(self, path):
        with path.open("rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            ranges = {"Accept-Ranges": "bytes"}
            header = self.headers.get("Range")
            try:
                start, end = library.byte_range(header, size)
            except ValueError:
                self.headers_for(416, "text/plain", 0, **{"Content-Range": f"bytes */{size}"})
                return
            if header:
                ranges["Content-Range"] = f"bytes {start}-{end}/{size}"
            left = end-start+1
            self.headers_for(206 if header else 200, "audio/"+path.suffix[1:], left, **ranges)
            if self.command == "HEAD":
                return
            handle.seek(start)
            while left:
                data = handle.read(min(left, 131072))
                if not data:
                    break
                self.wfile.write(data)
                left -= len(data)

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        try:
            url = urlsplit(self.path)
            if url.path in STATIC:
                file, mime = STATIC[url.path]
                data = (SITE/file).read_bytes()
                self.headers_for(200, mime+"; charset=utf-8", len(data))
                if self.command != "HEAD":
                    self.wfile.write(data)
            elif url.path == "/audition":
                params = parse_qs(url.query)
                data = recipes.audition(params["voice"][0], params.get("mode", ["masked"])[0],
                                        params.get("script", [None])[0])
                self.headers_for(200, "audio/wav", len(data))
                if self.command != "HEAD":
                    self.wfile.write(data)
            elif url.path == "/api/status":
                self.send_data(queue.current())
            elif url.path == "/api/catalog":
                self.send_data(recipes.catalog())
            elif url.path == "/api/library":
                self.send_data(library.listing())
            elif url.path in ("/audio", "/api/wave"):
                params = parse_qs(url.query)
                path = library.audio(params["id"][0], params["track"][0])
                if url.path == "/audio":
                    return self.stream(path)
                stat = path.stat()
                self.send_data(library.waveform(path, stat.st_mtime_ns, stat.st_size))
            else:
                self.send_error(404)
        except ConnectionError:
            pass
        except (KeyError, ValueError, TypeError, OSError) as exc:
            self.send_data({"error": str(exc)}, 400)

    do_HEAD = do_GET

    def do_POST(self):
        if not self.allowed(True):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= (172_000_000 if self.path == "/api/approve" else 128_000):
                raise ValueError("Invalid request size")
            payload = json.loads(self.rfile.read(length), object_pairs_hook=unique_fields)
            if not isinstance(payload, dict):
                raise ValueError("Expected JSON object")
            self.send_data(action(self.path, payload))
        except ConnectionError:
            pass
        except (KeyError, ValueError, TypeError, AttributeError, OSError, OverflowError) as exc:
            self.send_data({"error": str(exc)}, 400)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8848)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if args.open:
            from urllib.request import urlopen
            with urlopen(url+"api/catalog", timeout=3) as reply:
                if "heart" in json.load(reply)["factory"]:
                    webbrowser.open(url)
                    return
        raise
    print("NextLevel Studio  "+url+"   |   Ctrl+C to close", flush=True)
    if args.open:
        webbrowser.open(url)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            state = queue.current()
            if state["status"] == "running":
                queue.cancel(state["id"])


if __name__ == "__main__":
    main()
