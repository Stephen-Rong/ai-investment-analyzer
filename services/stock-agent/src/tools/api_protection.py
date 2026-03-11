"""
API保护模块 - 提供API调用保护机制

功能:
- 令牌桶限流器: 控制API调用频率
- 指数退避重试: 自动重试失败请求
- 熔断器: 防止级联故障
- 调用监控: 记录API调用统计
"""

import asyncio
import time
import random
import logging
from typing import Dict, Any, Optional, Callable, TypeVar


def _run_async(coro):
    """安全地运行异步代码 - 在已有loop时使用新task，否则创建新loop"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    else:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as executor:
            def run_in_new_loop():
                new_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(new_loop)
                try:
                    return new_loop.run_until_complete(coro)
                finally:
                    new_loop.close()
            future = executor.submit(run_in_new_loop)
            return future.result()
from dataclasses import dataclass, field
from enum import Enum
from functools import wraps
from pathlib import Path

logger = logging.getLogger(__name__)


class CircuitState(Enum):
    """熔断器状态"""
    CLOSED = "closed"      # 正常
    OPEN = "open"          # 熔断中
    HALF_OPEN = "half_open"  # 半开


@dataclass
class SourceConfig:
    """数据源配置"""
    name: str
    tokens_per_second: float = 0.1
    bucket_size: int = 10
    max_retries: int = 3
    base_delay: float = 1.0
    failure_threshold: int = 5
    reset_timeout: float = 60.0


SOURCE_CONFIGS: Dict[str, SourceConfig] = {
    "akshare": SourceConfig(
        name="akshare",
        tokens_per_second=0.1,
        bucket_size=10,
        max_retries=3,
        base_delay=1.0,
        failure_threshold=5,
        reset_timeout=60.0
    ),
    "baostock": SourceConfig(
        name="baostock",
        tokens_per_second=0.05,
        bucket_size=5,
        max_retries=3,
        base_delay=1.5,
        failure_threshold=5,
        reset_timeout=60.0
    ),
    "efinance": SourceConfig(
        name="efinance",
        tokens_per_second=0.2,
        bucket_size=20,
        max_retries=3,
        base_delay=1.0,
        failure_threshold=5,
        reset_timeout=60.0
    ),
    "adata": SourceConfig(
        name="adata",
        tokens_per_second=0.1,
        bucket_size=10,
        max_retries=3,
        base_delay=1.0,
        failure_threshold=5,
        reset_timeout=60.0
    ),
    "rsshub": SourceConfig(
        name="rsshub",
        tokens_per_second=0.2,
        bucket_size=15,
        max_retries=2,
        base_delay=2.0,
        failure_threshold=5,
        reset_timeout=120.0
    ),
}


class TokenBucketLimiter:
    """令牌桶限流器"""
    
    def __init__(self, tokens_per_second: float, bucket_size: int):
        self.tokens_per_second = tokens_per_second
        self.bucket_size = bucket_size
        self.tokens = float(bucket_size)
        self.last_update = time.time()
        self._lock = asyncio.Lock()
    
    async def acquire(self, tokens: int = 1) -> float:
        """获取令牌,返回需要等待的时间"""
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            self.tokens = min(self.bucket_size, self.tokens + elapsed * self.tokens_per_second)
            self.last_update = now
            
            if self.tokens >= tokens:
                self.tokens -= tokens
                return 0.0
            
            wait_time = (tokens - self.tokens) / self.tokens_per_second
            return wait_time
    
    async def wait_for_token(self, tokens: int = 1):
        """等待获取令牌"""
        wait_time = await self.acquire(tokens)
        if wait_time > 0:
            logger.debug(f"Rate limiting: waiting {wait_time:.2f}s")
            await asyncio.sleep(wait_time)


class CircuitBreaker:
    """熔断器"""
    
    def __init__(self, failure_threshold: int = 5, reset_timeout: float = 60.0):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: Optional[float] = None
        self.state = CircuitState.CLOSED
        self._lock = asyncio.Lock()
    
    async def call(self, func: Callable, *args, **kwargs):
        """执行函数,带熔断保护"""
        async with self._lock:
            if self.state == CircuitState.OPEN:
                if time.time() - self.last_failure_time >= self.reset_timeout:
                    logger.info("Circuit breaker: switching to HALF_OPEN")
                    self.state = CircuitState.HALF_OPEN
                else:
                    raise CircuitBreakerOpenError("Circuit breaker is OPEN")
        
        try:
            result = await func(*args, **kwargs) if asyncio.iscoroutinefunction(func) else func(*args, **kwargs)
            await self._on_success()
            return result
        except Exception as e:
            await self._on_failure()
            raise
    
    async def _on_success(self):
        """记录成功"""
        async with self._lock:
            self.success_count += 1
            self.failure_count = 0
            if self.state == CircuitState.HALF_OPEN:
                logger.info("Circuit breaker: closing after success")
                self.state = CircuitState.CLOSED
    
    async def _on_failure(self):
        """记录失败"""
        async with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.time()
            if self.failure_count >= self.failure_threshold:
                logger.warning(f"Circuit breaker: opening after {self.failure_count} failures")
                self.state = CircuitState.OPEN


class CircuitBreakerOpenError(Exception):
    """熔断器打开异常"""
    pass


class APICallStats:
    """API调用统计"""
    
    def __init__(self):
        self.calls: Dict[str, Dict[str, Any]] = {}
        self._lock = asyncio.Lock()
    
    async def record_call(self, source: str, success: bool, duration: float, error: str = None):
        """记录API调用"""
        async with self._lock:
            if source not in self.calls:
                self.calls[source] = {
                    "total": 0,
                    "success": 0,
                    "failure": 0,
                    "total_duration": 0.0,
                    "last_call": None,
                    "last_error": None
                }
            
            stats = self.calls[source]
            stats["total"] += 1
            stats["total_duration"] += duration
            stats["last_call"] = time.time()
            
            if success:
                stats["success"] += 1
            else:
                stats["failure"] += 1
                stats["last_error"] = error
    
    async def get_stats(self, source: str = None) -> Dict[str, Any]:
        """获取统计信息"""
        async with self._lock:
            if source:
                if source not in self.calls:
                    return {}
                
                stats = self.calls[source].copy()
                stats["success_rate"] = stats["success"] / stats["total"] if stats["total"] > 0 else 0
                stats["failure_rate"] = stats["failure"] / stats["total"] if stats["total"] > 0 else 0
                stats["avg_duration"] = stats["total_duration"] / stats["total"] if stats["total"] > 0 else 0
                return stats
            
            result = {}
            for src, stats in self.calls.items():
                result[src] = {
                    "total": stats["total"],
                    "success": stats["success"],
                    "failure": stats["failure"],
                    "success_rate": stats["success"] / stats["total"] if stats["total"] > 0 else 0,
                    "failure_rate": stats["failure"] / stats["total"] if stats["total"] > 0 else 0,
                    "avg_duration": stats["total_duration"] / stats["total"] if stats["total"] > 0 else 0,
                    "last_call": stats["last_call"],
                    "last_error": stats["last_error"]
                }
            return result
    
    async def reset(self, source: str = None):
        """重置统计"""
        async with self._lock:
            if source and source in self.calls:
                self.calls[source] = {
                    "total": 0,
                    "success": 0,
                    "failure": 0,
                    "total_duration": 0.0,
                    "last_call": None,
                    "last_error": None
                }
            elif source is None:
                self.calls = {}


class APIProtection:
    """API保护管理器"""
    
    _instance: Optional['APIProtection'] = None
    
    def __init__(self):
        self.limiters: Dict[str, TokenBucketLimiter] = {}
        self.breakers: Dict[str, CircuitBreaker] = {}
        self.stats = APICallStats()
        self._lock = asyncio.Lock()
    
    @classmethod
    def get_instance(cls) -> 'APIProtection':
        """获取单例"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    async def get_limiter(self, source: str) -> TokenBucketLimiter:
        """获取或创建限流器"""
        async with self._lock:
            if source not in self.limiters:
                config = SOURCE_CONFIGS.get(source, SourceConfig(name=source))
                self.limiters[source] = TokenBucketLimiter(
                    config.tokens_per_second,
                    config.bucket_size
                )
            return self.limiters[source]
    
    async def get_breaker(self, source: str) -> CircuitBreaker:
        """获取或创建熔断器"""
        async with self._lock:
            if source not in self.breakers:
                config = SOURCE_CONFIGS.get(source, SourceConfig(name=source))
                self.breakers[source] = CircuitBreaker(
                    config.failure_threshold,
                    config.reset_timeout
                )
            return self.breakers[source]
    
    async def call_with_protection(
        self,
        source: str,
        func: Callable,
        *args,
        max_retries: int = None,
        base_delay: float = None,
        **kwargs
    ):
        """带保护的API调用"""
        config = SOURCE_CONFIGS.get(source, SourceConfig(name=source))
        max_retries = max_retries or config.max_retries
        base_delay = base_delay or config.base_delay
        
        limiter = await self.get_limiter(source)
        breaker = await self.get_breaker(source)
        
        last_error = None
        for attempt in range(max_retries):
            await limiter.wait_for_token()
            
            start_time = time.time()
            try:
                result = await breaker.call(func, *args, **kwargs)
                duration = time.time() - start_time
                await self.stats.record_call(source, True, duration)
                return result
            except CircuitBreakerOpenError:
                raise
            except Exception as e:
                duration = time.time() - start_time
                last_error = str(e)
                await self.stats.record_call(source, False, duration, last_error)
                
                if attempt < max_retries - 1:
                    delay = base_delay * (2 ** attempt) + random.uniform(0, 0.1)
                    logger.warning(f"API call failed (attempt {attempt+1}/{max_retries}): {e}, retrying in {delay:.2f}s")
                    await asyncio.sleep(delay)
        
        raise APICallError(f"API call failed after {max_retries} retries: {last_error}")
    
    async def get_source_stats(self, source: str = None) -> Dict[str, Any]:
        """获取数据源统计"""
        return await self.stats.get_stats(source)
    
    async def reset_stats(self, source: str = None):
        """重置统计"""
        await self.stats.reset(source)


