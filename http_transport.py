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
from contextlib import contextmanager
from dataclasses import dataclass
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
        # uses HTTP/1.1, with retries and connection reuse disabled.
        if event in ("connection.connect_tcp.started", "connection.start_tls.started"):
            self._starts[event.removesuffix(".started")] = time.monotonic()
        elif event in ("connection.connect_tcp.complete", "connection.connect_tcp.failed",
                       "connection.start_tls.complete", "connection.start_tls.failed"):
            phase, _outcome = event.rsplit(".", 1)
            started = self._starts.pop(phase, None)
            if started is not None:
                name = "tcp" if phase == "connection.connect_tcp" else "tls"
                self.values[name] = (self.values[name] or 0) + self._elapsed(started)
        elif event == "http11.send_request_body.complete":
            self._starts["response"] = time.monotonic()
        elif event == "http11.receive_response_headers.complete":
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
        max_response_bytes: int = 2 * 1024 * 1024,
        max_asset_bytes: int | None = None,
        max_sitemap_bytes: int = MAX_SITEMAP_BYTES,
        resolver: DnsResolver | None = None,
        transport: httpx.BaseTransport | None = None,
        local_address: str | None = None,
    ):
        self.scope = origin(normalize_retrieval_url(seed))
        if self.scope is None:
            raise ValueError("A single HTTP(S) origin without credentials is required")
        if (not all(math.isfinite(v) and v > 0 for v in (timeout_seconds, total_deadline_seconds))
                or type(max_response_bytes) is not int or max_response_bytes < 1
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
        self.total_deadline_seconds = total_deadline_seconds
        self.max_response_bytes = max_response_bytes
        self.max_asset_bytes = max_response_bytes if max_asset_bytes is None else max_asset_bytes
        self.max_sitemap_bytes = max_sitemap_bytes
        self.resolver = resolver or SocketDnsResolver()
        self.test_transport = transport

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        # A fresh client per request prevents cookie and connection reuse.
        pass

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
                                timings=timings.values)
        duration = (self.total_deadline_seconds if deadline_seconds is None
                    else min(self.total_deadline_seconds, deadline_seconds))
        deadline_token = _DEADLINE.set(time.monotonic() + duration)
        status = None
        headers: dict[str, str] = {}
        header_lines: dict[str, tuple[str, ...]] = {}
        try:
            checked = self._validate(claim.url, timings, "dns")
            addresses = checked.addresses[:4]
            for index, address in enumerate(addresses):
                try:
                    target = checked.url.copy_with(host=str(address))
                    if target.raw_path != checked.url.raw_path:
                        raise _Failure("unsafe_url")
                    if self.test_transport is None:
                        transport = httpx.HTTPTransport(
                            verify=True, trust_env=False, retries=0,
                            local_address=str(self.local_address) if self.local_address is not None else None,
                        )
                        # httpx 0.27.2 / httpcore 1.0.9: add an absolute deadline at
                        # the socket boundary as httpx's ordinary timeout is per phase.
                        transport._pool._network_backend = _DeadlineBackend()
                    else:
                        transport = self.test_transport
                    with httpx.Client(transport=transport, follow_redirects=False, trust_env=False) as client:
                        with client.stream(
                            "GET", target,
                            headers={"Host": checked.url.netloc.decode("ascii"),
                                     "User-Agent": self.user_agent,
                                     "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                                     "Accept-Encoding": "identity"},
                            extensions={"sni_hostname": checked.url.raw_host.decode("ascii"),
                                        "trace": timings.trace},
                            follow_redirects=False, timeout=httpx.Timeout(min(self.timeout_seconds, _remaining()), connect=min(self.timeout_seconds, _remaining() / (len(addresses) - index))),
                        ) as result:
                            _remaining()
                            status = result.status_code
                            headers = _safe_headers(result.headers)
                            header_lines = {name: tuple(result.headers.get_list(name)) for name in ("x-robots-tag", "link") if name in result.headers}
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
                            body_limit = (self.max_asset_bytes if claim.kind == "asset" else
                                          self.max_sitemap_bytes if claim.kind == "sitemap" else self.max_response_bytes)
                            with timings.phase("body"):
                                body, raw_count = self._body(result, body_limit)
                            return Response(status, body, headers, timings=timings.values, wire_body_bytes=raw_count, header_lines=header_lines)
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    if status is not None or index + 1 == len(addresses):
                        raise
                    _remaining()
                    # No HTTP response yet; use only the next verified address.
                    continue
            raise _Failure("http_failure", True)
        except _Failure as exc:
            return Response(status, headers=headers, error=exc.code, retryable=exc.retryable,
                            timings=timings.values, header_lines=header_lines)
        except httpx.TimeoutException:
            code = "deadline_exceeded" if time.monotonic() >= _DEADLINE.get() else "request_timeout"
            return Response(status, headers=headers, error=code, retryable=True,
                            timings=timings.values, header_lines=header_lines)
        except httpx.HTTPError:
            return Response(status, headers=headers, error="http_failure", retryable=True,
                            timings=timings.values, header_lines=header_lines)
        finally:
            _DEADLINE.reset(deadline_token)
            timings.finish()
