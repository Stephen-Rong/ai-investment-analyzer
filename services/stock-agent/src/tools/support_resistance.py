"""
支撑阻力分析工具 - 识别关键支撑位和阻力位
"""

import json
import logging
import pandas as pd
import numpy as np
import talib
from typing import Dict, Any, List, Optional, Tuple
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def calculate_pivot_points(df: pd.DataFrame) -> Dict[str, float]:
    """
    计算枢轴点
    
    Args:
        df: 包含 OHLCV 数据的 DataFrame
    
    Returns:
        枢轴点水平字典
    """
    if len(df) < 2:
        return {"error": "数据不足"}
    
    # 使用前一根K线计算
    prev = df.iloc[-2] if len(df) >= 2 else df.iloc[-1]
    
    high = prev['high']
    low = prev['low']
    close = prev['close']
    
    # 计算枢轴点
    pivot = (high + low + close) / 3
    
    # 阻力位
    r1 = 2 * pivot - low
    r2 = pivot + (high - low)
    r3 = high + 2 * (pivot - low)
    
    # 支撑位
    s1 = 2 * pivot - high
    s2 = pivot - (high - low)
    s3 = low - 2 * (high - pivot)
    
    return {
        "pivot": round(float(pivot), 2),
        "resistance_1": round(float(r1), 2),
        "resistance_2": round(float(r2), 2),
        "resistance_3": round(float(r3), 2),
        "support_1": round(float(s1), 2),
        "support_2": round(float(s2), 2),
        "support_3": round(float(s3), 2)
    }


def find_price_extremes(df: pd.DataFrame, window: int = 20) -> Dict[str, List[float]]:
    """
    寻找价格极值点（前期高低点）
    
    Args:
        df: K线数据
        window: 寻找极值点的窗口大小
    
    Returns:
        包含高点和低点列表的字典
    """
    if len(df) < window:
        return {"highs": [], "lows": []}
    
    # 使用最近的数据
    recent = df.iloc[-window*3:] if len(df) >= window*3 else df
    
    highs = recent['high'].values
    lows = recent['low'].values
    
    # 寻找局部高点（比前后N个点都高）
    high_indices = []
    for i in range(window, len(highs) - window):
        if (highs[i] == max(highs[i-window:i+window+1]) and 
            highs[i] != highs[i-1]):  # 避免连续相同高点
            high_indices.append(i)
    
    # 寻找局部低点（比前后N个点都低）
    low_indices = []
    for i in range(window, len(lows) - window):
        if (lows[i] == min(lows[i-window:i+window+1]) and 
            lows[i] != lows[i-1]):  # 避免连续相同低点
            low_indices.append(i)
    
    # 获取价格值
    price_highs = [float(highs[i]) for i in high_indices[-5:]]  # 最近5个高点
    price_lows = [float(lows[i]) for i in low_indices[-5:]]     # 最近5个低点
    
    # 去重并排序
    price_highs = sorted(list(set(price_highs)), reverse=True)
    price_lows = sorted(list(set(price_lows)))
    
    return {
        "highs": price_highs,
        "lows": price_lows
    }


def find_round_levels(current_price: float) -> Dict[str, List[float]]:
    """
    寻找整数关口
    
    Args:
        current_price: 当前价格
    
    Returns:
        包含整数关口列表的字典
    """
    # 十元关口
    ten_level = round(current_price, -1)
    
    # 五元关口
    five_level = round(current_price / 5) * 5
    
    # 整数关口
    integer_level = round(current_price)
    
    # 计算上下关口
    levels = {
        "above": [],
        "below": []
    }
    
    # 上方关口
    for i in range(1, 4):
        level = ten_level + i * 10
        if level > current_price:
            levels["above"].append(level)
    
    # 下方关口
    for i in range(1, 4):
        level = ten_level - i * 10
        if level > 0 and level < current_price:
            levels["below"].append(level)
    
    # 添加五元和整数关口
    if five_level > current_price and five_level not in levels["above"]:
        levels["above"].append(five_level)
    elif five_level < current_price and five_level not in levels["below"]:
        levels["below"].append(five_level)
    
    if integer_level > current_price and integer_level not in levels["above"]:
        levels["above"].append(integer_level)
    elif integer_level < current_price and integer_level not in levels["below"]:
        levels["below"].append(integer_level)
    
    # 排序
    levels["above"].sort()
    levels["below"].sort(reverse=True)
    
    return levels


