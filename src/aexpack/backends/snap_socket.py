"""Lightweight pure-stdlib HTTP client for /run/snapd.socket."""

from __future__ import annotations

import http.client
import json
import os
import socket
from typing import Any


SNAPD_SOCKET_PATH = "/run/snapd.socket"


class SnapdError(RuntimeError):
    """Raised when snapd returns an error response or cannot be reached."""

    def __init__(self, message: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float = 15.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._socket_path)
        self.sock = sock


class SnapdSocketClient:
    """Read-only Unix socket client for the snapd REST API."""

    def __init__(self, socket_path: str = SNAPD_SOCKET_PATH, timeout: float = 15.0) -> None:
        self.socket_path = socket_path
        self.timeout = timeout

    def is_available(self) -> bool:
        return os.path.exists(self.socket_path)

    def get_json(self, path: str, timeout: float | None = None) -> dict[str, Any]:
        conn = _UnixHTTPConnection(self.socket_path, timeout=self.timeout if timeout is None else timeout)
        try:
            conn.request("GET", path, headers={"Host": "localhost", "Accept": "application/json"})
            resp = conn.getresponse()
            raw = resp.read()
        except OSError as exc:
            raise SnapdError(f"Unable to reach snapd socket at {self.socket_path}: {exc}") from exc
        finally:
            conn.close()

        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SnapdError(f"Invalid JSON from snapd ({path}): {exc}", status_code=resp.status) from exc

        status_code = int(payload.get("status-code", resp.status))
        if status_code >= 400:
            err_msg = payload.get("result", {}).get("message", f"HTTP {status_code}")
            raise SnapdError(str(err_msg), status_code=status_code)
        return payload
