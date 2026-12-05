from __future__ import annotations

import pytest

from app.api.widgets import _timed_call
from app.plugins import health
from app.plugins.base import Plugin


@pytest.fixture(autouse=True)
def _reset_health():
    health.reset()
    yield
    health.reset()


class _StubPlugin(Plugin):
    id = "stub"
    name = "Stub"

    def __init__(self, summary=None, exc: Exception | None = None):
        super().__init__({"id": "stub-1", "settings": {}})
        self._summary = summary
        self._exc = exc

    async def get_summary(self):
        if self._exc:
            raise self._exc
        return self._summary

    async def get_detail(self):
        return {}


def test_error_fields_omits_empty_detail():
    assert health.error_fields("Oops", "auth") == {"error": "Oops", "error_code": "auth"}
    assert health.error_fields("Oops", "auth", "HTTP 401")["error_detail"] == "HTTP 401"


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "auth"), (403, "auth"), (429, "rate_limited"), (500, "upstream_error"), (None, "unreachable")],
)
def test_code_for_status(status, code):
    assert health.code_for_status(status) == code


async def test_timed_call_records_success():
    plugin = _StubPlugin({"ok": True})
    result = await _timed_call("summary", plugin, plugin.get_summary())
    assert result == {"ok": True}
    entry = health.get("stub-1")
    assert entry["status"] == "ok"
    assert entry["last_ok_at"] is not None


async def test_timed_call_strips_error_detail_and_records_it():
    summary = {"items": [], **health.error_fields("Rate limited", "rate_limited", "GET x -> HTTP 429")}
    plugin = _StubPlugin(summary)

    result = await _timed_call("summary", plugin, plugin.get_summary())

    assert "error_detail" not in result
    assert result["error_code"] == "rate_limited"
    # The plugin's own dict is not mutated (it may be cached internally).
    assert "error_detail" in summary
    entry = health.get("stub-1")
    assert entry["status"] == "error"
    assert entry["last_error_code"] == "rate_limited"
    assert "HTTP 429" in entry["last_error"]
    assert entry["consecutive_failures"] == 1


async def test_timed_call_records_exceptions():
    plugin = _StubPlugin(exc=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        await _timed_call("summary", plugin, plugin.get_summary())
    entry = health.get("stub-1")
    assert entry["status"] == "error"
    assert "boom" in entry["last_error"]


async def test_success_after_failure_resets_status():
    await _timed_call("summary", _StubPlugin({"error": "x"}), _StubPlugin({"error": "x"}).get_summary())
    assert health.get("stub-1")["status"] == "error"
    ok = _StubPlugin({"fine": 1})
    await _timed_call("summary", ok, ok.get_summary())
    entry = health.get("stub-1")
    assert entry["status"] == "ok"
    assert entry["last_error"] == "x"  # history kept for the admin view
