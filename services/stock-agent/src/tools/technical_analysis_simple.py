"""
简化版技术分析工具 - 使用 symbol 参数而非 kline_data

这些工具封装了原有的技术分析工具，自动从缓存获取K线数据。
适用于 technical_analyst agent，简化 LLM 的调用过程。
"""

import json
import asyncio
from langchain_core.tools import tool
from typing import Optional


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


async def _get_kline_data_from_cache(symbol: str) -> Optional[str]:
    """从缓存获取K线数据"""
    try:
        from .cache_readers import get_cached_kline_daily
        result = await get_cached_kline_daily.ainvoke({
            "symbol": symbol,
            "period": "daily",
            "limit": 90
        })
        return result
    except Exception as e:
        return None


@tool
def calculate_technical_indicators_for_symbol(symbol: str) -> str:
    """
    计算技术指标（简化版 - 通过股票代码自动获取数据）
    
    Args:
        symbol: 股票代码（例如：601398, 000651）
    
    Returns:
        JSON 格式的指标结果，包含：
        - indicators: 添加指标列后的数据摘要
        - summary: 指标分析摘要
        - latest_values: 最新指标值
    """
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"[calculate_technical_indicators_for_symbol] Symbol: {symbol}")
    
    try:
        # 从缓存获取K线数据
        kline_result = _run_async(_get_kline_data_from_cache(symbol))
        
        if not kline_result:
            return json.dumps({
                "error": f"无法获取股票 {symbol} 的K线数据，请先调用 data_collector 收集数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 检查数据是否为空
        data = json.loads(kline_result)
        if data.get("error") or not data.get("data"):
            return json.dumps({
                "error": f"缓存中没有股票 {symbol} 的K线数据",
                "symbol": symbol,
                "cache_info": data.get("message", "数据缺失")
            }, ensure_ascii=False, indent=2)
        
        # 调用原有工具进行计算
        from .technical_indicators import calculate_technical_indicators
        result = calculate_technical_indicators.invoke({"kline_data": kline_result})
        
        return result
        
    except Exception as e:
        logger.error(f"计算技术指标失败: {e}")
        return json.dumps({
            "error": str(e),
            "symbol": symbol,
            "message": "技术指标计算失败"
        }, ensure_ascii=False, indent=2)


@tool
def detect_candle_patterns_for_symbol(symbol: str) -> str:
    """
    检测K线形态（简化版 - 通过股票代码自动获取数据）
    
    Args:
        symbol: 股票代码（例如：601398, 000651）
    
    Returns:
        JSON 格式的形态识别结果
    """
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"[detect_candle_patterns_for_symbol] Symbol: {symbol}")
    
    try:
        # 从缓存获取K线数据
        kline_result = _run_async(_get_kline_data_from_cache(symbol))
        
        if not kline_result:
            return json.dumps({
                "error": f"无法获取股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 检查数据
        data = json.loads(kline_result)
        if data.get("error") or not data.get("data"):
            return json.dumps({
                "error": f"缓存中没有股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 调用原有工具
        from .candle_patterns import detect_candle_patterns
        result = detect_candle_patterns.invoke({"kline_data": kline_result})
        
        return result
        
    except Exception as e:
        logger.error(f"检测K线形态失败: {e}")
        return json.dumps({
            "error": str(e),
            "symbol": symbol,
            "message": "K线形态检测失败"
        }, ensure_ascii=False, indent=2)


@tool
def analyze_volume_price_for_symbol(symbol: str) -> str:
    """
    分析量价关系（简化版 - 通过股票代码自动获取数据）
    
    Args:
        symbol: 股票代码（例如：601398, 000651）
    
    Returns:
        JSON 格式的量价分析结果
    """
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"[analyze_volume_price_for_symbol] Symbol: {symbol}")
    
    try:
        # 从缓存获取K线数据
        kline_result = _run_async(_get_kline_data_from_cache(symbol))
        
        if not kline_result:
            return json.dumps({
                "error": f"无法获取股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 检查数据
        data = json.loads(kline_result)
        if data.get("error") or not data.get("data"):
            return json.dumps({
                "error": f"缓存中没有股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 调用原有工具
        from .volume_price import analyze_volume_price
        result = analyze_volume_price.invoke({"kline_data": kline_result})
        
        return result
        
    except Exception as e:
        logger.error(f"分析量价关系失败: {e}")
        return json.dumps({
            "error": str(e),
            "symbol": symbol,
            "message": "量价关系分析失败"
        }, ensure_ascii=False, indent=2)


@tool
def analyze_chip_distribution_for_symbol(symbol: str) -> str:
    """
    分析筹码分布（简化版 - 通过股票代码自动获取数据）
    
    Args:
        symbol: 股票代码（例如：601398, 000651）
    
    Returns:
        JSON 格式的筹码分布分析结果
    """
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"[analyze_chip_distribution_for_symbol] Symbol: {symbol}")
    
    try:
        # 从缓存获取K线数据
        kline_result = _run_async(_get_kline_data_from_cache(symbol))
        
        if not kline_result:
            return json.dumps({
                "error": f"无法获取股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 检查数据
        data = json.loads(kline_result)
        if data.get("error") or not data.get("data"):
            return json.dumps({
                "error": f"缓存中没有股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 调用原有工具
        from .chip_distribution import analyze_chip_distribution
        result = analyze_chip_distribution.invoke({"kline_data": kline_result})
        
        return result
        
    except Exception as e:
        logger.error(f"分析筹码分布失败: {e}")
        return json.dumps({
            "error": str(e),
            "symbol": symbol,
            "message": "筹码分布分析失败"
        }, ensure_ascii=False, indent=2)


@tool
def calculate_support_resistance_for_symbol(symbol: str) -> str:
    """
    计算支撑阻力位（简化版 - 通过股票代码自动获取数据）
    
    Args:
        symbol: 股票代码（例如：601398, 000651）
    
    Returns:
        JSON 格式的支撑阻力位分析结果
    """
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"[calculate_support_resistance_for_symbol] Symbol: {symbol}")
    
    try:
        # 从缓存获取K线数据
        kline_result = _run_async(_get_kline_data_from_cache(symbol))
        
        if not kline_result:
            return json.dumps({
                "error": f"无法获取股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 检查数据
        data = json.loads(kline_result)
        if data.get("error") or not data.get("data"):
            return json.dumps({
                "error": f"缓存中没有股票 {symbol} 的K线数据",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        # 调用原有工具
        from .support_resistance import calculate_support_resistance
        result = calculate_support_resistance.invoke({"kline_data": kline_result})
        
        return result
        
    except Exception as e:
        logger.error(f"计算支撑阻力位失败: {e}")
        return json.dumps({
            "error": str(e),
            "symbol": symbol,
            "message": "支撑阻力位计算失败"
        }, ensure_ascii=False, indent=2)
