"""Local preview, with a loopback-only HTTP server and an optional browser window."""
import argparse
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import webbrowser

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8025)
    p.add_argument("--open", action="store_true")
    a = p.parse_args()
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(Path(__file__).resolve().parents[1] / "web"))
    with ThreadingHTTPServer(("127.0.0.1", a.port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if a.open:
            threading.Timer(.4, lambda: webbrowser.open(url)).start()
        server.serve_forever()
