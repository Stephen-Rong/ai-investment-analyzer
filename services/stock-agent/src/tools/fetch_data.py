"""
调用 data_collector 抓取数据的工具 - 缓存未命中时使用
"""

import json
import logging
import asyncio
from typing import Optional, Dict, Any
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


@tool
def fetch_financial_data(symbol: str, data_type: str = "all") -> str:
    """
    调用 data_collector 抓取财务数据（缓存未命中时使用）
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
        data_type: 数据类型 ("income_stmt", "balance_sheet", "cash_flow", "info", "all")
    
    Returns:
        JSON 格式的财务数据
    """
    import asyncio
    from .unified_cache import get_unified_cache, DataCategory
    
    cache = get_unified_cache()
    
    results = {}
    
    async def fetch_and_cache():
        from .financial_data import (
            fetch_income_statement,
            fetch_balance_sheet,
            fetch_cash_flow,
            fetch_stock_info
        )
        
        if data_type in ("income_stmt", "all"):
            try:
                income_data = await fetch_income_statement(symbol)
                results["income_stmt"] = income_data
                await cache.set(
                    f"financial:{symbol}:income_stmt:latest",
                    income_data,
                    DataCategory.DAILY_FINANCIAL
                )
            except Exception as e:
                logger.warning(f"Failed to fetch income statement: {e}")
                results["income_stmt"] = {"error": str(e)}
        
        if data_type in ("balance_sheet", "all"):
            try:
                balance_data = await fetch_balance_sheet(symbol)
                results["balance_sheet"] = balance_data
                await cache.set(
                    f"financial:{symbol}:balance_sheet:latest",
                    balance_data,
                    DataCategory.DAILY_FINANCIAL
                )
            except Exception as e:
                logger.warning(f"Failed to fetch balance sheet: {e}")
                results["balance_sheet"] = {"error": str(e)}
        
        if data_type in ("cash_flow", "all"):
            try:
                cash_flow_data = await fetch_cash_flow(symbol)
                results["cash_flow"] = cash_flow_data
                await cache.set(
                    f"financial:{symbol}:cash_flow:latest",
                    cash_flow_data,
                    DataCategory.DAILY_FINANCIAL
                )
            except Exception as e:
                logger.warning(f"Failed to fetch cash flow: {e}")
                results["cash_flow"] = {"error": str(e)}
        
        if data_type in ("info", "all"):
            try:
                stock_info = await fetch_stock_info(symbol)
                results["info"] = stock_info
                await cache.set(
                    f"financial:{symbol}:info:latest",
                    stock_info,
                    DataCategory.DAILY_FINANCIAL
                )
            except Exception as e:
                logger.warning(f"Failed to fetch stock info: {e}")
                results["info"] = {"error": str(e)}
        
        return results
    
    result = _run_async(fetch_and_cache())
    
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def fetch_news(symbol: str, limit: int = 10) -> str:
    """
    调用 data_collector 抓取新闻数据（缓存未命中时使用）
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
        limit: 返回新闻数量，默认 10
    
    Returns:
        JSON 格式的新闻数据
    """
    import asyncio
    from .unified_cache import get_unified_cache, DataCategory
    from datetime import datetime
    
    cache = get_unified_cache()
    
    async def do_fetch():
        from .news import AkshareStockFetcher
        
        fetcher = AkshareStockFetcher()
        
        try:
            news_items = fetcher.fetch(symbol=symbol, limit=limit)
            
            normalized = []
            for item in news_items:
                normalized.append({
                    "title": item.get("title", ""),
                    "content": item.get("content", ""),
                    "publish_time": item.get("publish_time", ""),
                    "source": item.get("source", ""),
                    "url": item.get("url", "")
                })
            
            news_data = {
                "symbol": symbol,
                "news_count": len(normalized),
                "news": normalized,
                "timestamp": datetime.now().isoformat()
            }
            
            await cache.set(
                f"news:{symbol}:latest",
                news_data,
                DataCategory.NEWS_SENTIMENT
            )
            
            return news_data
        except Exception as e:
            logger.error(f"Failed to fetch news for {symbol}: {e}")
            return {
                "symbol": symbol,
                "error": str(e),
                "news_count": 0,
                "news": []
            }
    
    result = _run_async(do_fetch())
    
    return json.dumps(result, ensure_ascii=False, indent=2)
