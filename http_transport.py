"""Single-request, public-address-only HTTP transport for the crawl core.

Redirects are
reported to the caller, never followed here. The checked numeric IP is used for
the connection while Host, TLS SNI and certificate verification use the URL host.
"""
from __future__ import annotations

import contextvars
import ipaddress
import math
import queue
import re
import socket
import threading
import time
import zlib
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Iterator, Protocol
from urllib.parse import quote, urlsplit

import httpcore
import httpx

from crawler import Claim, MAX_SITEMAP_BYTES, REDIRECTS, RETRYABLE, Response, origin
from url_resolution import normalize_retrieval_url, resolve_reference


_SAFE_HEADERS = {
    "accept-ranges", "cache-control", "content-encoding", "content-language",
    "content-length", "content-security-policy", "content-type", "etag", "expires",
    "last-modified", "link", "location", "retry-after", "vary", "x-content-type-options",
    "x-robots-tag",
}
_DNS_SLOTS = threading.BoundedSemaphore(4)
_DEADLINE = contextvars.ContextVar("seo_http_deadline", default=None)


class _AttemptTimings:
    """Per-attempt monotonic durations in milliseconds; unobserved phases are None."""

    def __init__(self):
        self.started = time.monotonic()
        self.values: dict[str, float | None] = dict.fromkeys(
            ("dns", "redirect_dns", "tcp", "tls", "response", "body", "total")
        )
        self._starts: dict[str, float] = {}
        self.stage = "dns"

    @staticmethod
    def _elapsed(started: float) -> float:
        return (time.monotonic() - started) * 1000.0

    @contextmanager
    def phase(self, name: str) -> Iterator[None]:
        started = time.monotonic()
        try:
            yield
        finally:
            self.values[name] = self._elapsed(started)

    def trace(self, event: str, _info: dict) -> None:
        # HTTPX 0.27.2 passes this callback to httpcore 1.0.9.  The transport
        # uses HTTP/1.1; TCP/TLS phases remain None when no new connection is made.
        if event in ("connection.connect_tcp.started", "connection.start_tls.started"):
            self.stage = "connect" if "connect_tcp" in event else "tls"
            self._starts[event.removesuffix(".started")] = time.monotonic()
        elif event in ("connection.connect_tcp.complete", "connection.connect_tcp.failed",
                       "connection.start_tls.complete", "connection.start_tls.failed"):
            phase, _outcome = event.rsplit(".", 1)
            started = self._starts.pop(phase, None)
            if started is not None:
                name = "tcp" if phase == "connection.connect_tcp" else "tls"
                self.values[name] = (self.values[name] or 0) + self._elapsed(started)
        elif event == "http11.send_request_headers.started":
            self.stage = "request_write"
        elif event == "http11.send_request_body.complete":
            self.stage = "response_wait"
            self._starts["response"] = time.monotonic()
        elif event == "http11.receive_response_headers.complete":
            self.stage = "response_body"
            started = self._starts.pop("response", None)
            if started is not None:
                self.values["response"] = self._elapsed(started)

    def finish(self) -> None:
        self.values["total"] = self._elapsed(self.started)


class _Failure(Exception):
    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


def _remaining() -> float:
    deadline = _DEADLINE.get()
    if deadline is None:
        raise RuntimeError("HTTP deadline is missing")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _Failure("deadline_exceeded", True)
    return remaining


def _timeout(timeout: float | None) -> float:
    remaining = _remaining()
    return remaining if timeout is None else min(timeout, remaining)


class _DeadlineStream(httpcore.NetworkStream):
    """Apply the remaining total deadline to each httpcore socket operation."""

    def __init__(self, wrapped):
        self.wrapped = wrapped

    def read(self, max_bytes, timeout=None):
        return self.wrapped.read(max_bytes, timeout=_timeout(timeout))

    def write(self, buffer, timeout=None):
        return self.wrapped.write(buffer, timeout=_timeout(timeout))

    def close(self):
        return self.wrapped.close()

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        return _DeadlineStream(self.wrapped.start_tls(
            ssl_context, server_hostname=server_hostname, timeout=_timeout(timeout)
        ))

    def get_extra_info(self, info):
        return self.wrapped.get_extra_info(info)