def calculate_moving_average_levels(df: pd.DataFrame) -> Dict[str, float]:
    """
    计算移动平均线支撑阻力
    
    Args:
        df: K线数据
    
    Returns:
        移动平均线水平字典
    """
    if len(df) < 60:
        return {"error": "数据不足，至少需要60根K线"}
    
    # 计算常用均线
    ma_levels = {}
    
    periods = [5, 10, 20, 30, 60]
    for period in periods:
        if len(df) >= period:
            ma = df['close'].rolling(window=period).mean().iloc[-1]
            ma_levels[f"MA_{period}"] = round(float(ma), 2)
    
    return ma_levels


def analyze_fibonacci_levels(df: pd.DataFrame, swing_period: int = 60) -> Dict[str, float]:
    """
    分析斐波那契回撤位
    
    Args:
        df: K线数据
        swing_period: 摆动周期
    
    Returns:
        斐波那契水平字典
    """
    if len(df) < swing_period:
        return {"error": f"数据不足，至少需要{swing_period}根K线"}
    
    # 寻找摆动高点和低点
    recent = df.iloc[-swing_period:]
    
    swing_high = recent['high'].max()
    swing_low = recent['low'].min()
    swing_range = swing_high - swing_low
    
    # 斐波那契回撤位
    fib_levels = {
        "0.0": swing_high,
        "0.236": swing_high - swing_range * 0.236,
        "0.382": swing_high - swing_range * 0.382,
        "0.5": swing_high - swing_range * 0.5,
        "0.618": swing_high - swing_range * 0.618,
        "0.786": swing_high - swing_range * 0.786,
        "1.0": swing_low
    }
    
    # 格式化
    formatted_levels = {}
    for key, value in fib_levels.items():
        formatted_levels[key] = round(float(value), 2)
    
    return formatted_levels


def analyze_volume_cluster_levels(df: pd.DataFrame, bins: int = 20) -> Dict[str, Any]:
    """
    分析成交量密集区（支撑阻力）
    
    Args:
        df: K线数据
        bins: 价格区间数量
    
    Returns:
        成交量密集区分析结果
    """
    if len(df) < 30:
        return {"error": "数据不足"}
    
    current_price = df['close'].iloc[-1]
    
    # 按价格区间分组
    df_binned = df.copy()
    df_binned['price_bin'] = pd.cut(df_binned['close'], bins=bins)
    
    volume_dist = df_binned.groupby('price_bin')['volume'].sum()
    
    if volume_dist.sum() == 0:
        return {"error": "成交量为0"}
    
    # 找到成交量最大的几个区间
    top_n = 3
    top_bins = volume_dist.nlargest(top_n)
    
    support_levels = []
    resistance_levels = []
    
    for bin_range, volume in top_bins.items():
        if hasattr(bin_range, 'left') and hasattr(bin_range, 'right'):
            bin_center = (bin_range.left + bin_range.right) / 2
            
            if bin_center < current_price:
                support_levels.append({
                    "price": round(float(bin_center), 2),
                    "volume": int(volume),
                    "strength": "强" if volume == top_bins.max() else "中"
                })
            else:
                resistance_levels.append({
                    "price": round(float(bin_center), 2),
                    "volume": int(volume),
                    "strength": "强" if volume == top_bins.max() else "中"
                })
    
    # 排序
    support_levels.sort(key=lambda x: x['price'], reverse=True)
    resistance_levels.sort(key=lambda x: x['price'])
    
    return {
        "support_levels": support_levels[:3],  # 最近3个支撑
        "resistance_levels": resistance_levels[:3],  # 最近3个阻力
        "current_price": round(float(current_price), 2)
    }


