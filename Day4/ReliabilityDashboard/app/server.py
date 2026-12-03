"""Local HTTP server for the pickup desk dashboard and controls."""

import argparse
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def make_server(desk, port=8000):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format_string, *args):
            pass

        def _send_json(self, status, value):
            body = json.dumps(value).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlsplit(self.path)
            if parsed.path == "/":
                page_path = os.path.join(ROOT, "web", "index.html")
                with open(page_path, "r", encoding="utf-8") as page_file:
                    body = page_file.read().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if parsed.path == "/api/state":
                try:
                    query = parse_qs(parsed.query)
                    since = int(query.get("since", ["0"])[0])
                    state = desk.state(since)
                except (TypeError, ValueError) as error:
                    self._send_json(400, {"error": str(error)})
                    return
                self._send_json(200, state)
                return

            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            if urlsplit(self.path).path != "/api/control":
                self.send_response(404)
                self.end_headers()
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                desk.control(payload)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
                self._send_json(400, {"error": str(error)})
                return
            self._send_json(200, {"ok": True})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    from app.desk import Desk

    parser = argparse.ArgumentParser(description="Run the local pickup desk.")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--tick", type=float, default=0.8, help="seconds between tickets")
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()

    desk = Desk(seed=args.seed, tick=args.tick)
    server = make_server(desk, args.port)
    import threading

    desk_thread = threading.Thread(target=desk.run, daemon=True)
    desk_thread.start()
    port = server.server_address[1]
    print("Pickup Desk is live at http://localhost:{} (press Ctrl+C to stop)".format(port))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        desk.stop = True
        server.server_close()


if __name__ == "__main__":
    main()