class _DeadlineBackend(httpcore.NetworkBackend):
    def __init__(self):
        self.wrapped = httpcore.SyncBackend()

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        # Reject a name here even if an internal caller accidentally supplies one.
        try:
            ipaddress.ip_address(host)
        except ValueError as exc:
            raise _Failure("unsafe_url") from exc
        return _DeadlineStream(self.wrapped.connect_tcp(
            host, port, timeout=_timeout(timeout), local_address=local_address,
            socket_options=socket_options,
        ))

    def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise _Failure("unsafe_url")

    def sleep(self, seconds):
        time.sleep(min(seconds, _remaining()))


class DnsResolver(Protocol):
    def resolve(self, host: str, port: int) -> tuple[str, ...]: ...


class SocketDnsResolver:
    def resolve(self, host: str, port: int) -> tuple[str, ...]:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        return tuple(record[4][0] for record in records)


@dataclass(frozen=True)
class _CheckedUrl:
    url: httpx.URL
    addresses: tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]


def _public_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        # Reject transition forms instead of relying on their embedded IPv4 policy.
        if address.ipv4_mapped is not None or address.sixtofour is not None or address.teredo is not None:
            return False
    return True


def _resolve_with_deadline(resolver: DnsResolver, host: str, port: int):
    if not _DNS_SLOTS.acquire(timeout=_remaining()):
        raise _Failure("deadline_exceeded", True)
    answers = queue.Queue(maxsize=1)

    def work():
        try:
            answers.put((True, resolver.resolve(host, port)))
        except Exception:
            answers.put((False, None))
        finally:
            _DNS_SLOTS.release()

    try:
        threading.Thread(target=work, daemon=True, name="seo-crawler-dns").start()
    except BaseException:
        _DNS_SLOTS.release()
        raise
    try:
        ok, records = answers.get(timeout=_remaining())
    except queue.Empty as exc:
        raise _Failure("deadline_exceeded", True) from exc
    if not ok or not records:
        raise _Failure("dns_failure", True)
    try:
        addresses = {ipaddress.ip_address(str(record)) for record in records}
    except (ValueError, TypeError) as exc:
        raise _Failure("dns_failure", True) from exc
    if not addresses:
        raise _Failure("dns_failure", True)
    if not all(_public_address(address) for address in addresses):
        raise _Failure("unsafe_address")
    # IPv4 first, then IPv6; only addresses checked in this resolution are used.
    return tuple(sorted(addresses, key=lambda value: (value.version, int(value))))


def _safe_headers(headers: httpx.Headers) -> dict[str, str]:
    return {key: headers.get(key, "") for key in _SAFE_HEADERS if key in headers}


