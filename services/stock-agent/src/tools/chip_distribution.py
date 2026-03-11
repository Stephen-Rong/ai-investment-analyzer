"""
筹码分布分析工具 - 估算筹码分布情况
"""

import json
import logging
import pandas as pd
import numpy as np
from typing import Dict, Any, List, Optional, Tuple
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def estimate_profit_ratio(df: pd.DataFrame, current_price: float = None) -> Dict[str, Any]:
    """
    估算获利比例
    
    Args:
        df: K线数据
        current_price: 当前价格，如为None则使用最新收盘价
    
    Returns:
        获利比例分析结果
    """
    if len(df) < 20:
        return {"error": "数据不足，至少需要20根K线"}
    
    if current_price is None:
        current_price = df['close'].iloc[-1]
    
    # 计算每个价格区间的成交量权重
    # 使用最近60个交易日的数据
    recent = df.iloc[-60:] if len(df) >= 60 else df
    
    # 按价格分组计算成交量
    price_bins = 20
    df_binned = recent.copy()
    df_binned['price_bin'] = pd.cut(df_binned['close'], bins=price_bins)
    
    chip_dist = df_binned.groupby('price_bin')['volume'].sum()
    total_volume = chip_dist.sum()
    
    if total_volume == 0:
        return {"error": "成交量为0"}
    
    # 计算每个价格区间的筹码占比
    chip_pct = chip_dist / total_volume
    
    # 计算获利筹码（价格低于当前价的筹码）
    profitable_chips = 0
    for bin_range, pct in chip_pct.items():
        if hasattr(bin_range, 'right') and bin_range.right <= current_price:
            profitable_chips += pct
        elif hasattr(bin_range, 'left') and bin_range.right:
            # 部分在获利区间
            if bin_range.left < current_price < bin_range.right:
                # 线性插值估算
                bin_width = bin_range.right - bin_range.left
                profitable_portion = (current_price - bin_range.left) / bin_width
                profitable_chips += pct * profitable_portion
    
    profit_ratio = profitable_chips
    
    # 判断获利状态
    profit_status = "多数亏损"
    if profit_ratio > 0.8:
        profit_status = "多数获利"
    elif profit_ratio > 0.5:
        profit_status = "半数获利"
    elif profit_ratio > 0.2:
        profit_status = "少数获利"
    
    return {
        "current_price": round(float(current_price), 2),
        "profit_ratio": round(float(profit_ratio), 3),
        "profit_pct": round(float(profit_ratio * 100), 1),
        "profit_status": profit_status,
        "analysis_period": len(recent),
        "price_bins": price_bins
    }


def calculate_average_cost(df: pd.DataFrame) -> Dict[str, Any]:
    """
    计算平均成本
    
    Args:
        df: K线数据
    
    Returns:
        平均成本分析结果
    """
    if len(df) < 20:
        return {"error": "数据不足"}
    
    # 使用成交量加权平均价作为平均成本
    total_amount = (df['close'] * df['volume']).sum()
    total_volume = df['volume'].sum()
    
    if total_volume == 0:
        return {"error": "成交量为0"}
    
    avg_cost = total_amount / total_volume
    current_price = df['close'].iloc[-1]
    
    # 计算盈亏比例
    profit_pct = (current_price - avg_cost) / avg_cost * 100
    
    # 判断成本位置
    cost_position = "高于现价" if avg_cost > current_price else "低于现价"
    
    # 计算成本集中度（最近20日）
    recent = df.iloc[-20:] if len(df) >= 20 else df
    recent_avg_cost = (recent['close'] * recent['volume']).sum() / recent['volume'].sum()
    
    return {
        "avg_cost_all": round(float(avg_cost), 2),
        "avg_cost_recent_20": round(float(recent_avg_cost), 2),
        "current_price": round(float(current_price), 2),
        "profit_pct": round(float(profit_pct), 2),
        "cost_position": cost_position,
        "analysis_period": len(df)
    }


