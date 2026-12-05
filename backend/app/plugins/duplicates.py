"""Find tile instances that duplicate each other.

Two kinds of group, shown together on the tile report:

* **exact** — same widget type, on the same tab, with identical effective
  settings (ignoring purely cosmetic keys such as ``title``). The same tile
  on two different tabs is often deliberate, so that's only "likely". Removing all but one of these
  loses nothing, so the report offers a "Remove duplicates" action for them.
* **likely** — same widget type and either the same derived label (the
  condition that makes ``naming.display_names`` append " (2)", " (3)" ...)
  or identical settings on different tabs. These are shown for review only.

Personal-scope tiles whose real configuration lives in per-user
``widget_user_settings`` rows can't be proven identical from the shared
settings alone, so they are never reported as *exact*.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

# Settings that only change how a tile is labelled, not what it shows.
COSMETIC_SETTING_KEYS = frozenset({"title"})

DuplicateKind = Literal["exact", "likely"]


@dataclass(frozen=True)
class TileFingerprint:
    widget_id: str
    widget_type: str
    source: str  # "builtin" | "custom"
    settings: dict[str, Any]
    label: str
    order: int  # lower = older; builtins sort before customs
    tab: str = ""
    # False when the shared settings don't capture what the tile shows (a
    # personal-scope tile with per-user overrides) or aren't known at all
    # (plugin not loaded) — such tiles can only ever be "likely" duplicates.
    comparable: bool = True


def _settings_key(settings: dict[str, Any]) -> str:
    meaningful = {k: v for k, v in settings.items() if k not in COSMETIC_SETTING_KEYS}
    return json.dumps(meaningful, sort_keys=True, default=str)


def _suggested_keep(members: list[TileFingerprint]) -> str:
    return min(members, key=lambda m: (m.source != "builtin", m.order, m.widget_id)).widget_id


def find_duplicate_groups(tiles: list[TileFingerprint]) -> list[dict[str, Any]]:
    """Group duplicate tiles. Returns one dict per group of 2+ tiles:
    ``{group_id, kind, type, tile_ids, suggested_keep_id}``. ``tile_ids`` are
    ordered with the suggested keep first, then oldest to newest."""
    groups: list[dict[str, Any]] = []
    in_exact: set[str] = set()

    exact_buckets: dict[tuple[str, str, str], list[TileFingerprint]] = {}
    for tile in tiles:
        if not tile.comparable:
            continue
        exact_buckets.setdefault((tile.widget_type, tile.tab, _settings_key(tile.settings)), []).append(tile)

    # Union-find over "same label" and "same settings, any tab" so a tile
    # linked to the group either way lands in a single likely group.
    parent: dict[str, str] = {t.widget_id: t.widget_id for t in tiles}

    def _find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _link(bucket_key_fn: Any) -> None:
        first_by_key: dict[Any, str] = {}
        for tile in tiles:
            key = bucket_key_fn(tile)
            if key is None:
                continue
            if key in first_by_key:
                parent[_find(tile.widget_id)] = _find(first_by_key[key])
            else:
                first_by_key[key] = tile.widget_id

    _link(lambda t: (t.widget_type, "label", t.label))
    _link(lambda t: (t.widget_type, "settings", _settings_key(t.settings)) if t.comparable else None)

    likely_buckets: dict[str, list[TileFingerprint]] = {}
    for tile in tiles:
        likely_buckets.setdefault(_find(tile.widget_id), []).append(tile)

    def _emit(kind: DuplicateKind, members: list[TileFingerprint]) -> None:
        keep = _suggested_keep(members)
        ordered = sorted(members, key=lambda m: (m.widget_id != keep, m.source != "builtin", m.order, m.widget_id))
        groups.append(
            {
                "group_id": f"{kind}:{keep}",
                "kind": kind,
                "type": members[0].widget_type,
                "tile_ids": [m.widget_id for m in ordered],
                "suggested_keep_id": keep,
            }
        )

    for members in exact_buckets.values():
        if len(members) >= 2:
            _emit("exact", members)
            in_exact.update(m.widget_id for m in members)

    for members in likely_buckets.values():
        remaining = [m for m in members if m.widget_id not in in_exact]
        if len(remaining) >= 2:
            _emit("likely", remaining)

    groups.sort(key=lambda g: (g["kind"] != "exact", g["type"], g["group_id"]))
    return groups


def exact_group_containing(groups: list[dict[str, Any]], widget_id: str) -> dict[str, Any] | None:
    for group in groups:
        if group["kind"] == "exact" and widget_id in group["tile_ids"]:
            return group
    return None
