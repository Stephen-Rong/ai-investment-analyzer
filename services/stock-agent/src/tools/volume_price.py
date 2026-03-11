"""
量价分析工具 - 分析成交量与价格的关系
"""

import json
import logging
import pandas as pd
import numpy as np
import talib
from typing import Dict, Any, List, Optional, Tuple
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def analyze_volume_ratio(df: pd.DataFrame) -> Dict[str, Any]:
    """
    分析成交量比率
    
    Args:
        df: 包含 OHLCV 数据的 DataFrame
    
    Returns:
        成交量比率分析结果
    """
    if len(df) < 20:
        return {"error": "数据不足，至少需要20根K线"}
    
    latest = df.iloc[-1]
    volume = latest['volume']
    
    # 计算各种平均成交量
    avg_volume_5 = df['volume'].rolling(5).mean().iloc[-1]
    avg_volume_10 = df['volume'].rolling(10).mean().iloc[-1]
    avg_volume_20 = df['volume'].rolling(20).mean().iloc[-1]
    
    # 计算成交量比率
    ratio_5 = volume / avg_volume_5 if avg_volume_5 > 0 else 1
    ratio_10 = volume / avg_volume_10 if avg_volume_10 > 0 else 1
    ratio_20 = volume / avg_volume_20 if avg_volume_20 > 0 else 1
    
    # 判断成交量状态
    volume_status = "正常"
    if ratio_20 > 2:
        volume_status = "巨量"
    elif ratio_20 > 1.5:
        volume_status = "放量"
    elif ratio_20 < 0.5:
        volume_status = "缩量"
    
    return {
        "current_volume": int(volume),
        "avg_volume_5": int(avg_volume_5),
        "avg_volume_10": int(avg_volume_10),
        "avg_volume_20": int(avg_volume_20),
        "volume_ratio_5": round(float(ratio_5), 2),
        "volume_ratio_10": round(float(ratio_10), 2),
        "volume_ratio_20": round(float(ratio_20), 2),
        "volume_status": volume_status
    }


def detect_volume_price_divergence(df: pd.DataFrame, window: int = 10) -> Dict[str, Any]:
    """
    检测量价背离
    
    Args:
        df: K线数据
        window: 分析窗口大小
    
    Returns:
        量价背离分析结果
    """
    if len(df) < window:
        return {"error": f"数据不足，至少需要{window}根K线"}
    
    recent = df.iloc[-window:]
    
    # 价格变化
    price_change = recent['close'].pct_change().dropna()
    price_trend = "上涨" if price_change.mean() > 0 else "下跌"
    
    # 成交量变化
    volume_change = recent['volume'].pct_change().dropna()
    volume_trend = "增加" if volume_change.mean() > 0 else "减少"
    
    # 检测顶背离（价格新高，成交量未新高）
    price_highs = recent['close'].values
    volume_highs = recent['volume'].values
    
    latest_price = price_highs[-1]
    latest_volume = volume_highs[-1]
    
    max_price = price_highs.max()
    max_volume = volume_highs.max()
    
    top_divergence = False
    bottom_divergence = False
    
    # 顶背离：价格创新高，成交量未创新高
    if latest_price == max_price and latest_volume < max_volume:
        top_divergence = True
    
    # 底背离：价格创新低，成交量未创新低
    min_price = price_highs.min()
    min_volume = volume_highs.min()
    
    if latest_price == min_price and latest_volume > min_volume:
        bottom_divergence = True
    
    # 量价配合度
    correlation = recent['close'].corr(recent['volume'])
    price_volume_fit = "配合" if correlation > 0.3 else "背离" if correlation < -0.3 else "中性"
    
    return {
        "price_trend": price_trend,
        "volume_trend": volume_trend,
        "top_divergence": top_divergence,
        "bottom_divergence": bottom_divergence,
        "correlation": round(float(correlation), 3),
        "price_volume_fit": price_volume_fit,
        "analysis_window": window
    }