def analyze_chip_concentration(df: pd.DataFrame, bins: int = 20) -> Dict[str, Any]:
    """
    分析筹码集中度
    
    Args:
        df: K线数据
        bins: 价格区间数量
    
    Returns:
        筹码集中度分析结果
    """
    if len(df) < 30:
        return {"error": "数据不足，至少需要30根K线"}
    
    current_price = df['close'].iloc[-1]
    
    # 按价格区间分组
    df_binned = df.copy()
    df_binned['price_bin'] = pd.cut(df_binned['close'], bins=bins)
    
    chip_dist = df_binned.groupby('price_bin')['volume'].sum()
    total_volume = chip_dist.sum()
    
    if total_volume == 0:
        return {"error": "成交量为0"}
    
    chip_pct = chip_dist / total_volume
    
    # 计算筹码集中度（70%筹码的价格区间）
    cumulative = chip_pct.cumsum()
    
    try:
        # 找到15%和85%分位点
        lower_idx = cumulative[cumulative >= 0.15].index[0]
        upper_idx = cumulative[cumulative >= 0.85].index[0]
        
        if hasattr(lower_idx, 'right') and hasattr(upper_idx, 'right'):
            concentration_range = upper_idx.right - lower_idx.left
            concentration_pct = concentration_range / current_price * 100 if current_price > 0 else 0
        else:
            concentration_range = 0
            concentration_pct = 0
    except:
        concentration_range = 0
        concentration_pct = 0
    
    # 判断集中度
    concentration = "分散"
    if concentration_pct < 10:
        concentration = "高度集中"
    elif concentration_pct < 20:
        concentration = "较集中"
    elif concentration_pct < 30:
        concentration = "一般"
    
    # 找到筹码密集区
    max_chip_bin = chip_pct.idxmax()
    max_chip_pct = chip_pct.max()
    
    return {
        "concentration_range": round(float(concentration_range), 2),
        "concentration_pct": round(float(concentration_pct), 2),
        "concentration_status": concentration,
        "max_chip_bin": str(max_chip_bin),
        "max_chip_pct": round(float(max_chip_pct), 3),
        "price_bins": bins,
        "current_price": round(float(current_price), 2)
    }


def analyze_chip_movement(df: pd.DataFrame, short_period: int = 5, long_period: int = 20) -> Dict[str, Any]:
    """
    分析筹码移动趋势
    
    Args:
        df: K线数据
        short_period: 短期窗口
        long_period: 长期窗口
    
    Returns:
        筹码移动分析结果
    """
    if len(df) < long_period:
        return {"error": f"数据不足，至少需要{long_period}根K线"}
    
    # 计算短期和长期平均成本
    df_short = df.iloc[-short_period:]
    df_long = df.iloc[-long_period:]
    
    avg_cost_short = (df_short['close'] * df_short['volume']).sum() / df_short['volume'].sum()
    avg_cost_long = (df_long['close'] * df_long['volume']).sum() / df_long['volume'].sum()
    
    current_price = df['close'].iloc[-1]
    
    # 判断筹码移动方向
    chip_movement = "上移" if avg_cost_short > avg_cost_long else "下移"
    
    # 计算移动速度
    movement_speed = (avg_cost_short - avg_cost_long) / avg_cost_long * 100
    
    # 判断主力行为
    main_force_action = "观望"
    if chip_movement == "上移" and movement_speed > 1:
        main_force_action = "吸筹"
    elif chip_movement == "下移" and movement_speed < -1:
        main_force_action = "派发"
    
    return {
        "avg_cost_short": round(float(avg_cost_short), 2),
        "avg_cost_long": round(float(avg_cost_long), 2),
        "chip_movement": chip_movement,
        "movement_speed_pct": round(float(movement_speed), 2),
        "main_force_action": main_force_action,
        "current_price": round(float(current_price), 2),
        "short_period": short_period,
        "long_period": long_period
    }


