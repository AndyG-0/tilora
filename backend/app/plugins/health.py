"""Per-widget integration health, plus the shared summary error contract.

Error contract
--------------
A plugin's summary/detail dict may carry these optional keys when its
upstream source failed:

* ``error`` – a short message that is safe to show any user.
* ``error_code`` – one of :data:`ERROR_CODES`, so the frontend can pick a
  translated message and an icon.
* ``error_detail`` – the full technical cause (exception text, HTTP status).
  This key is **removed** by the widgets API before the response is cached
  or sent, and is only kept in the in-memory health store, which admins see
  on the Reports page.

Use :func:`error_fields` to build these keys.

Health store
------------
In-memory only, by design: it describes what happened since the backend
started, which is what an admin wants when asking "why is this tile
empty?". It resets on restart.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Literal

ErrorCode = Literal["unreachable", "auth", "rate_limited", "upstream_error", "misconfigured"]
ERROR_CODES: tuple[str, ...] = ("unreachable", "auth", "rate_limited", "upstream_error", "misconfigured")

_DETAIL_MAX_LEN = 500

_lock = threading.Lock()
_health: dict[str, dict[str, Any]] = {}


def error_fields(message: str, code: ErrorCode, detail: str | None = None) -> dict[str, Any]:
    """Build the error keys for a plugin summary/detail dict."""
    fields: dict[str, Any] = {"error": message, "error_code": code}
    if detail:
        fields["error_detail"] = detail
    return fields


def code_for_status(status: int | None) -> ErrorCode:
    """Map an upstream HTTP status to an error code."""
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "rate_limited"
    if status is None:
        return "unreachable"
    return "upstream_error"


def _entry(widget_id: str) -> dict[str, Any]:
    entry = _health.get(widget_id)
    if entry is None:
        entry = {
            "last_ok_at": None,
            "last_error_at": None,
            "last_error": None,
            "last_error_code": None,
            "consecutive_failures": 0,
        }
        _health[widget_id] = entry
    return entry


def record_success(widget_id: str) -> None:
    with _lock:
        entry = _entry(widget_id)
        entry["last_ok_at"] = time.time()
        entry["consecutive_failures"] = 0


def record_failure(widget_id: str, message: str, code: str | None = None) -> None:
    with _lock:
        entry = _entry(widget_id)
        entry["last_error_at"] = time.time()
        entry["last_error"] = message[:_DETAIL_MAX_LEN]
        entry["last_error_code"] = code
        entry["consecutive_failures"] += 1


def record_result(widget_id: str, result: Any) -> Any:
    """Record a plugin call's outcome and strip ``error_detail`` from it.

    Returns the dict to send to the client (a shallow copy when stripped,
    so a plugin's own cached dict is never mutated).
    """
    if not isinstance(result, dict) or not result.get("error"):
        record_success(widget_id)
        return result
    detail = result.get("error_detail")
    message = str(result["error"])
    if detail and detail != message:
        message = f"{message}: {detail}"
    record_failure(widget_id, message, result.get("error_code"))
    if "error_detail" in result:
        result = {k: v for k, v in result.items() if k != "error_detail"}
    return result


def get(widget_id: str) -> dict[str, Any] | None:
    with _lock:
        entry = _health.get(widget_id)
        if entry is None:
            return None
        status = "error" if entry["consecutive_failures"] > 0 else "ok"
        return {**entry, "status": status}


def reset() -> None:
    """Clear all health (tests)."""
    with _lock:
        _health.clear()
