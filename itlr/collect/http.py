"""Khối kiểm tra robots.txt + rate limiting + HTTP client có retry/backoff/timeout.

Đảm bảo "chỉ thu thập nguồn ĐƯỢC PHÉP":
- robots: robotparser của urllib, cache theo host; khi KHÔNG tải được robots.txt
  (lỗi mạng/5xx) thì coi như KHÔNG ĐƯỢC phép (cẩn trọng theo chuẩn RFC 9309);
  404/403/410 hoặc robots trống nghĩa là mọi URL được phép.
- rate: thời gian tối thiểu giữa 2 lần gọi đến CÙNG host + jitter, chống spam máy chủ;
  tôn trọng Crawl-delay trong robots.txt.
- client: fetch() trả (status, body_bytes); retry exponential backoff + jitter cho
  429/5xx/timeout; mọi lỗi đều được LOG — không nuốt âm thầm (sàn CONSTRAINTS §2).
"""

from __future__ import annotations

import logging
import ipaddress
import socket
import random
import time
import urllib.error

import httpx
import urllib.robotparser
import urllib.parse

LOG = logging.getLogger("itlr.collect")

USER_AGENT = ("Mozilla/5.0 (compatible; ITLR-RAG/2.0; academic-research-crawler)")


class RobotsCtx:
    """Kiểm tra robots.txt theo host, cache TTL (mặc định 1h/host)."""

    def __init__(self, timeout=10.0, user_agent=USER_AGENT, fetcher=None, ttl=3600.0):
        self.timeout = float(timeout)
        self.user_agent = user_agent
        self._fetcher = fetcher or self._default_fetch
        self._ttl = float(ttl)
        self._cache: dict[str, tuple[dict, float]] = {}  # host → ({"kind": parsed|empty|unknown}, ts)

    @staticmethod
    def _default_fetch(url, timeout):
        status, body = HttpFetcher(timeout_connect=timeout, request_timeout=timeout,
                                   max_retries=0, max_bytes=512 * 1024).fetch(
                                       url, respect_robots=False)
        if status >= 400:
            raise urllib.error.HTTPError(url, status, 'robots.txt fetch failed', None, None)
        return body.decode('utf-8', errors='replace')

    def _robots_for(self, scheme_netloc: str):
        """Trả về ("rp", RobotFileParser) | ("empty", None) | ("unknown", None)."""
        now = time.time()
        hit = self._cache.get(scheme_netloc)
        if hit and now - hit[1] < self._ttl:
            return hit[0]

        kind, parser = "unknown", None
        try:
            text = self._fetcher(f"https://{scheme_netloc}/robots.txt", self.timeout)
            parser = urllib.robotparser.RobotFileParser()
            if text.strip():
                parser.parse(text.splitlines())
                kind = "rp"
            else:
                kind = "empty"
        except Exception as exc:  # noqa: BLE001
            code = getattr(exc, "code", None)
            if code in (403, 404, 410):
                LOG.info("robots.txt %s → HTTP %s (không tồn tại/khóa → cho phép crawl)",
                         scheme_netloc, code)
                kind = "empty"
            else:
                LOG.warning("robots.txt %s KHÔNG truy cập được (%s) → TỪ CHỐI crawl "
                            "theo mặc định an toàn đến khi kiểm tra được (RFC 9309).",
                            scheme_netloc, exc)
                kind = "unknown"

        self._cache[scheme_netloc] = ((kind, parser), now)
        return (kind, parser)

    def allowed(self, url) -> tuple[bool, float]:
        """Trả về (cho_phép, crawl_delay_s). Delay = Crawl-delay nếu robotparser khai báo."""
        p = urllib.parse.urlsplit(url)
        kind, parser = self._robots_for(p.netloc)
        if kind == "unknown" or (kind == "rp" and parser is None):
            return False, 0.0
        if kind == "empty":
            return True, 0.0
        ok = parser.can_fetch(self.user_agent, url)
        if not ok:
            LOG.info("robots.txt từ chối: %s", url)
            return False, 0.0
        delay = 0.0
        try:
            d = parser.crawl_delay(self.user_agent)
            delay = float(d) if d else 0.0
        except Exception:  # noqa: BLE001
            delay = 0.0
        return True, delay


