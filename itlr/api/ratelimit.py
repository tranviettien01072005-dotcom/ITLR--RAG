"""Rate limiting TRONG TIẾN TRÌNH (sliding window) cho API FastAPI.

Giới hạn theo client IP trên các endpoint đắt (chat gọi LLM, search chạy retrieval).
Chỉ dùng một worker và một replica. Mặc định bỏ qua forwarding headers; sau reverse
proxy chỉ bật proxy headers với danh sách IP proxy tin cậy tường minh. Cấu hình qua env (đọc LẠI mỗi lần gọi — đổi runtime không cần restart):

    ITLR_RATE_SEARCH_PER_MIN = 120   (0 = tắt limiter cho bucket này)
    ITLR_RATE_CHAT_PER_MIN   = 30

429 trả kèm Retry-After để client/backoff đúng nghĩa, không âm thầm bỏ qua.
"""

from __future__ import annotations

import ipaddress
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_LOCK = threading.Lock()
# Bucket này -> (IP -> deque timestamps). Giữ trong RAM; chỉ nhãn IP nên nhẹ.
_HITS: dict[str, dict[str, deque[float]]] = defaultdict(dict)
MAX_TRACKED_KEYS = 100_000  # chống phình RAM khi bị dội request giả IP
_SLOTS: dict[str, threading.BoundedSemaphore] = {}


def _env_int(name: str, default: int) -> int:
    raw = str(os.environ.get(name, "")).strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    if value < 0:
        return default
    return value


def _trusted_proxy(host: str) -> bool:
    raw = os.environ.get("ITLR_TRUSTED_PROXIES", "")
    networks = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            continue
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(address in network for network in networks)


def client_ip(request: Request) -> str:
    host = request.client.host if request.client else ""
    host = host or "unknown"
    # Behind the single Express proxy every web user shares one peer address; only trust
    # forwarding headers from explicitly configured proxy addresses.
    if _trusted_proxy(host):
        forwarded = request.headers.get("x-forwarded-for", "")
        first = forwarded.split(",", 1)[0].strip()
        if first:
            try:
                return str(ipaddress.ip_address(first))
            except ValueError:
                pass
    return host


def acquire_slot(bucket: str, default_limit: int) -> str | None:
    """Non-blocking in-flight cap; returns a token to release, or None when saturated."""
    limit = _env_int(f"ITLR_CONCURRENCY_{bucket}", default_limit)
    if limit <= 0:
        return ""
    with _LOCK:
        sem = _SLOTS.get(bucket)
        if sem is None:
            sem = threading.BoundedSemaphore(limit)
            _SLOTS[bucket] = sem
    if not sem.acquire(blocking=False):
        return None
    return bucket


def release_slot(token: str | None) -> None:
    if not token:
        return
    sem = _SLOTS.get(token)
    if sem is not None:
        try:
            sem.release()
        except ValueError:
            pass


def enforce(request: Request, bucket: str, default_per_min: int) -> None:
    limit = _env_int(f"ITLR_RATE_{bucket}_PER_MIN", default_per_min)
    if limit <= 0:
        return
    key = client_ip(request)
    now = time.monotonic()
    with _LOCK:
        per_ip = _HITS[bucket]
        if key not in per_ip and len(per_ip) >= MAX_TRACKED_KEYS:
            expired = [ip for ip, times in per_ip.items() if not times or now - times[-1] > 60]
            for ip in expired:
                del per_ip[ip]
            if len(per_ip) >= MAX_TRACKED_KEYS:
                raise HTTPException(status_code=429, detail="Rate limiter capacity reached",
                                    headers={"Retry-After": "60"})
        hits = per_ip.setdefault(key, deque())
        while hits and now - hits[0] > 60.0:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(
                status_code=429,
                detail=f"Quá nhiều yêu cầu ({bucket}). Thử lại sau ít phút.",
                headers={"Retry-After": "60"},
            )
        hits.append(now)


def reset(state: dict | None = None) -> None:
    """Chỉ dành cho test: dọn sạch đếm rate."""
    with _LOCK:
        _HITS.clear()


def validate_workers() -> None:
    """In-memory buckets require exactly one process; deployment must enforce one replica."""
    for name in ("WEB_CONCURRENCY", "UVICORN_WORKERS"):
        if os.environ.get(name, "1") != "1":
            raise RuntimeError(f"{name} must be 1 with the in-process rate limiter")