class APICallError(Exception):
    """API调用错误"""
    pass


def with_api_protection(source: str):
    """API保护装饰器"""
    def decorator(func: Callable):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            protection = APIProtection.get_instance()
            return await protection.call_with_protection(source, func, *args, **kwargs)
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            protection = APIProtection.get_instance()
            return _run_async(protection.call_with_protection(source, func, *args, **kwargs))
        
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper
    
    return decorator


def get_api_protection() -> APIProtection:
    """获取API保护单例"""
    return APIProtection.get_instance()


async def call_with_retry(
    func: Callable,
    max_retries: int = 3,
    base_delay: float = 1.0,
    *args,
    **kwargs
):
    """通用重试装饰器"""
    last_error = None
    for attempt in range(max_retries):
        try:
            if asyncio.iscoroutinefunction(func):
                return await func(*args, **kwargs)
            return func(*args, **kwargs)
        except Exception as e:
            last_error = e
            if attempt < max_retries - 1:
                delay = base_delay * (2 ** attempt) + random.uniform(0, 0.1)
                logger.warning(f"Call failed (attempt {attempt+1}/{max_retries}): {e}, retrying in {delay:.2f}s")
                await asyncio.sleep(delay)
    
    raise APICallError(f"Call failed after {max_retries} retries: {last_error}")
