from __future__ import annotations

import httpx
import pytest
import respx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import settings as settings_api
from app.auth import get_current_admin
from app.integrations import caldav_client, settings_checks


@pytest.fixture
def client(tmp_db):
    app = FastAPI()
    app.include_router(settings_api.router)
    app.dependency_overrides[get_current_admin] = lambda: {"id": "admin", "role": "admin"}
    return TestClient(app)


def test_test_connection_requires_an_admin_session():
    app = FastAPI()
    app.include_router(settings_api.router)

    response = TestClient(app).post("/api/settings/openai/test-connection", json={})

    assert response.status_code == 401


def test_unknown_service_is_404(client):
    response = client.post("/api/settings/nope/test-connection", json={})

    assert response.status_code == 404


def test_missing_key_reports_not_set_without_a_network_call(client):
    with respx.mock(assert_all_called=False) as mock:
        response = client.post("/api/settings/openai/test-connection", json={})

    assert response.json() == {"ok": False, "detail": None, "error": "OpenAI API key is not set"}
    assert not mock.calls


@respx.mock
def test_form_value_is_tested_without_being_saved(client):
    route = respx.get("https://api.openai.com/v1/models").mock(
        return_value=httpx.Response(200, json={"data": [{"id": "a"}, {"id": "b"}]})
    )

    response = client.post("/api/settings/openai/test-connection", json={"openai_api_key": "sk-form"})

    assert response.json() == {"ok": True, "detail": "Key accepted (2 models available)", "error": None}
    assert route.calls.last.request.headers["authorization"] == "Bearer sk-form"
    assert client.get("/api/settings").json()["has_openai_api_key"] is False


@respx.mock
def test_blank_form_value_falls_back_to_the_stored_secret(client):
    from app.storage import db

    db.save_app_settings({"anthropic_api_key": "sk-stored"})
    route = respx.get("https://api.anthropic.com/v1/models").mock(return_value=httpx.Response(200, json={"data": []}))

    response = client.post("/api/settings/anthropic/test-connection", json={"anthropic_api_key": ""})

    assert response.json()["ok"] is True
    assert route.calls.last.request.headers["x-api-key"] == "sk-stored"
    assert route.calls.last.request.headers["anthropic-version"] == "2023-06-01"


@respx.mock
def test_rejected_key_explains_why(client):
    respx.get("https://generativelanguage.googleapis.com/v1beta/models").mock(return_value=httpx.Response(403))

    response = client.post("/api/settings/gemini/test-connection", json={"gemini_api_key": "bad"})

    assert response.json() == {
        "ok": False,
        "detail": None,
        "error": "Google Gemini rejected the credentials (HTTP 403)",
    }


@respx.mock
def test_unreachable_service_explains_why(client):
    respx.get("https://discord.com/api/v10/users/@me").mock(side_effect=httpx.ConnectError("no route"))

    response = client.post("/api/settings/discord/test-connection", json={"discord_bot_token": "t"})

    body = response.json()
    assert body["ok"] is False
    assert body["error"] == "Could not reach Discord (ConnectError)"


@respx.mock
def test_unreachable_error_never_echoes_the_request_url(client):
    # TMDB takes the key as a query parameter, and httpx errors can include
    # the URL they failed on; the message shown in Settings must not.
    respx.get("https://api.themoviedb.org/3/configuration").mock(
        side_effect=httpx.ConnectError("failed: https://api.themoviedb.org/3/configuration?api_key=sekret-key")
    )

    response = client.post("/api/settings/tmdb/test-connection", json={"tmdb_api_key": "sekret-key"})

    body = response.json()
    assert body["ok"] is False
    assert "sekret-key" not in body["error"]


@respx.mock
def test_discord_reports_the_bot_name(client):
    route = respx.get("https://discord.com/api/v10/users/@me").mock(
        return_value=httpx.Response(200, json={"username": "tilora-bot"})
    )

    response = client.post("/api/settings/discord/test-connection", json={"discord_bot_token": "tok"})

    assert response.json()["detail"] == "Signed in as tilora-bot"
    assert route.calls.last.request.headers["authorization"] == "Bot tok"


@respx.mock
def test_tmdb_passes_the_key_as_a_query_param(client):
    route = respx.get("https://api.themoviedb.org/3/configuration").mock(return_value=httpx.Response(200, json={}))

    response = client.post("/api/settings/tmdb/test-connection", json={"tmdb_api_key": "k"})

    assert response.json()["ok"] is True
    assert route.calls.last.request.url.params["api_key"] == "k"


