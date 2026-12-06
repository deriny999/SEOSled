from __future__ import annotations

import gzip
import os
import socket
import ssl
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import httpcore
import httpx

from crawler import Claim
from http_transport import HttpTransport


SITE = "https://public.example"


def claim(url=SITE + "/", kind="page"):
    return Claim(1, kind, url, 1, "token")


class BodyStream(httpx.SyncByteStream):
    def __init__(self, body):
        self.body = body

    def __iter__(self):
        yield self.body


def streamed(body, headers=None):
    return httpx.Response(200, headers=headers, stream=BodyStream(body))


class Resolver:
    # Synthetic public DNS answers; mock/local backends do not contact these hosts.
    def __init__(self, *answers):
        self.answers = list(answers or [("8.8.8.8",)])
        self.calls = []

    def resolve(self, host, port):
        self.calls.append((host, port))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


class HttpTransportTests(unittest.TestCase):
    def make(self, handler, resolver=None, **kwargs):
        return HttpTransport(SITE, resolver=resolver or Resolver(),
                             transport=httpx.MockTransport(handler), **kwargs)

    def assert_timings(self, timings):
        self.assertEqual(set(timings), {"dns", "redirect_dns", "tcp", "tls", "response", "body", "total"})
        self.assertIsNotNone(timings["total"])
        for name, duration in timings.items():
            if duration is not None:
                with self.subTest(phase=name):
                    self.assertGreaterEqual(duration, 0)
                    self.assertLessEqual(duration, timings["total"])

    def test_asset_limit_and_wire_size_are_independent_of_html_limit(self):
        body = b"let a = 1;\n" * 30
        compressed = gzip.compress(body)
        headers = {"content-encoding": "gzip", "content-length": str(len(compressed))}
        fetch = self.make(lambda _: streamed(compressed, headers), max_response_bytes=32, max_asset_bytes=512)
        page = fetch(claim())
        self.assertEqual((page.status, page.error, page.wire_body_bytes), (200, "response_too_large", None))
        asset = fetch(claim(kind="asset"))
        self.assertEqual(asset.body, body)
        self.assertEqual(asset.wire_body_bytes, len(compressed))
        self.assertNotEqual(len(asset.body), asset.wire_body_bytes)

    def test_mock_timings_are_per_attempt_and_unobserved_network_phases_are_null(self):
        fetch = self.make(lambda _: streamed(b"ok"))
        first, second = fetch(claim()), fetch(claim())
        self.assert_timings(first.timings)
        self.assert_timings(second.timings)
        self.assertIsNot(first.timings, second.timings)
        self.assertIsNotNone(first.timings["dns"])
        self.assertIsNotNone(first.timings["body"])
        for phase in ("redirect_dns", "tcp", "tls", "response"):
            self.assertIsNone(first.timings[phase], phase)

    def test_literal_ip_has_no_dns_phase(self):
        resolver = Resolver()
        seed = "https://8.8.8.8/"
        fetch = HttpTransport(seed, resolver=resolver,
                              transport=httpx.MockTransport(lambda _: streamed(b"ok")))
        response = fetch(claim(seed))
        self.assertEqual((response.status, response.body), (200, b"ok"))
        self.assertEqual(resolver.calls, [])
        self.assertIsNone(response.timings["dns"])
        self.assert_timings(response.timings)

    def test_dns_and_redirect_dns_are_measured_separately(self):
        # A synthetic resolver must not depend on Windows timer/sleep
        # granularity. Advance the transport's own monotonic clock only;
        # the real resolver thread, deadline queue and HTTP mock stay in use.
        from types import SimpleNamespace
        ticks = [100.0]

        class TimedResolver:
            def __init__(self):
                self.calls = 0

            def resolve(self, host, port):
                self.calls += 1
                ticks[0] += 0.03 if self.calls == 1 else 0.05
                return ("8.8.8.8",)

        def handler(_):
            ticks[0] += 0.007
            return httpx.Response(302, headers={"Location": "/next"})

        resolver = TimedResolver()
        clock = SimpleNamespace(monotonic=lambda: ticks[0], time=time.time)
        with patch("http_transport.time", clock):
            response = self.make(handler, resolver)(claim())
        self.assertEqual((response.status, response.error, resolver.calls), (302, "", 2))
        self.assert_timings(response.timings)
        self.assertAlmostEqual(response.timings["dns"], 30.0, places=6)
        self.assertAlmostEqual(response.timings["redirect_dns"], 50.0, places=6)
        self.assertAlmostEqual(response.timings["total"], 87.0, places=6)
        self.assertIsNone(response.timings["body"])

    def test_error_timings_record_attempted_phases(self):
        dns = self.make(lambda _: self.fail("must not request"),
                        Resolver(socket.gaierror("error")))(claim())
        self.assertEqual(dns.error, "dns_failure")
        self.assert_timings(dns.timings)
        self.assertIsNotNone(dns.timings["dns"])
        for phase in ("redirect_dns", "tcp", "tls", "response", "body"):
            self.assertIsNone(dns.timings[phase], phase)

        body = self.make(lambda _: streamed(b"abcd", {"Content-Length": "4"}),
                         max_response_bytes=2)(claim())
        self.assertEqual(body.error, "response_too_large")
        self.assertIsNotNone(body.timings["body"])
        self.assert_timings(body.timings)

        zero = self.make(lambda _: self.fail("must not request"))(claim(), deadline_seconds=0)
        self.assertEqual(zero.error, "deadline_exceeded")
        self.assert_timings(zero.timings)
        self.assertTrue(all(value is None for key, value in zero.timings.items() if key != "total"))

    def test_retryable_status_does_not_depend_on_decoding_its_body(self):
        fetch = self.make(lambda _: httpx.Response(
            429, headers={"Retry-After": "120", "Content-Encoding": "unsupported"},
            stream=BodyStream(b"opaque body"),
        ))
        response = fetch(claim())
        self.assertEqual((response.status, response.error, response.body), (429, "", b""))
        self.assertEqual(response.header("retry-after"), "120")
        self.assertTrue(response.retryable)

    def test_pins_ip_and_preserves_wire_target_host_and_sni(self):
        seen = []

        def handler(request):
            seen.append(request)
            return streamed(b"ok", {"Content-Type": "text/html"})

        transport = self.make(handler)
        response = transport(claim(SITE + "/a%2Fb//c?z=2&a=1"))
        self.assertEqual((response.status, response.body, response.error), (200, b"ok", ""))
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].method, "GET")
        self.assertEqual(seen[0].url.host, "8.8.8.8")
        self.assertEqual(seen[0].url.raw_path, b"/a%2Fb//c?z=2&a=1")
        self.assertEqual(seen[0].headers["Host"], "public.example")
        self.assertEqual(seen[0].extensions["sni_hostname"], "public.example")
        self.assertEqual(seen[0].headers["Accept-Encoding"], "identity")

    def test_redirects_are_single_hop_including_robots(self):
        requests = []
        resolver = Resolver()

        def handler(request):
            requests.append(request)
            return httpx.Response(302, headers={"Location": "/next//a%2Fb?b=2&a=1"})

        response = self.make(handler, resolver)(claim(SITE + "/robots.txt", "robots"))
        self.assertEqual(response.status, 302)
        self.assertEqual(response.header("location"), "/next//a%2Fb?b=2&a=1")
        self.assertEqual(response.error, "")
        self.assertEqual(len(requests), 1)
        self.assertEqual(len(resolver.calls), 2)

    def test_external_or_different_origin_redirect_never_connects(self):
        for location in ("https://other.example/", "http://public.example/",
                         "https://public.example:444/", "//evil.example/x"):
            with self.subTest(location=location):
                seen, resolver = [], Resolver()

                def handler(request):
                    seen.append(request)
                    return httpx.Response(301, headers={"Location": location})

                response = self.make(handler, resolver)(claim())
                self.assertEqual((response.status, response.header("location")), (301, location))
                self.assertEqual(response.error, "redirect_out_of_scope")
                self.assertFalse(response.retryable)
                self.assertEqual(len(seen), 1)
                self.assertEqual(resolver.calls, [("public.example", 443)])

    def test_redirect_rebinding_and_temporary_dns_failure_are_distinct(self):
        for bad_answer, expected, retryable in [
            (("8.8.8.8", "127.0.0.1"), "redirect_unsafe_address", False),
            (socket.gaierror("no answer"), "redirect_dns_failure", True),
        ]:
            with self.subTest(expected=expected):
                resolver = Resolver(("8.8.8.8",), bad_answer)
                response = self.make(lambda _: httpx.Response(302, headers={"Location": "/next"}),
                                     resolver)(claim())
                self.assertEqual((response.status, response.header("location")), (302, "/next"))
                self.assertEqual((response.error, response.retryable), (expected, retryable))
                self.assertIsNotNone(response.timings["dns"])
                self.assertIsNotNone(response.timings["redirect_dns"])
                self.assert_timings(response.timings)

    def test_initial_scope_and_nonpublic_dns_are_rejected_without_http(self):
        for url, resolver, expected in [
            ("https://outside.example/", Resolver(), "out_of_scope"),
            (SITE + "/", Resolver(("8.8.8.8", "10.0.0.1")), "unsafe_address"),
            (SITE + "/", Resolver(("224.0.0.1",)), "unsafe_address"),
            (SITE + "/", Resolver(("::ffff:127.0.0.1",)), "unsafe_address"),
            (SITE + "/", Resolver(socket.gaierror("error")), "dns_failure"),
        ]:
            with self.subTest(expected=expected):
                def no_http(_):
                    self.fail("blocked URL reached the HTTP transport")

                response = self.make(no_http, resolver)(claim(url))
                self.assertIsNone(response.status)
                self.assertEqual(response.error, expected)
                self.assertEqual(response.retryable, expected == "dns_failure")

    def test_refuses_paths_that_httpx_would_rewrite(self):
        for path in ("/a/../b", "/a/./b", "/a/%2e./b", "/a/%broken"):
            with self.subTest(path=path):
                response = self.make(lambda _: self.fail("must not request"))(claim(SITE + path))
                self.assertEqual((response.status, response.error, response.retryable),
                                 (None, "unsafe_url", False))

    def test_unicode_host_and_path_keep_idna_host_and_expected_wire_bytes(self):
        seen = []
        seed = "https://пример.test/"

        def handler(request):
            seen.append(request)
            return streamed(b"ok")

        response = HttpTransport(seed, resolver=Resolver(), transport=httpx.MockTransport(handler))(
            claim(seed + "путь//a%2Fb?b=2&a=1")
        )
        self.assertEqual((response.status, response.error), (200, ""))
        self.assertEqual(seen[0].headers["Host"], "xn--e1afmkfd.test")
        self.assertEqual(seen[0].url.raw_path, b"/%D0%BF%D1%83%D1%82%D1%8C//a%2Fb?b=2&a=1")

    def test_dns_deadline_is_bounded_even_if_resolver_stalls(self):
        class SlowResolver:
            def resolve(self, host, port):
                time.sleep(0.4)
                return ("8.8.8.8",)

        started = time.monotonic()
        result = self.make(lambda _: self.fail("must not request"), SlowResolver(),
                           total_deadline_seconds=0.08)(claim())
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.3)
        self.assertEqual((result.error, result.retryable), ("deadline_exceeded", True))

    def test_per_call_deadline_is_bounded_by_run_and_constructor(self):
        class SlowResolver:
            def resolve(self, host, port):
                time.sleep(0.25)
                return ("8.8.8.8",)

        fetch = self.make(lambda _: self.fail("must not request"), SlowResolver(),
                          total_deadline_seconds=0.06)
        for seconds in (0.03, 1):
            with self.subTest(seconds=seconds):
                started = time.monotonic()
                response = fetch(claim(), deadline_seconds=seconds)
                self.assertLess(time.monotonic() - started, 0.2)
                self.assertEqual((response.error, response.retryable), ("deadline_exceeded", True))
        self.assertEqual(fetch(claim(), deadline_seconds=0).error, "deadline_exceeded")

    def test_body_limit_covers_raw_and_decoded_bytes(self):
        for body, headers in [
            (b"a" * 40, {"Content-Length": "40"}),
            (b"a" * 40, {}),
            (gzip.compress(b"a" * 1000), {"Content-Encoding": "gzip"}),
        ]:
            with self.subTest(headers=headers):
                result = self.make(lambda _: streamed(body, headers),
                                   max_response_bytes=32)(claim())
                self.assertEqual(result.status, 200)
                self.assertEqual((result.error, result.retryable), ("response_too_large", False))

    def test_gzip_decoding_and_invalid_compressed_body(self):
        content = gzip.compress(b"one") + gzip.compress(b"two")
        response = self.make(lambda _: streamed(content, {"Content-Encoding": "gzip"}))(claim())
        self.assertEqual((response.status, response.body, response.error), (200, b"onetwo", ""))
        broken = self.make(lambda _: streamed(content[:-2], {"Content-Encoding": "gzip"}))(claim())
        self.assertEqual((broken.status, broken.error, broken.retryable),
                         (200, "invalid_compressed_body", False))

    def test_duplicate_location_is_not_guessed(self):
        response = self.make(lambda _: httpx.Response(302, headers=[("Location", "/a"),
                                                                   ("Location", "/b")]))(claim())
        self.assertEqual((response.status, response.error, response.retryable),
                         (302, "redirect_invalid_location", False))
        self.assertEqual(response.header("location"), "/a, /b")

    def test_real_local_socket_binds_source_keeps_path_and_ignores_environment_proxy(self):
        paths, hosts, connected = [], [], []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                hosts.append(self.headers.get("Host"))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        original = httpcore.SyncBackend.connect_tcp
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def local_connect(backend, host, port, **kwargs):
                connected.append((host, port, kwargs.get("local_address")))
                return original(backend, "127.0.0.1", server.server_port, **kwargs)

            try:
                seed = f"http://public.example:{server.server_port}/"
                with patch.object(httpcore.SyncBackend, "connect_tcp", local_connect), patch.dict(
                    os.environ, {"HTTP_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}
                ):
                    fetch = HttpTransport(seed, resolver=Resolver(), local_address="127.0.0.1")
                    response = fetch(claim(seed + "a%2Fb//c?z=2&a=1"))
                self.assertEqual((response.status, response.body, response.error), (200, b"ok", ""))
                self.assertEqual(paths, ["/a%2Fb//c?z=2&a=1"])
                self.assertEqual(hosts, [f"public.example:{server.server_port}"])
                self.assertEqual(connected, [("8.8.8.8", server.server_port, "127.0.0.1")])
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_source_ip_family_is_checked_before_sending(self):
        url = SITE + "/"
        requests = []
        resolver = Resolver(("8.8.8.8", "2001:4860:4860::8888"))
        fetch = self.make(lambda request: requests.append(request) or streamed(b"ok"), resolver,
                          local_address="::1")
        self.assertEqual(fetch(claim(url)).status, 200)
        self.assertEqual(requests[0].url.host, "2001:4860:4860::8888")
        self.assertEqual(requests[0].extensions["sni_hostname"], "public.example")
        fetch = self.make(lambda _: self.fail("wrong address family must not be requested"),
                          local_address="::1")
        response = fetch(claim(url))
        self.assertEqual(response.error, "address_family_unavailable")
        self.assertFalse(response.retryable)
        with self.assertRaises(ValueError):
            self.make(lambda _: None, local_address="0.0.0.0")

    def test_total_deadline_interrupts_slow_but_active_headers(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    self.connection.sendall(b"HTTP/1.1 200 OK\r\nX-Slow: ")
                    for _ in range(25):
                        time.sleep(0.03)
                        self.connection.sendall(b"x")
                    self.connection.sendall(b"\r\nContent-Length: 2\r\n\r\nok")
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        original = httpcore.SyncBackend.connect_tcp
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def local_connect(backend, host, port, **kwargs):
                return original(backend, "127.0.0.1", server.server_port, **kwargs)

            try:
                seed = f"http://public.example:{server.server_port}/"
                with patch.object(httpcore.SyncBackend, "connect_tcp", local_connect):
                    fetch = HttpTransport(seed, resolver=Resolver(), timeout_seconds=1,
                                          total_deadline_seconds=0.23)
                    start = time.monotonic()
                    response = fetch(claim(seed))
                    elapsed = time.monotonic() - start
                self.assertLess(elapsed, 0.6)
                self.assertIn(response.error, ("deadline_exceeded", "request_timeout"))
                self.assertTrue(response.retryable)
                self.assert_timings(response.timings)
                self.assertIsNotNone(response.timings["tcp"])
                self.assertIsNone(response.timings["response"])
                self.assertIsNone(response.timings["body"])
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_socket_response_and_body_waits_are_separate(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(0.06)
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                time.sleep(0.06)
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        original = httpcore.SyncBackend.connect_tcp
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def local_connect(backend, host, port, **kwargs):
                self.assertEqual(host, "8.8.8.8")
                return original(backend, "127.0.0.1", server.server_port, **kwargs)

            try:
                seed = f"http://public.example:{server.server_port}/"
                with patch.object(httpcore.SyncBackend, "connect_tcp", local_connect):
                    response = HttpTransport(seed, resolver=Resolver())(claim(seed))
                self.assertEqual((response.status, response.body, response.error), (200, b"ok", ""))
                self.assert_timings(response.timings)
                self.assertIsNotNone(response.timings["tcp"])
                self.assertIsNone(response.timings["tls"])
                self.assertGreaterEqual(response.timings["response"], 40)
                self.assertGreaterEqual(response.timings["body"], 40)
                self.assertGreaterEqual(response.timings["total"],
                                        response.timings["response"] + response.timings["body"])
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_connection_failure_records_tcp_without_later_phases(self):
        def fail_connect(backend, host, port, **kwargs):
            self.assertEqual(host, "8.8.8.8")
            raise httpcore.ConnectError("local test failure")

        with patch.object(httpcore.SyncBackend, "connect_tcp", fail_connect):
            response = HttpTransport(SITE, resolver=Resolver())(claim())
        self.assertEqual((response.status, response.error, response.retryable),
                         (None, "http_failure", True))
        self.assert_timings(response.timings)
        self.assertIsNotNone(response.timings["dns"])
        self.assertIsNotNone(response.timings["tcp"])
        for phase in ("tls", "response", "body", "redirect_dns"):
            self.assertIsNone(response.timings[phase], phase)

    def test_tls_sni_and_hostname_verification_on_local_server(self):
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.x509.oid import NameOID
        except ImportError:
            self.skipTest("cryptography is optional for the local TLS integration test")
        from datetime import datetime, timezone

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "public.example")])
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(datetime(2020, 1, 1, tzinfo=timezone.utc))
                .not_valid_after(datetime(2050, 1, 1, tzinfo=timezone.utc))
                .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("public.example")]), critical=False)
                .sign(key, hashes.SHA256()))
        seen_sni, hosts = [], []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                hosts.append(self.headers.get("Host"))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"secure")

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as directory:
            certificate = Path(directory) / "test-cert.pem"
            private_key = Path(directory) / "test-key.pem"
            certificate.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
            private_key.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(str(certificate), str(private_key))
            context.set_servername_callback(lambda sock, name, ctx: seen_sni.append(name))
            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                server.socket = context.wrap_socket(server.socket, server_side=True)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                original = httpcore.SyncBackend.connect_tcp

                def local_connect(backend, host, port, **kwargs):
                    self.assertEqual(host, "8.8.8.8")
                    return original(backend, "127.0.0.1", server.server_port, **kwargs)

                def trusted_context(*args, **kwargs):
                    return ssl.create_default_context(cafile=str(certificate))

                try:
                    with patch.object(httpcore.SyncBackend, "connect_tcp", local_connect), patch(
                        "httpx._transports.default.create_ssl_context", trusted_context
                    ):
                        seed = f"https://public.example:{server.server_port}/"
                        good = HttpTransport(seed, resolver=Resolver())(claim(seed))
                        other = f"https://wrong.example:{server.server_port}/"
                        bad = HttpTransport(other, resolver=Resolver())(claim(other))
                    self.assertEqual((good.status, good.body), (200, b"secure"))
                    self.assertEqual((bad.status, bad.error), (None, "http_failure"))
                    self.assert_timings(good.timings)
                    self.assert_timings(bad.timings)
                    for phase in ("dns", "tcp", "tls", "response", "body"):
                        self.assertIsNotNone(good.timings[phase], phase)
                    self.assertIsNotNone(bad.timings["tcp"])
                    self.assertIsNotNone(bad.timings["tls"])
                    self.assertIsNone(bad.timings["response"])
                    self.assertIsNone(bad.timings["body"])
                    self.assertEqual(seen_sni, ["public.example", "wrong.example"])
                    self.assertEqual(hosts, [f"public.example:{server.server_port}"])
                finally:
                    server.shutdown()
                    thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
