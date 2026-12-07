"""Client for iCloud's private Photos library via the unofficial `icloudpy`
package — full account access, gated by real Apple ID authentication
(including 2FA). Contrast with `icloud_shared_album.py`, which needs no
credentials at all but only exposes one publicly-shared album.

Credentials and sessions are per-user (see `app.storage.db.user_credentials`
and PhotosPlugin's per-provider `settings_scope`) — each household member
connects their own Apple ID, so every function here takes a `user_id` used
to key both the on-disk session cookies (under
`ICLOUD_SESSION_DIR/{user_id}/`) and the in-process service/photo-list cache.

Auth is two steps, mirroring icloudpy's own flow:
1. `start_auth(user_id, username, password)` builds a session — reusing a
   previously trusted one persisted on disk when possible — and reports
   whether a 2FA code is needed.
2. If so, `verify_2fa(user_id, code)` validates it and trusts the session so
   future backend restarts don't need an interactive 2FA prompt again, until
   Apple expires that trust (currently ~2 months), at which point
   `start_auth` will report `requires_2fa: True` again and this flow must be
   repeated.

The constructed `ICloudPyService` is itself cached in-process (not just its
on-disk cookies) since building one makes a real authenticate() network
call — reused across the auth check and every photo list/download.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import functools
import json
import logging
import os.path
import re
import shutil
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from icloudpy import ICloudPyService
from icloudpy.base import ICloudPySession
from icloudpy.exceptions import ICloudPyAPIResponseException, ICloudPyException, ICloudPyFailedLoginException
from icloudpy.services.photos import PhotoAsset

from app.config import ICLOUD_SESSION_DIR
from app.storage.cache import cache

logger = logging.getLogger(__name__)

# icloudpy's ICloudPySession (a requests.Session subclass) never passes a
# `timeout=` to the underlying requests call anywhere in the package — a
# stalled Apple server that accepts a TCP connection but never responds
# blocks the calling thread forever. Every call in this module runs on the
# dedicated _ICLOUD_EXECUTOR below (not the process-wide shared default
# executor), so a slow/stuck iCloud call can no longer pin a slot that
# unrelated asyncio.to_thread(...) calls elsewhere in the app depend on
# (including DB lookups in app.auth, run on every request) — this is the same
# class of bug already fixed for caldav.DAVClient (see caldav_client.py) and
# speedtest.Speedtest (see speedtest_runner.py), just without a
# constructor-level timeout= to lean on. Even so, `requests`' timeout= only
# bounds each individual blocking recv()/poll() call, not the total duration
# of a streamed read — a connection trickling data just under that per-call
# threshold can run for minutes. _download() below enforces a real wall-clock
# ceiling on the one read loop we can fully control; iCloudPySession's
# pagination internals can't get the same treatment without vendoring
# icloudpy, so isolating them onto their own bounded executor (rather than
# the shared default one) is the practical mitigation there.
#
# ICloudPyService.__init__ calls self.authenticate() immediately after
# constructing self.session = ICloudPySession(self) — the first network call
# happens *during construction*, before _build_service() below ever gets to
# touch the returned instance. Patching the *class* here, once, at import
# time is the only way to cover that first call along with every later one.
_ICLOUD_REQUEST_TIMEOUT = (10, 30)  # (connect, read) seconds

if not getattr(ICloudPySession.request, "_tilora_patched", False):
    _original_icloud_session_request = ICloudPySession.request

    @functools.wraps(_original_icloud_session_request)
    def _icloud_session_request_with_timeout(self, method, url, **kwargs):
        kwargs.setdefault("timeout", _ICLOUD_REQUEST_TIMEOUT)
        return _original_icloud_session_request(self, method, url, **kwargs)

    _icloud_session_request_with_timeout._tilora_patched = True
    ICloudPySession.request = _icloud_session_request_with_timeout

# Isolated from asyncio's shared default ThreadPoolExecutor (see comment
# above) — small on purpose, since its job is to cap how many threads iCloud
# work can ever occupy, not to add parallelism.
_ICLOUD_EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="icloud")


async def _run_in_icloud_executor(func, *args):
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_ICLOUD_EXECUTOR, func, *args)


_SERVICE_CACHE_TTL_SECONDS = 30 * 60
_PENDING_SERVICE_TTL_SECONDS = 10 * 60
_PHOTO_LIST_CACHE_TTL_SECONDS = 5 * 60
_DEFAULT_ALBUM = "All Photos"
# Bounds how long the producer thread in iter_photo_chunks will wait for the
# consumer to drain the queue before giving up and exiting on its own. If a
# consumer abandons the `async for` over this generator without it being
# aclose()'d (e.g. a DB error mid-loop in app.plugins.photos.indexer._run_scan),
# nobody calls queue.get() again — without this bound, the producer thread
# blocks in run_coroutine_threadsafe(...).result() *forever*, permanently
# occupying one worker slot in asyncio's shared default ThreadPoolExecutor
# (the same pool every asyncio.to_thread(db.*) call in this app uses). 30s is
# comfortably above the ~10s worst case for a single *live* consumer
# iteration (bounded by sqlite's busy_timeout, see app.storage.db._connect)
# plus scheduling overhead, so a merely-slow-but-alive consumer never trips
# it, while a truly abandoned one is bounded to roughly this long instead of
# indefinitely.
_QUEUE_PUT_TIMEOUT_SECONDS = 30
# Total wall-clock budget for downloading one photo's bytes, enforced by
# manually walking response.iter_content() below rather than relying on
# `requests`' timeout= (a per-recv()/poll() stall bound, not a total-duration
# one — see the module-level comment above). Comfortably above what a
# healthy connection needs for a single "medium"-size asset, and below the
# photo route's own 45s request timeout (app.api.photos) so a slow download
# fails as a download error rather than a 504.
_DOWNLOAD_TOTAL_TIMEOUT_SECONDS = 40


def _service_cache_key(user_id: str) -> str:
    return f"icloud_photos:service:{user_id}"


def _pending_service_cache_key(user_id: str) -> str:
    return f"icloud_photos:pending_service:{user_id}"


def _photo_list_cache_key(user_id: str) -> str:
    return f"icloud_photos:list:{user_id}"


def _asset_cache_key(user_id: str, photo_id: str) -> str:
    return f"icloud_photos:asset:{user_id}:{photo_id}"


# A looked-up asset carries signed download URLs, which Apple expires after a
# while -- keep it well under that so a cached one never serves a dead URL.
_ASSET_CACHE_TTL_SECONDS = 10 * 60

# Recently downloaded photo bytes, so the tile cycling back to a photo (or
# several devices showing the same one) doesn't re-download it from iCloud.
# Bounded by total size, oldest evicted first.
_BYTES_CACHE_MAX_BYTES = 64 * 1024 * 1024
_bytes_cache: OrderedDict[tuple[str, str], tuple[bytes, str]] = OrderedDict()
_bytes_cache_size = 0

# One full album listing per user at a time: concurrent cache misses used to
# each start their own (slow, paginated) listing and fill the 4-thread pool.
_list_locks: dict[str, asyncio.Lock] = {}


def _bytes_cache_get(user_id: str, photo_id: str) -> tuple[bytes, str] | None:
    key = (user_id, photo_id)
    hit = _bytes_cache.get(key)
    if hit is not None:
        _bytes_cache.move_to_end(key)
    return hit


def _bytes_cache_put(user_id: str, photo_id: str, value: tuple[bytes, str]) -> None:
    global _bytes_cache_size
    size = len(value[0])
    if size > _BYTES_CACHE_MAX_BYTES // 4:
        return
    key = (user_id, photo_id)
    if key in _bytes_cache:
        _bytes_cache_size -= len(_bytes_cache.pop(key)[0])
    _bytes_cache[key] = value
    _bytes_cache_size += size
    while _bytes_cache_size > _BYTES_CACHE_MAX_BYTES and _bytes_cache:
        _, (evicted, _) = _bytes_cache.popitem(last=False)
        _bytes_cache_size -= len(evicted)


def reset_process_state() -> None:
    """Drop the in-process bytes cache and list locks (tests run each case on a fresh event loop)."""
    global _bytes_cache_size
    _bytes_cache.clear()
    _bytes_cache_size = 0
    _list_locks.clear()


def _clear_bytes_cache(user_id: str) -> None:
    global _bytes_cache_size
    for key in [key for key in _bytes_cache if key[0] == user_id]:
        _bytes_cache_size -= len(_bytes_cache.pop(key)[0])


# Every caller passes `user["id"]` straight from `get_current_user` — always
# a server-generated `uuid4().hex` (see app.api.users.create_profile), never
# text a client can choose the content of — but validate the charset before
# it ever touches a path expression anyway, and use the os.path.realpath +
# str.startswith containment idiom (rather than Path.resolve() +
# Path.is_relative_to(), which static analysis doesn't credit as a
# sanitizing barrier) so a symlink planted at `ICLOUD_SESSION_DIR/<user_id>`
# still can't escape the session root.
_USER_ID_FORMAT = re.compile(r"^[A-Za-z0-9_-]+$")


def _session_dir(user_id: str) -> Path:
    if not _USER_ID_FORMAT.fullmatch(user_id):
        raise ValueError(f"Invalid user_id: {user_id!r}")
    base = os.path.realpath(ICLOUD_SESSION_DIR)
    candidate = os.path.realpath(os.path.join(base, user_id))
    if candidate != base and not candidate.startswith(base + os.sep):
        raise ValueError(f"Invalid user_id: {user_id!r}")
    return Path(candidate)


def is_configured(username: str | None, password: str | None) -> bool:
    return bool(username and password)


def _is_auth_error(exc: Exception) -> bool:
    if isinstance(exc, ICloudPyAPIResponseException):
        return exc.code in (421, 450, 500) or "Authentication required" in str(exc)
    return False


def _format_auth_error(exc: Exception) -> str:
    msg = str(exc)
    if "503" in msg or "Service Unavailable" in msg:
        return (
            "Apple authentication server is temporarily throttling or unavailable (HTTP 503). "
            "Please wait 15–30 minutes before trying again."
        )
    if "Invalid email/password" in msg:
        return "Invalid Apple ID or password."
    return "Could not connect to Apple ID."


def _build_service(user_id: str, username: str, password: str) -> ICloudPyService:
    session_dir = _session_dir(user_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    return ICloudPyService(username, password, cookie_directory=str(session_dir))


# Keyed by user_id so a second concurrent cache-miss for the same user awaits
# the first build's result instead of kicking off its own redundant
# _build_service (each its own full authenticate() call) — without this, two
# requests racing a cold cache (e.g. multiple tabs/devices, or a tile poll
# racing the post-connect immediate index scan) double the pool pressure at
# exactly the moment a user is actively interacting with the widget.
_service_build_locks: dict[str, asyncio.Lock] = {}


def _get_service_build_lock(user_id: str) -> asyncio.Lock:
    lock = _service_build_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _service_build_locks[user_id] = lock
    return lock


async def _get_or_build_service(
    user_id: str, username: str, password: str
) -> tuple[ICloudPyService | None, str | None]:
    cache_key = _service_cache_key(user_id)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached, None

    async with _get_service_build_lock(user_id):
        # Re-check: another caller may have finished building (and cached)
        # the service while we were waiting for the lock.
        cached = cache.get(cache_key)
        if cached is not None:
            return cached, None

        try:
            service = await _run_in_icloud_executor(_build_service, user_id, username, password)
        except ICloudPyFailedLoginException as exc:
            logger.warning("iCloud login failed for account '%s': %s", username, exc)
            return None, _format_auth_error(exc)
        except ICloudPyAPIResponseException as exc:
            logger.warning("iCloud API error initializing service for account '%s': %s", username, exc)
            return None, _format_auth_error(exc)
        except (ICloudPyException, Exception) as exc:
            logger.warning("iCloud service initialization failed for account '%s'", username, exc_info=True)
            return None, _format_auth_error(exc)

        if not service.requires_2fa:
            cache.set(cache_key, service, _SERVICE_CACHE_TTL_SECONDS)
        return service, None


async def start_auth(user_id: str, username: str, password: str) -> dict[str, Any]:
    """Authenticates (or resumes a trusted session); reports whether 2FA is needed."""
    try:
        service, error_msg = await _get_or_build_service(user_id, username, password)
    except Exception as exc:
        logger.warning("iCloud start_auth failed for user %s", user_id, exc_info=True)
        return {"connected": False, "requires_2fa": False, "error": _format_auth_error(exc)}

    if service is None:
        return {"connected": False, "requires_2fa": False, "error": error_msg}
    if service.requires_2fa:
        try:
            pushed = await _run_in_icloud_executor(service.trigger_2fa_push_notification)
            if not pushed:
                logger.warning("iCloud 2FA push notification trigger failed for account '%s'", username)
        except Exception:
            logger.warning("iCloud 2FA push notification failed for account '%s'", username, exc_info=True)
        cache.set(_pending_service_cache_key(user_id), service, _PENDING_SERVICE_TTL_SECONDS)
        return {"connected": False, "requires_2fa": True}
    return {"connected": True, "requires_2fa": False}


async def verify_2fa(user_id: str, code: str) -> bool:
    service = cache.get(_pending_service_cache_key(user_id))
    if service is None:
        return False

    def _verify() -> bool:
        if not service.validate_2fa_code(code):
            return False
        if not service.is_trusted_session:
            service.trust_session()
        return True

    try:
        verified = await _run_in_icloud_executor(_verify)
    except Exception:
        logger.warning("iCloud 2FA verification failed for user %s", user_id, exc_info=True)
        return False

    if verified:
        cache.delete(_pending_service_cache_key(user_id))
        cache.set(_service_cache_key(user_id), service, _SERVICE_CACHE_TTL_SECONDS)
    return verified


def clear_session_dir(user_id: str) -> None:
    session_dir = _session_dir(user_id)
    if session_dir.exists():
        shutil.rmtree(session_dir, ignore_errors=True)


def invalidate_service_cache(user_id: str, clear_disk: bool = False) -> None:
    """Drops any cached authenticated service/photo-list state for a user.

    `_get_or_build_service` only rebuilds when the cache is empty, so it has
    no way to notice on its own that the user's configured Apple ID
    changed — without this, a stale session (and cached photo list) for the
    *previous* account keeps serving requests for up to
    _SERVICE_CACHE_TTL_SECONDS after the switch. Called from
    app.api.icloud_auth whenever a user's credentials are set/cleared.
    """
    cache.delete(_service_cache_key(user_id))
    cache.delete(_pending_service_cache_key(user_id))
    cache.delete(_photo_list_cache_key(user_id))
    cache.delete_prefix(f"icloud_photos:asset:{user_id}:")
    _clear_bytes_cache(user_id)
    if clear_disk:
        clear_session_dir(user_id)


def is_connected_cached(user_id: str) -> bool:
    """Whether a trusted session is already live in-process for this user, with no network call.

    Used for a cheap status check; a full connectivity check happens
    implicitly the next time `list_photos` runs.
    """
    return cache.get(_service_cache_key(user_id)) is not None


def _photo_dict(asset: Any) -> dict[str, Any]:
    return {"id": asset.id, "filename": asset.filename}


async def list_photos(
    user_id: str, username: str, password: str, album_name: str = _DEFAULT_ALBUM
) -> list[dict[str, Any]]:
    """Metadata for photos in the given album. Cached briefly (see module docstring)."""
    cache_key = _photo_list_cache_key(user_id)
    cached = cache.get(cache_key)
    if cached is not None:
        return [_photo_dict(asset) for asset in cached]

    lock = _list_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        # Another request may have finished the listing while we waited.
        cached = cache.get(cache_key)
        if cached is not None:
            return [_photo_dict(asset) for asset in cached]
        return await _list_photos_uncached(user_id, username, password, album_name)


async def _list_photos_uncached(user_id: str, username: str, password: str, album_name: str) -> list[dict[str, Any]]:
    cache_key = _photo_list_cache_key(user_id)

    service, _ = await _get_or_build_service(user_id, username, password)
    if service is None or service.requires_2fa:
        return []

    def _list() -> list[Any]:
        album = service.photos.albums.get(album_name)
        if album is None:
            return []
        return list(album.photos)

    try:
        assets = await _run_in_icloud_executor(_list)
    except ICloudPyAPIResponseException as exc:
        logger.warning("iCloud API error in list_photos for user %s: %s", user_id, exc)
        if _is_auth_error(exc):
            invalidate_service_cache(user_id)
        return []
    except Exception as exc:
        logger.warning("iCloud list_photos failed for user %s: %s", user_id, exc, exc_info=True)
        return []

    cache.set(cache_key, assets, _PHOTO_LIST_CACHE_TTL_SECONDS)
    return [_photo_dict(asset) for asset in assets]


async def iter_photo_chunks(
    user_id: str, username: str, password: str, album_name: str = _DEFAULT_ALBUM, chunk_size: int = 200
) -> AsyncIterator[list[dict[str, Any]]]:
    """Metadata for photos in the given album, yielded in bounded-memory
    batches — for the background index scan (see app.plugins.photos.indexer),
    which can't afford `list_photos`'s `list(album.photos)` eagerly holding
    every asset (and Apple's paginated fetches behind it) in memory at once
    for a large library.

    Wraps icloudpy's blocking `PhotoAlbum.iter_chunks` generator (which
    performs blocking HTTP as it's pulled) via a producer thread feeding a
    small bounded queue, so at most a couple of chunks are ever in memory
    regardless of album size.

    Callers MUST ensure this generator is promptly `aclose()`'d if abandoned
    before exhaustion (e.g. via `contextlib.aclosing()`), not just dropped —
    see app.plugins.photos.plugin._enumerate_photo_ids_chunks for the
    required pattern. Even so, the producer thread's queue.put() calls are
    independently bounded by `_QUEUE_PUT_TIMEOUT_SECONDS` so it can never
    block forever regardless of when (or whether) aclose() runs.
    """
    service, _ = await _get_or_build_service(user_id, username, password)
    if service is None or service.requires_2fa:
        return

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    sentinel = object()

    def _put(item: Any) -> bool:
        """Puts `item` onto `queue` from the producer thread, bounded so a
        consumer that's gone away for good can't pin this thread (and its
        shared default-executor slot) forever. Returns False if the item
        couldn't be delivered within the timeout, in which case the caller
        should stop producing.
        """
        future = asyncio.run_coroutine_threadsafe(queue.put(item), loop)
        try:
            future.result(timeout=_QUEUE_PUT_TIMEOUT_SECONDS)
            return True
        except concurrent.futures.TimeoutError:
            # Safe from this thread: run_coroutine_threadsafe bridges `future`
            # to the underlying queue.put() Task via asyncio's internal
            # future-chaining, whose cancel-propagation already dispatches
            # through loop.call_soon_threadsafe — cancelling `future` here
            # correctly injects CancelledError into queue.put()'s await point
            # on the loop thread and unblocks it.
            future.cancel()
            logger.warning(
                "iCloud iter_photo_chunks producer for user %s timed out after %ss waiting for the "
                "consumer to drain the queue — abandoning this scan.",
                user_id,
                _QUEUE_PUT_TIMEOUT_SECONDS,
            )
            return False

    def _produce() -> None:
        try:
            album = service.photos.albums.get(album_name)
            if album is not None:
                for chunk in album.iter_chunks(chunk_size=chunk_size):
                    dicts = [_photo_dict(asset) for asset in chunk]
                    if not _put(dicts):
                        return
        except ICloudPyAPIResponseException as exc:
            logger.warning("iCloud API error in iter_photo_chunks for user %s: %s", user_id, exc)
            if _is_auth_error(exc):
                invalidate_service_cache(user_id)
        except Exception as exc:
            logger.warning("iCloud iter_photo_chunks failed for user %s: %s", user_id, exc, exc_info=True)
        finally:
            _put(sentinel)

    # run_in_executor already returns a scheduled asyncio.Future (unlike
    # asyncio.to_thread's coroutine), so it's awaited directly below rather
    # than wrapped in create_task, which requires a coroutine.
    producer = loop.run_in_executor(_ICLOUD_EXECUTOR, _produce)
    try:
        while True:
            item = await queue.get()
            if item is sentinel:
                break
            yield item
    finally:
        await producer


async def fetch_photo_bytes(
    user_id: str, username: str, password: str, photo_id: str, album_name: str = _DEFAULT_ALBUM
) -> tuple[bytes, str] | None:
    """The raw bytes + content-type for one photo, by id from `list_photos`.

    Resolves the asset from (in order) the recently-listed album, a cached
    single-record lookup, or a fresh CloudKit lookup of just that record --
    never a full album listing unless the lookup itself fails. Listing a
    large library pages through every photo and used to outlast the photo
    route's timeout (a 504) every time the 5-minute list cache expired.
    """
    hit = _bytes_cache_get(user_id, photo_id)
    if hit is not None:
        return hit

    asset = await _resolve_asset(user_id, username, password, photo_id, album_name)
    if asset is None:
        return None
    result = await _download_asset(user_id, asset, photo_id)
    if result is not None:
        _bytes_cache_put(user_id, photo_id, result)
    return result


async def _resolve_asset(
    user_id: str, username: str, password: str, photo_id: str, album_name: str
) -> PhotoAsset | None:
    listed = cache.get(_photo_list_cache_key(user_id))
    if listed is not None:
        asset = next((a for a in listed if a.id == photo_id), None)
        if asset is not None:
            return asset

    asset_key = _asset_cache_key(user_id, photo_id)
    asset = cache.get(asset_key)
    if asset is not None:
        return asset

    service, _ = await _get_or_build_service(user_id, username, password)
    if service is None or service.requires_2fa:
        return None

    try:
        asset = await _run_in_icloud_executor(_lookup_asset, service, photo_id)
    except ICloudPyAPIResponseException as exc:
        logger.warning("iCloud API error looking up photo %s for user %s: %s", photo_id, user_id, exc)
        if _is_auth_error(exc):
            invalidate_service_cache(user_id)
            return None
        asset = None
    except Exception as exc:
        logger.warning("iCloud lookup failed for photo %s (user %s): %s", photo_id, user_id, exc, exc_info=True)
        asset = None

    if asset is None:
        # Fall back to the (slow, but single-flight) full listing.
        try:
            await list_photos(user_id, username, password, album_name)
        except Exception:
            logger.warning("iCloud failed listing photos during fetch_photo_bytes for user %s", user_id, exc_info=True)
        listed = cache.get(_photo_list_cache_key(user_id)) or []
        return next((a for a in listed if a.id == photo_id), None)

    cache.set(asset_key, asset, _ASSET_CACHE_TTL_SECONDS)
    return asset


def _lookup_asset(service: Any, photo_id: str) -> PhotoAsset | None:
    """Fetch one photo's master record by id (a CloudKit records/lookup) and
    wrap it in icloudpy's PhotoAsset -- whose download versions only need the
    master record, so the asset record is left empty."""
    photos = service.photos
    url = f"{photos._service_endpoint}/records/lookup?{urlencode(photos.params)}"
    body = json.dumps({"records": [{"recordName": photo_id}], "zoneID": photos.zone_id})
    response = photos.session.post(url, data=body, headers={"Content-type": "text/plain"})
    records = response.json().get("records") or []
    record = next((r for r in records if r.get("recordName") == photo_id and "fields" in r), None)
    if record is None:
        return None
    return PhotoAsset(photos, record, {})


async def _download_asset(user_id: str, asset: Any, photo_id: str) -> tuple[bytes, str] | None:

    def _download() -> tuple[bytes, str] | None:
        response = asset.download("medium")
        if response is None:
            return None
        # response.content (b"".join(self.iter_content(...))) has no total
        # duration cap — a connection trickling small chunks in under
        # `requests`' per-recv() timeout can run for minutes. Walk the chunks
        # ourselves against a wall-clock deadline instead, so a slow-trickle
        # stall is actually aborted rather than just outlasting the caller's
        # timeout while still pinning this thread.
        deadline = time.monotonic() + _DOWNLOAD_TOTAL_TIMEOUT_SECONDS
        chunks: list[bytes] = []
        try:
            for chunk in response.iter_content(chunk_size=65536):
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise TimeoutError(
                        f"iCloud photo download for {photo_id} exceeded {_DOWNLOAD_TOTAL_TIMEOUT_SECONDS}s total"
                    )
        finally:
            response.close()
        return b"".join(chunks), response.headers.get("content-type", "image/jpeg")

    try:
        return await _run_in_icloud_executor(_download)
    except ICloudPyAPIResponseException as exc:
        logger.warning("iCloud API error downloading photo %s for user %s: %s", photo_id, user_id, exc)
        if _is_auth_error(exc):
            invalidate_service_cache(user_id)
        return None
    except Exception as exc:
        logger.warning("iCloud download failed for photo %s (user %s): %s", photo_id, user_id, exc, exc_info=True)
        return None
