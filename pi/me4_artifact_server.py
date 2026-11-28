"""Serve immutable pilot page PNGs from the Orin over the private LAN."""
import argparse
from functools import partial
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
from shutil import copyfileobj


class ArtifactHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, root, token, **kwargs):
        self.root = root
        self.token = token
        super().__init__(*args, **kwargs)

    def do_GET(self):
        authorization = self.headers.get("Authorization", "").encode()
        if not compare_digest(authorization, self.token):
            self.send_error(403)
            return
        if not re.fullmatch(r"/[a-f0-9]{64}\.png", self.path):
            self.send_error(404)
            return
        path = self.root / self.path[1:]
        try:
            if path.is_symlink():
                self.send_error(404)
                return
            source = path.open("rb")
        except OSError:
            self.send_error(404)
            return
        with source:
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(os.fstat(source.fileno()).st_size))
            self.end_headers()
            copyfileobj(source, self.wfile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    token = os.environ["ME4_ARTIFACT_TOKEN"]
    if not token or not args.root.is_dir():
        parser.error("A token and an existing artifact directory are required")
    handler = partial(ArtifactHandler, root=args.root.resolve(), token=f"Bearer {token}".encode())
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        server.serve_forever()
