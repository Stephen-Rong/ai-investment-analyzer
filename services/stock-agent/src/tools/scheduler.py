"""
定时任务调度器
根据 watchlist.yaml 中的 schedule 配置执行定时任务
"""
import asyncio
import logging
import json
from pathlib import Path
from datetime import datetime, time
from typing import Dict, Any, Optional
import yaml

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = {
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


def load_config() -> Dict[str, Any]:
    """加载watchlist配置"""
    base_dir = Path(__file__).parent.parent.parent
    config_path = base_dir / "data" / "watchlist.yaml"
    
    if not config_path.exists():
        logger.warning(f"Config not found: {config_path}, using defaults")
        return DEFAULT_CONFIG
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f) or {}
        return config
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return DEFAULT_CONFIG


class NewsScheduler:
    """定时更新调度器"""
    
    def __init__(self):
        self.config = load_config()
        self.schedule = self.config.get("schedule", {})
        self._running = False
        self._tasks = []
        self._last_daily_run = None
    
    async def update_news(self):
        """更新新闻数据"""
        try:
            logger.info("📰 Running scheduled news update...")
            from src.tools.unified_cache import get_unified_cache
            from src.tools.stock_data import news_crawler
            
            config = load_config()
            
            watchlist = config.get("watchlist", [])
            symbols = [item.get("symbol") for item in watchlist if item.get("symbol")]
            industries = config.get("industries", [])
            
            cache = get_unified_cache()
            await cache.init()  # 确保在当前事件循环中初始化缓存
            
            for symbol in symbols[:20]:
                try:
                    result = await news_crawler.ainvoke({"symbol": symbol, "limit": 10, "hours": 336})
                    if result:
                        data = json.loads(result)
                        if data.get("news"):
                            await cache.add_news_batch(symbol, data["news"])
                            logger.info(f"  ✅ Updated news for {symbol}")
                except Exception as e:
                    logger.warning(f"  ❌ Failed to update {symbol}: {e}")
            
            for industry in industries[:10]:
                try:
                    from src.tools.industry_news import get_industry_news_fetcher
                    fetcher = get_industry_news_fetcher()
                    keywords = [industry] + config.get("industry_keywords", {}).get(industry, [industry])
                    news_items = fetcher.fetch_industry_news(industry, keywords=keywords, limit=20)
                    if news_items:
                        await cache.add_news_batch(f"industry:{industry}", news_items)
                        logger.info(f"  ✅ Updated news for industry: {industry}")
                except Exception as e:
                    logger.warning(f"  ❌ Failed to update industry {industry}: {e}")
            
            logger.info("✅ Scheduled news update completed")
            
        except Exception as e:
            logger.error(f"❌ News update failed: {e}")
    
    async def update_kline(self):
        """更新K线数据"""
        try:
            logger.info("📈 Running scheduled kline update...")
            from src.tools.unified_cache import get_unified_cache, DataCategory
            from src.tools.stock_data import kline_api
            
            config = load_config()
            watchlist = config.get("watchlist", [])
            symbols = [item.get("symbol") for item in watchlist if item.get("symbol")]
            
            cache = get_unified_cache()
            
            for symbol in symbols[:30]:
                try:
                    result = await kline_api.ainvoke({"symbol": symbol, "period": "daily", "limit": 100})
                    if result:
                        data = json.loads(result)
                        if data.get("data"):
                            cache_key = f"kline:{symbol}:daily"
                            await cache.set(cache_key, data, DataCategory.DAILY_KLINE, source="tencent")
                            logger.info(f"  ✅ Updated kline for {symbol}")
                except Exception as e:
                    logger.warning(f"  ❌ Failed to update kline for {symbol}: {e}")
            
            logger.info("✅ Scheduled kline update completed")
            
        except Exception as e:
            logger.error(f"❌ Kline update failed: {e}")
    
    async def update_financial(self):
        """更新财务数据"""
        try:
            logger.info("📊 Running scheduled financial update...")
            from src.tools.unified_cache import get_unified_cache, DataCategory
            from src.tools.stock_data import financial_report_parser
            
            config = load_config()
            watchlist = config.get("watchlist", [])
            symbols = [item.get("symbol") for item in watchlist if item.get("symbol")]
            
            cache = get_unified_cache()
            
            for symbol in symbols[:30]:
                try:
                    result = await financial_report_parser.ainvoke({"symbol": symbol, "report_type": "latest"})
                    if result:
                        data = json.loads(result)
                        if data.get("data"):
                            cache_key = f"financial:{symbol}"
                            await cache.set(cache_key, data, DataCategory.DAILY_FINANCIAL, source="akshare")
                            logger.info(f"  ✅ Updated financial for {symbol}")
                except Exception as e:
                    logger.warning(f"  ❌ Failed to update financial for {symbol}: {e}")
            
            logger.info("✅ Scheduled financial update completed")
            
        except Exception as e:
            logger.error(f"❌ Financial update failed: {e}")
    
    async def update_macro(self):
        """更新宏观经济数据"""
        try:
            logger.info("🌐 Running scheduled macro update...")
            from src.tools.unified_cache import get_unified_cache, DataCategory
            from src.tools.stock_data import macro_data_api
            
            cache = get_unified_cache()
            
            indicators = [
                ("cpi", "china"),
                ("gdp", "china"),
                ("pmi", "china"),
                ("m2", "china"),
                ("pmi_cx_man", "china"),
                ("pmi_cx_ser", "china"),
                ("pmi_cx_com", "china"),
            ]
            
            for indicator, country in indicators:
                try:
                    result = await macro_data_api.ainvoke({"indicator": indicator, "country": country})
                    if result:
                        data = json.loads(result)
                        if not data.get("error"):
                            cache_key = f"macro:{indicator}:{country}"
                            await cache.set(cache_key, data, DataCategory.MACRO_ECONOMIC, source="akshare")
                            logger.info(f"  ✅ Updated macro data: {indicator} ({country})")
                except Exception as e:
                    logger.warning(f"  ❌ Failed to update macro {indicator}: {e}")
            
            logger.info("✅ Scheduled macro update completed")
            
        except Exception as e:
            logger.error(f"❌ Macro update failed: {e}")
    
    async def cleanup_old_news(self):
        """清理过期新闻"""
        try:
            logger.info("🧹 Running scheduled news cleanup...")
            from src.tools.unified_cache import get_unified_cache
            import time
            
            cache = get_unified_cache()
            before_time = time.time() - (7 * 24 * 3600)
            removed = await cache.clear_old_news(before_time=before_time)
            logger.info(f"✅ Cleaned up {removed} old news items")
            
        except Exception as e:
            logger.error(f"❌ News cleanup failed: {e}")
    
    async def run_daily_tasks(self):
        """执行每日定时任务"""
        now = datetime.now()
        
        if self._last_daily_run and self._last_daily_run.date() == now.date():
            logger.debug("Daily tasks already run today, skipping")
            return
        
        self._last_daily_run = now
        daily_config = self.schedule.get("daily", {})
        current_hour = now.hour
        
        task_map = {
            "kline": self.update_kline,
            "financial": self.update_financial,
            "macro": self.update_macro,
            "cleanup": self.cleanup_old_news,
        }
        
        for task_name, task_func in task_map.items():
            task_config = daily_config.get(task_name, {})
            if not task_config.get("enabled", True):
                continue
            
            task_hour = task_config.get("hour", 0)
            
            if current_hour >= task_hour:
                logger.info(f"Running daily task: {task_name}")
                try:
                    await task_func()
                except Exception as e:
                    logger.error(f"Daily task {task_name} failed: {e}")


