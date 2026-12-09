"""
Tests for the signing-key (JWKS) cache used by token validation.

The keys are cached for 10 minutes; a token with an unknown `kid` refetches them
once (at most once every 30 seconds); concurrent fetches share one request; a
refresh replaces the set; unusable entries are skipped; a failed scheduled
refresh keeps the cached keys.

No network: client setup is patched, `requests.get` serves local JWKS fixtures,
and the cache clock is a fake.
"""

import base64
import copy
import json
import logging
import pickle
import threading
import time
import unittest
from concurrent.futures import Future, ThreadPoolExecutor, wait
from unittest.mock import MagicMock, patch

import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from scalekit import ScalekitClient
from scalekit.common.exceptions import (
    ScalekitException,
    ScalekitServerException,
    ScalekitSigningKeyNotFoundException,
    ScalekitValidateTokenFailureException,
)
from scalekit.core import _JWKS_REFETCH_COOLDOWN_S, _JWKS_TTL_S, CoreClient

ENV_URL = "https://acme.scalekit.cloud"


def _b64(n: int) -> str:
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class _Key:
    def __init__(self, kid):
        self.kid = kid
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.private_pem = self.private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        self.public_pem = (
            self.private.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode("utf-8")
        )

    def jwk(self, **extra):
        numbers = self.private.public_key().public_numbers()
        entry = {
            "kty": "RSA",
            "use": "sig",
            "alg": "RS256",
            "kid": self.kid,
            "n": _b64(numbers.n),
            "e": _b64(numbers.e),
        }
        entry.update(extra)
        return entry

    def sign(self, kid=None, headers=None):
        now = int(time.time())
        hdrs = {"kid": self.kid if kid is None else kid}
        if headers is not None:
            hdrs = headers
        return jwt.encode(
            {"sub": "user_1", "iat": now, "exp": now + 3600},
            self.private_pem,
            algorithm="RS256",
            headers=hdrs,
        )


def _response(keys=None, status=200, content=None):
    resp = MagicMock()
    resp.status_code = status
    if content is None:
        content = json.dumps({"keys": keys if keys is not None else []}).encode()
    resp.content = content
    resp.text = content.decode(errors="replace")
    resp.headers = {}
    resp.json.side_effect = lambda: json.loads(content)
    return resp


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def _build_client():
    with (
        patch.object(CoreClient, "_CoreClient__authenticate_client"),
        patch("scalekit.core.grpc.secure_channel"),
        patch("scalekit.core.grpc.ssl_channel_credentials"),
        patch("scalekit.core.grpc.access_token_call_credentials"),
        patch("scalekit.core.grpc.composite_channel_credentials"),
    ):
        return ScalekitClient(ENV_URL, "cid", "csec")


class TestJwksCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.k1 = _Key("key-1")
        cls.k2 = _Key("key-2")

    def setUp(self):
        self.client = _build_client()
        self.core = self.client.core_client
        self.clock = _Clock()
        self.core._clock = self.clock
        patcher = patch("scalekit.core.requests.get")
        self.get = patcher.start()
        self.addCleanup(patcher.stop)

    def serve(self, *keys):
        self.get.side_effect = None
        self.get.return_value = _response([k.jwk() for k in keys])

    def claims(self, token):
        return self.client.validate_access_token_and_get_claims(token)

    # --- TTL ---

    def test_first_validation_fetches_once_then_uses_cache(self):
        self.serve(self.k1)
        self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
        self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(self.get.call_args.args[0], ENV_URL + "/keys")

    def test_refresh_after_ttl_drops_removed_key(self):
        self.serve(self.k1, self.k2)
        self.claims(self.k1.sign())
        self.serve(self.k2)
        self.clock.advance(_JWKS_TTL_S - 1)
        self.claims(self.k1.sign())  # still within TTL: cached set
        self.assertEqual(self.get.call_count, 1)
        self.clock.advance(2)
        with self.assertRaises(ScalekitSigningKeyNotFoundException):
            self.claims(self.k1.sign())
        self.assertEqual(self.claims(self.k2.sign())["sub"], "user_1")
        self.assertNotIn("key-1", self.core.keys)

    # --- rotation / unknown kid ---

    def test_new_kid_triggers_one_refetch_and_validates(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        self.serve(self.k1, self.k2)
        self.assertEqual(self.claims(self.k2.sign())["sub"], "user_1")
        self.assertEqual(self.get.call_count, 2)

    def test_unknown_kid_after_refetch_is_key_error_compatible(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        token = self.k2.sign()
        with self.assertRaises(KeyError) as ctx:
            self.claims(token)
        exc = ctx.exception
        self.assertIsInstance(exc, ScalekitSigningKeyNotFoundException)
        self.assertIsInstance(exc, ScalekitValidateTokenFailureException)
        self.assertIsInstance(exc, ScalekitException)
        self.assertEqual(exc.kid, "key-2")
        self.assertEqual(exc.args, ("key-2",))
        self.assertIn("key-2", str(exc))
        self.assertFalse(str(exc).startswith(("'", '"')))
        self.assertEqual(self.get.call_count, 2)
        self.assertFalse(self.client.validate_access_token(token))

    def test_unknown_kid_right_after_fetch_does_not_refetch(self):
        self.serve(self.k1)
        with self.assertRaises(ScalekitSigningKeyNotFoundException):
            self.claims(self.k2.sign())
        self.assertEqual(self.get.call_count, 1)

    def test_unknown_kid_refetches_at_most_once_per_cooldown(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        for _ in range(5):
            with self.assertRaises(ScalekitSigningKeyNotFoundException):
                self.claims(self.k2.sign(kid="random-kid"))
            self.clock.advance(1)
        self.assertEqual(self.get.call_count, 2)
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        with self.assertRaises(ScalekitSigningKeyNotFoundException):
            self.claims(self.k2.sign(kid="random-kid"))
        self.assertEqual(self.get.call_count, 3)

    def test_forced_refetch_failure_raises_not_found_from_fetch_error(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        self.get.side_effect = requests.exceptions.ConnectionError("down")
        with self.assertRaises(ScalekitSigningKeyNotFoundException) as ctx:
            self.claims(self.k2.sign())
        self.assertIsInstance(ctx.exception.__cause__, ScalekitException)
        # The cached key still validates.
        self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")

    def test_token_without_kid(self):
        self.serve(self.k1)
        token = self.k1.sign(headers={})
        with self.assertRaises(KeyError) as ctx:
            self.claims(token)
        self.assertIsInstance(ctx.exception, ScalekitSigningKeyNotFoundException)
        self.assertIsNone(ctx.exception.kid)
        self.assertEqual(ctx.exception.args, ("kid",))
        self.assertEqual(self.get.call_count, 0)

    def test_long_kid_is_truncated_in_message(self):
        self.serve(self.k1)
        with self.assertRaises(ScalekitSigningKeyNotFoundException) as ctx:
            self.claims(self.k1.sign(kid="x" * 5000))
        self.assertLess(len(str(ctx.exception)), 300)

    # --- algorithm pinning ---

    def test_hs256_token_rejected_even_with_known_kid(self):
        self.serve(self.k1)
        token = jwt.encode(
            {"sub": "attacker"},
            "secret-of-at-least-32-bytes-long!!",
            algorithm="HS256",
            headers={"kid": "key-1"},
        )
        with self.assertRaises(ScalekitValidateTokenFailureException):
            self.claims(token)

    # --- unusable entries ---

    def test_unusable_entries_are_skipped(self):
        ec_key = ec.generate_private_key(ec.SECP256R1()).public_key().public_numbers()
        entries = [
            {
                "kty": "EC",
                "crv": "P-256",
                "kid": "ec",
                "x": _b64(ec_key.x),
                "y": _b64(ec_key.y),
            },
            {"kty": "oct", "kid": "oct", "k": "c2VjcmV0"},
            {"kty": "RSA", "kid": "no-n", "e": "AQAB"},
            {"kty": "RSA", "kid": "bad-n", "n": "!!!", "e": "AQAB"},
            self.k2.jwk(kid="enc", use="enc"),
            self.k2.jwk(kid="rs512", alg="RS512"),
            self.k2.jwk(kid=""),
            {k: v for k, v in self.k2.jwk().items() if k != "kid"},
            "not-a-dict",
            self.k1.jwk(),
        ]
        self.get.return_value = _response(entries)
        self.core.get_jwks()
        self.assertEqual(list(self.core.keys), ["key-1"])
        self.assertEqual(self.core.keys["key-1"], self.k1.public_pem)

    def test_private_key_entry_is_skipped(self):
        numbers = self.k2.private.private_numbers()
        entry = self.k2.jwk(
            d=_b64(numbers.d),
            p=_b64(numbers.p),
            q=_b64(numbers.q),
            dp=_b64(numbers.dmp1),
            dq=_b64(numbers.dmq1),
            qi=_b64(numbers.iqmp),
        )
        self.get.return_value = _response([entry, self.k1.jwk()])
        self.core.get_jwks()
        self.assertEqual(list(self.core.keys), ["key-1"])

    def test_all_entries_unusable_gives_not_found(self):
        self.get.return_value = _response(
            [{"kty": "oct", "kid": "key-1", "k": "c2VjcmV0"}]
        )
        with self.assertRaises(ScalekitSigningKeyNotFoundException):
            self.claims(self.k1.sign())
        self.assertEqual(self.core.keys, {})
        self.assertEqual(self.get.call_count, 1)
        # Nothing was cached: the next validation fetches again, and a key that
        # has appeared since is used.
        with self.assertRaises(ScalekitSigningKeyNotFoundException):
            self.claims(self.k1.sign())
        self.assertEqual(self.get.call_count, 2)
        self.serve(self.k1)
        self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
        self.assertEqual(self.get.call_count, 3)

    # --- fetch failures ---

    def test_first_fetch_failures_raise_as_before(self):
        cases = [
            (requests.exceptions.ConnectionError("down"), ScalekitException),
            (requests.exceptions.ReadTimeout("slow"), ScalekitServerException),
            (_response(status=503, content=b"unavailable"), ScalekitServerException),
            (_response(content=b"<html>"), ScalekitException),
            (_response(content=b'{"nokeys": []}'), ScalekitException),
        ]
        for outcome, expected in cases:
            with self.subTest(outcome=outcome):
                self.get.reset_mock()
                if isinstance(outcome, Exception):
                    self.get.side_effect = outcome
                else:
                    self.get.side_effect = None
                    self.get.return_value = outcome
                with self.assertRaises(expected):
                    self.claims(self.k1.sign())
                # Each validation retries the first fetch (no keys to fall back on).
                with self.assertRaises(expected):
                    self.claims(self.k1.sign())
                self.assertEqual(self.get.call_count, 2)

    def test_scheduled_refresh_failure_keeps_stale_keys_and_retries_after_cooldown(
        self,
    ):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_TTL_S)
        self.get.side_effect = requests.exceptions.ConnectionError("down")
        with self.assertLogs("scalekit.core", level="WARNING") as logs:
            self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
        self.assertIn("keeping the 1 cached keys", logs.output[0])
        self.assertEqual(self.get.call_count, 2)
        # Within the cooldown: no new attempt, stale keys served.
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S - 1)
        self.claims(self.k1.sign())
        self.assertEqual(self.get.call_count, 2)
        # After the cooldown the refresh is retried and, once it succeeds, replaces the set.
        self.clock.advance(1)
        self.serve(self.k2)
        with self.assertRaises(ScalekitSigningKeyNotFoundException):
            self.claims(self.k1.sign())
        self.assertEqual(self.get.call_count, 3)
        self.assertEqual(self.claims(self.k2.sign())["sub"], "user_1")

    def test_scheduled_refresh_with_no_usable_key_keeps_stale_keys(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_TTL_S)
        for body in ([], [{"kty": "oct", "kid": "key-1", "k": "c2VjcmV0"}]):
            with self.subTest(body=body):
                self.get.reset_mock()
                self.get.return_value = _response(body)
                with self.assertLogs("scalekit.core", level="WARNING"):
                    self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
                self.assertEqual(self.get.call_count, 1)
                self.assertEqual(self.core.keys, {"key-1": self.k1.public_pem})
                # Counts as a failed refresh: the cooldown applies before a retry.
                self.claims(self.k1.sign())
                self.assertEqual(self.get.call_count, 1)
                self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)

    def test_forced_refetch_with_no_usable_key_keeps_old_set_and_raises(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        self.get.return_value = _response([])
        with self.assertRaises(ScalekitSigningKeyNotFoundException) as ctx:
            self.claims(self.k2.sign())
        self.assertIsInstance(ctx.exception.__cause__, ScalekitException)
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(self.core.keys, {"key-1": self.k1.public_pem})
        self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")

    def test_scheduled_refresh_error_status_keeps_stale_keys(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_TTL_S)
        self.get.return_value = _response(status=500, content=b"oops")
        with self.assertLogs("scalekit.core", level="WARNING"):
            self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")

    # --- compatibility ---

    def test_preseeded_keys_skip_network(self):
        self.core.keys = {"key-1": self.k1.public_pem}
        self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
        self.get.assert_not_called()

    def test_keys_seeded_in_place_skip_network(self):
        for seed in ("item", "update"):
            with self.subTest(seed=seed):
                self.setUp()
                self.get.side_effect = requests.exceptions.ConnectionError("down")
                if seed == "item":
                    self.core.keys["key-1"] = self.k1.public_pem
                else:
                    self.core.keys.update({"key-1": self.k1.public_pem})
                self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
                self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
                self.assertEqual(self.get.call_count, 0)

    def test_seeded_keys_are_refreshed_after_ttl(self):
        self.core.keys["key-1"] = self.k1.public_pem
        self.claims(self.k1.sign())
        self.get.assert_not_called()
        self.serve(self.k2)
        self.clock.advance(_JWKS_TTL_S)
        self.assertEqual(self.claims(self.k2.sign())["sub"], "user_1")
        self.assertEqual(self.get.call_count, 1)
        self.assertEqual(list(self.core.keys), ["key-2"])

    def test_routine_refresh_logs_nothing_at_info(self):
        self.serve(self.k1)
        logger = logging.getLogger("scalekit.core")
        records = []
        handler = logging.Handler(level=logging.INFO)
        handler.emit = records.append
        logger.addHandler(handler)
        previous = logger.level
        logger.setLevel(logging.DEBUG)
        try:
            self.claims(self.k1.sign())
            self.clock.advance(_JWKS_TTL_S)
            self.claims(self.k1.sign())
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous)
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(records, [])

    def test_preseeded_empty_keys_still_fetch(self):
        self.core.keys = {}
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.assertEqual(self.get.call_count, 1)

    def test_get_jwks_populates_keys(self):
        self.serve(self.k1, self.k2)
        self.assertIsNone(self.core.get_jwks())
        self.assertEqual(
            self.core.keys, {"key-1": self.k1.public_pem, "key-2": self.k2.public_pem}
        )

    def test_logs_contain_no_key_material_or_tokens(self):
        token = self.k1.sign()
        self.serve(self.k1)
        with self.assertLogs("scalekit.core", level="DEBUG") as logs:
            self.claims(token)
            self.clock.advance(_JWKS_TTL_S)
            self.get.side_effect = requests.exceptions.ConnectionError("down")
            self.claims(token)
            self.get.side_effect = None
            self.get.return_value = _response(
                [{"kty": "oct", "kid": "k", "k": "c2VjcmV0"}]
            )
            self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
            self.core.get_jwks()
        text = "\n".join(logs.output)
        for secret in (
            token,
            self.k1.jwk()["n"],
            "BEGIN PUBLIC KEY",
            "c2VjcmV0",
            "csec",
        ):
            self.assertNotIn(secret, text)

    # --- concurrency ---

    def _hold_fetch(self, outcome, hold_s=5.0):
        # hold_s=None holds the fetch until release is set: the test must then
        # set it in a finally block.
        release = threading.Event()
        started = threading.Event()

        def fake_get(*args, **kwargs):
            started.set()
            release.wait(hold_s)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        self.get.side_effect = fake_get
        return started, release

    def test_concurrent_first_fetch_collapses_into_one_request(self):
        started, release = self._hold_fetch(_response([self.k1.jwk()]))
        token = self.k1.sign()
        with ThreadPoolExecutor(max_workers=20) as pool:
            futures = [pool.submit(self.claims, token) for _ in range(20)]
            started.wait(5)
            time.sleep(0.2)  # let the other threads reach the shared fetch
            release.set()
            results = [f.result(5) for f in futures]
        self.assertTrue(all(r["sub"] == "user_1" for r in results))
        self.assertEqual(self.get.call_count, 1)

    def test_concurrent_unknown_kid_collapses_into_one_refetch(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_REFETCH_COOLDOWN_S)
        started, release = self._hold_fetch(_response([self.k1.jwk(), self.k2.jwk()]))
        token = self.k2.sign()
        with ThreadPoolExecutor(max_workers=20) as pool:
            futures = [pool.submit(self.claims, token) for _ in range(20)]
            started.wait(5)
            time.sleep(0.2)
            release.set()
            results = [f.result(5) for f in futures]
        self.assertTrue(all(r["sub"] == "user_1" for r in results))
        self.assertEqual(self.get.call_count, 2)

    def test_scheduled_refresh_only_starter_waits(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_TTL_S)
        started, release = self._hold_fetch(_response([self.k1.jwk()]))
        token = self.k1.sign()
        with ThreadPoolExecutor(max_workers=20) as pool:
            starter = pool.submit(self.claims, token)
            self.assertTrue(started.wait(5))
            others = [pool.submit(self.claims, token) for _ in range(19)]
            # The fetch is still held: every other thread finishes on the stale set.
            done, not_done = wait(others, timeout=5)
            self.assertEqual(len(not_done), 0)
            self.assertFalse(starter.done())
            self.assertTrue(all(f.result()["sub"] == "user_1" for f in done))
            release.set()
            self.assertEqual(starter.result(5)["sub"], "user_1")
        self.assertEqual(self.get.call_count, 2)

    def test_cooldown_blocked_miss_sees_refresh_that_just_completed(self):
        # B skips the scheduled refresh A started, misses the new kid on the old
        # set, and A's refresh completes before B's refetch, which the cooldown
        # then blocks. B must find the kid in the refreshed set.
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_TTL_S)
        started, release = self._hold_fetch(_response([self.k1.jwk(), self.k2.jwk()]))
        real_refresh = self.core._refresh_jwks
        with ThreadPoolExecutor(max_workers=1) as pool:
            starter = pool.submit(self.claims, self.k1.sign())
            self.assertTrue(started.wait(5))

            forced_calls = []

            def refresh_after_starter_finishes(**kwargs):
                if kwargs.get("join_inflight", True):  # the unknown-kid refetch
                    forced_calls.append(kwargs)
                    self.assertNotIn("key-2", self.core.keys)  # B missed on the old set
                    release.set()
                    starter.result(5)
                return real_refresh(**kwargs)

            with patch.object(
                self.core, "_refresh_jwks", side_effect=refresh_after_starter_finishes
            ):
                self.assertEqual(self.claims(self.k2.sign())["sub"], "user_1")
        self.assertEqual(len(forced_calls), 1)
        self.assertEqual(self.get.call_count, 2)

    def test_unknown_kid_joins_inflight_scheduled_refresh(self):
        self.serve(self.k1)
        self.claims(self.k1.sign())
        self.clock.advance(_JWKS_TTL_S)
        started, release = self._hold_fetch(_response([self.k1.jwk(), self.k2.jwk()]))
        with ThreadPoolExecutor(max_workers=2) as pool:
            starter = pool.submit(self.claims, self.k1.sign())
            self.assertTrue(started.wait(5))
            rotated = pool.submit(self.claims, self.k2.sign())
            time.sleep(0.2)
            self.assertFalse(rotated.done())  # waits for the fetch in flight
            release.set()
            self.assertEqual(rotated.result(5)["sub"], "user_1")
            self.assertEqual(starter.result(5)["sub"], "user_1")
        self.assertEqual(self.get.call_count, 2)

    def test_first_fetch_uses_keys_another_caller_just_fetched(self):
        # This caller saw an empty cache; another caller's first fetch finished
        # before this one started its own. It must use those keys, not fetch
        # again (here the second request would fail).
        self.serve(self.k1)
        real_refresh = self.core._refresh_jwks

        def other_caller_fetches_first(**kwargs):
            real_refresh(respect_cooldown=False)
            self.get.side_effect = requests.exceptions.ConnectionError("down")
            return real_refresh(**kwargs)

        with patch.object(
            self.core, "_refresh_jwks", side_effect=other_caller_fetches_first
        ):
            self.assertEqual(self.claims(self.k1.sign())["sub"], "user_1")
        self.assertEqual(self.get.call_count, 1)

    def test_concurrent_failed_first_fetch_is_shared(self):
        started, release = self._hold_fetch(
            requests.exceptions.ConnectionError("down"), hold_s=None
        )
        token = self.k1.sign()
        joined = threading.Semaphore(0)

        class CountingFuture(Future):
            def result(self, timeout=None):
                joined.release()  # this caller now waits on the shared fetch
                return super().result(timeout)

        with (
            patch("scalekit.core.Future", CountingFuture),
            ThreadPoolExecutor(max_workers=20) as pool,
        ):
            futures = [pool.submit(self.claims, token) for _ in range(20)]
            try:
                self.assertTrue(started.wait(5))
                for _ in range(19):  # every other caller joins before the fetch fails
                    self.assertTrue(joined.acquire(timeout=5))
            finally:
                release.set()
            errors = [f.exception(5) for f in futures]
        self.assertTrue(all(isinstance(e, ScalekitException) for e in errors))
        self.assertEqual(self.get.call_count, 1)


