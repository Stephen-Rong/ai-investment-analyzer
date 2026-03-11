"""
批量更新调度模块 - 定时批量更新缓存数据

功能:
- 每日批量更新: K线、财务数据
- 每小时批量更新: 新闻数据
- 宏观数据更新: 每日06:00
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Callable
from pathlib import Path
import yaml

logger = logging.getLogger(__name__)

# 默认自选股配置
DEFAULT_WATCHLIST = {
    "watchlist": [
        {"symbol": "000001", "name": "平安银行", "market": "sz"},
        {"symbol": "600519", "name": "贵州茅台", "market": "sh"},
        {"symbol": "300750", "name": "宁德时代", "market": "sz"},
    ],
    "industries": ["新能源", "医药", "半导体"],
    "industry_keywords": {
        "新能源": ["光伏", "风电", "锂电池"],
        "医药": ["医药", "医疗器械"],
        "半导体": ["芯片", "半导体"],
    },
    "schedule": {
        "daily": {
            "kline": {"hour": 2, "minute": 0, "enabled": True},
            "financial": {"hour": 3, "minute": 0, "enabled": True},
            "cleanup": {"hour": 4, "minute": 0, "enabled": True},
            "macro": {"hour": 6, "minute": 0, "enabled": True},
        },
        "interval": {
            "news": {"seconds": 3600, "enabled": True},
        }
    }
}


def load_watchlist() -> Dict[str, Any]:
    """动态加载自选股配置（实现热加载）"""
    base_dir = Path(__file__).parent.parent.parent
    config_path = base_dir / "data" / "watchlist.yaml"
    
    if not config_path.exists():
        logger.warning(f"Watchlist config not found: {config_path}, using defaults")
        return DEFAULT_WATCHLIST
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        if not config:
            logger.warning("Watchlist config is empty, using defaults")
            return DEFAULT_WATCHLIST
        
        logger.info(f"Loaded watchlist: {len(config.get('watchlist', []))} stocks, {len(config.get('industries', []))} industries")
        return config
        
    except yaml.YAMLError as e:
        logger.error(f"Failed to parse watchlist config: {e}, using defaults")
        return DEFAULT_WATCHLIST
    except Exception as e:
        logger.error(f"Failed to load watchlist config: {e}, using defaults")
        return DEFAULT_WATCHLIST


def get_watchlist_symbols() -> List[str]:
    """获取自选股代码列表"""
    config = load_watchlist()
    return [item["symbol"] for item in config.get("watchlist", [])]


def get_industries() -> List[str]:
    """获取关注行业列表"""
    config = load_watchlist()
    return config.get("industries", [])


def get_industry_keywords() -> Dict[str, List[str]]:
    """获取行业关键字映射"""
    config = load_watchlist()
    return config.get("industry_keywords", {})


class BatchJob:
    """批量任务"""
    
    def __init__(
        self,
        name: str,
        func: Callable,
        interval_seconds: int,
        run_at_hour: Optional[int] = None,
        run_at_minute: Optional[int] = None,
        enabled: bool = True
    ):
        self.name = name
        self.func = func
        self.interval_seconds = interval_seconds
        self.run_at_hour = run_at_hour
        self.run_at_minute = run_at_minute
        self.enabled = enabled
        self.last_run: Optional[float] = None
        self.next_run: Optional[float] = None
        self.run_count = 0
        self.error_count = 0
        self.last_error: Optional[str] = None
        self.consecutive_errors = 0
        self.max_consecutive_errors = 3
    
    def should_run(self) -> bool:
        """检查是否应该运行"""
        if not self.enabled:
            return False
        
        now = time.time()
        
        if self.run_at_hour is not None:
            current_hour = datetime.now().hour
            current_minute = datetime.now().minute
            
            if self.run_at_minute is not None:
                should_run = current_hour == self.run_at_hour and current_minute == self.run_at_minute
            else:
                should_run = current_hour == self.run_at_hour
            
            if should_run and (self.last_run is None or now - self.last_run >= 3600):
                return True
            return False
        
        if self.last_run is None:
            return True
        
        return now - self.last_run >= self.interval_seconds
    
    async def run(self):
        """运行任务"""
        logger.info(f"Starting batch job: {self.name}")
        start_time = time.time()
        
        try:
            if asyncio.iscoroutinefunction(self.func):
                await self.func()
            else:
                self.func()
            
            self.last_run = time.time()
            self.run_count += 1
            self.consecutive_errors = 0  # 重置连续错误计数
            duration = time.time() - start_time
            logger.info(f"Batch job completed: {self.name}, duration: {duration:.2f}s")
            
        except Exception as e:
            self.error_count += 1
            self.consecutive_errors += 1
            self.last_error = str(e)
            duration = time.time() - start_time
            
            # 连续错误超过阈值时禁用任务
            if self.consecutive_errors >= self.max_consecutive_errors:
                self.enabled = False
                logger.warning(
                    f"Task '{self.name}' disabled after {self.max_consecutive_errors} "
                    f"consecutive failures. Last error: {e}"
                )
            
            logger.error(f"Batch job failed: {self.name}, error: {e}, duration: {duration:.2f}s")
    
    def get_status(self) -> Dict[str, Any]:
        """获取任务状态"""
        return {
            "name": self.name,
            "enabled": self.enabled,
            "last_run": self.last_run,
            "run_count": self.run_count,
            "error_count": self.error_count,
            "last_error": self.last_error,
            "interval_seconds": self.interval_seconds,
            "run_at_hour": self.run_at_hour,
            "run_at_minute": self.run_at_minute,
            "consecutive_errors": self.consecutive_errors,
            "max_consecutive_errors": self.max_consecutive_errors,
            "next_retry": "manual" if not self.enabled and self.consecutive_errors >= self.max_consecutive_errors else None
        }


class BatchUpdater:
    """批量更新调度器"""
    
    _instance: Optional['BatchUpdater'] = None
    
    def __init__(self):
        self.jobs: Dict[str, BatchJob] = {}
        self.running = False
        self._task: Optional[asyncio.Task] = None
    
    @classmethod
    def get_instance(cls) -> 'BatchUpdater':
        """获取单例"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    def register_job(
        self,
        name: str,
        func: Callable,
        interval_seconds: Optional[int] = None,
        run_at_hour: Optional[int] = None,
        run_at_minute: Optional[int] = None,
        enabled: bool = True
    ):
        """注册批量任务"""
        if interval_seconds is None and run_at_hour is None:
            raise ValueError("Must specify either interval_seconds or run_at_hour")
        
        job = BatchJob(
            name=name,
            func=func,
            interval_seconds=interval_seconds or 86400,
            run_at_hour=run_at_hour,
            run_at_minute=run_at_minute,
            enabled=enabled
        )
        
        self.jobs[name] = job
        logger.info(f"Registered batch job: {name}")
    
    def unregister_job(self, name: str):
        """注销批量任务"""
        if name in self.jobs:
            del self.jobs[name]
            logger.info(f"Unregistered batch job: {name}")
    
    def enable_job(self, name: str):
        """启用任务"""
        if name in self.jobs:
            self.jobs[name].enabled = True
            logger.info(f"Enabled batch job: {name}")
    
    def disable_job(self, name: str):
        """禁用任务"""
        if name in self.jobs:
            self.jobs[name].enabled = False
            logger.info(f"Disabled batch job: {name}")
    
    async def run_jobs(self):
        """运行所有需要执行的任务"""
        for name, job in self.jobs.items():
            if job.should_run():
                await job.run()
    
    async def start(self, check_interval: int = 3600):
        """启动调度器"""
        if self.running:
            logger.warning("BatchUpdater already running")
            return
        
        self.running = True
        logger.info(f"BatchUpdater started (check_interval={check_interval}s)")
        
        while self.running:
            try:
                await self.run_jobs()
            except Exception as e:
                logger.error(f"Error in batch updater loop: {e}")
            
            await asyncio.sleep(check_interval)
    
    def stop(self):
        """停止调度器"""
        self.running = False
        if self._task:
            self._task.cancel()
        logger.info("BatchUpdater stopped")
    
    def get_status(self) -> Dict[str, Any]:
        """获取调度器状态"""
        return {
            "running": self.running,
            "jobs": {name: job.get_status() for name, job in self.jobs.items()}
        }
    
    def get_job_status(self, name: str) -> Optional[Dict[str, Any]]:
        """获取指定任务状态"""
        if name in self.jobs:
            return self.jobs[name].get_status()
        return None


