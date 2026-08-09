"""Container-only Rain authorization stub for the Compose route contract."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AUTHORIZE_PATH = "/mock-rain/authorize"


class Handler(BaseHTTPRequestHandler):
    """Approve one named card and decline every other well-formed checkout."""

    def do_POST(self) -> None:
        if self.path != AUTHORIZE_PATH:
            self._reply(404, {"error": "wrong route"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        approved = body.get("card_id") == "card-approved"
        self._reply(
            200,
            {
                "id": "tx-approved" if approved else "tx-declined",
                "status": "pending" if approved else "declined",
                "declinedReason": None if approved else "card_inactive",
            },
        )

    def log_message(self, _format: str, *_args: object) -> None:
        """Keep test logs deterministic unless an assertion requests container logs."""

    def _reply(self, status: int, body: dict[str, object]) -> None:
        encoded = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()  # noqa: S104 - disposable stack stub must bind its container interface
