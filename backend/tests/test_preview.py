"""The preview-copy contract: the demo seed (app/preview/seed.py), the preview
dashboard (app/preview/dashboard.yaml), the configurable cookie names that let
several previews share one host, and the .preview/ files that tie them
together."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import auth, config
from app.api import devices as devices_api
from app.api import users as users_api
from app.plugins.registry_types import PLUGIN_CLASSES_BY_TYPE
from app.preview import seed as preview_seed
from app.storage import db

REPO_ROOT = Path(__file__).resolve().parents[2]
PREVIEW_DASHBOARD = Path(preview_seed.__file__).with_name("dashboard.yaml")

# Widget types that need no external service, account, key or LAN device.
OFFLINE_TYPES = {
    "clock",
    "date",
    "chores",
    "shopping",
    "message",
    "alert",
    "system_monitor",
    "game2048",
    "wordle",
    "bookmarks",
}


# --- seed -------------------------------------------------------------------


@pytest.mark.parametrize("profile", [None, "", "prod", "DEMO"])
def test_seed_refuses_to_run_outside_a_preview(tmp_db, profile):
    with pytest.raises(preview_seed.SeedRefused):
        preview_seed.seed(profile)

    assert db.list_users() == []


def test_main_exits_nonzero_without_preview_profile(tmp_db, monkeypatch, capsys):
    monkeypatch.delenv("PREVIEW_PROFILE", raising=False)

    assert preview_seed.main() == 2
    assert "PREVIEW_PROFILE" in capsys.readouterr().err
    assert db.list_users() == []


@pytest.mark.parametrize("profile", ["demo", "live"])
def test_seed_creates_the_demo_household(tmp_db, profile):
    assert preview_seed.seed(profile) is True

    users = db.list_users()
    assert [(u["name"], u["role"]) for u in users] == [("Alex (demo)", "admin"), ("Sam (demo)", "member")]
    admin, member = users
    assert auth.verify_pin(preview_seed.DEMO_PIN, admin["pin_hash"], admin["pin_salt"], admin["pin_iterations"])
    assert member["pin_hash"] is None

    admin_chores = db.list_chores("chores", admin["id"])
    assert {c["text"] for c in admin_chores} == {text for text, _ in preview_seed.ADMIN_CHORES}
    assert [c["text"] for c in admin_chores if c["completed"]] == ["Book a dentist appointment"]
    assert len(db.list_chores("chores", member["id"])) == len(preview_seed.MEMBER_CHORES)

    items = db.list_shopping_items("shopping")
    assert len(items) == len(preview_seed.SHOPPING)
    assert [i["text"] for i in items if i["checked"]] == ["Bananas"]

    assert len(db.list_active_alerts("alert")) == 1


def test_seed_is_idempotent(tmp_db):
    assert preview_seed.seed("demo") is True
    assert preview_seed.seed("demo") is False

    assert len(db.list_users()) == 2
    assert len(db.list_shopping_items("shopping")) == len(preview_seed.SHOPPING)
    assert len(db.list_active_alerts("alert")) == 1


def test_seed_never_overwrites_what_a_user_changed(tmp_db):
    preview_seed.seed("demo")
    admin = db.list_users()[0]
    db.update_user(admin["id"], name="Renamed")
    for item in db.list_shopping_items("shopping"):
        db.remove_shopping_item(item["id"])
    for chore in db.list_chores("chores", admin["id"]):
        db.remove_chore(chore["id"], admin["id"])

    assert preview_seed.seed("demo") is False

    assert db.get_user(admin["id"])["name"] == "Renamed"
    assert db.list_shopping_items("shopping") == []
    assert db.list_chores("chores", admin["id"]) == []


def test_seed_leaves_a_household_set_up_through_the_app_alone(tmp_db):
    db.create_user("u1", "Real person", None, None, None, None, "2026-01-01T00:00:00+00:00", "admin")

    assert preview_seed.seed("demo") is False

    assert [u["name"] for u in db.list_users()] == ["Real person"]
    assert db.list_shopping_items("shopping") == []


def test_seed_rerun_after_a_partial_failure_does_not_duplicate_lists(tmp_db, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("boom")

    with monkeypatch.context() as m, pytest.raises(RuntimeError):
        m.setattr(db, "create_user", fail)
        preview_seed.seed("demo")
    assert db.list_users() == []

    assert preview_seed.seed("demo") is True
    assert len(db.list_shopping_items("shopping")) == len(preview_seed.SHOPPING)
    assert len(db.list_active_alerts("alert")) == 1


def test_seeded_admin_can_log_in_with_the_demo_pin(tmp_db):
    preview_seed.seed("demo")
    admin = db.list_users()[0]
    app = FastAPI()
    app.include_router(devices_api.router)
    app.include_router(users_api.router)
    client = TestClient(app)
    client.post("/api/devices/register")

    assert client.post(f"/api/users/{admin['id']}/login", json={"pin": "0000"}).status_code == 401
    response = client.post(f"/api/users/{admin['id']}/login", json={"pin": preview_seed.DEMO_PIN})

    assert response.status_code == 200
    assert client.get("/api/users/me").json()["role"] == "admin"


# --- preview dashboard ------------------------------------------------------


def test_preview_dashboard_is_valid_and_only_uses_offline_widgets():
    dashboard = yaml.safe_load(PREVIEW_DASHBOARD.read_text())
    config._validate_dashboard_config(dashboard)

    types = {w["type"] for w in dashboard["widgets"]}
    assert types <= OFFLINE_TYPES
    assert types <= set(PLUGIN_CLASSES_BY_TYPE)
    ids = {w["id"] for w in dashboard["widgets"]}
    assert {"chores", "shopping", "alert"} <= ids  # the widget ids the seed fills


# --- cookie names -----------------------------------------------------------


def test_cookie_names_default_to_the_historic_names():
    assert config.Settings.model_fields["cookie_name_prefix"].default == "tilora"
    assert auth.cookie_names("tilora") == ("tilora_device", "tilora_session")


def test_cookie_name_prefix_accepts_a_preview_id():
    cfg = config.Settings(cookie_name_prefix="tilora_pr-84")

    assert auth.cookie_names(cfg.cookie_name_prefix) == ("tilora_pr-84_device", "tilora_pr-84_session")


@pytest.mark.parametrize("bad", ["", "a b", "a;b", "a=b", "x" * 65])
def test_cookie_name_prefix_rejects_cookie_syntax(bad):
    with pytest.raises(ValidationError):
        config.Settings(cookie_name_prefix=bad)


# --- .preview/ files --------------------------------------------------------


def test_preview_contract_matches_the_app():
    contract = tomllib.loads((REPO_ROOT / ".preview" / "preview.toml").read_text())
    compose = yaml.safe_load((REPO_ROOT / ".preview" / "compose.yaml").read_text())

    service, _, command = contract["seed"].partition(":")
    assert service.strip() in compose["services"]
    assert "app.preview.seed" in command

    backend_env = dict(e.split("=", 1) for e in compose["services"]["backend"]["environment"])
    assert backend_env["DASHBOARD_CONFIG_PATH"] == "/app/app/preview/dashboard.yaml"
    assert "${PREVIEW_ID}" in backend_env["COOKIE_NAME_PREFIX"]
    assert contract["expose"]["backend"]["health_path"] == "/api/health"
    assert preview_seed.ADMIN["name"] in contract["login"]
    assert preview_seed.DEMO_PIN in contract["login"]


def test_preview_e2e_suite_matches_the_contract():
    """The e2e gate (.preview/e2e): its image tag must match the pinned
    @playwright/test version, it only runs under the e2e profile, and its
    demo login matches the seed."""
    contract = tomllib.loads((REPO_ROOT / ".preview" / "preview.toml").read_text())
    compose = yaml.safe_load((REPO_ROOT / ".preview" / "compose.yaml").read_text())
    e2e_dir = REPO_ROOT / ".preview" / "e2e"

    service = contract["e2e"].split(":", 1)[0].strip()
    e2e = compose["services"][service]
    assert e2e["profiles"] == ["e2e"]
    assert e2e["environment"] == ["BASE_URL=${PREVIEW_URL_FRONTEND}"]

    version = json.loads((e2e_dir / "package.json").read_text())["devDependencies"]["@playwright/test"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), "pin an exact version so it matches the image"
    lock = json.loads((e2e_dir / "package-lock.json").read_text())
    assert lock["packages"]["node_modules/@playwright/test"]["version"] == version
    assert f"FROM mcr.microsoft.com/playwright:v{version}-noble" in (e2e_dir / "Dockerfile").read_text()

    helpers = (e2e_dir / "tests" / "helpers.ts").read_text()
    assert f"name: '{preview_seed.ADMIN['name']}', pin: '{preview_seed.DEMO_PIN}'" in helpers
    assert f"name: '{preview_seed.MEMBER['name']}'" in helpers