class RateLimiter:
    """Giới hạn tần suất: >= min_interval giây giữa 2 lần gọi cùng host (+ jitter).

    Tuần tự, không thread pool — đơn giản, dễ đoán, tiết kiệm tài nguyên.
    """

    def __init__(self, min_interval=3.0, jitter=0.5, sleeper=time.sleep):
        self.min_interval = float(min_interval)
        self.jitter = float(jitter)
        self._sleeper = sleeper
        self._last: dict[str, float] = {}

    def wait(self, host: str, extra_delay: float = 0.0) -> float:
        """Chờ đến lượt của `host`; trả về số giây đã chờ."""
        now = time.monotonic()
        last = self._last.get(host, 0.0)
        base = max(self.min_interval, float(extra_delay))
        wait_s = (last + base) - now
        if self.jitter and wait_s > 0:
            wait_s += random.uniform(0, self.jitter)
        sleep_s = max(0.0, wait_s)
        if sleep_s > 0:
            self._sleeper(sleep_s)
        self._last[host] = time.monotonic()
        return sleep_s


class HttpError(Exception):
    """Fetch thất bại sau hết số lần thử (hoặc bị robots từ chối)."""


class _RobotsDenied(HttpError):
    """A denied redirect is a policy decision, not a retryable network failure."""


class _UnsafeTarget(HttpError):
    """Crawler destinations must stay on the public HTTP(S) network."""


def _public_addresses(url: str) -> list:
    """Resolve once and reject every non-public address in the answer."""
    try:
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme not in ("http", "https") or not parts.hostname
                or parts.username is not None or parts.password is not None):
            raise ValueError("Public HTTP(S) URL without credentials required")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        try:
            addresses = [ipaddress.ip_address(parts.hostname)]
        except ValueError:
            addresses = [ipaddress.ip_address(row[4][0]) for row in
                         socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)]
        if not addresses or any(not address.is_global or address.is_multicast for address in addresses):
            raise ValueError("Non-public crawler destination")
        return addresses
    except (ValueError, OSError) as exc:
        raise _UnsafeTarget("Crawler target rejected: public HTTP(S) destination required") from exc


def _validate_public_url(url: str) -> None:
    _public_addresses(url)


class _PublicTransport(httpx.HTTPTransport):
    """Connect to a validated numeric address while retaining HTTP Host and TLS SNI.

    Connections cannot be reused across names sharing an IP: each hostname must have
    its own certificate verification. Environment proxies must not bypass this transport.
    """

    def __init__(self):
        super().__init__(trust_env=False, limits=httpx.Limits(max_keepalive_connections=0))

    def handle_request(self, request):
        address = _public_addresses(str(request.url))[0]
        pinned = httpx.Request(
            request.method, request.url.copy_with(host=str(address)),
            headers=request.headers, stream=request.stream,
            extensions={**request.extensions, 'sni_hostname': request.url.host})
        return super().handle_request(pinned)