async def update_daily_kline(symbols: Optional[List[str]] = None):
    """更新日K线数据 (1天、90天、756天)
    
    更新流程:
    1. daily: 存1天数据，TTL=3天
    2. daily:90: 存90天数据，TTL=100天
    3. daily:756: 增量合并756天数据，TTL=770天
    """
    from .kline_merger import (
        update_daily_1day,
        update_daily_90,
        update_daily_756_merge
    )
    from .unified_cache import get_unified_cache
    
    cache = get_unified_cache()
    
    if symbols is None:
        symbols = get_watchlist_symbols()
    
    logger.info(f"Updating daily K-line for {len(symbols)} stocks: {symbols}")
    
    for symbol in symbols:
        try:
            # 1. 更新 daily (1天)
            await update_daily_1day(cache, symbol, limit=1)
            
            # 2. 更新 daily:90 (90天)
            await update_daily_90(cache, symbol, limit=90)
            
            # 3. 增量更新 daily:756 (756天)
            await update_daily_756_merge(cache, symbol)
            
            logger.info(f"Updated daily K-line (1/90/756) for {symbol}")
        except Exception as e:
            logger.error(f"Failed to update daily K-line for {symbol}: {e}")


async def update_financial_data(symbols: Optional[List[str]] = None):
    """更新财务数据"""
    from .stock_data import financial_report_parser
    
    if symbols is None:
        symbols = get_watchlist_symbols()
    
    logger.info(f"Updating financial data for {len(symbols)} stocks: {symbols}")
    
    for symbol in symbols:
        try:
            result = await asyncio.get_event_loop().run_in_executor(
                None, financial_report_parser.invoke, {"symbol": symbol}
            )
            logger.info(f"Updated financial data for {symbol}")
        except Exception as e:
            logger.error(f"Failed to update financial data for {symbol}: {e}")


