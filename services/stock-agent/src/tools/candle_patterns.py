"""
K线形态识别工具 - 识别蜡烛图形态和图表形态
"""

import json
import logging
import pandas as pd
import numpy as np
import talib
from typing import Dict, Any, List, Optional
from langchain_core.tools import tool
try:
    from scipy.signal import argrelextrema
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    logger.warning("scipy not available, some pattern detection will be limited")

logger = logging.getLogger(__name__)


def detect_candlestick_patterns(df: pd.DataFrame) -> Dict[str, str]:
    """
    检测蜡烛图形态
    
    Args:
        df: 包含 OHLCV 数据的 DataFrame
    
    Returns:
        形态检测结果字典，值: "看涨"/"看跌"/"无"
    """
    if len(df) < 3:
        return {"error": "数据不足，至少需要3根K线"}
    
    # 提取 numpy 数组
    open_prices = df['open'].values.astype(float)
    high_prices = df['high'].values.astype(float)
    low_prices = df['low'].values.astype(float)
    close_prices = df['close'].values.astype(float)
    
    patterns = {}
    
    # 使用 TA-Lib 检测形态
    try:
        # 单根K线形态
        patterns['doji'] = talib.CDLDOJI(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['hammer'] = talib.CDLHAMMER(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['hanging_man'] = talib.CDLHANGINGMAN(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['shooting_star'] = talib.CDLSHOOTINGSTAR(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['inverted_hammer'] = talib.CDLINVERTEDHAMMER(open_prices, high_prices, low_prices, close_prices)[-1]
        
        # 两根K线形态
        patterns['engulfing'] = talib.CDLENGULFING(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['harami'] = talib.CDLHARAMI(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['piercing'] = talib.CDLPIERCING(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['dark_cloud_cover'] = talib.CDLDARKCLOUDCOVER(open_prices, high_prices, low_prices, close_prices)[-1]
        
        # 三根K线形态
        patterns['morning_star'] = talib.CDLMORNINGSTAR(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['evening_star'] = talib.CDLEVENINGSTAR(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['three_white_soldiers'] = talib.CDL3WHITESOLDIERS(open_prices, high_prices, low_prices, close_prices)[-1]
        patterns['three_black_crows'] = talib.CDL3BLACKCROWS(open_prices, high_prices, low_prices, close_prices)[-1]
        
    except Exception as e:
        logger.error(f"TA-Lib 形态检测失败: {str(e)}")
        patterns = {k: 0 for k in [
            'doji', 'hammer', 'hanging_man', 'shooting_star', 'inverted_hammer',
            'engulfing', 'harami', 'piercing', 'dark_cloud_cover',
            'morning_star', 'evening_star', 'three_white_soldiers', 'three_black_crows'
        ]}
    
    # 转换为可读信号
    signals = {}
    for name, value in patterns.items():
        if value > 0:
            signals[name] = "看涨"
        elif value < 0:
            signals[name] = "看跌"
        else:
            signals[name] = "无"
    
    return signals


def detect_head_shoulders(df: pd.DataFrame, window: int = 20) -> Optional[str]:
    """
    检测头肩顶/底形态
    
    Args:
        df: K线数据
        window: 寻找极值点的窗口大小
    
    Returns:
        "头肩顶"/"头肩底"/None
    """
    if len(df) < window * 3:
        return None
    
    if not SCIPY_AVAILABLE:
        logger.warning("scipy not available, using simplified head-shoulders detection")
        return None
    
    try:
        # 使用最近的数据
        recent = df.iloc[-window*3:]
        highs = recent['high'].values
        lows = recent['low'].values
        
        # 寻找局部高点
        peak_indices = argrelextrema(highs, np.greater, order=window)[0]
        # 寻找局部低点
        trough_indices = argrelextrema(lows, np.less, order=window)[0]
        
        # 检查头肩顶 (3个高点，中间最高)
        if len(peak_indices) >= 3:
            recent_peaks = peak_indices[-3:]
            if (highs[recent_peaks[1]] > highs[recent_peaks[0]] and 
                highs[recent_peaks[1]] > highs[recent_peaks[2]]):
                return "头肩顶"
        
        # 检查头肩底 (3个低点，中间最低)
        if len(trough_indices) >= 3:
            recent_troughs = trough_indices[-3:]
            if (lows[recent_troughs[1]] < lows[recent_troughs[0]] and 
                lows[recent_troughs[1]] < lows[recent_troughs[2]]):
                return "头肩底"
        
        return None
    except Exception as e:
        logger.error(f"Head-shoulders detection failed: {str(e)}")
        return None


def detect_double_patterns(df: pd.DataFrame, window: int = 20) -> Dict[str, bool]:
    """
    检测双顶/双底形态
    
    Args:
        df: K线数据
        window: 寻找极值点的窗口大小
    
    Returns:
        包含双顶/双底检测结果的字典
    """
    if len(df) < window * 2:
        return {"double_top": False, "double_bottom": False}
    
    recent = df.iloc[-window*2:]
    highs = recent['high'].values
    lows = recent['low'].values
    
    # 寻找局部高点
    peak_indices = argrelextrema(highs, np.greater, order=window)[0]
    # 寻找局部低点
    trough_indices = argrelextrema(lows, np.less, order=window)[0]
    
    result = {"double_top": False, "double_bottom": False}
    
    # 检测双顶
    if len(peak_indices) >= 2:
        recent_peaks = peak_indices[-2:]
        # 两个高点相近（相差不超过2%）
        peak1 = highs[recent_peaks[0]]
        peak2 = highs[recent_peaks[1]]
        if abs(peak1 - peak2) / max(peak1, peak2) < 0.02:
            result["double_top"] = bool(True)
    
    # 检测双底
    if len(trough_indices) >= 2:
        recent_troughs = trough_indices[-2:]
        # 两个低点相近（相差不超过2%）
        trough1 = lows[recent_troughs[0]]
        trough2 = lows[recent_troughs[1]]
        if abs(trough1 - trough2) / max(trough1, trough2) < 0.02:
            result["double_bottom"] = bool(True)
    
    return result


def detect_triangle_patterns(df: pd.DataFrame, window: int = 20) -> Dict[str, bool]:
    """
    检测三角形形态（收敛形态）
    
    Args:
        df: K线数据
        window: 分析窗口大小
    
    Returns:
        包含三角形形态检测结果的字典
    """
    if len(df) < window:
        return {"ascending_triangle": False, "descending_triangle": False, "symmetrical_triangle": False}
    
    recent = df.iloc[-window:]
    
    # 计算高点和低点的趋势线
    highs = recent['high'].values
    lows = recent['low'].values
    
    # 线性回归拟合
    x = np.arange(len(highs))
    high_slope, _ = np.polyfit(x, highs, 1)
    low_slope, _ = np.polyfit(x, lows, 1)
    
    result = {
        "ascending_triangle": False,
        "descending_triangle": False,
        "symmetrical_triangle": False
    }
    
    # 上升三角形：高点水平，低点上升
    if abs(high_slope) < 0.001 and low_slope > 0.001:
        result["ascending_triangle"] = bool(True)
    
    # 下降三角形：低点水平，高点下降
    elif abs(low_slope) < 0.001 and high_slope < -0.001:
        result["descending_triangle"] = bool(True)
    
    # 对称三角形：高点和低点收敛
    elif high_slope < -0.001 and low_slope > 0.001:
        result["symmetrical_triangle"] = bool(True)
    
    return result


def analyze_candle_body(df: pd.DataFrame) -> Dict[str, Any]:
    """
    分析K线实体特征
    
    Args:
        df: K线数据
    
    Returns:
        实体分析结果
    """
    if len(df) < 1:
        return {"error": "数据不足"}
    
    latest = df.iloc[-1]
    open_price = latest['open']
    close_price = latest['close']
    high_price = latest['high']
    low_price = latest['low']
    
    # 计算实体大小
    body_size = abs(close_price - open_price)
    total_range = high_price - low_price
    
    # 实体比例
    body_ratio = body_size / total_range if total_range > 0 else 0
    
    # 判断阳线/阴线
    is_bullish = close_price > open_price
    candle_type = "阳线" if is_bullish else "阴线"
    
    # 实体强度
    strength = "小"
    if body_ratio > 0.7:
        strength = "大"
    elif body_ratio > 0.3:
        strength = "中"
    
    # 上下影线分析
    upper_shadow = high_price - max(open_price, close_price)
    lower_shadow = min(open_price, close_price) - low_price
    
    return {
        "candle_type": candle_type,
        "body_size": round(float(body_size), 2),
        "body_ratio": round(float(body_ratio), 3),
        "strength": strength,
        "upper_shadow": round(float(upper_shadow), 2),
        "lower_shadow": round(float(lower_shadow), 2),
        "is_doji": bool(body_ratio < 0.1)  # 十字星
    }


@tool
def detect_candle_patterns(kline_data: str) -> str:
    """
    检测K线形态
    
    Args:
        kline_data: JSON 格式的 K 线数据
        - 支持直接格式: {"symbol": "...", "klines": [...]}
        - 支持包装格式 (来自 get_cached_kline_daily): {"data": {"symbol": "...", "klines": [...]}, "stale": false, ...}
    
    Returns:
        JSON 格式的形态检测结果
    """
    try:
        # 解析输入数据
        data = json.loads(kline_data)
        
        # 从 kline_cache 导入解析函数
        from .kline_cache import parse_kline_data
        
        # 处理包装格式 (来自 get_cached_kline_daily)
        if isinstance(data, dict) and 'data' in data:
            actual_data = data['data']
        else:
            actual_data = data
        
        # 解析 K 线数据
        df = parse_kline_data(actual_data)
        
        if df is None or len(df) == 0:
            return json.dumps({
                "error": "无法解析 K 线数据"
            }, ensure_ascii=False, indent=2)
        
        # 检测各种形态
        candlestick_patterns = detect_candlestick_patterns(df)
        head_shoulders = detect_head_shoulders(df)
        double_patterns = detect_double_patterns(df)
        triangle_patterns = detect_triangle_patterns(df)
        candle_body_analysis = analyze_candle_body(df)
        
        # 统计看涨/看跌信号
        bullish_signals = [k for k, v in candlestick_patterns.items() if v == "看涨"]
        bearish_signals = [k for k, v in candlestick_patterns.items() if v == "看跌"]
        
        # 准备返回结果
        result = {
            "candlestick_patterns": candlestick_patterns,
            "chart_patterns": {
                "head_shoulders": head_shoulders,
                "double_top": double_patterns["double_top"],
                "double_bottom": double_patterns["double_bottom"],
                "ascending_triangle": triangle_patterns["ascending_triangle"],
                "descending_triangle": triangle_patterns["descending_triangle"],
                "symmetrical_triangle": triangle_patterns["symmetrical_triangle"]
            },
            "candle_body_analysis": candle_body_analysis,
            "signal_summary": {
                "bullish_count": len(bullish_signals),
                "bearish_count": len(bearish_signals),
                "bullish_signals": bullish_signals,
                "bearish_signals": bearish_signals,
                "overall_bias": "看涨" if len(bullish_signals) > len(bearish_signals) else 
                               "看跌" if len(bearish_signals) > len(bullish_signals) else "中性"
            }
        }
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except json.JSONDecodeError as e:
        return json.dumps({
            "error": f"JSON 解析失败: {str(e)}"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"检测K线形态失败: {str(e)}")
        return json.dumps({
            "error": str(e),
            "message": "K线形态检测失败"
        }, ensure_ascii=False, indent=2)


# 测试函数
if __name__ == "__main__":
    # 创建测试数据
    dates = pd.date_range(start='2024-01-01', periods=100, freq='D')
    np.random.seed(42)
    
    test_df = pd.DataFrame({
        'open': np.random.uniform(90, 110, 100),
        'high': np.random.uniform(95, 115, 100),
        'low': np.random.uniform(85, 105, 100),
        'close': np.random.uniform(92, 108, 100),
        'volume': np.random.randint(1000000, 5000000, 100)
    }, index=dates)
    
    # 测试形态检测
    patterns = detect_candlestick_patterns(test_df)
    print("蜡烛图形态检测结果:")
    for name, signal in patterns.items():
        if signal != "无":
            print(f"  {name}: {signal}")
    
    # 测试图表形态
    head_shoulders = detect_head_shoulders(test_df)
    if head_shoulders:
        print(f"\n图表形态: {head_shoulders}")
    
    double_patterns = detect_double_patterns(test_df)
    print(f"\n双顶/双底: {double_patterns}")
    
    triangle_patterns = detect_triangle_patterns(test_df)
    print(f"三角形形态: {triangle_patterns}")
    
    # 测试K线实体分析
    candle_body = analyze_candle_body(test_df)
    print(f"\nK线实体分析: {candle_body}")