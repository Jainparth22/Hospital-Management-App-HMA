# backend/cache.py
import os
from typing import Any, Dict, Optional

from flask_caching import Cache

# Default cache object; real configuration happens in init_cache()
# No constructor config: it would override the application's settings.
cache = Cache()

# ---- TTL / policy constants (seconds) --------------------------------------

# Global default, if app.config["CACHE_DEFAULT_TIMEOUT"] is not set
DEFAULT_CACHE_TIMEOUT = 60

# API-level policies – tune these for performance vs freshness
DOCTOR_AVAILABILITY_TTL = 60          # doctor schedule is time-sensitive
PATIENT_SEARCH_TTL = 300              # search results can be cached a bit longer


# ---- Initialization --------------------------------------------------------

def init_cache(app):
    """
    Initialize the flask-caching Cache with Redis URL from app config / env.

    Priority:
      1. app.config["REDIS_URL"]
      2. app.config["CELERY_BROKER_URL"]
      3. ENV REDIS_URL
      4. "redis://localhost:6379/0"

    Also ensures CACHE_DEFAULT_TIMEOUT is set.
    """
    # Try app config first
    redis_url = (
        app.config.get("REDIS_URL")
        or app.config.get("CELERY_BROKER_URL")
        or os.getenv("REDIS_URL")
        or "redis://localhost:6379/0"
    )

    default_timeout = int(app.config.get("CACHE_DEFAULT_TIMEOUT", DEFAULT_CACHE_TIMEOUT))

    cache_config = {
        "CACHE_TYPE": app.config.get("CACHE_TYPE", "RedisCache"),
        "CACHE_REDIS_URL": redis_url,
        "CACHE_DEFAULT_TIMEOUT": default_timeout,
    }

    # Merge into app config so @cache.cached on views sees these settings
    app.config.update(cache_config)
    cache.init_app(app)
    return cache


# ---- Safe low-level helpers ------------------------------------------------

def cache_get(key: str, default: Any = None) -> Any:
    """
    Safe wrapper around cache.get().
    Never raises; returns default on error or missing value.
    """
    try:
        value = cache.get(key)
        return default if value is None else value
    except Exception:
        return default


def cache_set(key: str, value: Any, timeout: Optional[int] = None) -> None:
    """
    Safe wrapper around cache.set().
    Never raises; ignores errors (so Redis outages don't crash API).
    """
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        pass


def invalidate_key(name: str):
    """
    Delete a single cache key (safe).
    Keeps silent on errors so cache problems don't crash the app.
    """
    try:
        cache.delete(name)
    except Exception:
        # don't crash on cache issues
        pass


def _get_redis_client():
    """
    Try several ways to obtain the underlying redis-py client from flask-caching's Cache.
    Returns None if not available.
    """
    client = getattr(cache, "cache", None)
    if client is None:
        return None

    # Different flask-caching versions expose the redis client differently.
    for attr in ("_client", "client", "redis_client"):
        c = getattr(client, attr, None)
        if c is not None:
            return c

    # In some wrappers the client is the object itself
    return client


def invalidate_pattern(pattern: str):
    """
    Delete keys matching pattern using SCAN (non-blocking).

    Use patterns like "doctor:availability:*" or "patient:search:*".
    SCAN is preferred over KEYS in production because KEYS blocks Redis on large DBs.
    """
    try:
        r = _get_redis_client()
        if r is None:
            return

        # scan_iter returns bytes or str depending on client/serializer.
        for raw_k in r.scan_iter(match=pattern):
            # normalize key to str for cache.delete usage
            k = raw_k.decode("utf-8") if isinstance(raw_k, (bytes, bytearray)) else raw_k
            try:
                # prefer server-side delete via redis client
                try:
                    r.delete(raw_k)
                except Exception:
                    # fallback to cache.delete which may have prefix logic
                    try:
                        cache.delete(k)
                    except Exception:
                        pass
            except Exception:
                # ignore per-key failures; continue scanning
                continue
    except Exception:
        # never raise from cache cleanup
        pass


# ---- Key builders: doctor availability & patient search --------------------

def doctor_availability_cache_key(doctor_id: int, for_date: str) -> str:
    """
    Build a stable cache key for doctor availability endpoint.

    for_date: string in 'YYYY-MM-DD' (IST handling is done at the API/service layer).
    Example key: 'doctor:availability:42:2025-11-25'
    """
    return f"doctor:availability:{doctor_id}:{for_date}"


def patient_search_cache_key(
    search_term: str,
    page: int = 1,
    per_page: int = 20,
    extra_filters: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Build a stable cache key for patient search.

    extra_filters is a dict (e.g. {"gender": "F", "age_min": 20}).
    We sort keys so order does not change the cache key.
    Example:
      'patient:search:q=rahul|page=1|per_page=20|age_min=20|gender=F'
    """
    search_term = (search_term or "").strip().lower()
    base_parts = [
        f"q={search_term}",
        f"page={page}",
        f"per_page={per_page}",
    ]

    if extra_filters:
        # sort by key for deterministic key
        for k in sorted(extra_filters.keys()):
            v = extra_filters[k]
            base_parts.append(f"{k}={v}")

    joined = "|".join(base_parts)
    return f"patient:search:{joined}"


# ---- High-level convenience functions for API usage ------------------------

def cache_doctor_availability(doctor_id: int, for_date: str, data: Any) -> None:
    """
    Store doctor availability payload with the configured TTL.
    """
    key = doctor_availability_cache_key(doctor_id, for_date)
    cache_set(key, data, timeout=DOCTOR_AVAILABILITY_TTL)


def get_cached_doctor_availability(doctor_id: int, for_date: str) -> Any:
    """
    Fetch cached doctor availability payload if present.
    Returns None when missing / error.
    """
    key = doctor_availability_cache_key(doctor_id, for_date)
    return cache_get(key, default=None)


def cache_patient_search_result(
    search_term: str,
    data: Any,
    page: int = 1,
    per_page: int = 20,
    extra_filters: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Store patient search results payload with the configured TTL.
    """
    key = patient_search_cache_key(
        search_term=search_term,
        page=page,
        per_page=per_page,
        extra_filters=extra_filters,
    )
    cache_set(key, data, timeout=PATIENT_SEARCH_TTL)


def get_cached_patient_search_result(
    search_term: str,
    page: int = 1,
    per_page: int = 20,
    extra_filters: Optional[Dict[str, Any]] = None,
) -> Any:
    """
    Fetch cached patient search results payload if present.
    Returns None when missing / error.
    """
    key = patient_search_cache_key(
        search_term=search_term,
        page=page,
        per_page=per_page,
        extra_filters=extra_filters,
    )
    return cache_get(key, default=None)


# ---- Targeted invalidation helpers ----------------------------------------

def invalidate_doctor_availability(doctor_id: Optional[int] = None) -> None:
    """
    Invalidate doctor availability cache.

    - If doctor_id is given: clears that doctor's availability across all dates.
      Pattern: 'doctor:availability:<id>:*'
    - If doctor_id is None: clears all doctor availability keys.
      Pattern: 'doctor:availability:*'
    """
    if doctor_id is None:
        pattern = "doctor:availability:*"
    else:
        pattern = f"doctor:availability:{doctor_id}:*"

    invalidate_pattern(pattern)


def invalidate_patient_search_cache() -> None:
    """
    Invalidate all patient search cache entries.
    Pattern: 'patient:search:*'
    """
    invalidate_pattern("patient:search:*")
