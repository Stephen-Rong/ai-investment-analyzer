"""
实时行情缓存读取器
"""

import json
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


@tool
async def get_cached_market_data(symbol: str) -> str:
    """
    从缓存读取实时行情数据
    
    返回格式:
        {
            "data": {...},           # 缓存数据
            "stale": false,          # 是否为过期数据
            "timestamp": 1234567890,
            "ttl_remaining": 300,
            "source": "cache"
        }
    
    Args:
        symbol: 股票代码 (例如: 600519, 000001)
    
    Returns:
        JSON格式的缓存数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    try:
        cache = get_unified_cache()
        cache_key = f"realtime:{symbol}"
        
        data = await cache.get(cache_key)
        status = await cache.get_cache_status(cache_key)
        
        if data is None:
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss - no data available",
                "message": f"请先调用 data_collector 或 market_data_api 获取 {symbol} 的行情数据",
                "cache_key": cache_key,
                "category": DataCategory.REALTIME_PRICE.value,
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
        logger.error(f"get_cached_market_data 异常: {symbol}, 错误: {e}")
        return json.dumps({
            "error": True,
            "message": str(e),
            "symbol": symbol
        }, ensure_ascii=False, indent=2)
