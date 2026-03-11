"""
新闻数据缓存读取器
"""

import json
import time
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


@tool
async def get_cached_news(symbol: str, limit: int = 10, hours: int = 336) -> str:
    """
    从缓存读取新闻数据 (支持 14 天时间范围查询)
    
    Args:
        symbol: 股票代码
        limit: 返回数量
        hours: 查询时间范围 (小时)，默认 336(14 天)
    
    Returns:
        JSON 格式的缓存新闻数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    try:
        cache = get_unified_cache()
        
        stock_news = await cache.get_news_range(
            symbol=symbol,
            start_time=time.time() - hours * 3600,
            end_time=time.time(),
            limit=limit * 2
        )
        
        macro_news = await cache.get_news_range(
            symbol="MACRO",
            start_time=time.time() - hours * 3600,
            end_time=time.time(),
            limit=limit
        )
        
        industry_news = []
        stock_industries = await _get_stock_industries(symbol)
        for industry in stock_industries:
            industry_symbol = f"industry:{industry}"
            ind_news = await cache.get_news_range(
                symbol=industry_symbol,
                start_time=time.time() - hours * 3600,
                end_time=time.time(),
                limit=limit // 2
            )
            industry_news.extend(ind_news)
        
        all_news = macro_news + industry_news + stock_news
        all_news.sort(
            key=lambda x: x.get("publish_time", 0) if isinstance(x.get("publish_time"), (int, float)) else 0,
            reverse=True
        )
        
        seen_titles = set()
        unique_news = []
        for item in all_news:
            title = item.get("title", "")
            if title and title not in seen_titles:
                seen_titles.add(title)
                unique_news.append(item)
        
        if not unique_news:
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss",
                "message": f"请先调用 data_collector 或 news_crawler 获取 {symbol} 的新闻数据",
                "category": DataCategory.NEWS_SENTIMENT.value,
                "source": "cache"
            }, ensure_ascii=False, indent=2)
        
        stats = await cache.get_news_stats(symbol)
        
        return json.dumps({
            "data": unique_news[:limit],
            "stale": False,
            "timestamp": time.time(),
            "hours": hours,
            "total_in_cache": stats.get("total_news", 0),
            "macro_news_count": len(macro_news),
            "industry_news_count": len(industry_news),
            "stock_news_count": len(stock_news),
            "industries_queried": stock_industries,
            "source": "cache"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"get_cached_news 异常：{symbol}, 错误：{e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)


async def _get_stock_industries(symbol: str) -> list:
    """
    获取股票所属的行业列表
    
    从 watchlist.yaml 中读取股票与行业的映射关系
    简化处理：根据股票名称关键字匹配行业
    """
    import yaml
    import os
    
    watchlist_path = os.path.join(
        os.path.dirname(__file__), 
        "../../../data/watchlist.yaml"
    )
    
    try:
        with open(watchlist_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f) or {}
        
        stock_name_map = {
            '300750': ['新能源'],
            '002594': ['新能源'],
            '601012': ['新能源'],
            '600276': ['医药'],
            '000538': ['医药'],
            '603986': ['半导体'],
            '002371': ['半导体'],
            '601318': ['金融', '非银金融'],
            '601398': ['金融'],
            '600036': ['金融'],
            '600887': ['消费'],
            '000651': ['电器', '消费'],
            '000423': ['消费', '医药'],
            '002230': ['AI', '机器人'],
            '300024': ['机器人'],
            '300274': ['新能源'],
            '601985': ['新能源'],
        }
        
        industries = stock_name_map.get(symbol, [])
        
        return industries
        
    except Exception as e:
        logger.warning(f"获取股票行业失败 {symbol}: {e}")
        return []