def analyze_order_ratio(df: pd.DataFrame) -> Dict[str, Any]:
    """
    分析委托比例（简化版，基于成交量估算）
    
    Args:
        df: K线数据
    
    Returns:
        委托比例分析结果
    """
    if len(df) < 5:
        return {"error": "数据不足"}
    
    # 使用最近5根K线分析
    recent = df.iloc[-5:]
    
    # 计算上涨和下跌时的平均成交量
    up_days = recent[recent['close'] > recent['open']]
    down_days = recent[recent['close'] < recent['open']]
    
    avg_volume_up = up_days['volume'].mean() if len(up_days) > 0 else 0
    avg_volume_down = down_days['volume'].mean() if len(down_days) > 0 else 0
    
    # 计算买卖力量对比
    buy_power = avg_volume_up
    sell_power = avg_volume_down
    
    total_power = buy_power + sell_power
    buy_ratio = buy_power / total_power if total_power > 0 else 0.5
    
    # 判断主力意图
    main_force_intent = "中性"
    if buy_ratio > 0.7:
        main_force_intent = "吸筹"
    elif buy_ratio < 0.3:
        main_force_intent = "派发"
    
    return {
        "buy_power": int(buy_power),
        "sell_power": int(sell_power),
        "buy_ratio": round(float(buy_ratio), 3),
        "main_force_intent": main_force_intent,
        "up_days_count": len(up_days),
        "down_days_count": len(down_days)
    }


def analyze_main_force_flow(df: pd.DataFrame) -> Dict[str, Any]:
    """
    分析主力资金流向（基于OBV和价格变化估算）
    
    Args:
        df: K线数据
    
    Returns:
        主力资金流向分析结果
    """
    if len(df) < 20:
        return {"error": "数据不足，至少需要20根K线"}
    
    # 计算OBV
    obv = talib.OBV(df['close'].values.astype(float), df['volume'].values.astype(float))
    df['OBV'] = obv
    
    # 分析OBV趋势
    obv_trend = "上升" if obv[-1] > obv[-5] else "下降" if obv[-1] < obv[-5] else "持平"
    
    # 计算价格与OBV的相关性
    correlation = df['close'].corr(df['OBV'])
    
    # 判断资金流向
    fund_flow = "流入" if obv_trend == "上升" and correlation > 0 else "流出" if obv_trend == "下降" and correlation > 0 else "不明"
    
    # 计算资金流向强度
    obv_change_pct = (obv[-1] - obv[-20]) / abs(obv[-20]) * 100 if obv[-20] != 0 else 0
    price_change_pct = (df['close'].iloc[-1] - df['close'].iloc[-20]) / df['close'].iloc[-20] * 100
    
    flow_strength = "弱"
    if abs(obv_change_pct) > 10:
        flow_strength = "强"
    elif abs(obv_change_pct) > 5:
        flow_strength = "中"
    
    return {
        "obv_current": int(obv[-1]),
        "obv_trend": obv_trend,
        "obv_change_5": int(obv[-1] - obv[-5]),
        "obv_change_20": int(obv[-1] - obv[-20]),
        "obv_change_pct": round(float(obv_change_pct), 2),
        "price_change_pct": round(float(price_change_pct), 2),
        "correlation": round(float(correlation), 3),
        "fund_flow": fund_flow,
        "flow_strength": flow_strength
    }