class HttpTransport:
    """Callable fetcher. A trusted test may inject a resolver or mock transport."""

    def __init__(
        self,
        seed: str,
        *,
        user_agent: str = "SeoAuditPrototype/1.0",
        timeout_seconds: float = 5.0,
        total_deadline_seconds: float = 10.0,
        connect_timeout_seconds: float | None = None,
        max_response_bytes: int = 2 * 1024 * 1024,
        max_page_bytes: int | None = None,
        max_asset_bytes: int | None = None,
        max_sitemap_bytes: int = MAX_SITEMAP_BYTES,
        resolver: DnsResolver | None = None,
        transport: httpx.BaseTransport | None = None,
        local_address: str | None = None,
        reuse_connections: bool = True,
        reuse_responses: bool = False,
    ):
        self.scope = origin(normalize_retrieval_url(seed))
        if self.scope is None:
            raise ValueError("A single HTTP(S) origin without credentials is required")
        connect_timeout_seconds = timeout_seconds if connect_timeout_seconds is None else connect_timeout_seconds
        if (not all(math.isfinite(v) and v > 0 for v in (timeout_seconds, total_deadline_seconds, connect_timeout_seconds))
                or type(max_response_bytes) is not int or max_response_bytes < 1
                or (max_page_bytes is not None and (type(max_page_bytes) is not int or not 1<=max_page_bytes<=8*1024*1024))
                or type(max_sitemap_bytes) is not int or not 1 <= max_sitemap_bytes <= MAX_SITEMAP_BYTES
                or (max_asset_bytes is not None and (type(max_asset_bytes) is not int or max_asset_bytes < 1))):
            raise ValueError("Invalid HTTP limits")
        if not user_agent or any(ord(ch) < 32 or ord(ch) > 126 for ch in user_agent):
            raise ValueError("User-Agent must be printable ASCII")
        self.local_address = ipaddress.ip_address(local_address) if local_address is not None else None
        if self.local_address is not None and (
            self.local_address.is_unspecified or self.local_address.is_multicast
        ):
            raise ValueError("A concrete unicast local address is required")
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.connect_timeout_seconds = connect_timeout_seconds
        self.total_deadline_seconds = total_deadline_seconds
        self.max_response_bytes = max_response_bytes
        self.max_page_bytes = max_response_bytes if max_page_bytes is None else max_page_bytes
        self.max_asset_bytes = max_response_bytes if max_asset_bytes is None else max_asset_bytes
        self.max_sitemap_bytes = max_sitemap_bytes
        self.resolver = resolver or SocketDnsResolver()
        self.test_transport = transport
        self.reuse_connections = reuse_connections
        self.reuse_responses = reuse_responses
        self._active = False
        self._client = None
        self._cache = OrderedDict()
        self._cache_bytes = 0

    def __enter__(self):
        self._active = True
        return self

    def __exit__(self, *_):
        self.close()

    def _clear_cache(self):
        self._cache.clear()
        self._cache_bytes = 0

    def close(self):
        if self._client is not None:
            self._client.close()
            self._client = None
        self._clear_cache()
        self._active = False

    def _new_client(self, *, pooled: bool):
        if self.test_transport is None:
            transport = httpx.HTTPTransport(
                verify=True, trust_env=False, retries=0,
                local_address=str(self.local_address) if self.local_address is not None else None,
                limits=httpx.Limits(max_connections=4, max_keepalive_connections=4 if pooled else 0,
                                    keepalive_expiry=10.0),
            )
            # Same bounded backend for both cold and reused socket operations.
            transport._pool._network_backend = _DeadlineBackend()
        else:
            transport = self.test_transport
        return httpx.Client(transport=transport, follow_redirects=False, trust_env=False)

    @contextmanager
    def _client_context(self):
        # Only an explicitly entered transport owns a persistent connection pool.
        # The instance is scoped to one origin and is used by one runner.
        pooled = self._active and self.reuse_connections and self.test_transport is None
        if pooled:
            if self._client is None:
                self._client = self._new_client(pooled=True)
            client = self._client
        else:
            client = self._new_client(pooled=False)
        client.cookies.clear()
        try:
            yield client
        finally:
            client.cookies.clear()
            if not pooled:
                client.close()

    @staticmethod
    def _wire_key(checked):
        # Validation has already compared raw_path with the intended target.
        # Host/SNI and path/query must be identical, not merely similar URLs.
        return (checked.url.raw_scheme, checked.url.raw_host, checked.url.netloc, checked.url.raw_path)

    def _cache_get(self, checked, claim, timings):
        if not self._active or not self.reuse_responses or claim.kind not in {"page", "asset", "render_asset"}:
            return None
        key = self._wire_key(checked)
        item = self._cache.get(key)
        if item is None:
            return None
        source, address, saved, expiry, size = item
        if time.monotonic() >= expiry or address not in checked.addresses:
            self._cache_bytes -= size
            del self._cache[key]
            return None
        if source.kind == claim.kind and source.url == claim.url and (claim.kind!="render_asset" or source.task_id==claim.task_id):
            return None
        if claim.kind=="render_asset" and not self._explicit_public_cache(saved.header("cache-control")):
            return None
        # The original role's response must fit both roles' body/wire limits.
        limit = self._body_limit(claim.kind)
        if len(saved.body) > limit or saved.wire_body_bytes is None or saved.wire_body_bytes > limit:
            return None
        self._cache.move_to_end(key)
        return replace(saved, timings=dict(timings.values), reused_from=source.url,
                       reused_kind=source.kind, observed_at=saved.observed_at)

    def _body_limit(self,kind):
        if kind in {"asset","render_asset","render_data"}:return self.max_asset_bytes
        if kind=="sitemap":return self.max_sitemap_bytes
        if kind=="page":return self.max_page_bytes
        return self.max_response_bytes

    @staticmethod
    def _explicit_public_cache(value):
        directives={item.strip().lower().partition("=")[0]:item.strip().partition("=")[2].strip('"')
                    for item in value.split(",") if item.strip()}
        try:
            return "public" in directives and int(directives.get("max-age","0"))>0
        except ValueError:
            return False

    def _cache_put(self, checked, claim, address, response, headers):
        if (not self._active or not self.reuse_responses or claim.kind not in {"page", "asset", "render_asset"}
                or response.status != 200 or response.error or response.wire_body_bytes is None):
            return
        directives = {item.strip().lower().partition("=")[0]: item.strip().partition("=")[2].strip('"')
                      for item in headers.get("cache-control", "").split(",") if item.strip()}
        vary = {item.strip().lower() for item in headers.get("vary", "").split(",")}
        if ("set-cookie" in headers or vary & {"*", "cookie", "authorization"}
                or directives.keys() & {"no-store", "no-cache", "private", "must-revalidate"}):
            return
        if claim.kind=="render_asset" and not self._explicit_public_cache(headers.get("cache-control","")):
            return
        ttl = 30.0
        if "max-age" in directives:
            try:
                ttl = min(ttl, float(int(directives["max-age"])) - int(headers.get("age", "0")))
            except (ValueError, OverflowError):
                return
        if ttl <= 0:
            return
        size = len(response.body) + sum(len(k) + len(v) for k, v in response.headers.items())
        if size > 2 * 1024 * 1024:
            return
        key = self._wire_key(checked)
        old = self._cache.pop(key, None)
        if old:
            self._cache_bytes -= old[4]
        while self._cache and (len(self._cache) >= 256 or self._cache_bytes + size > 16 * 1024 * 1024):
            _, item = self._cache.popitem(last=False)
            self._cache_bytes -= item[4]
        self._cache[key] = (claim, address, response, time.monotonic() + ttl, size)
        self._cache_bytes += size

    def _validate(self, raw_url: str, timings: _AttemptTimings, dns_phase: str) -> _CheckedUrl:
        _remaining()
        if any(ord(char) < 33 or ord(char) == 127 for char in raw_url) or "\\" in raw_url:
            raise _Failure("unsafe_url")
        if origin(raw_url) != self.scope:
            raise _Failure("out_of_scope")
        try:
            parts = urlsplit(raw_url)
            path = parts.path or "/"
            if any(re.sub(r"%2e", ".", segment, flags=re.IGNORECASE) in (".", "..")
                   for segment in path.split("/")):
                raise _Failure("unsafe_url")
            if re.search(r"%(?![0-9a-fA-F]{2})", path + parts.query):
                raise _Failure("unsafe_url")
            safe = "%!$&'()*+,;=:/[]@-._~"
            expected = quote(path, safe=safe)
            if "?" in raw_url.split("#", 1)[0]:
                expected += "?" + quote(parts.query, safe=safe + "?")
            url = httpx.URL(raw_url)
            if url.scheme not in ("http", "https") or not url.host or url.userinfo:
                raise ValueError("invalid authority")
            if url.raw_path != expected.encode("ascii"):
                raise _Failure("unsafe_url")
            host = url.raw_host.decode("ascii").rstrip(".").lower()
            if not host or "%" in host or host == "localhost" or host.endswith(".localhost"):
                raise ValueError("invalid host")
            port = url.port or (443 if url.scheme == "https" else 80)
            try:
                literal = ipaddress.ip_address(host)
            except ValueError:
                with timings.phase(dns_phase):
                    addresses = _resolve_with_deadline(self.resolver, host, port)
            else:
                if not _public_address(literal):
                    raise _Failure("unsafe_address")
                addresses = (literal,)
            if self.local_address is not None:
                addresses = tuple(address for address in addresses if address.version == self.local_address.version)
                if not addresses:
                    raise _Failure("address_family_unavailable")
            return _CheckedUrl(url, addresses)
        except _Failure:
            raise
        except (ValueError, UnicodeError, httpx.InvalidURL) as exc:
            raise _Failure("unsafe_url") from exc

    def _body(self, response: httpx.Response, limit: int) -> tuple[bytes, int]:
        length = response.headers.get("content-length", "")
        if length.isascii() and length.isdecimal():
            if len(length) > 20 or int(length) > limit:
                raise _Failure("response_too_large")
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if encoding not in ("", "identity", "gzip", "x-gzip"):
            raise _Failure("unsupported_content_encoding")
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding in ("gzip", "x-gzip") else None
        body = bytearray()
        raw_count = 0
        try:
            for chunk in response.iter_raw():
                _remaining()
                raw_count += len(chunk)
                if raw_count > limit:
                    raise _Failure("response_too_large")
                if decoder is None:
                    body.extend(chunk)
                else:
                    while chunk:
                        if decoder.eof:
                            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
                        body.extend(decoder.decompress(chunk, limit + 1 - len(body)))
                        chunk = decoder.unused_data if decoder.eof else decoder.unconsumed_tail
                        if len(body) > limit:
                            raise _Failure("response_too_large")
                if len(body) > limit:
                    raise _Failure("response_too_large")
            _remaining()
            if decoder is not None and not decoder.eof:
                raise _Failure("invalid_compressed_body")
        except zlib.error as exc:
            raise _Failure("invalid_compressed_body") from exc
        return bytes(body), raw_count

    def __call__(self, claim: Claim, *, deadline_seconds: float | None = None) -> Response:
        timings = _AttemptTimings()
        if deadline_seconds is not None:
            if not math.isfinite(deadline_seconds):
                raise ValueError("deadline_seconds must be finite")
            if deadline_seconds <= 0:
                timings.finish()
                return Response(None, error="deadline_exceeded", retryable=True,
                                timings=timings.values, failure_stage="budget")
        duration = (self.total_deadline_seconds if deadline_seconds is None
                    else min(self.total_deadline_seconds, deadline_seconds))
        deadline_token = _DEADLINE.set(time.monotonic() + duration)
        status = None
        headers: dict[str, str] = {}
        header_lines: dict[str, tuple[str, ...]] = {}
        reused = None
        try:
            checked = self._validate(claim.url, timings, "dns")
            reused = self._cache_get(checked, claim, timings)
            if reused is not None:
                return replace(reused, timings=timings.values)
            # A real new request supersedes any old evidence for this identity,
            # even if the new response is uncacheable.
            old = self._cache.pop(self._wire_key(checked), None)
            if old:
                self._cache_bytes -= old[4]
            addresses = checked.addresses[:4]
            for index, address in enumerate(addresses):
                try:
                    timings.stage = "connect"
                    target = checked.url.copy_with(host=str(address))
                    if target.raw_path != checked.url.raw_path:
                        raise _Failure("unsafe_url")
                    with self._client_context() as client:
                        with client.stream(
                            "GET", target,
                            headers={"Host": checked.url.netloc.decode("ascii"),
                                     "User-Agent": self.user_agent,
                                     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                                     "Accept-Encoding": "identity"},
                            extensions={"sni_hostname": checked.url.raw_host.decode("ascii"),
                                        "trace": timings.trace},
                            follow_redirects=False, timeout=httpx.Timeout(min(self.timeout_seconds, _remaining()), connect=min(self.connect_timeout_seconds, _remaining() / (len(addresses) - index))),
                        ) as result:
                            status = result.status_code
                            timings.stage = "response_body"
                            headers = _safe_headers(result.headers)
                            header_lines = {name: tuple(result.headers.get_list(name)) for name in ("x-robots-tag", "link") if name in result.headers}
                            _remaining()
                            if status in REDIRECTS:
                                locations = result.headers.get_list("location")
                                if len(locations) != 1 or not locations[0].strip():
                                    raise _Failure("redirect_invalid_location")
                                if any(ord(char) < 32 or ord(char) == 127 for char in locations[0]):
                                    raise _Failure("redirect_invalid_location")
                                try:
                                    redirect_target = resolve_reference(claim.url, locations[0])
                                    self._validate(redirect_target, timings, "redirect_dns")
                                except _Failure as exc:
                                    code = {"out_of_scope": "redirect_out_of_scope",
                                            "unsafe_address": "redirect_unsafe_address",
                                            "unsafe_url": "redirect_unsafe_url",
                                            "dns_failure": "redirect_dns_failure",
                                            "deadline_exceeded": "redirect_deadline"}.get(exc.code, exc.code)
                                    raise _Failure(code, exc.retryable) from exc
                                return Response(status, headers=headers, timings=timings.values, header_lines=header_lines)
                            if status in RETRYABLE:
                                return Response(status, headers=headers, timings=timings.values, header_lines=header_lines)
                            body_limit = self._body_limit(claim.kind)
                            with timings.phase("body"):
                                body, raw_count = self._body(result, body_limit)
                            response = Response(status, body, headers, timings=timings.values,
                                                wire_body_bytes=raw_count, header_lines=header_lines,
                                                observed_at=time.time())
                            self._cache_put(checked, claim, address, response, result.headers)
                            return response
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    self._clear_cache()
                    if status is not None or index + 1 == len(addresses):
                        raise
                    _remaining()
                    # No HTTP response yet; use only the next verified address.
                    continue
            raise _Failure("http_failure", True)
        except _Failure as exc:
            self._clear_cache()
            return Response(status, headers=headers, error=exc.code, retryable=exc.retryable,
                            timings=timings.values, header_lines=header_lines, failure_stage=timings.stage)
        except httpx.TimeoutException as exc:
            self._clear_cache()
            code = "deadline_exceeded" if time.monotonic() >= _DEADLINE.get() else "request_timeout"
            stage = timings.stage
            if isinstance(exc,httpx.ReadTimeout):
                stage = "response_body" if status is not None else "response_wait"
            elif isinstance(exc,httpx.PoolTimeout):
                stage = "local_pool"
            return Response(status, headers=headers, error=code, retryable=True,
                            timings=timings.values, header_lines=header_lines, failure_stage=stage)
        except httpx.HTTPError as exc:
            self._clear_cache()
            stage=timings.stage
            if isinstance(exc,(httpx.ReadError,httpx.RemoteProtocolError)):
                stage="response_body" if status is not None else "response_wait"
            return Response(status, headers=headers, error="http_failure", retryable=True,
                            timings=timings.values, header_lines=header_lines, failure_stage=stage)
        finally:
            if status != 200 and reused is None:
                self._clear_cache()
            _DEADLINE.reset(deadline_token)
            timings.finish()