def calculate_gap_levels(df: pd.DataFrame) -> Dict[str, List[Dict[str, Any]]]:
    """
    计算缺口水平
    
    Args:
        df: K线数据
    
    Returns:
        缺口分析结果
    """
    if len(df) < 10:
        return {"gaps": []}
    
    gaps = []
    
    for i in range(1, len(df)):
        prev_high = df.iloc[i-1]['high']
        prev_low = df.iloc[i-1]['low']
        curr_open = df.iloc[i]['open']
        curr_low = df.iloc[i]['low']
        curr_high = df.iloc[i]['high']
        
        # 向上缺口
        if curr_low > prev_high:
            gap = {
                "type": "向上缺口",
                "gap_low": round(float(prev_high), 2),
                "gap_high": round(float(curr_low), 2),
                "date": df.index[i].strftime("%Y-%m-%d"),
                "status": "未回补" if df.iloc[i:]['low'].min() > prev_high else "已回补"
            }
            gaps.append(gap)
        
        # 向下缺口
        elif curr_high < prev_low:
            gap = {
                "type": "向下缺口",
                "gap_high": round(float(prev_low), 2),
                "gap_low": round(float(curr_high), 2),
                "date": df.index[i].strftime("%Y-%m-%d"),
                "status": "未回补" if df.iloc[i:]['high'].max() < prev_low else "已回补"
            }
            gaps.append(gap)
    
    # 只保留最近10个缺口
    recent_gaps = gaps[-10:] if gaps else []
    
    return {"gaps": recent_gaps}


