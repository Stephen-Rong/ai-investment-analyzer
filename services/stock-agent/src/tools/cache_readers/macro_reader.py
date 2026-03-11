"""
宏观数据缓存读取器
"""

import json
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


@tool
async def get_cached_macro_data(indicator: str = "cpi", country: str = "china") -> str:
    """
    从缓存读取宏观数据
    
    Args:
        indicator: 指标类型 (cpi, gdp, pmi, m2)
        country: 国家/地区
    
    Returns:
        JSON格式的缓存宏观数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    try:
        cache = get_unified_cache()
        cache_key = f"macro:{indicator}:{country}"
        
        data = await cache.get(cache_key)
        status = await cache.get_cache_status(cache_key)
        
        if data is None:
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss",
                "message": f"请先调用 data_collector 或 macro_data_api 获取 {indicator} 数据",
                "cache_key": cache_key,
                "category": DataCategory.MACRO_ECONOMIC.value,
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
        logger.error(f"get_cached_macro_data 异常: {indicator}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)
