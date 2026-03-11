"""
分钟K线缓存读取器
"""

import json
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


@tool
async def get_cached_kline_intraday(symbol: str, period: str = "60", limit: int = 240) -> str:
    """
    从缓存读取分钟K线数据
    
    Args:
        symbol: 股票代码
        period: K线周期 ("1", "5", "15", "30", "60")
        limit: 返回数量
    
    Returns:
        JSON格式的缓存K线数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    try:
        cache = get_unified_cache()
        cache_key = f"kline_intraday:{symbol}:{period}:{limit}"
        
        data = await cache.get(cache_key)
        status = await cache.get_cache_status(cache_key)
        
        if data is None:
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss",
                "message": f"请先调用 kline_api 获取 {symbol} 的分钟K线数据",
                "cache_key": cache_key,
                "category": DataCategory.INTRADAY_KLINE.value,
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
        logger.error(f"get_cached_kline_intraday 异常: {symbol}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)
