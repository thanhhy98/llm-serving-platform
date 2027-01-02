import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import RedisError

import app as gateway


REDIS_URL = "redis://127.0.0.1:16379/0"


@unittest.skipUnless(
    os.getenv("RUN_REDIS_TESTS") == "1",
    "Requires isolated Redis integration container",
)
class RedisTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.redis_a = Redis.from_url(
            REDIS_URL,
            socket_timeout=2,
            socket_connect_timeout=2,
        )

        self.redis_b = Redis.from_url(
            REDIS_URL,
            socket_timeout=2,
            socket_connect_timeout=2,
        )

        self.addAsyncCleanup(self.redis_a.aclose)
        self.addAsyncCleanup(self.redis_b.aclose)

        prefix = f"test:{uuid4().hex}"

        self.rate_key = f"{prefix}:rate_limit"
        self.lock_key = f"{prefix}:concurrency"

        self.addAsyncCleanup(
            self.redis_a.delete,
            self.rate_key,
            self.lock_key,
        )

        await self.redis_a.ping()
        await self.redis_b.ping()

        self.enterContext(
            patch.object(gateway, "REDIS_URL", REDIS_URL)
        )

    async def make_client(
        self,
        redis_client,
        middleware,
        window=60,
        started=None,
        release=None,
        fail=False,
    ):
        rate_key = self.rate_key
        lock_key = self.lock_key

        class TestRateLimiter(gateway.RateLimitMiddleware):
            def __init__(self, app):
                super().__init__(app)
                self.key = rate_key
                self.window = window

        class TestConcurrencyLimiter(
            gateway.ConcurrencyLimitMiddleware
        ):
            def __init__(self, app):
                super().__init__(app)
                self.lock_key = lock_key

        api = FastAPI()
        api.state.redis_client = redis_client

        @api.post("/generate")
        async def generate():
            if started is not None:
                started.set()
                await release.wait()

            if fail:
                raise RuntimeError("Simulated inference failure")

            return {"status": "ok"}

        if middleware == "rate":
            api.add_middleware(TestRateLimiter)
        else:
            api.add_middleware(TestConcurrencyLimiter)

        return await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(
                    app=api,
                    raise_app_exceptions=False,
                ),
                base_url="http://test",
            )
        )

    async def test_global_rate_limit_across_replicas(self):
        a = await self.make_client(self.redis_a, "rate")
        b = await self.make_client(self.redis_b, "rate")

        for client in (a, b, a):
            response = await client.post("/generate")
            self.assertEqual(response.status_code, 200)

        response = await b.post("/generate")

        self.assertEqual(response.status_code, 429)
        self.assertGreater(
            int(response.headers["Retry-After"]), 0
        )

        self.assertEqual(
            await self.redis_a.zcard(self.rate_key), 3
        )

    async def test_rate_limit_window_expires(self):
        a = await self.make_client(
            self.redis_a, "rate", window=1
        )

        for _ in range(3):
            response = await a.post("/generate")
            self.assertEqual(response.status_code, 200)

        response = await a.post("/generate")
        self.assertEqual(response.status_code, 429)

        await asyncio.sleep(1.1)

        response = await a.post("/generate")
        self.assertEqual(response.status_code, 200)

    async def test_global_concurrency_and_release(self):
        started = asyncio.Event()
        release = asyncio.Event()

        a = await self.make_client(
            self.redis_a,
            "concurrency",
            started=started,
            release=release,
        )

        b = await self.make_client(
            self.redis_b, "concurrency"
        )

        first = asyncio.create_task(a.post("/generate"))

        try:
            await asyncio.wait_for(
                started.wait(), timeout=5
            )

            response = await b.post("/generate")

            self.assertEqual(response.status_code, 503)
            self.assertEqual(
                response.json()["detail"],
                "Inference server is busy",
            )

        finally:
            release.set()
            completed = await asyncio.wait_for(first, timeout=5)

        self.assertEqual(completed.status_code, 200)

        self.assertEqual(
            await self.redis_a.exists(self.lock_key), 0
        )

        response = await b.post("/generate")
        self.assertEqual(response.status_code, 200)

    async def test_wrong_owner_cannot_release_lock(self):
        await self.redis_a.set(
            self.lock_key,
            "correct-owner",
            ex=180,
        )

        await self.redis_b.eval(
            gateway.RELEASE_LOCK_SCRIPT,
            1,
            self.lock_key,
            "incorrect-owner",
        )

        self.assertEqual(
            await self.redis_a.get(self.lock_key),
            b"correct-owner",
        )

        await self.redis_a.eval(
            gateway.RELEASE_LOCK_SCRIPT,
            1,
            self.lock_key,
            "correct-owner",
        )

        self.assertEqual(
            await self.redis_a.exists(self.lock_key), 0
        )

    async def test_lock_released_after_inference_failure(self):
        a = await self.make_client(
            self.redis_a,
            "concurrency",
            fail=True,
        )

        response = await a.post("/generate")
        self.assertEqual(response.status_code, 500)

        self.assertEqual(
            await self.redis_a.exists(self.lock_key), 0
        )

    async def test_rate_limiter_fails_closed(self):
        unavailable = SimpleNamespace(
            eval=AsyncMock(
                side_effect=RedisError("Unavailable")
            )
        )

        a = await self.make_client(unavailable, "rate")

        response = await a.post("/generate")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "Rate limiter unavailable",
        )

    async def test_concurrency_limiter_fails_closed(self):
        unavailable = SimpleNamespace(
            set=AsyncMock(
                side_effect=RedisError("Unavailable")
            )
        )

        a = await self.make_client(
            unavailable, "concurrency"
        )

        response = await a.post("/generate")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"],
            "Concurrency limiter unavailable",
        )


if __name__ == "__main__":
    unittest.main()