from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import update_check
from app.api import version


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(version.router)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_latest():
    update_check._latest.update(latest_version=None, release_url=None, compare=None, ahead_by=0)
    yield
    update_check._latest.update(latest_version=None, release_url=None, compare=None, ahead_by=0)


def test_get_version_returns_update_status_shape(client, monkeypatch):
    monkeypatch.setattr(update_check, "_described_version", lambda: "1.0.0-5-gabc1234")
    monkeypatch.setattr(update_check, "INSTALL_METHOD", "native")
    monkeypatch.setattr(update_check, "CHANNEL", "edge")
    monkeypatch.setattr(update_check, "_current_commit", lambda: "abc1234")
    update_check._latest.update(
        latest_version="1.2.0", release_url="https://github.com/x/releases/tag/v1.2.0", compare="behind"
    )

    response = client.get("/api/version")

    assert response.status_code == 200
    assert response.json() == {
        "current_version": "1.0.0-5-gabc1234",
        "channel": "edge",
        "commit": "abc1234",
        "latest_version": "1.2.0",
        "update_available": True,
        "release_url": "https://github.com/x/releases/tag/v1.2.0",
        "install_method": "native",
        "update_running": False,
    }
