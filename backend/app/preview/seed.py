"""Demo seed for throwaway preview copies of Tilora.

Run by the preview runner (claude-queue) once the stack is healthy, on a fresh
database (see `seed` in .preview/preview.toml):

    uv run python -m app.preview.seed

It creates a fake two-person household so a reviewer lands on a dashboard
that already has profiles, a to-do list, a shopping list and an alert:

- "Alex (demo)": admin, PIN 1234
- "Sam (demo)": member, no PIN

Everything here is made up. It refuses to run unless PREVIEW_PROFILE is set,
so it can never touch a real install by accident, and it is idempotent: once
any profile exists (seeded, or created through the app's own setup screen) it
changes nothing, so it never overwrites what someone did in the app.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from uuid import uuid4

from app.auth import hash_pin
from app.storage import db

PROFILES = ("demo", "live")

DEMO_PIN = "1234"
ADMIN = {"name": "Alex (demo)", "avatar": "🦊", "role": "admin", "pin": DEMO_PIN}
MEMBER = {"name": "Sam (demo)", "avatar": "🐢", "role": "member", "pin": None}

# (text, completed)
ADMIN_CHORES = [
    ("Take the recycling out", False),
    ("Water the basil", False),
    ("Book a dentist appointment", True),
]
MEMBER_CHORES = [
    ("Finish the library book", False),
    ("Feed the cat", False),
]
# (text, added_by, checked)
SHOPPING = [
    ("Oat milk", ADMIN["name"], False),
    ("Eggs", MEMBER["name"], False),
    ("Coffee beans", ADMIN["name"], False),
    ("Tortillas", MEMBER["name"], False),
    ("Bananas", ADMIN["name"], True),
]
ALERT = ("This is a preview copy with fake demo data. Nothing here is real.", "info")


class SeedRefused(RuntimeError):
    pass


def seed(profile: str | None) -> bool:
    """Seed the demo household. Returns True if it seeded, False if there was
    already data to leave alone. Raises SeedRefused outside a preview."""
    if profile not in PROFILES:
        raise SeedRefused(
            "PREVIEW_PROFILE is not set to demo or live: this seed only runs inside a preview copy, "
            "never against a real install."
        )
    db.init_db()
    if db.list_users():
        return False

    admin_id, member_id = uuid4().hex, uuid4().hex

    # Lists first, profiles last: if anything below fails, no profile exists
    # yet, so a re-run starts over instead of skipping. Each list is only
    # filled while it is still empty, so a re-run never adds duplicates.
    for user_id, chores in ((admin_id, ADMIN_CHORES), (member_id, MEMBER_CHORES)):
        if db.list_chores("chores", user_id):
            continue
        for text, completed in chores:
            chore = db.add_chore("chores", user_id, text)
            if completed:
                db.complete_chore(chore["id"], user_id)

    if not db.list_shopping_items("shopping"):
        for text, added_by, checked in SHOPPING:
            item = db.add_shopping_item("shopping", text, added_by)
            if checked:
                db.check_shopping_item(item["id"], added_by)

    if not db.list_active_alerts("alert"):
        db.create_alert("alert", ALERT[0], ALERT[1])

    for user_id, user in ((admin_id, ADMIN), (member_id, MEMBER)):
        pin_hash = pin_salt = pin_iterations = None
        if user["pin"]:
            pin_hash, pin_salt, pin_iterations = hash_pin(user["pin"])
        # A fresh timestamp each, so the login screen (ordered by created_at)
        # always lists the admin first.
        created_at = datetime.now(UTC).isoformat()
        db.create_user(
            user_id, user["name"], user["avatar"], pin_hash, pin_salt, pin_iterations, created_at, user["role"]
        )
    return True


def main() -> int:
    try:
        seeded = seed(os.environ.get("PREVIEW_PROFILE"))
    except SeedRefused as e:
        print(f"preview seed: {e}", file=sys.stderr)
        return 2
    print("preview seed: demo household created" if seeded else "preview seed: profiles already exist, nothing to do")
    return 0


if __name__ == "__main__":
    sys.exit(main())