class HttpFetcher:
    """HTTP fetch (httpx, tạo client mới cho từng lần gọi — không dùng chung),

    retry exponential backoff cho 429/5xx/timeout, tôn trọng robots + rate limit.
    Trả (status, body_bytes). 4xx khác không retry — caller tự quyết định.
    """

    def __init__(self, timeout_connect=15.0, request_timeout=30.0,
                 max_retries=3, backoff_base=1.6, backoff_cap=30.0,
                 user_agent=USER_AGENT, rate_limiter=None, robots=None,
                 max_bytes=16 * 1024 * 1024, max_redirects=5):
        self._httpx = httpx
        self.timeout_connect = float(timeout_connect)
        self.request_timeout = float(request_timeout)
        self.max_retries = int(max_retries)
        self.backoff_base = float(backoff_base)
        self.backoff_cap = float(backoff_cap)
        self.max_bytes = max(1, int(max_bytes))
        self.max_redirects = max(0, int(max_redirects))
        self.user_agent = user_agent
        self.rate: RateLimiter | None = rate_limiter
        self.robots: RobotsCtx | None = robots

    def _new_client(self, request_hook):
        timeout = self._httpx.Timeout(self.request_timeout, connect=self.timeout_connect)
        return self._httpx.Client(
            timeout=timeout, follow_redirects=False, trust_env=False,
            transport=_PublicTransport(),
            headers={"User-Agent": self.user_agent},
            event_hooks={"request": [request_hook]},
        )

    @staticmethod
    def _declared_length(response) -> int | None:
        raw = response.headers.get("content-length") if getattr(response, "headers", None) else None
        if raw is None:
            return None
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return None
        return value if value >= 0 else None

    def _bounded_body(self, response, max_bytes: int) -> bytes:
        """Đọc body với trần byte cứng — từ chối sớm nếu Content-Length vượt trần."""
        declared = self._declared_length(response)
        if declared is not None and declared > max_bytes:
            raise _UnsafeTarget(f"Response vượt trần {max_bytes} byte (Content-Length {declared})")
        chunks: list[bytes] = []
        total = 0
        iter_bytes = getattr(response, "iter_bytes", None)
        if iter_bytes is None:
            body = response.content
            if len(body) > max_bytes:
                raise _UnsafeTarget(f"Response vượt trần {max_bytes} byte")
            return body
        for chunk in iter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise _UnsafeTarget(f"Response vượt trần {max_bytes} byte")
            chunks.append(chunk)
        return b"".join(chunks)

    def _request(self, client, url: str, max_bytes: int):
        """One request; stream the body so an untrusted length cannot exhaust memory."""
        stream = getattr(client, "stream", None)
        if stream is None:  # test doubles / minimal clients
            response = client.get(url)
            return response, self._bounded_body(response, max_bytes)
        with stream("GET", url) as response:
            return response, self._bounded_body(response, max_bytes)

    def _throttle(self, url: str, crawl_delay: float = 0.0):
        if self.rate is not None:
            self.rate.wait(urllib.parse.urlsplit(url).netloc, extra_delay=crawl_delay)

    def fetch(self, url: str, *, respect_robots=True) -> tuple[int, bytes]:
        """Fetch URL → (status, body_bytes); raise HttpError nếu robots chặn hoặc hết retry."""
        def before_request(request):
            target = str(request.url)
            _validate_public_url(target)
            crawl_delay = 0.0
            if self.robots is not None and respect_robots:
                ok, crawl_delay = self.robots.allowed(target)
                if not ok:
                    raise _RobotsDenied(f"robots.txt từ chối: {target}")
            self._throttle(target, crawl_delay)

        cap = max(0, self.max_retries)
        last_err = None
        for attempt in range(cap + 1):
            client = None
            try:
                client = self._new_client(before_request)
                target = url
                for _hop in range(self.max_redirects + 1):
                    resp, body = self._request(client, target, self.max_bytes)
                    code = resp.status_code
                    if code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location") if getattr(resp, "headers", None) else None
                        if not location:
                            last_err = f"HTTP {code} thiếu Location"
                            raise HttpError(last_err)
                        # Next hop is validated and throttled by the request hook.
                        target = urllib.parse.urljoin(target, location)
                        continue
                    if 200 <= code < 300:
                        return code, body
                    if code == 429 or 500 <= code < 600:
                        last_err = f"HTTP {code} retryable"
                        raise HttpError(last_err)
                    # 4xx khác (404/401/...) — không retry
                    LOG.info("fetch %s → HTTP %s (không retry)", url, code)
                    return code, body
                raise _UnsafeTarget(f"Quá {self.max_redirects} lần chuyển hướng: {url}")
            except (_RobotsDenied, _UnsafeTarget):
                raise
            except self._httpx.TimeoutException as exc:
                last_err = f"timeout: {exc}"
            except self._httpx.TransportError as exc:
                last_err = f"lỗi mạng: {exc}"
            except HttpError as exc:
                last_err = str(exc)
            except Exception as exc:  # noqa: BLE001
                LOG.warning("fetch ngoài dự kiến %s: %s", url, exc)
                last_err = f"ngoài dự kiến: {exc}"
            finally:
                if client is not None:
                    client.close()

            if attempt < cap:
                delay = min(self.backoff_cap, self.backoff_base ** attempt)
                delay *= random.uniform(0.6, 1.4)
                LOG.warning("fetch %s thử %d/%d lỗi (%s) — chờ %.1fs rồi thử lại",
                            url, attempt + 1, cap + 1, last_err, delay)
                time.sleep(delay)

        LOG.error("fetch HẾT SỐ lần thử (%d): %s — lỗi cuối: %s", cap + 1, url, last_err)
        raise HttpError(f"{last_err} sau {cap + 1} lần thử: {url}")
