"""
参考数据缓存读取器
"""

import json
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


@tool
async def get_cached_reference_data(key: str) -> str:
    """
    从缓存读取参考数据 (公司信息、股票搜索结果等)
    
    Args:
        key: 参考数据键 (如股票代码)
    
    Returns:
        JSON格式的缓存参考数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    try:
        cache = get_unified_cache()
        cache_key = f"ref:{key}"
        
        data = await cache.get(cache_key)
        status = await cache.get_cache_status(cache_key)
        
        if data is None:
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss",
                "message": f"请先调用相关API获取 {key} 的参考数据",
                "cache_key": cache_key,
                "category": DataCategory.REFERENCE_DATA.value,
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
        logger.error(f"get_cached_reference_data 异常: {key}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)