@tool
def calculate_support_resistance(kline_data: str) -> str:
    """
    计算支撑阻力位
    
    Args:
        kline_data: JSON 格式的 K 线数据
        - 支持直接格式: {"symbol": "...", "klines": [...]}
        - 支持包装格式 (来自 get_cached_kline_daily): {"data": {"symbol": "...", "klines": [...]}, "stale": false, ...}
    
    Returns:
        JSON 格式的支撑阻力分析结果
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
        
        current_price = df['close'].iloc[-1]
        
        # 执行各种支撑阻力分析
        pivot_points = calculate_pivot_points(df)
        price_extremes = find_price_extremes(df)
        round_levels = find_round_levels(current_price)
        ma_levels = calculate_moving_average_levels(df)
        fibonacci_levels = analyze_fibonacci_levels(df)
        volume_cluster_levels = analyze_volume_cluster_levels(df)
        gap_levels = calculate_gap_levels(df)
        
        # 综合支撑位（去重、排序）
        all_support_levels = []
        
        # 添加枢轴点支撑
        if "support_1" in pivot_points:
            all_support_levels.append({
                "price": pivot_points["support_1"],
                "type": "枢轴点",
                "strength": "强"
            })
        if "support_2" in pivot_points:
            all_support_levels.append({
                "price": pivot_points["support_2"],
                "type": "枢轴点",
                "strength": "中"
            })
        
        # 添加前期低点
        for price in price_extremes.get("lows", []):
            if price < current_price:
                all_support_levels.append({
                    "price": price,
                    "type": "前期低点",
                    "strength": "强" if price in price_extremes.get("lows", [])[-2:] else "中"
                })
        
        # 添加整数关口
        for price in round_levels.get("below", []):
            all_support_levels.append({
                "price": price,
                "type": "整数关口",
                "strength": "中"
            })
        
        # 添加移动平均线
        for ma_name, ma_price in ma_levels.items():
            if ma_price < current_price:
                all_support_levels.append({
                    "price": ma_price,
                    "type": ma_name,
                    "strength": "中"
                })
        
        # 添加成交量密集区支撑
        for level in volume_cluster_levels.get("support_levels", []):
            all_support_levels.append({
                "price": level["price"],
                "type": "成交量密集区",
                "strength": level["strength"]
            })
        
        # 综合阻力位（去重、排序）
        all_resistance_levels = []
        
        # 添加枢轴点阻力
        if "resistance_1" in pivot_points:
            all_resistance_levels.append({
                "price": pivot_points["resistance_1"],
                "type": "枢轴点",
                "strength": "强"
            })
        if "resistance_2" in pivot_points:
            all_resistance_levels.append({
                "price": pivot_points["resistance_2"],
                "type": "枢轴点",
                "strength": "中"
            })
        
        # 添加前期高点
        for price in price_extremes.get("highs", []):
            if price > current_price:
                all_resistance_levels.append({
                    "price": price,
                    "type": "前期高点",
                    "strength": "强" if price in price_extremes.get("highs", [])[-2:] else "中"
                })
        
        # 添加整数关口
        for price in round_levels.get("above", []):
            all_resistance_levels.append({
                "price": price,
                "type": "整数关口",
                "strength": "中"
            })
        
        # 添加移动平均线
        for ma_name, ma_price in ma_levels.items():
            if ma_price > current_price:
                all_resistance_levels.append({
                    "price": ma_price,
                    "type": ma_name,
                    "strength": "中"
                })
        
        # 添加成交量密集区阻力
        for level in volume_cluster_levels.get("resistance_levels", []):
            all_resistance_levels.append({
                "price": level["price"],
                "type": "成交量密集区",
                "strength": level["strength"]
            })
        
        # 去重并排序
        def deduplicate_levels(levels):
            seen = set()
            unique_levels = []
            for level in levels:
                price_key = f"{level['price']:.2f}"
                if price_key not in seen:
                    seen.add(price_key)
                    unique_levels.append(level)
            return unique_levels
        
        all_support_levels = deduplicate_levels(all_support_levels)
        all_resistance_levels = deduplicate_levels(all_resistance_levels)
        
        # 按价格排序
        all_support_levels.sort(key=lambda x: x['price'], reverse=True)  # 从高到低
        all_resistance_levels.sort(key=lambda x: x['price'])  # 从低到高
        
        # 只保留最近的关键水平
        key_support_levels = all_support_levels[:5]
        key_resistance_levels = all_resistance_levels[:5]
        
        # 准备返回结果
        result = {
            "current_price": round(float(current_price), 2),
            "key_support_levels": key_support_levels,
            "key_resistance_levels": key_resistance_levels,
            "detailed_analysis": {
                "pivot_points": pivot_points,
                "price_extremes": price_extremes,
                "round_levels": round_levels,
                "moving_average_levels": ma_levels,
                "fibonacci_levels": fibonacci_levels,
                "volume_cluster_levels": volume_cluster_levels,
                "gap_levels": gap_levels
            },
            "summary": {
                "support_count": len(key_support_levels),
                "resistance_count": len(key_resistance_levels),
                "nearest_support": key_support_levels[0]['price'] if key_support_levels else None,
                "nearest_resistance": key_resistance_levels[0]['price'] if key_resistance_levels else None,
                "support_resistance_ratio": f"{len(key_support_levels)}:{len(key_resistance_levels)}"
            }
        }
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except json.JSONDecodeError as e:
        return json.dumps({
            "error": f"JSON 解析失败: {str(e)}"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"支撑阻力分析失败: {str(e)}")
        return json.dumps({
            "error": str(e),
            "message": "支撑阻力分析失败"
        }, ensure_ascii=False, indent=2)


# 测试函数
if __name__ == "__main__":
    # 创建测试数据
    dates = pd.date_range(start='2024-01-01', periods=100, freq='D')
    np.random.seed(42)
    
    # 模拟有趋势的数据
    trend = np.linspace(90, 110, 100)
    noise = np.random.normal(0, 3, 100)
    
    test_df = pd.DataFrame({
        'open': trend + noise - 1,
        'high': trend + noise + 2,
        'low': trend + noise - 2,
        'close': trend + noise,
        'volume': np.random.randint(1000000, 5000000, 100)
    }, index=dates)
    
    # 测试各种分析
    print("枢轴点分析:")
    print(calculate_pivot_points(test_df))
    
    print("\n价格极值点分析:")
    print(find_price_extremes(test_df))
    
    print("\n整数关口分析:")
    current_price = test_df['close'].iloc[-1]
    print(find_round_levels(current_price))
    
    print("\n移动平均线水平:")
    print(calculate_moving_average_levels(test_df))
    
    print("\n斐波那契水平:")
    print(analyze_fibonacci_levels(test_df))
    
    print("\n成交量密集区分析:")
    print(analyze_volume_cluster_levels(test_df))
    
    print("\n缺口分析:")
    print(calculate_gap_levels(test_df))