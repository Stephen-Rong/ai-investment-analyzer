import aiosqlite
import json
import time
import logging
from typing import Optional, List, Dict, Any
from pathlib import Path

logger = logging.getLogger(__name__)

LIST_CACHE_TTL = 3600
CONTENT_CACHE_TTL = 259200
REALTIME_TTL = 300           # 实时行情 300秒
KLINE_DAILY_TTL = 300      # 日K线 300秒
KLINE_WEEKLY_TTL = 300     # 周K线 300秒
FINANCIAL_CACHE_TTL = 86400  # 财务数据 1天
RESEARCH_REPORT_CACHE_TTL = 86400   # 研报缓存 24小时
ANNOUNCEMENT_CACHE_TTL = 21600      # 公告缓存 6小时


class NewsCache:
    """SQLite-based news cache (independent from convertible-bond-api)"""
    
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            base_dir = Path(__file__).parent.parent.parent.parent
            db_dir = base_dir / "data"
            db_dir.mkdir(exist_ok=True)
            db_path = str(db_dir / "news_cache.db")
        
        self.db_path = db_path
        self._initialized = False
    
    async def init(self):
        """Initialize database schema"""
        if self._initialized:
            return
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS news_cache (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    ttl INTEGER NOT NULL
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_timestamp ON news_cache(timestamp)
            """)
            await db.commit()
        
        self._initialized = True
        logger.info(f"News cache initialized at {self.db_path}")
    
    async def get(self, key: str) -> Optional[List[Dict[str, Any]]]:
        """Get cached value by key"""
        await self.init()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT value, timestamp, ttl FROM news_cache WHERE key = ?",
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
    
    async def set(self, key: str, value: List[Dict[str, Any]], ttl: int = LIST_CACHE_TTL):
        """Set cache value with TTL"""
        await self.init()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO news_cache (key, value, timestamp, ttl) VALUES (?, ?, ?, ?)",
                (key, json.dumps(value, ensure_ascii=False), time.time(), ttl)
            )
            await db.commit()
    
    async def delete(self, key: str):
        """Delete cache entry"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM news_cache WHERE key = ?", (key,))
            await db.commit()
    
    async def clear_expired(self):
        """Clear all expired entries"""
        await self.init()
        now = time.time()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM news_cache WHERE timestamp + ttl < ?",
                (now,)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        if deleted > 0:
            logger.info(f"Cleared {deleted} expired cache entries")
        return deleted
    
    async def get_content(self, url: str) -> Optional[str]:
        """Get cached full content for URL"""
        await self.init()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT value, timestamp, ttl FROM news_cache WHERE key = ?",
                (f"content:{url}",)
            )
            row = await cursor.fetchone()
        
        if not row:
            return None
        
        value, timestamp, ttl = row
        if time.time() - timestamp > ttl:
            await self.delete(f"content:{url}")
            return None
        
        return value
    
    async def set_content(self, url: str, content: str, ttl: int = CONTENT_CACHE_TTL):
        """Cache full content for URL"""
        await self.init()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR REPLACE INTO news_cache (key, value, timestamp, ttl) VALUES (?, ?, ?, ?)",
                (f"content:{url}", content, time.time(), ttl)
            )
            await db.commit()


_cache_instance: Optional[NewsCache] = None


def get_news_cache() -> NewsCache:
    """Get singleton cache instance"""
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = NewsCache()
    return _cache_instance