def analyze_volume_profile(df: pd.DataFrame, bins: int = 10) -> Dict[str, Any]:
    """
    分析成交量分布（按价格区间）
    
    Args:
        df: K线数据
        bins: 价格区间数量
    
    Returns:
        成交量分布分析结果
    """
    if len(df) < 20:
        return {"error": "数据不足"}
    
    current_price = df['close'].iloc[-1]
    
    # 按价格区间分组
    df['price_bin'] = pd.cut(df['close'], bins=bins)
    volume_dist = df.groupby('price_bin')['volume'].sum()
    total_volume = volume_dist.sum()
    
    if total_volume == 0:
        return {"error": "成交量为0"}
    
    # 计算每个区间的成交量占比
    volume_pct = volume_dist / total_volume
    
    # 找到成交量最大的价格区间
    max_volume_bin = volume_pct.idxmax()
    max_volume_pct = volume_pct.max()
    
    # 计算当前价格所在区间的成交量占比
    current_bin = None
    for bin_range in volume_pct.index:
        if hasattr(bin_range, 'left') and hasattr(bin_range, 'right'):
            if bin_range.left < current_price <= bin_range.right:
                current_bin = bin_range
                break
    
    current_volume_pct = volume_pct[current_bin] if current_bin in volume_pct.index else 0
    
    # 判断成交量集中度
    concentration = "分散"
    if max_volume_pct > 0.3:
        concentration = "集中"
    elif max_volume_pct > 0.2:
        concentration = "较集中"
    
    return {
        "total_volume": int(total_volume),
        "price_bins": bins,
        "max_volume_bin": str(max_volume_bin),
        "max_volume_pct": round(float(max_volume_pct), 3),
        "current_price_bin": str(current_bin) if current_bin else "未知",
        "current_volume_pct": round(float(current_volume_pct), 3),
        "concentration": concentration
    }


@tool
def analyze_volume_price(kline_data: str) -> str:
    """
    分析量价关系
    
    Args:
        kline_data: JSON 格式的 K 线数据
        - 支持直接格式: {"symbol": "...", "klines": [...]}
        - 支持包装格式 (来自 get_cached_kline_daily): {"data": {"symbol": "...", "klines": [...]}, "stale": false, ...}
    
    Returns:
        JSON 格式的量价分析结果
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
        
        # 执行各种量价分析
        volume_ratio = analyze_volume_ratio(df)
        divergence = detect_volume_price_divergence(df)
        order_ratio = analyze_order_ratio(df)
        main_force = analyze_main_force_flow(df)
        volume_profile = analyze_volume_profile(df)
        
        # 综合判断
        overall_judgment = "中性"
        
        # 看涨信号：放量上涨、底背离、主力流入
        bullish_signals = 0
        if volume_ratio.get('volume_status') in ['放量', '巨量'] and divergence.get('price_trend') == '上涨':
            bullish_signals += 1
        if divergence.get('bottom_divergence'):
            bullish_signals += 1
        if main_force.get('fund_flow') == '流入':
            bullish_signals += 1
        
        # 看跌信号：放量下跌、顶背离、主力流出
        bearish_signals = 0
        if volume_ratio.get('volume_status') in ['放量', '巨量'] and divergence.get('price_trend') == '下跌':
            bearish_signals += 1
        if divergence.get('top_divergence'):
            bearish_signals += 1
        if main_force.get('fund_flow') == '流出':
            bearish_signals += 1
        
        if bullish_signals > bearish_signals:
            overall_judgment = "看涨"
        elif bearish_signals > bullish_signals:
            overall_judgment = "看跌"
        
        # 准备返回结果
        result = {
            "volume_analysis": volume_ratio,
            "divergence_analysis": divergence,
            "order_analysis": order_ratio,
            "main_force_analysis": main_force,
            "volume_profile_analysis": volume_profile,
            "overall_judgment": {
                "bias": overall_judgment,
                "bullish_signals": bullish_signals,
                "bearish_signals": bearish_signals,
                "confidence": min(abs(bullish_signals - bearish_signals) * 25, 100)
            }
        }
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except json.JSONDecodeError as e:
        return json.dumps({
            "error": f"JSON 解析失败: {str(e)}"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"量价分析失败: {str(e)}")
        return json.dumps({
            "error": str(e),
            "message": "量价分析失败"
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
    
    # 测试各种分析
    print("成交量比率分析:")
    print(analyze_volume_ratio(test_df))
    
    print("\n量价背离分析:")
    print(detect_volume_price_divergence(test_df))
    
    print("\n委托比例分析:")
    print(analyze_order_ratio(test_df))
    
    print("\n主力资金流向分析:")
    print(analyze_main_force_flow(test_df))
    
    print("\n成交量分布分析:")
    print(analyze_volume_profile(test_df))