# modules/rate_limiter.py — Token Bucket assíncrono para controle de rate limit
import asyncio
import time
from modules.logger import get_logger


class TokenBucket:
    """
    Token Bucket assíncrono.
    Acumula 'rate' tokens por segundo até o limite 'burst'.
    Cada chamada consome 1 token; se não houver tokens, aguarda.
    """

    def __init__(self, rate: float, burst: float = None):
        self._rate   = rate
        self._burst  = burst if burst else max(rate * 2, 5)
        self._tokens = self._burst
        self._last   = time.monotonic()
        self._lock   = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rate
                await asyncio.sleep(wait)

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last
        self._last = now
        self._tokens = min(self._burst, self._tokens + elapsed * self._rate)


class RateLimiter:
    """Gerencia o rate limiter do DexScreener (único gargalo)."""

    def __init__(self):
        import config as c
        self.dex = TokenBucket(rate=c.DEX_SAFE_RPS, burst=c.DEX_SAFE_RPS * 2)
        get_logger().info(
            f"RateLimiter: DEX = {c.DEX_SAFE_RPS:.1f} req/s "
            f"(90% de {c.DEX_RATE_LIMIT_PER_MIN}/min)"
        )

    async def acquire_dex(self) -> None:
        await self.dex.acquire()
