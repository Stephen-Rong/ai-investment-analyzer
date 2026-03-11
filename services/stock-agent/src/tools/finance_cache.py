"""
财务和新闻缓存读取工具 - 供分析 Agent 使用
"""

import json
import time
import logging
import asyncio
from typing import Optional, List, Dict, Any
from langchain_core.tools import tool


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


logger = logging.getLogger(__name__)

FINANCIAL_CACHE_TTL = 86400
NEWS_CACHE_TTL = 3600


class FinancialCache:
    """SQLite-based financial data cache"""
    
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            from pathlib import Path
            base_dir = Path(__file__).parent.parent.parent
            db_dir = base_dir / "data"
            db_dir.mkdir(exist_ok=True)
            db_path = str(db_dir / "financial_cache.db")
        
        self.db_path = db_path
        self._initialized = False
    
    async def init(self):
        """Initialize database schema"""
        if self._initialized:
            return
        
        import aiosqlite
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS financial_cache (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    ttl INTEGER NOT NULL
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_timestamp ON financial_cache(timestamp)
            """)
            await db.commit()
        
        self._initialized = True
        logger.info(f"Financial cache initialized at {self.db_path}")
    
    async def get(self, key: str) -> Optional[Dict[str, Any]]:
        """Get cached value by key"""
        import aiosqlite
        await self.init()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT value, timestamp, ttl FROM financial_cache WHERE key = ?",
                (key,)
            )
            row = await cursor.fetchone()
        
        if not row:
            return None
        
        value, timestamp, ttl = row
        if time.time() - timestamp > ttl:
            await self.delete(key)
            return None
        
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    
    async def set(self, key: str, value: Dict[str, Any], ttl: int = FINANCIAL_CACHE_TTL):
        """Set cache value with TTL"""
        import aiosqlite
        await self.init()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO financial_cache (key, value, timestamp, ttl) VALUES (?, ?, ?, ?)",
                (key, json.dumps(value, ensure_ascii=False), time.time(), ttl)
            )
            await db.commit()
    
    async def delete(self, key: str):
        """Delete cache entry"""
        import aiosqlite
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM financial_cache WHERE key = ?", (key,))
            await db.commit()


_financial_cache: Optional[FinancialCache] = None


def get_financial_cache() -> FinancialCache:
    """Get singleton financial cache instance"""
    global _financial_cache
    if _financial_cache is None:
        _financial_cache = FinancialCache()
    return _financial_cache


@tool
def get_cached_financial_data(symbol: str, data_type: str = "all") -> str:
    """
    从缓存读取财务数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
        data_type: 数据类型 ("income_stmt", "balance_sheet", "cash_flow", "info", "all")
    
    Returns:
        JSON 格式的缓存数据，若未命中返回 {"cached": false, "data_type": "xxx", "message": "缓存未命中"}
    """
    import asyncio
    
    cache = get_financial_cache()
    
    if data_type == "all":
        keys = [
            f"financial:{symbol}:income_stmt:latest",
            f"financial:{symbol}:balance_sheet:latest",
            f"financial:{symbol}:cash_flow:latest",
            f"financial:{symbol}:info:latest",
        ]
    else:
        keys = [f"financial:{symbol}:{data_type}:latest"]
    
    results = {}
    any_cached = False
    
    async def fetch_all():
        nonlocal any_cached
        for key in keys:
            data = await cache.get(key)
            if data:
                any_cached = True
                data_type_key = key.split(":")[2]
                results[data_type_key] = data
    
    import asyncio
    _run_async(fetch_all())
    
    if not any_cached:
        return json.dumps({
            "cached": False,
            "symbol": symbol,
            "requested_types": data_type,
            "message": "缓存未命中，请调用 fetch_financial_data 抓取数据"
        }, ensure_ascii=False, indent=2)
    
    return json.dumps({
        "cached": True,
        "symbol": symbol,
        "data": results,
        "timestamp": time.time()
    }, ensure_ascii=False, indent=2)


@tool
def get_cached_news(symbol: str, limit: int = 10) -> str:
    """
    从缓存读取新闻数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
        limit: 返回新闻数量，默认 10
    
    Returns:
        JSON 格式的缓存新闻数据，若未命中返回 {"cached": false}
    """
    import asyncio
    
    cache = get_financial_cache()
    key = f"news:{symbol}:latest"
    
    async def fetch_news():
        return await cache.get(key)
    
    result = _run_async(fetch_news())
    
    if not result:
        return json.dumps({
            "cached": False,
            "symbol": symbol,
            "message": "缓存未命中，请调用 fetch_news 抓取数据"
        }, ensure_ascii=False, indent=2)
    
    news_items = result.get("news", [])[:limit] if isinstance(result, dict) else result[:limit]
    
    return json.dumps({
        "cached": True,
        "symbol": symbol,
        "news_count": len(news_items),
        "news": news_items,
        "timestamp": time.time()
    }, ensure_ascii=False, indent=2)
