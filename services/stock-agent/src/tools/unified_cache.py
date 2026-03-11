"""
统一缓存模块 - 支持不同数据类别的TTL配置

数据类别定义:
- REALTIME_PRICE: 实时数据 (行情) - TTL: 300秒 (5分钟)
- DAILY_FINANCIAL: 日更数据 (财务报告) - TTL: 86400秒 (1天)
- DAILY_KLINE: 日K线数据 - TTL: 86400秒 (1天)
- INTRADAY_KLINE: 分钟K线数据 - TTL: 1800秒 (30分钟)
- MACRO_ECONOMIC: 宏观数据 - TTL: 86400秒 (1天)
- NEWS_SENTIMENT: 新闻数据 - TTL: 1209600秒 (14天)
- REFERENCE_DATA: 参考数据 - LRU清理
- ANALYSIS_RESULT: 分析结果 - 分级TTL (0.5-48小时)
"""

import aiosqlite
import json
import time
import logging
import uuid
import asyncio
from typing import Optional, List, Dict, Any, Union, Tuple
from pathlib import Path
from enum import Enum
from dataclasses import dataclass, field
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)


class DynamicConnectionPool:
    """
    动态连接池 - 根据负载自动调整大小
    
    配置:
    - min_size: 最小连接数 (默认3)
    - max_size: 最大连接数 (默认10)
    - idle_timeout: 空闲连接超时 (默认300秒)
    - check_interval: 负载检查间隔 (默认60秒)
    
    动态调整策略:
    - 活跃连接数 > 当前池大小的80%: 扩容
    - 活跃连接数 < 当前池大小的30%: 缩容
    - 扩容/缩容步长: 2个连接
    """
    
    def __init__(
        self,
        db_path: str,
        min_size: int = 3,
        max_size: int = 10,
        idle_timeout: float = 300,
        check_interval: float = 60
    ):
        self.db_path = db_path
        self.min_size = min_size
        self.max_size = max_size
        self.idle_timeout = idle_timeout
        self.check_interval = check_interval
        
        # 连接池状态
        self._pool: List[aiosqlite.Connection] = []
        self._in_use: set = set()
        self._lock = asyncio.Lock()
        self._initialized = False
        self._current_size = min_size
        
        # 统计信息
        self._stats = {
            "total_requests": 0,
            "pool_hits": 0,
            "pool_misses": 0,
            "avg_wait_time": 0,
            "last_adjustment": time.time()
        }
        
        # 负载监控
        self._concurrent_requests = 0
        self._max_concurrent_seen = 0
        self._last_check = time.time()
        
        # 调整任务
        self._adjust_task: Optional[asyncio.Task] = None
    
    async def init(self):
        """初始化连接池"""
        if self._initialized:
            return
        
        async with self._lock:
            # 创建初始连接
            for _ in range(self.min_size):
                conn = await self._create_connection()
                self._pool.append(conn)
            
            self._initialized = True
            logger.info(f"DynamicConnectionPool initialized: size={self.min_size}, range=[{self.min_size}, {self.max_size}]")
            
            # 启动调整任务
            self._adjust_task = asyncio.create_task(self._adjustment_loop())
    
    async def _create_connection(self) -> aiosqlite.Connection:
        """创建新连接并配置优化参数"""
        conn = await aiosqlite.connect(self.db_path)
        
        # 启用 WAL 模式（核心优化）
        await conn.execute("PRAGMA journal_mode=WAL")
        
        # 设置 busy timeout（30秒）- 允许更长的等待时间处理并发写入
        await conn.execute("PRAGMA busy_timeout=30000")
        
        # 同步模式：NORMAL（平衡性能与可靠性）
        await conn.execute("PRAGMA synchronous=NORMAL")
        
        # 缓存大小：64MB
        await conn.execute("PRAGMA cache_size=-64000")
        
        # 临时表存储在内存
        await conn.execute("PRAGMA temp_store=memory")
        
        # 启用外键约束
        await conn.execute("PRAGMA foreign_keys=ON")
        
        return conn
    
    @asynccontextmanager
    async def acquire(self):
        """获取连接（上下文管理器）"""
        conn = None
        start_time = time.time()
        
        try:
            # 更新统计
            self._stats["total_requests"] += 1
            self._concurrent_requests += 1
            self._max_concurrent_seen = max(
                self._max_concurrent_seen,
                self._concurrent_requests
            )
            
            async with self._lock:
                # 尝试从池中获取可用连接
                while self._pool:
                    candidate = self._pool.pop(0)
                    if candidate not in self._in_use:
                        # 验证连接有效性
                        try:
                            await candidate.execute("SELECT 1")
                            conn = candidate
                            self._in_use.add(conn)
                            self._stats["pool_hits"] += 1
                            break
                        except Exception:
                            # 连接失效，关闭并创建新连接
                            try:
                                await candidate.close()
                            except:
                                pass
                            conn = await self._create_connection()
                            self._in_use.add(conn)
                            break
                
                # 池空但未满：创建新连接
                if conn is None and len(self._in_use) < self._current_size:
                    conn = await self._create_connection()
                    self._in_use.add(conn)
                    self._stats["pool_misses"] += 1
                
                # 池满：等待
                if conn is None:
                    wait_start = time.time()
                    while not self._pool:
                        self._lock.release()
                        await asyncio.sleep(0.01)
                        await self._lock.acquire()
                    
                    conn = self._pool.pop(0)
                    self._in_use.add(conn)
                    wait_time = time.time() - wait_start
                    self._stats["avg_wait_time"] = (
                        self._stats["avg_wait_time"] * 0.9 + wait_time * 0.1
                    )
            
            yield conn
            
        finally:
            self._concurrent_requests -= 1
            if conn:
                async with self._lock:
                    self._in_use.discard(conn)
                    if len(self._pool) < self._current_size:
                        self._pool.append(conn)
                    else:
                        # 池已满，关闭多余连接
                        try:
                            await conn.close()
                        except:
                            pass
    
    async def _adjustment_loop(self):
        """连接池大小调整循环"""
        while True:
            try:
                await asyncio.sleep(self.check_interval)
                await self._adjust_pool_size()
            except Exception as e:
                logger.warning(f"Pool adjustment error: {e}")
    
    async def _adjust_pool_size(self):
        """根据负载动态调整连接池大小"""
        current_time = time.time()
        time_since_last = current_time - self._last_check
        
        if time_since_last < self.check_interval:
            return
        
        async with self._lock:
            # 计算负载指标
            active_ratio = len(self._in_use) / self._current_size if self._current_size > 0 else 0
            max_seen_ratio = self._max_concurrent_seen / self._current_size if self._current_size > 0 else 0
            
            # 扩容条件
            if (active_ratio > 0.8 or max_seen_ratio > 0.9) and self._current_size < self.max_size:
                expand_by = min(2, self.max_size - self._current_size)
                for _ in range(expand_by):
                    try:
                        conn = await self._create_connection()
                        self._pool.append(conn)
                        self._current_size += 1
                    except Exception as e:
                        logger.warning(f"Failed to expand pool: {e}")
                        break
                
                logger.info(f"Pool expanded: {self._current_size - expand_by} -> {self._current_size}")
                self._stats["last_adjustment"] = current_time
            
            # 缩容条件
            elif active_ratio < 0.3 and self._current_size > self.min_size:
                shrink_by = min(2, self._current_size - self.min_size)
                excess = len(self._pool) - (self._current_size - shrink_by)
                
                for _ in range(excess):
                    if self._pool:
                        conn = self._pool.pop()
                        try:
                            await conn.close()
                        except:
                            pass
                
                self._current_size -= shrink_by
                logger.info(f"Pool shrunk: {self._current_size + shrink_by} -> {self._current_size}")
                self._stats["last_adjustment"] = current_time
            
            # 重置统计
            self._max_concurrent_seen = 0
            self._last_check = current_time
    
    async def close(self):
        """关闭连接池"""
        if self._adjust_task:
            self._adjust_task.cancel()
            try:
                await self._adjust_task
            except asyncio.CancelledError:
                pass
        
        async with self._lock:
            for conn in self._pool:
                try:
                    await conn.close()
                except:
                    pass
            
            for conn in self._in_use:
                try:
                    await conn.close()
                except:
                    pass
            
            self._pool.clear()
            self._in_use.clear()
            self._initialized = False
        
        logger.info("DynamicConnectionPool closed")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取连接池统计信息"""
        return {
            "current_size": self._current_size,
            "available": len(self._pool),
            "in_use": len(self._in_use),
            "min_size": self.min_size,
            "max_size": self.max_size,
            **self._stats
        }


def normalize_timestamp(value: Any) -> float:
    """Normalize timestamp to Unix epoch float"""
    if value is None:
        return time.time()
    
    if isinstance(value, (int, float)):
        return float(value)
    
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return time.time()
        
        try:
            if value.isdigit():
                return float(value)
            
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(value)
            return dt.timestamp()
        except Exception:
            pass
        
        try:
            from dateutil import parser
            return parser.parse(value).timestamp()
        except Exception:
            pass
    
    return time.time()


class DataCategory(Enum):
    """数据类别枚举"""
    REALTIME_PRICE = "realtime_price"        # 实时行情 (300s)
    DAILY_FINANCIAL = "daily_financial"     # 财务报告 (86400s)
    DAILY_KLINE = "daily_kline"             # 日K线 (86400s)
    INTRADAY_KLINE = "intraday_kline"       # 分钟K线 (1800s)
    MACRO_ECONOMIC = "macro_economic"      # 宏观数据 (86400s)
    NEWS_SENTIMENT = "news_sentiment"       # 新闻数据 (1209600s = 14天)
    REFERENCE_DATA = "reference_data"        # 参考数据 (LRU清理)
    ANALYSIS_RESULT = "analysis_result"     # 分析结果 (分级TTL)
    
    # 向后兼容别名
    @property
    def REALTIME(self):
        return self.REALTIME_PRICE
    
    @property
    def DAILY(self):
        return self.DAILY_FINANCIAL
    
    @property
    def WEEKLY(self):
        return self.DAILY_KLINE
    
    @property
    def MACRO(self):
        return self.MACRO_ECONOMIC
    
    @property
    def NEWS(self):
        return self.NEWS_SENTIMENT


@dataclass
class TTLConfig:
    """TTL配置"""
    category: DataCategory
    seconds: int
    description: str


TTL_CONFIGS: Dict[DataCategory, TTLConfig] = {
    DataCategory.REALTIME_PRICE: TTLConfig(
        DataCategory.REALTIME_PRICE,
        seconds=600,
        description="实时数据: 行情、资金流向、北向资金、融资融券"
    ),
    DataCategory.DAILY_FINANCIAL: TTLConfig(
        DataCategory.DAILY_FINANCIAL,
        seconds=86400,
        description="日更数据: 财务报告、股东信息、财务比率"
    ),
    DataCategory.DAILY_KLINE: TTLConfig(
        DataCategory.DAILY_KLINE,
        seconds=86400,
        description="日K线数据: 日K线、周K线"
    ),
    DataCategory.INTRADAY_KLINE: TTLConfig(
        DataCategory.INTRADAY_KLINE,
        seconds=1800,
        description="分钟K线数据: 1分钟、5分钟、15分钟、30分钟、60分钟"
    ),
    DataCategory.MACRO_ECONOMIC: TTLConfig(
        DataCategory.MACRO_ECONOMIC,
        seconds=86400,
        description="宏观数据: CPI、GDP、PMI、利率等"
    ),
    DataCategory.NEWS_SENTIMENT: TTLConfig(
        DataCategory.NEWS_SENTIMENT,
        seconds=1209600,
        description="新闻数据: 公告、研报、舆情 (14天)"
    ),
    DataCategory.REFERENCE_DATA: TTLConfig(
        DataCategory.REFERENCE_DATA,
        seconds=2592000,
        description="参考数据: 公司信息、股票搜索 (LRU清理)"
    ),
    DataCategory.ANALYSIS_RESULT: TTLConfig(
        DataCategory.ANALYSIS_RESULT,
        seconds=3600,
        description="分析结果: Agent分析输出 (分级TTL)"
    ),
}

AGENT_TTL_CONFIG = {
    "technical_analyst": 1800,       # 0.5小时
    "sentiment_analyst": 7200,      # 2小时
    "fundamental_analyst": 86400,   # 24小时
    "industry_researcher": 172800, # 48小时
    "macro_analyst": 86400,         # 24小时
    "quant_strategist": 43200,      # 12小时
    "risk_assessor": 21600,         # 6小时
}


def get_ttl(category: DataCategory) -> int:
    """获取指定类别的TTL"""
    return TTL_CONFIGS.get(category, TTL_CONFIGS[DataCategory.DAILY_FINANCIAL]).seconds


def get_agent_ttl(agent_name: str) -> int:
    """获取指定Agent的分析结果TTL"""
    return AGENT_TTL_CONFIG.get(agent_name, 3600)


CACHE_KEY_PREFIX = {
    "realtime_price": "realtime",           # 实时行情
    "kline_daily": "kline",                # 日K线
    "kline_weekly": "kline",               # 周K线
    "kline_intraday": "kline_intraday",    # 分钟K线
    "technical": "tech",                   # 技术数据
    "financial_income": "fin:income",      # 利润表
    "financial_balance": "fin:balance",    # 资产负债表
    "financial_cashflow": "fin:cf",       # 现金流量表
    "financial_info": "fin:info",          # 股票基本信息
    "financial_ratio": "fin:ratio",        # 财务比率
    "news_stream": "news",                 # 新闻流
    "macro": "macro",                      # 宏观数据
    "industry": "industry",                # 行业数据
    "reference": "ref",                    # 参考数据
    "analysis_result": "result",           # 分析结果
}


def make_cache_key(prefix: str, symbol: str = None, *suffixes) -> str:
    """
    生成标准化的缓存键
    
    格式: {prefix}:{symbol}:{suffix1}:{suffix2}:...
    示例: 
        - realtime:600519
        - kline:600519:daily:90
        - fin:income:600519:2024Q1
        - macro:cpi:china:2024-01
    """
    parts = [prefix]
    if symbol:
        parts.append(symbol)
    parts.extend(suffixes)
    return ":".join(parts)


class UnifiedCache:
    """
    统一缓存类 - 支持不同数据类别的TTL配置
    
    使用动态连接池管理SQLite连接，支持高并发读取:
    - WAL模式: 读写不互斥
    - 动态连接池: 根据负载自动调整大小(3-10个连接)
    - 连接复用: 减少连接创建开销
    
    使用示例:
        cache = UnifiedCache()
        
        # 写入实时数据 (5分钟TTL)
        await cache.set("realtime:600519", data, DataCategory.REALTIME_PRICE)
        
        # 写入日更数据 (1天TTL)
        await cache.set("fin:income:600519", data, DataCategory.DAILY_FINANCIAL)
        
        # 写入新闻流 (14天TTL)
        await cache.add_news("600519", news_item)
        
        # 读取数据 (自动检查TTL)
        data = await cache.get("realtime:600519")
        
        # 获取连接池统计
        stats = cache.get_pool_stats()
    """
    
    _instance: Optional['UnifiedCache'] = None
    
    def __init__(
        self,
        db_path: Optional[str] = None,
        pool_min_size: int = 3,
        pool_max_size: int = 10
    ):
        if db_path is None:
            base_dir = Path(__file__).parent.parent.parent
            db_dir = base_dir / "data"
            db_dir.mkdir(exist_ok=True)
            db_path = str(db_dir / "unified_cache.db")
        
        self.db_path = db_path
        self._initialized = False
        self._pool: Optional[DynamicConnectionPool] = None
        self._pool_min_size = pool_min_size
        self._pool_max_size = pool_max_size
    
    @classmethod
    def get_instance(cls, **kwargs) -> 'UnifiedCache':
        """获取单例实例"""
        if cls._instance is None:
            cls._instance = cls(**kwargs)
        return cls._instance
    
    async def init(self):
        """初始化数据库schema和连接池"""
        if self._initialized:
            return
        
        # 初始化连接池
        self._pool = DynamicConnectionPool(
            db_path=self.db_path,
            min_size=self._pool_min_size,
            max_size=self._pool_max_size
        )
        await self._pool.init()
        
        # 初始化数据库schema（使用第一个连接）
        async with self._pool.acquire() as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS unified_cache (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    ttl INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    source TEXT DEFAULT '',
                    access_count INTEGER DEFAULT 0,
                    last_accessed REAL DEFAULT 0,
                    created_at REAL NOT NULL
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_timestamp ON unified_cache(timestamp)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_category ON unified_cache(category)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_access ON unified_cache(last_accessed)
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS news_stream (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    news_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT,
                    url TEXT,
                    source TEXT,
                    publish_time REAL NOT NULL,
                    timestamp REAL NOT NULL,
                    ttl INTEGER NOT NULL,
                    created_at REAL NOT NULL,
                    symbols TEXT DEFAULT '[]',
                    industries TEXT DEFAULT '[]',
                    UNIQUE(symbol, news_id)
                )
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_news_symbol_time ON news_stream(symbol, publish_time)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_news_publish_time ON news_stream(publish_time)
            """)
            
            await db.commit()
        
        self._initialized = True
        logger.info(f"UnifiedCache initialized at {self.db_path} with dynamic pool [{self._pool_min_size}-{self._pool_max_size}]")
    
    def get_pool_stats(self) -> Dict[str, Any]:
        """获取连接池统计信息"""
        if self._pool:
            return self._pool.get_stats()
        return {"error": "Pool not initialized"}
    
    async def get(self, key: str, update_access: bool = True) -> Optional[Union[Dict, List, Any]]:
        """获取缓存值 (自动检查TTL)"""
        await self.init()
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(
                "SELECT value, timestamp, ttl FROM unified_cache WHERE key = ?",
                (key,)
            )
            row = await cursor.fetchone()
            
            if not row:
                return None
            
            value, timestamp, ttl = row
            if time.time() - timestamp > ttl:
                # 过期数据：删除并返回None
                await db.execute("DELETE FROM unified_cache WHERE key = ?", (key,))
                await db.commit()
                return None
            
            if update_access:
                await db.execute(
                    "UPDATE unified_cache SET access_count = access_count + 1, last_accessed = ? WHERE key = ?",
                    (time.time(), key)
                )
                await db.commit()
            
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return value
    
    async def set(
        self,
        key: str,
        value: Any,
        category: DataCategory = DataCategory.DAILY_FINANCIAL,
        source: str = "",
        custom_ttl: int = None
    ):
        """设置缓存值"""
        await self.init()
        
        ttl = custom_ttl if custom_ttl is not None else get_ttl(category)
        
        async with self._pool.acquire() as db:
            await db.execute(
                """INSERT OR REPLACE INTO unified_cache 
                   (key, value, timestamp, ttl, category, source, access_count, last_accessed, created_at) 
                   VALUES (?, ?, ?, ?, ?, ?, COALESCE((SELECT access_count FROM unified_cache WHERE key = ?), 0),
                           COALESCE((SELECT last_accessed FROM unified_cache WHERE key = ?), ?), ?)""",
                (key, json.dumps(value, ensure_ascii=False), time.time(), ttl, category.value, source, key, key, time.time(), time.time())
            )
            await db.commit()
        
        logger.debug(f"Cached {key} with TTL={ttl}s (category={category.value})")
    
    async def set_with_ttl(
        self,
        key: str,
        value: Any,
        ttl: int,
        category: DataCategory = DataCategory.DAILY_FINANCIAL,
        source: str = ""
    ):
        """设置缓存值 (自定义TTL)"""
        await self.init()
        
        async with self._pool.acquire() as db:
            await db.execute(
                """INSERT OR REPLACE INTO unified_cache 
                   (key, value, timestamp, ttl, category, source, access_count, last_accessed, created_at) 
                   VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (key, json.dumps(value, ensure_ascii=False), time.time(), ttl, category.value, source, time.time(), time.time())
            )
            await db.commit()
        
        logger.debug(f"Cached {key} with custom TTL={ttl}s")
    
    async def add_news(
        self,
        symbol: str,
        news_item: Dict[str, Any],
        ttl: int = 1209600
    ) -> bool:
        """添加新闻到新闻流"""
        await self.init()
        
        news_id = news_item.get("id") or news_item.get("news_id") or str(uuid.uuid4())
        
        try:
            async with self._pool.acquire() as db:
                await db.execute(
                    """INSERT OR REPLACE INTO news_stream 
                       (symbol, news_id, title, content, url, source, publish_time, timestamp, ttl, created_at, symbols, industries) 
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        symbol,
                        news_id,
                        news_item.get("title", ""),
                        news_item.get("content", ""),
                        news_item.get("url", ""),
                        news_item.get("source", ""),
                        normalize_timestamp(news_item.get("publish_time")),
                        time.time(),
                        ttl,
                        time.time(),
                        json.dumps(news_item.get("symbols", [])),
                        json.dumps(news_item.get("industries", []))
                    )
                )
                await db.commit()
            return True
        except Exception as e:
            logger.warning(f"Failed to add news for {symbol}: {e}")
            return False
    
    async def add_news_batch(
        self,
        symbol: str,
        news_items: List[Dict[str, Any]],
        ttl: int = 1209600
    ) -> int:
        """批量添加新闻 - 使用事务优化"""
        await self.init()
        
        if not news_items:
            return 0
        
        count = 0
        max_retries = 5
        
        for attempt in range(max_retries):
            try:
                async with self._pool.acquire() as db:
                    # 批量查询已存在的 MACRO 标题
                    existing_titles = set()
                    if symbol == "MACRO":
                        cursor = await db.execute(
                            "SELECT title FROM news_stream WHERE symbol = 'MACRO'"
                        )
                        rows = await cursor.fetchall()
                        existing_titles = {row[0] for row in rows}
                    
                    # 开始事务 - 所有写入在一个事务中完成
                    await db.execute("BEGIN IMMEDIATE")
                    
                    try:
                        for news_item in news_items:
                            news_id = news_item.get("id") or news_item.get("news_id") or str(uuid.uuid4())
                            title = news_item.get("title", "")
                            source = news_item.get("source", "")
                            
                            item_symbol = news_item.get("symbol") or symbol
                            
                            # MACRO 去重检查
                            if item_symbol == "MACRO" and title:
                                if title in existing_titles:
                                    logger.debug(f"Skip duplicate macro news: {title[:30]}...")
                                    continue
                                existing_titles.add(title)
                            
                            await db.execute(
                                """INSERT OR IGNORE INTO news_stream 
                                   (symbol, news_id, title, content, url, source, publish_time, timestamp, ttl, created_at, symbols, industries) 
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                (
                                    item_symbol,
                                    news_id,
                                    title,
                                    news_item.get("content", ""),
                                    news_item.get("url", ""),
                                    source,
                                    normalize_timestamp(news_item.get("publish_time")),
                                    time.time(),
                                    ttl,
                                    time.time(),
                                    json.dumps(news_item.get("symbols", [])),
                                    json.dumps(news_item.get("industries", []))
                                )
                            )
                            count += 1
                        
                        await db.commit()
                        break  # Success
                        
                    except Exception as e:
                        await db.rollback()
                        if "locked" in str(e).lower() and attempt < max_retries - 1:
                            import random
                            wait_time = 1 + random.uniform(0, 1)
                            logger.warning(f"DB locked in transaction, retry {attempt + 1}/{max_retries}, wait {wait_time:.1f}s")
                            await asyncio.sleep(wait_time)
                            continue
                        raise
                        
            except Exception as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    import random
                    wait_time = 1 + random.uniform(0, 1)
                    logger.warning(f"DB locked on acquire, retry {attempt + 1}/{max_retries}, wait {wait_time:.1f}s")
                    await asyncio.sleep(wait_time)
                else:
                    logger.error(f"add_news_batch failed: {e}")
                    break
        
        return count
    
    async def get_news_range(
        self,
        symbol: str = None,
        symbols: List[str] = None,
        industries: List[str] = None,
        start_time: float = None,
        end_time: float = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """获取指定时间范围内的新闻，支持多标签查询"""
        await self.init()
        
        if end_time is None:
            end_time = time.time()
        if start_time is None:
            start_time = end_time - 1209600
        
        # 构建查询条件
        conditions = []
        params = []
        
        # symbol 精确匹配
        if symbol:
            conditions.append("symbol = ?")
            params.append(symbol)
        
        # symbols JSON 数组包含任一股票
        if symbols and len(symbols) > 0:
            symbol_conditions = []
            for s in symbols:
                symbol_conditions.append(f"symbols LIKE ?")
                params.append(f'%"{s}"%')
            conditions.append(f"({') OR ('.join(symbol_conditions)})")
        
        # industries JSON 数组包含任一行业
        if industries and len(industries) > 0:
            industry_conditions = []
            for ind in industries:
                industry_conditions.append(f"industries LIKE ?")
                params.append(f'%"{ind}"%')
            conditions.append(f"({') OR ('.join(industry_conditions)})")
        
        # 如果没有指定任何条件，默认查询所有
        if not conditions:
            conditions.append("1=1")
        
        where_clause = " AND ".join(conditions)
        
        query = f"""
            SELECT news_id, title, content, url, source, publish_time, timestamp, ttl, symbols, industries
            FROM news_stream 
            WHERE {where_clause} AND CAST(
                CASE 
                    WHEN typeof(publish_time) = 'text' THEN 
                        strftime('%s', publish_time) 
                    ELSE 
                        publish_time 
                END AS INTEGER
            ) >= ? AND CAST(
                CASE 
                    WHEN typeof(publish_time) = 'text' THEN 
                        strftime('%s', publish_time) 
                    ELSE 
                        publish_time 
                END AS INTEGER
            ) <= ?
            ORDER BY 
                CASE 
                    WHEN typeof(publish_time) = 'text' THEN 
                        strftime('%s', publish_time) 
                    ELSE 
                        publish_time 
                END DESC
            LIMIT ?
        """
        params.extend([start_time, end_time, limit])
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(query, params)
            rows = await cursor.fetchall()
        
        results = []
        for row in rows:
            # 解析 JSON 字段
            symbols_json = row[8] if row[8] else '[]'
            industries_json = row[9] if row[9] else '[]'
            try:
                symbols_list = json.loads(symbols_json) if symbols_json else []
                industries_list = json.loads(industries_json) if industries_json else []
            except:
                symbols_list = []
                industries_list = []
            
            results.append({
                "news_id": row[0],
                "title": row[1],
                "content": row[2],
                "url": row[3],
                "source": row[4],
                "publish_time": row[5],
                "cached_at": row[6],
                "ttl": row[7],
                "symbols": symbols_list,
                "industries": industries_list
            })
        
        return results
    
    async def get_all_news(
        self,
        limit: int = 100,
        offset: int = 0,
        sources: List[str] = None
    ) -> List[Dict[str, Any]]:
        """获取所有新闻（不分symbol，支持分页和来源筛选）"""
        await self.init()
        
        async with self._pool.acquire() as db:
            if sources:
                # 根据来源筛选
                placeholders = ','.join(['?' for _ in sources])
                params = list(sources) + [limit, offset]
                cursor = await db.execute(
                    f"""SELECT symbol, news_id, title, content, url, source, publish_time, timestamp, ttl
                       FROM news_stream 
                       WHERE source IN ({placeholders})
                       ORDER BY 
                           CASE 
                               WHEN typeof(publish_time) = 'text' THEN 
                                   strftime('%s', publish_time) 
                               ELSE 
                                   publish_time 
                           END DESC
                       LIMIT ? OFFSET ?""",
                    params
                )
            else:
                cursor = await db.execute(
                    """SELECT symbol, news_id, title, content, url, source, publish_time, timestamp, ttl
                       FROM news_stream 
                       ORDER BY 
                           CASE 
                               WHEN typeof(publish_time) = 'text' THEN 
                                   strftime('%s', publish_time) 
                               ELSE 
                                   publish_time 
                           END DESC
                       LIMIT ? OFFSET ?""",
                    (limit, offset)
                )
            rows = await cursor.fetchall()
        
        results = []
        for row in rows:
            results.append({
                "symbol": row[0],
                "news_id": row[1],
                "title": row[2],
                "content": row[3],
                "url": row[4],
                "source": row[5],
                "publish_time": row[6],
                "cached_at": row[7],
                "ttl": row[8]
            })
        
        return results
    
    async def get_news_count(
        self,
        sources: List[str] = None,
        symbols: List[str] = None
    ) -> int:
        """获取新闻总数"""
        await self.init()
        
        async with self._pool.acquire() as db:
            if sources:
                placeholders = ','.join(['?' for _ in sources])
                cursor = await db.execute(
                    f"SELECT COUNT(*) FROM news_stream WHERE source IN ({placeholders})",
                    list(sources)
                )
            elif symbols:
                placeholders = ','.join(['?' for _ in symbols])
                cursor = await db.execute(
                    f"SELECT COUNT(*) FROM news_stream WHERE symbol IN ({placeholders})",
                    list(symbols)
                )
            else:
                cursor = await db.execute("SELECT COUNT(*) FROM news_stream")
            
            row = await cursor.fetchone()
            return row[0] if row else 0
    
    async def get_news_by_symbols(
        self,
        symbols: List[str],
        limit: int = 100,
        offset: int = 0
    ) -> List[Dict[str, Any]]:
        """根据股票代码列表获取新闻（用于自选股）"""
        await self.init()
        
        if not symbols:
            return []
        
        async with self._pool.acquire() as db:
            placeholders = ','.join(['?' for _ in symbols])
            cursor = await db.execute(
                f"""SELECT symbol, news_id, title, content, url, source, publish_time, timestamp, ttl
                   FROM news_stream 
                   WHERE symbol IN ({placeholders})
                   ORDER BY 
                       CASE 
                           WHEN typeof(publish_time) = 'text' THEN 
                               strftime('%s', publish_time) 
                           ELSE 
                               publish_time 
                       END DESC
                   LIMIT ? OFFSET ?""",
                (*symbols, limit, offset)
            )
            rows = await cursor.fetchall()
        
        results = []
        for row in rows:
            results.append({
                "symbol": row[0],
                "news_id": row[1],
                "title": row[2],
                "content": row[3],
                "url": row[4],
                "source": row[5],
                "publish_time": row[6],
                "cached_at": row[7],
                "ttl": row[8]
            })
        
        return results
    
    async def get_news_stats(self, symbol: str = None) -> Dict[str, Any]:
        """获取新闻流统计"""
        await self.init()
        
        async with self._pool.acquire() as db:
            if symbol:
                cursor = await db.execute(
                    "SELECT COUNT(*), MIN(publish_time), MAX(publish_time) FROM news_stream WHERE symbol = ?",
                    (symbol,)
                )
            else:
                cursor = await db.execute(
                    "SELECT COUNT(*), MIN(publish_time), MAX(publish_time) FROM news_stream"
                )
            
            row = await cursor.fetchone()
        
        return {
            "total_news": row[0] or 0,
            "oldest_timestamp": row[1],
            "newest_timestamp": row[2]
        }
    
    async def clear_old_news(self, before_time: float = None) -> int:
        """清理过期新闻"""
        await self.init()
        
        if before_time is None:
            before_time = time.time() - 1209600
        
        async with self._pool.acquire() as db:
            # 处理 publish_time 可能是文本(ISO格式)或数值(时间戳)的情况
            # 使用 CAST 确保数值比较，避免 SQLite 文本比较问题
            cursor = await db.execute(
                """DELETE FROM news_stream 
                WHERE CAST(
                    CASE 
                        WHEN typeof(publish_time) = 'text' THEN 
                            strftime('%s', publish_time) 
                        ELSE 
                            publish_time 
                    END AS INTEGER
                ) + ttl < ?""",
                (before_time,)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        if deleted > 0:
            logger.info(f"Cleared {deleted} expired news entries")
        return deleted
    
    async def clear_future_news(self) -> int:
        """清理未来日期的新闻（测试数据）"""
        await self.init()
        
        now = time.time()
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(
                """DELETE FROM news_stream 
                WHERE CAST(
                    CASE 
                        WHEN typeof(publish_time) = 'text' THEN 
                            strftime('%s', publish_time) 
                        ELSE 
                            publish_time 
                    END AS INTEGER
                ) > ?""",
                (now,)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        if deleted > 0:
            logger.info(f"Cleared {deleted} future-dated news entries (test data)")
        return deleted
    
    async def clear_old_news_aggressive(self, days: int = 7) -> int:
        """激进清理：删除指定天数之前的新闻（不考虑TTL）"""
        await self.init()
        
        before_time = time.time() - (days * 86400)
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(
                """DELETE FROM news_stream 
                WHERE CAST(
                    CASE 
                        WHEN typeof(publish_time) = 'text' THEN 
                            strftime('%s', publish_time) 
                        ELSE 
                            publish_time 
                    END AS INTEGER
                ) < ?""",
                (before_time,)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        if deleted > 0:
            logger.info(f"Aggressively cleared {deleted} news entries older than {days} days")
        return deleted
    
    async def delete(self, key: str):
        """删除缓存项"""
        await self.init()
        
        async with self._pool.acquire() as db:
            await db.execute("DELETE FROM unified_cache WHERE key = ?", (key,))
            await db.commit()
    
    async def clear_expired(self) -> int:
        """清理所有过期缓存项"""
        await self.init()
        now = time.time()
        
        async with self._pool.acquire() as db:
            # 使用 CAST 确保数值比较，避免 SQLite 类型问题
            cursor = await db.execute(
                "DELETE FROM unified_cache WHERE timestamp + ttl < CAST(? AS REAL)",
                (now,)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        if deleted > 0:
            logger.info(f"Cleared {deleted} expired cache entries")
        return deleted
    
    async def clear_category(self, category: DataCategory) -> int:
        """清理指定类别的所有缓存"""
        await self.init()
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(
                "DELETE FROM unified_cache WHERE category = ?",
                (category.value,)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        logger.info(f"Cleared {deleted} entries for category {category.value}")
        return deleted
    
    async def cleanup_lru(self, max_entries: int = 1000) -> int:
        """LRU清理 - 保留最近访问的条目"""
        await self.init()
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(
                "SELECT COUNT(*) FROM unified_cache WHERE category = ?",
                (DataCategory.REFERENCE_DATA.value,)
            )
            count = (await cursor.fetchone())[0]
            
            if count <= max_entries:
                return 0
            
            to_delete = count - max_entries
            
            cursor = await db.execute(
                """DELETE FROM unified_cache 
                   WHERE category = ? AND key IN (
                       SELECT key FROM unified_cache 
                       WHERE category = ? 
                       ORDER BY last_accessed ASC 
                       LIMIT ?
                   )""",
                (DataCategory.REFERENCE_DATA.value, DataCategory.REFERENCE_DATA.value, to_delete)
            )
            await db.commit()
            deleted = cursor.rowcount
        
        if deleted > 0:
            logger.info(f"LRU cleanup: removed {deleted} old reference data entries")
        return deleted
    
    async def get_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息"""
        await self.init()
        now = time.time()
        
        async with self._pool.acquire() as db:
            cursor = await db.execute("SELECT COUNT(*) FROM unified_cache")
            total = (await cursor.fetchone())[0]
            
            cursor = await db.execute(
                """SELECT category, COUNT(*), 
                   SUM(CASE WHEN timestamp + ttl > ? THEN 1 ELSE 0 END) 
                   FROM unified_cache GROUP BY category""",
                (now,)
            )
            category_stats = {}
            for row in await cursor.fetchall():
                category_stats[row[0]] = {
                    "total": row[1],
                    "valid": row[2]
                }
            
            cursor = await db.execute(
                "SELECT COUNT(*) FROM unified_cache WHERE timestamp + ttl < CAST(? AS REAL)",
                (now,)
            )
            expired = (await cursor.fetchone())[0]
            
            cursor = await db.execute("SELECT COUNT(*) FROM news_stream")
            news_total = (await cursor.fetchone())[0]
            
            news_old = 0
            cursor = await db.execute(
                """SELECT COUNT(*) FROM news_stream 
                WHERE CAST(
                    CASE 
                        WHEN typeof(publish_time) = 'text' THEN 
                            strftime('%s', publish_time) 
                        ELSE 
                            publish_time 
                    END AS INTEGER
                ) + ttl < ?""",
                (now,)
            )
            news_old = (await cursor.fetchone())[0]
        
        return {
            "total": total,
            "expired": expired,
            "valid": total - expired,
            "by_category": category_stats,
            "news_stream": {
                "total": news_total,
                "expired": news_old,
                "valid": news_total - news_old
            }
        }
    
    async def get_cache_status(self, key: str) -> Optional[Dict[str, Any]]:
        """获取缓存项状态"""
        await self.init()
        
        async with self._pool.acquire() as db:
            cursor = await db.execute(
                "SELECT timestamp, ttl, category, source FROM unified_cache WHERE key = ?",
                (key,)
            )
            row = await cursor.fetchone()
        
        if not row:
            return None
        
        timestamp, ttl, category, source = row
        now = time.time()
        ttl_remaining = ttl - (now - timestamp)
        
        return {
            "key": key,
            "timestamp": timestamp,
            "ttl": ttl,
            "ttl_remaining": ttl_remaining,
            "expired": ttl_remaining < 0,
            "category": category,
            "source": source
        }
    
    async def exists(self, key: str) -> bool:
        """检查缓存键是否存在且未过期"""
        return await self.get(key) is not None


# 缓存实例 - 全局单例
_cache_instance = None


def get_unified_cache() -> UnifiedCache:
    """获取统一缓存（全局单例）"""
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = UnifiedCache()
    return _cache_instance


async def get_cache():
    """获取缓存实例 (兼容旧代码)"""
    return get_unified_cache()