class TestClientWithoutInit(unittest.TestCase):
    """A CoreClient built with __new__ (subclasses, test doubles) keeps working."""

    def test_keys_and_get_jwks_without_init(self):
        k1 = _Key("key-1")
        a = CoreClient.__new__(CoreClient)
        b = CoreClient.__new__(CoreClient)
        a.env_url = ENV_URL
        a.access_token = None
        self.assertEqual(a.keys, {})
        a.keys["edited"] = "x"  # must not leak into another instance
        self.assertNotIn("edited", b.keys)
        b.keys = {}
        with patch(
            "scalekit.core.requests.get", return_value=_response([k1.jwk()])
        ) as get:
            a.keys = {}
            a.get_jwks()
            a.get_jwks()
        self.assertEqual(get.call_count, 1)
        self.assertEqual(a.keys, {"key-1": k1.public_pem})


class TestSigningKeyNotFoundException(unittest.TestCase):
    def test_is_key_error_and_token_failure(self):
        exc = ScalekitSigningKeyNotFoundException("kid-1")
        self.assertIsInstance(exc, KeyError)
        self.assertIsInstance(exc, ScalekitValidateTokenFailureException)
        self.assertEqual(exc.kid, "kid-1")
        self.assertIn("kid-1", str(exc))

    def test_args_match_the_old_key_error(self):
        try:
            raise ScalekitSigningKeyNotFoundException("kid-1")
        except KeyError as e:
            self.assertEqual(e.args[0], "kid-1")
        self.assertEqual(ScalekitSigningKeyNotFoundException(None).args, ("kid",))

    def test_pickle_and_copy_round_trip(self):
        for kid in ("kid-1", None):
            exc = ScalekitSigningKeyNotFoundException(kid)
            for clone in (
                pickle.loads(pickle.dumps(exc)),
                copy.copy(exc),
                copy.deepcopy(exc),
            ):
                with self.subTest(kid=kid, clone=type(clone)):
                    self.assertIsInstance(clone, ScalekitSigningKeyNotFoundException)
                    self.assertEqual(clone.kid, kid)
                    self.assertEqual(clone.args, exc.args)
                    self.assertEqual(str(clone), str(exc))


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    unittest.main()
