"""
K线数据缓存读取工具 - 供技术分析 Agent 使用
从缓存读取 realtime 行情和 K 线数据
"""

import json
import time
import logging
import asyncio
import pandas as pd
from typing import Optional, Dict, Any, List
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


def get_financial_cache():
    """获取财务缓存实例"""
    from .finance_cache import get_financial_cache as get_cache
    return get_cache()


@tool
def get_market_data(symbol: str) -> str:
    """
    从缓存读取市场数据（一次获取全部）
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        JSON 格式的市场数据，包含：
        - realtime: 实时行情
        - daily_kline: 日K线数据 (90+天)
        - weekly_kline: 周K线数据 (52周)
        若缓存未命中返回 {"error": "缓存未命中"}
    """
    cache = get_financial_cache()
    
    async def fetch_all_data():
        # 1. 读取实时行情
        realtime_key = f"realtime:{symbol}"
        realtime_data = await cache.get(realtime_key)
        
        # 2. 读取日K线 (默认90天)
        daily_key = f"kline:{symbol}:daily:90"
        daily_data = await cache.get(daily_key)
        
        # 3. 读取周K线 (默认52周)
        weekly_key = f"kline:{symbol}:weekly:52"
        weekly_data = await cache.get(weekly_key)
        
        return realtime_data, daily_data, weekly_data
    
    try:
        import asyncio
        realtime_data, daily_data, weekly_data = _run_async(fetch_all_data())
        
        # 检查是否有数据
        if not any([realtime_data, daily_data, weekly_data]):
            return json.dumps({
                "error": "缓存未命中",
                "symbol": symbol,
                "message": "请先调用 data_collector 获取数据",
                "cache_keys": [
                    f"realtime:{symbol}",
                    f"kline:{symbol}:daily:90",
                    f"kline:{symbol}:weekly:52"
                ]
            }, ensure_ascii=False, indent=2)
        
        # 格式化返回数据
        result = {
            "symbol": symbol,
            "timestamp": time.time(),
            "realtime": realtime_data or {},
            "daily_kline": daily_data or {},
            "weekly_kline": weekly_data or {},
            "data_summary": {
                "has_realtime": bool(realtime_data),
                "has_daily_kline": bool(daily_data),
                "has_weekly_kline": bool(weekly_data)
            }
        }
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"读取市场数据失败: {str(e)}")
        return json.dumps({
            "error": str(e),
            "symbol": symbol,
            "message": "读取缓存失败"
        }, ensure_ascii=False, indent=2)


def parse_kline_data(kline_dict: Dict[str, Any]) -> Optional[pd.DataFrame]:
    """
    将缓存的 K 线数据转换为 pandas DataFrame
    
    Args:
        kline_dict: 缓存中的 K 线数据字典
    
    Returns:
        DataFrame with columns: ['date', 'open', 'high', 'low', 'close', 'volume']
    """
    if not kline_dict or not isinstance(kline_dict, dict):
        return None
    
    try:
        # 尝试不同的数据格式
        if 'data' in kline_dict:
            data = kline_dict['data']
        elif 'kline' in kline_dict:
            data = kline_dict['kline']
        else:
            data = kline_dict
        
        # 处理嵌套的 klines 数组
        if isinstance(data, dict) and 'klines' in data:
            data = data['klines']
        
        if isinstance(data, list):
            df = pd.DataFrame(data)
        elif isinstance(data, dict):
            df = pd.DataFrame([data])
        else:
            return None
        
        # 标准化列名
        column_mapping = {
            '日期': 'date', 'Date': 'date', 'date': 'date',
            '开盘': 'open', 'Open': 'open', 'open': 'open',
            '最高': 'high', 'High': 'high', 'high': 'high',
            '最低': 'low', 'Low': 'low', 'low': 'low',
            '收盘': 'close', 'Close': 'close', 'close': 'close',
            '成交量': 'volume', 'Volume': 'volume', 'volume': 'volume',
            '成交额': 'amount', 'Amount': 'amount', 'amount': 'amount'
        }
        
        df = df.rename(columns={k: v for k, v in column_mapping.items() if k in df.columns})
        
        # 确保必要的列存在
        required_cols = ['date', 'open', 'high', 'low', 'close', 'volume']
        missing_cols = [col for col in required_cols if col not in df.columns]
        
        if missing_cols:
            logger.warning(f"K线数据缺少列: {missing_cols}")
            return None
        
        # 转换数据类型
        numeric_cols = ['open', 'high', 'low', 'close', 'volume']
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors='coerce')
        
        # 转换日期
        df['date'] = pd.to_datetime(df['date'], errors='coerce')
        
        # 设置日期索引
        df.set_index('date', inplace=True)
        df.sort_index(inplace=True)
        
        return df
        
    except Exception as e:
        logger.error(f"解析K线数据失败: {str(e)}")
        return None


# 测试函数
if __name__ == "__main__":
    # 测试数据解析
    test_data = {
        "data": [
            {"date": "2024-01-01", "open": 100.0, "high": 105.0, "low": 98.0, "close": 102.0, "volume": 1000000},
            {"date": "2024-01-02", "open": 102.0, "high": 108.0, "low": 101.0, "close": 106.0, "volume": 1200000}
        ]
    }
    
    df = parse_kline_data(test_data)
    if df is not None:
        print(f"解析成功，数据形状: {df.shape}")
        print(df.head())
    else:
        print("解析失败")