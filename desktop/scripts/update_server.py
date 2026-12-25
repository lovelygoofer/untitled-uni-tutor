"""A local stand-in for the release server, for update tests only.

    python desktop/scripts/update_server.py DIR --port 8765

Serves ``DIR/latest.json`` at ``/latest.json`` (404 if absent, to imitate a missing
release) and ``DIR/files/<name>`` at ``/files/<name>``. Tests change the scenario by
changing files in DIR; if ``DIR/interrupt`` exists, downloads stop halfway and the
connection is closed, as on a dropped network. Binds to 127.0.0.1 only.
"""

import argparse
import http.server
from pathlib import Path
from urllib.parse import unquote


def handler_for(root: Path):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server API)
            path = unquote(self.path.split("?", 1)[0])
            if path == "/latest.json":
                target = root / "latest.json"
            elif path.startswith("/files/") and "/" not in path[len("/files/") :]:
                target = root / "files" / path[len("/files/") :]
            else:
                target = None
            if target is None or not target.is_file():
                self.send_error(404)
                return
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            kind = "application/json" if target.suffix == ".json" else "application/octet-stream"
            self.send_header("Content-Type", kind)
            self.end_headers()
            if target.parent.name == "files" and (root / "interrupt").exists():
                self.wfile.write(body[: len(body) // 2])
                self.wfile.flush()
                self.close_connection = True
                return
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            print("[update-server]", fmt % args, flush=True)

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(args.root))
    print(f"[update-server] serving {args.root} on http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