@respx.mock
def test_searxng_runs_a_test_search(client):
    respx.get("http://searx.local/search").mock(
        return_value=httpx.Response(200, json={"results": [{"title": "t", "url": "http://x", "content": "c"}]})
    )

    response = client.post("/api/settings/searxng/test-connection", json={"searxng_url": "http://searx.local"})

    assert response.json() == {"ok": True, "detail": "Search works (1 results for a test query)", "error": None}


@respx.mock
def test_piper_server_error_fails(client):
    respx.get("http://piper.local:5000").mock(return_value=httpx.Response(502))

    response = client.post("/api/settings/piper/test-connection", json={"piper_server_url": "http://piper.local:5000"})

    assert response.json()["error"] == "Piper server returned HTTP 502"


@respx.mock
def test_piper_reachable_is_ok_even_without_a_root_page(client):
    respx.get("http://piper.local:5000").mock(return_value=httpx.Response(404))

    response = client.post("/api/settings/piper/test-connection", json={"piper_server_url": "http://piper.local:5000"})

    assert response.json()["ok"] is True


@respx.mock
def test_artificial_analysis_checks_only_the_first_page(client):
    route = respx.get("https://artificialanalysis.ai/api/v2/language/models/free").mock(
        return_value=httpx.Response(200, json={"data": [{}, {}, {}], "pagination": {"has_more": True}})
    )

    response = client.post(
        "/api/settings/artificial_analysis/test-connection", json={"artificial_analysis_api_key": "aa"}
    )

    assert response.json()["detail"] == "Key accepted (3 models on the first page)"
    assert route.call_count == 1


def test_caldav_auth_failure_is_explained(client, monkeypatch):
    async def reject(url, username, password):
        raise caldav_client.CalDAVAuthError("401")

    monkeypatch.setattr(caldav_client, "list_calendars", reject)

    response = client.post(
        "/api/settings/caldav/test-connection",
        json={"caldav_url": "https://dav.local", "caldav_username": "me", "caldav_password": "pw"},
    )

    assert response.json()["error"] == "CalDAV server rejected the username or password"


def test_caldav_success_counts_calendars(client, monkeypatch):
    async def ok(url, username, password):
        return [{"id": "a"}, {"id": "b"}]

    monkeypatch.setattr(caldav_client, "list_calendars", ok)

    response = client.post(
        "/api/settings/caldav/test-connection",
        json={"caldav_url": "https://dav.local", "caldav_username": "me", "caldav_password": "pw"},
    )

    assert response.json()["detail"] == "Signed in (2 calendars found)"


def test_every_check_targets_a_real_settings_section():
    assert set(settings_checks.CHECKS) == {
        "anthropic",
        "openai",
        "gemini",
        "searxng",
        "piper",
        "caldav",
        "discord",
        "tmdb",
        "artificial_analysis",
        "adsb_lol",
        "nasa",
    }


@respx.mock
def test_nasa_check_reports_the_asteroid_count(client):
    respx.get("https://api.nasa.gov/neo/rest/v1/stats").mock(
        return_value=httpx.Response(200, json={"near_earth_object_count": 41234})
    )

    response = client.post("/api/settings/nasa/test-connection", json={"nasa_api_key": "k"})

    assert response.json()["detail"] == "Key accepted (41,234 near-Earth asteroids tracked)"


@respx.mock
def test_nasa_check_explains_a_rejected_key_without_echoing_it(client):
    respx.get("https://api.nasa.gov/neo/rest/v1/stats").mock(return_value=httpx.Response(403))

    response = client.post("/api/settings/nasa/test-connection", json={"nasa_api_key": "secret-key"})

    body = response.json()
    assert body["ok"] is False
    assert "rejected the API key" in body["error"]
    assert "secret-key" not in response.text


@respx.mock
def test_adsb_lol_sends_the_key_and_reports_the_remaining_limit(client):
    route = respx.get("https://api.adsb.lol/v2/point/0/0/1").mock(
        return_value=httpx.Response(
            200,
            json={"ac": []},
            headers={"x-ratelimit-limit": "1000, 1000;w=86400", "x-ratelimit-remaining": "998"},
        )
    )

    response = client.post("/api/settings/adsb_lol/test-connection", json={"adsb_lol_api_key": "k"})

    assert response.json() == {"ok": True, "detail": "Key accepted (998 of 1000 requests left today)", "error": None}
    assert route.calls.last.request.headers["x-api-key"] == "k"
