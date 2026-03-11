"""
K线数据合并工具

用于增量合并更新756天K线数据
"""

import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)


def normalize_symbol(symbol: str) -> str:
    """标准化股票代码"""
    return symbol.replace('.SH', '').replace('.SZ', '').replace('.HK', '').replace('.BJ', '')


def get_ttl_for_limit(limit: int) -> int:
    """根据limit返回对应的TTL"""
    if limit == 1:
        return 3 * 86400      # 3天
    elif limit == 90:
        return 100 * 86400    # 100天
    elif limit >= 756:
        return 770 * 86400    # 770天
    else:
        return 24 * 86400     # 默认24小时


def get_cache_key(symbol: str, limit: int) -> str:
    """根据limit返回对应的cache key"""
    symbol_norm = normalize_symbol(symbol)
    if limit == 1:
        return f"kline:{symbol_norm}:daily"
    elif limit == 90:
        return f"kline:{symbol_norm}:daily:90"
    elif limit >= 756:
        return f"kline:{symbol_norm}:daily:756"
    else:
        return f"kline:{symbol_norm}:daily:{limit}"


def merge_kline_data(data_90: Dict, data_756: Optional[Dict]) -> Dict:
    """
    增量合并K线数据
    
    Args:
        data_90: 90天数据 {"data": [...], ...}
        data_756: 现有756天数据 {"data": [...], ...} 或 None
    
    Returns:
        合并后的756天数据
    """
    klines_90 = data_90.get("data", []) or data_90.get("klines", [])
    
    if not klines_90:
        logger.warning("90天数据为空，无法合并")
        return data_756 or {"data": []}
    
    # 获取90天数据的日期集合
    existing_dates = {d.get("date") for d in klines_90 if d.get("date")}
    
    # 获取756天中的历史数据（不在90天中的）
    if data_756:
        klines_756 = data_756.get("data", []) or data_756.get("klines", [])
        historical = [d for d in klines_756 
                    if d.get("date") and d.get("date") not in existing_dates]
    else:
        historical = []
    
    # 合并
    merged = klines_90 + historical
    
    # 按日期排序，取最近756天
    merged_sorted = sorted(merged, key=lambda x: x.get("date", ""))[-756:]
    
    return {"data": merged_sorted}


def convert_to_daily_format(kline_result: Dict) -> Dict:
    """
    将 kline_api 返回的格式转换为统一格式
    
    kline_api 返回: {"symbol": "xxx", "period": "daily", "count": 90, "klines": [...], ...}
    统一格式: {"data": [...], ...}
    """
    if "klines" in kline_result:
        return {"data": kline_result["klines"]}
    elif "data" in kline_result:
        return kline_result
    else:
        return {"data": []}


async def update_daily_756_merge(cache, symbol: str) -> bool:
    """
    增量更新756天K线数据
    
    Args:
        cache: unified cache 实例
        symbol: 股票代码
    
    Returns:
        是否成功
    """
    symbol_norm = normalize_symbol(symbol)
    
    # 读取 daily:90 数据
    key_90 = f"kline:{symbol_norm}:daily:90"
    data_90_raw = await cache.get(key_90)
    
    if data_90_raw is None:
        logger.warning(f"daily:90 数据不存在，跳过合并: {symbol}")
        return False
    
    # 解析数据
    try:
        data_90 = json.loads(data_90_raw) if isinstance(data_90_raw, str) else data_90_raw
        data_90 = convert_to_daily_format(data_90)
    except Exception as e:
        logger.error(f"解析 daily:90 数据失败: {e}")
        return False
    
    # 读取现有的 daily:756 数据
    key_756 = f"kline:{symbol_norm}:daily:756"
    data_756_raw = await cache.get(key_756)
    
    if data_756_raw:
        try:
            data_756 = json.loads(data_756_raw) if isinstance(data_756_raw, str) else data_756_raw
            data_756 = convert_to_daily_format(data_756)
        except Exception as e:
            logger.error(f"解析 daily:756 数据失败: {e}")
            data_756 = None
    else:
        data_756 = None
    
    # 合并数据
    merged = merge_kline_data(data_90, data_756)
    
    if not merged.get("data"):
        logger.warning(f"合并后数据为空: {symbol}")
        return False
    
    # 保存到 daily:756
    ttl = 770 * 86400  # 770天
    from .unified_cache import DataCategory
    
    try:
        await cache.set(
            key_756,
            merged,
            custom_ttl=ttl,
            category=DataCategory.DAILY_KLINE,
            source="merge"
        )
        logger.info(f"增量更新 daily:756 成功: {symbol}, {len(merged['data'])} 条")
        return True
    except Exception as e:
        logger.error(f"保存 daily:756 失败: {e}")
        return False


