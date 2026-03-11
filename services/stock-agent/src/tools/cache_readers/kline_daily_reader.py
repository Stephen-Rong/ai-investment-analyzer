"""
日K线缓存读取器

支持3种缓存key:
- daily: 1天数据
- daily:90: 90天数据  
- daily:756: 756天数据
"""

import json
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


def _get_cache_key(symbol_norm: str, period: str, limit: int) -> str:
    """根据period和limit返回正确的cache key"""
    if period != "daily":
        return f"kline:{symbol_norm}:{period}:{limit}"
    
    # 日K线根据limit选择不同的key
    if limit == 1:
        return f"kline:{symbol_norm}:daily"
    elif limit <= 90:
        return f"kline:{symbol_norm}:daily:90"
    else:  # limit > 90
        return f"kline:{symbol_norm}:daily:756"


def _get_fallback_keys(symbol_norm: str, period: str, limit: int) -> list:
    """返回fallback key列表（按优先级排序）"""
    if period != "daily":
        return []
    
    if limit == 1:
        return [f"kline:{symbol_norm}:daily:90", f"kline:{symbol_norm}:daily:756"]
    elif limit <= 90:
        return [f"kline:{symbol_norm}:daily:756"]
    else:
        return [f"kline:{symbol_norm}:daily:90"]


@tool
async def get_cached_kline_daily(symbol: str, period: str = "daily", limit: int = 90) -> str:
    """
    从缓存读取日K线/周K线数据
    
    返回格式:
        {
            "data": {...},
            "stale": false,
            "timestamp": 1234567890,
            "ttl_remaining": 86400,
            "source": "cache"
        }
    
    日K线缓存key规则:
        - limit=1: 读取 daily (1天)
        - limit<=90: 读取 daily:90 (90天)
        - limit>90: 读取 daily:756 (756天)
    
    Args:
        symbol: 股票代码
        period: K线周期 ("daily" 或 "weekly")
        limit: 返回数量 (默认90天)
    
    Returns:
        JSON格式的缓存K线数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    symbol_norm = symbol.replace('.SH', '').replace('.SZ', '').replace('.HK', '')
    
    cache_key = _get_cache_key(symbol_norm, period, limit)
    fallback_keys = _get_fallback_keys(symbol_norm, period, limit)
    
    try:
        cache = get_unified_cache()
        
        data = await cache.get(cache_key)
        status = await cache.get_cache_status(cache_key)
        
        if data is None and fallback_keys:
            for fallback_key in fallback_keys:
                data = await cache.get(fallback_key)
                status = await cache.get_cache_status(fallback_key)
                if data is not None:
                    logger.info(f"Fallback from {cache_key} to {fallback_key} for {symbol}")
                    cache_key = fallback_key
                    break
        
        if data is None:
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss",
                "message": f"请先调用 data_collector 或 kline_api 获取 {symbol} 的K线数据",
                "cache_key": cache_key,
                "category": DataCategory.DAILY_KLINE.value,
                "source": "cache"
            }, ensure_ascii=False, indent=2)
        
        return json.dumps({
            "data": data,
            "stale": status.get("expired", False) if status else False,
            "timestamp": status.get("timestamp") if status else None,
            "ttl_remaining": status.get("ttl_remaining") if status else None,
            "source": "cache"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"get_cached_kline_daily 异常: {symbol}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)