def analyze_cost_pressure(df: pd.DataFrame) -> Dict[str, Any]:
    """
    分析成本压力（套牢盘分析）
    
    Args:
        df: K线数据
    
    Returns:
        成本压力分析结果
    """
    if len(df) < 60:
        return {"error": "数据不足，至少需要60根K线"}
    
    current_price = df['close'].iloc[-1]
    
    # 分析不同时间段的成本分布
    periods = {
        "recent_5": df.iloc[-5:],
        "recent_20": df.iloc[-20:],
        "recent_60": df.iloc[-60:]
    }
    
    cost_levels = {}
    for period_name, period_df in periods.items():
        if len(period_df) == 0:
            continue
        
        avg_cost = (period_df['close'] * period_df['volume']).sum() / period_df['volume'].sum()
        cost_levels[period_name] = round(float(avg_cost), 2)
    
    # 计算压力位和支撑位
    pressure_levels = []
    support_levels = []
    
    for period_name, cost in cost_levels.items():
        if cost > current_price:
            pressure_levels.append({
                "period": period_name,
                "price": cost,
                "distance_pct": round((cost - current_price) / current_price * 100, 2)
            })
        else:
            support_levels.append({
                "period": period_name,
                "price": cost,
                "distance_pct": round((current_price - cost) / current_price * 100, 2)
            })
    
    # 排序
    pressure_levels.sort(key=lambda x: x['price'])
    support_levels.sort(key=lambda x: x['price'], reverse=True)
    
    # 判断压力强度
    pressure_intensity = "弱"
    if pressure_levels:
        nearest_pressure = pressure_levels[0]
        if nearest_pressure['distance_pct'] < 5:
            pressure_intensity = "强"
        elif nearest_pressure['distance_pct'] < 10:
            pressure_intensity = "中"
    
    return {
        "cost_levels": cost_levels,
        "pressure_levels": pressure_levels[:3],  # 最近3个压力位
        "support_levels": support_levels[:3],    # 最近3个支撑位
        "pressure_intensity": pressure_intensity,
        "current_price": round(float(current_price), 2)
    }


@tool
def analyze_chip_distribution(kline_data: str) -> str:
    """
    分析筹码分布
    
    Args:
        kline_data: JSON 格式的 K 线数据
        - 支持直接格式: {"symbol": "...", "klines": [...]}
        - 支持包装格式 (来自 get_cached_kline_daily): {"data": {"symbol": "...", "klines": [...]}, "stale": false, ...}
    
    Returns:
        JSON 格式的筹码分布分析结果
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
        
        # 执行各种筹码分析
        profit_ratio = estimate_profit_ratio(df)
        avg_cost = calculate_average_cost(df)
        concentration = analyze_chip_concentration(df)
        chip_movement = analyze_chip_movement(df)
        cost_pressure = analyze_cost_pressure(df)
        
        # 综合判断
        overall_judgment = "中性"
        
        # 看涨信号：获利比例低、成本集中、筹码上移
        bullish_signals = 0
        if profit_ratio.get('profit_ratio', 0) < 0.3:
            bullish_signals += 1  # 多数亏损，上涨空间大
        if concentration.get('concentration_status') in ['高度集中', '较集中']:
            bullish_signals += 1  # 筹码集中，易拉升
        if chip_movement.get('chip_movement') == '上移':
            bullish_signals += 1  # 筹码上移，资金进场
        
        # 看跌信号：获利比例高、成本分散、筹码下移
        bearish_signals = 0
        if profit_ratio.get('profit_ratio', 0) > 0.7:
            bearish_signals += 1  # 多数获利，抛压大
        if concentration.get('concentration_status') == '分散':
            bearish_signals += 1  # 筹码分散，难拉升
        if chip_movement.get('chip_movement') == '下移':
            bearish_signals += 1  # 筹码下移，资金离场
        
        if bullish_signals > bearish_signals:
            overall_judgment = "看涨"
        elif bearish_signals > bullish_signals:
            overall_judgment = "看跌"
        
        # 准备返回结果
        result = {
            "profit_analysis": profit_ratio,
            "cost_analysis": avg_cost,
            "concentration_analysis": concentration,
            "movement_analysis": chip_movement,
            "pressure_analysis": cost_pressure,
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
        logger.error(f"筹码分析失败: {str(e)}")
        return json.dumps({
            "error": str(e),
            "message": "筹码分析失败"
        }, ensure_ascii=False, indent=2)


# 测试函数
if __name__ == "__main__":
    # 创建测试数据
    dates = pd.date_range(start='2024-01-01', periods=100, freq='D')
    np.random.seed(42)
    
    # 模拟一个上升趋势
    trend = np.linspace(90, 110, 100)
    noise = np.random.normal(0, 2, 100)
    
    test_df = pd.DataFrame({
        'open': trend + noise - 1,
        'high': trend + noise + 2,
        'low': trend + noise - 2,
        'close': trend + noise,
        'volume': np.random.randint(1000000, 5000000, 100)
    }, index=dates)
    
    # 测试各种分析
    print("获利比例分析:")
    print(estimate_profit_ratio(test_df))
    
    print("\n平均成本分析:")
    print(calculate_average_cost(test_df))
    
    print("\n筹码集中度分析:")
    print(analyze_chip_concentration(test_df))
    
    print("\n筹码移动分析:")
    print(analyze_chip_movement(test_df))
    
    print("\n成本压力分析:")
    print(analyze_cost_pressure(test_df))