_scheduler: Optional[NewsScheduler] = None


def get_scheduler() -> NewsScheduler:
    """获取调度器单例"""
    global _scheduler
    if _scheduler is None:
        _scheduler = NewsScheduler()
    return _scheduler


async def start_scheduler():
    """启动调度器"""
    scheduler = get_scheduler()
    interval_config = scheduler.schedule.get("interval", {}).get("news", {})
    daily_config = scheduler.schedule.get("daily", {})
    
    news_enabled = interval_config.get("enabled", True)
    any_daily_enabled = any(
        cfg.get("enabled", True) for cfg in daily_config.values()
    )
    
    if not news_enabled and not any_daily_enabled:
        logger.info("📰 All schedulers are disabled in config")
        return
    
    interval_seconds = interval_config.get("seconds", 3600)
    print(f"📰 Starting scheduler (news interval: {interval_seconds}s, daily: {any_daily_enabled})", flush=True)
    logger.info(f"📰 Starting scheduler (news interval: {interval_seconds}s, daily tasks enabled: {any_daily_enabled})")
    
    if news_enabled:
        try:
            print("📰 Running initial news update...", flush=True)
            await scheduler.update_news()
            print("📰 Initial news update done", flush=True)
        except Exception as e:
            print(f"ERROR in news update: {e}", flush=True)
            logger.error(f"Initial news update failed: {e}")
    
    if any_daily_enabled:
        try:
            print("📰 Running initial daily tasks...", flush=True)
            await scheduler.run_daily_tasks()
            print("📰 Initial daily tasks done", flush=True)
        except Exception as e:
            print(f"ERROR in daily tasks: {e}", flush=True)
            logger.error(f"Initial daily tasks failed: {e}")
    
    last_daily_check = datetime.now()
    last_news_update = datetime.now()
    
    print(f"📰 Scheduler entering periodic loop (news interval: {interval_seconds}s)", flush=True)
    logger.info(f"📰 Scheduler entering periodic loop")
    
    while True:
        try:
            await asyncio.sleep(60)
            
            if news_enabled:
                now = datetime.now()
                time_since_last_update = (now - last_news_update).total_seconds()
                
                if time_since_last_update >= interval_seconds:
                    try:
                        print(f"📰 [Periodic] Running news update at {now.strftime('%H:%M:%S')}, last run: {last_news_update.strftime('%H:%M:%S')}", flush=True)
                        await scheduler.update_news()
                        last_news_update = now
                        print(f"📰 [Periodic] News update completed at {datetime.now().strftime('%H:%M:%S')}", flush=True)
                    except Exception as e:
                        logger.error(f"News update error: {e}")
            
            now = datetime.now()
            if now.hour == 0 and now.minute < 2 and (now - last_daily_check).total_seconds() > 3600:
                if any_daily_enabled:
                    try:
                        await scheduler.run_daily_tasks()
                    except Exception as e:
                        logger.error(f"Daily tasks error: {e}")
                last_daily_check = now
                
        except asyncio.CancelledError:
            logger.info("📰 Scheduler stopped")
            break
        except Exception as e:
            logger.error(f"Scheduler error: {e}")
            await asyncio.sleep(60)


def stop_scheduler():
    """停止调度器"""
    global _scheduler
    if _scheduler:
        _scheduler._running = False
        _scheduler = None
