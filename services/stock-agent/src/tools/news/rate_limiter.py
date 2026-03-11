import time
import random
import asyncio
import logging
from typing import Dict, Optional
from functools import wraps

logger = logging.getLogger(__name__)

BASE_DELAY = 5
JITTER = 2


class RateLimiter:
    """Rate limiter with base delay + jitter"""
    
    def __init__(self, base_delay: float = BASE_DELAY, jitter: float = JITTER):
        self.base_delay = base_delay
        self.jitter = jitter
        self._last_request_time: Dict[str, float] = {}
        self._lock = asyncio.Lock()
    
    async def wait(self, source: str):
        """Wait appropriate time before making request"""
        async with self._lock:
            now = time.time()
            last_time = self._last_request_time.get(source, 0)
            
            delay = self.base_delay + random.uniform(0, self.jitter)
            elapsed = now - last_time
            
            if elapsed < delay:
                wait_time = delay - elapsed
                logger.debug(f"Rate limiting {source}: waiting {wait_time:.2f}s")
                await asyncio.sleep(wait_time)
            
            self._last_request_time[source] = time.time()
    
    def sync_wait(self, source: str):
        """Synchronous version for non-async code"""
        now = time.time()
        last_time = self._last_request_time.get(source, 0)
        
        delay = self.base_delay + random.uniform(0, self.jitter)
        elapsed = now - last_time
        
        if elapsed < delay:
            wait_time = delay - elapsed
            logger.debug(f"Rate limiting {source}: waiting {wait_time:.2f}s")
            time.sleep(wait_time)
        
        self._last_request_time[source] = time.time()


_rate_limiter: Optional[RateLimiter] = None


def get_rate_limiter() -> RateLimiter:
    """Get singleton rate limiter"""
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter()
    return _rate_limiter