async def update_macro_data():
    """更新宏观数据"""
    from .stock_data import macro_data_api
    
    indicators = ["cpi", "gdp", "pmi", "m2"]
    for indicator in indicators:
        try:
            result = await asyncio.get_event_loop().run_in_executor(
                None, macro_data_api.invoke, {"indicator": indicator, "country": "china"}
            )
            logger.info(f"Updated macro data for {indicator}")
        except Exception as e:
            logger.error(f"Failed to update macro data for {indicator}: {e}")


async def cleanup_expired_cache():
    """清理过期缓存"""
    from .unified_cache import get_unified_cache
    
    cache = get_unified_cache()
    
    try:
        deleted = await cache.clear_expired()
        logger.info(f"Cleaned up {deleted} expired cache entries")
        
        deleted_news = await cache.clear_old_news()
        logger.info(f"Cleaned up {deleted_news} expired news entries (TTL based)")
        
        future_deleted = await cache.clear_future_news()
        if future_deleted > 0:
            logger.info(f"Cleaned up {future_deleted} future-dated news entries (test data)")
        
        aggressive_deleted = await cache.clear_old_news_aggressive(days=14)
        if aggressive_deleted > 0:
            logger.info(f"Aggressively cleaned up {aggressive_deleted} news entries older than 14 days")
        
        await cache.cleanup_lru()
        logger.info("LRU cleanup completed")
        
        # 执行 VACUUM 释放空间
        import sqlite3
        import os
        try:
            db_path = os.path.join(os.path.dirname(__file__), "..", "..", "data", "unified_cache.db")
            db_path = os.path.normpath(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute("VACUUM")
            conn.close()
            logger.info("Database VACUUM completed, space reclaimed")
        except Exception as e:
            logger.error(f"VACUUM failed: {e}")
        
    except Exception as e:
        logger.error(f"Failed to cleanup cache: {e}")


def setup_default_jobs(updater: BatchUpdater):
    """设置默认批量任务"""
    config = load_watchlist()
    schedule = config.get("schedule", {})
    daily = schedule.get("daily", {})
    interval_cfg = schedule.get("interval", {})
    
    kline_cfg = daily.get("kline", {})
    updater.register_job(
        name="daily_kline",
        func=update_daily_kline,
        run_at_hour=kline_cfg.get("hour", 2),
        run_at_minute=kline_cfg.get("minute", 0),
        enabled=kline_cfg.get("enabled", True)
    )
    
    financial_cfg = daily.get("financial", {})
    updater.register_job(
        name="financial_data",
        func=update_financial_data,
        run_at_hour=financial_cfg.get("hour", 3),
        run_at_minute=financial_cfg.get("minute", 0),
        enabled=financial_cfg.get("enabled", True)
    )
    
    macro_cfg = daily.get("macro", {})
    updater.register_job(
        name="macro_data",
        func=update_macro_data,
        run_at_hour=macro_cfg.get("hour", 6),
        run_at_minute=macro_cfg.get("minute", 0),
        enabled=macro_cfg.get("enabled", True)
    )
    
    news_cfg = interval_cfg.get("news", {})
    updater.register_job(
        name="news_batch",
        func=update_news_batch,
        run_at_hour=None,
        interval_seconds=news_cfg.get("seconds", 3600),
        enabled=news_cfg.get("enabled", True)
    )
    
    updater.register_job(
        name="industry_news",
        func=update_industry_news,
        run_at_hour=None,
        interval_seconds=news_cfg.get("seconds", 3600),
        enabled=news_cfg.get("enabled", True)
    )
    
    cleanup_cfg = daily.get("cleanup", {})
    updater.register_job(
        name="cleanup",
        func=cleanup_expired_cache,
        run_at_hour=cleanup_cfg.get("hour", 4),
        run_at_minute=cleanup_cfg.get("minute", 0),
        enabled=cleanup_cfg.get("enabled", True)
    )


async def update_news_batch():
    """批量更新新闻数据 - 自选股新闻"""
    from .stock_data import news_crawler
    from .unified_cache import get_unified_cache
    import json
    
    cache = get_unified_cache()
    symbols = get_watchlist_symbols()
    logger.info(f"Updating news for {len(symbols)} stocks: {symbols}")
    
    total_updated = 0
    for symbol in symbols:
        try:
            result = await news_crawler.ainvoke({"symbol": symbol, "limit": 50, "hours": 336})
            if result:
                data = json.loads(result)
                if data.get("news"):
                    await cache.add_news_batch(symbol, data["news"])
                    total_updated += len(data["news"])
                    logger.info(f"Updated news for {symbol}: {len(data['news'])} items")
        except Exception as e:
            logger.error(f"Failed to update news for {symbol}: {e}")
    
    logger.info(f"Total news updated: {total_updated} items")


async def update_industry_news():
    """批量更新行业新闻"""
    from .industry_news import IndustryNewsFetcher
    from .unified_cache import get_unified_cache
    
    cache = get_unified_cache()
    industries = get_industries()
    keywords_map = get_industry_keywords()
    
    logger.info(f"Updating news for {len(industries)} industries: {industries}")
    
    fetcher = IndustryNewsFetcher()
    total_updated = 0
    
    for industry in industries:
        try:
            keywords = keywords_map.get(industry, [industry])
            news_items = fetcher.fetch_industry_news(industry, keywords, limit=30)
            if news_items:
                await cache.add_news_batch(f"industry:{industry}", news_items)
                total_updated += len(news_items)
                logger.info(f"Updated industry news for {industry}: {len(news_items)} items")
        except Exception as e:
            logger.error(f"Failed to update industry news for {industry}: {e}")
    
    logger.info(f"Total industry news updated: {total_updated} items")


def get_batch_updater() -> BatchUpdater:
    """获取批量更新器单例"""
    return BatchUpdater.get_instance()