async def update_daily_1day(cache, symbol: str, limit: int = 1) -> bool:
    """
    更新1天K线数据
    
    Args:
        cache: unified cache 实例
        symbol: 股票代码
        limit: 数据条数
    
    Returns:
        是否成功
    """
    from .stock_data import kline_api
    
    symbol_norm = normalize_symbol(symbol)
    key = f"kline:{symbol_norm}:daily"
    
    try:
        # 调用 kline_api 获取数据
        result = await kline_api.ainvoke({"symbol": symbol, "period": "daily", "limit": limit})
        data = json.loads(result)
        
        if data.get("error"):
            logger.warning(f"获取 daily 数据失败: {symbol}, {data.get('message')}")
            return False
        
        # 转换为统一格式
        if "klines" in data:
            kline_data = {"data": data["klines"]}
        else:
            kline_data = data
        
        # 保存
        ttl = 3 * 86400  # 3天
        from .unified_cache import DataCategory
        
        await cache.set(key, kline_data, custom_ttl=ttl, category=DataCategory.DAILY_KLINE)
        logger.info(f"更新 daily 成功: {symbol}, {len(kline_data.get('data', []))} 条")
        return True
        
    except Exception as e:
        logger.error(f"更新 daily 失败: {e}")
        return False


async def update_daily_90(cache, symbol: str, limit: int = 90) -> bool:
    """
    更新90天K线数据
    
    Args:
        cache: unified cache 实例
        symbol: 股票代码
        limit: 数据条数
    
    Returns:
        是否成功
    """
    from .stock_data import kline_api
    
    symbol_norm = normalize_symbol(symbol)
    key = f"kline:{symbol_norm}:daily:90"
    
    try:
        # 调用 kline_api 获取数据
        result = await kline_api.ainvoke({"symbol": symbol, "period": "daily", "limit": limit})
        data = json.loads(result)
        
        if data.get("error"):
            logger.warning(f"获取 daily:90 数据失败: {symbol}, {data.get('message')}")
            return False
        
        # 转换为统一格式
        if "klines" in data:
            kline_data = {"data": data["klines"]}
        else:
            kline_data = data
        
        # 保存
        ttl = 100 * 86400  # 100天
        from .unified_cache import DataCategory
        
        await cache.set(key, kline_data, custom_ttl=ttl, category=DataCategory.DAILY_KLINE)
        logger.info(f"更新 daily:90 成功: {symbol}, {len(kline_data.get('data', []))} 条")
        return True
        
    except Exception as e:
        logger.error(f"更新 daily:90 失败: {e}")
        return False


if __name__ == "__main__":
    # 测试
    logging.basicConfig(level=logging.INFO)
    
    # 测试合并逻辑
    data_90 = {
        "data": [
            {"date": "2026-03-01", "open": 10.0, "close": 10.5},
            {"date": "2026-03-02", "open": 10.5, "close": 11.0},
            {"date": "2026-03-03", "open": 11.0, "close": 10.8},
        ]
    }
    
    data_756 = {
        "data": [
            {"date": "2024-01-01", "open": 8.0, "close": 8.5},
            {"date": "2024-06-01", "open": 9.0, "close": 9.5},
            {"date": "2025-01-01", "open": 9.5, "close": 10.0},
            {"date": "2026-02-28", "open": 10.2, "close": 10.0},
        ]
    }
    
    result = merge_kline_data(data_90, data_756)
    print(f"合并后数据条数: {len(result['data'])}")
    print(f"日期范围: {result['data'][0]['date']} - {result['data'][-1]['date']}")
