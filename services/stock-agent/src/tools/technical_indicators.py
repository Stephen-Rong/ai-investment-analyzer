"""
技术指标计算工具 - 使用 TA-Lib 计算技术指标
"""

import json
import logging
import pandas as pd
import numpy as np
import talib
from typing import Dict, Any, List, Optional, Tuple
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def validate_dataframe(df: pd.DataFrame) -> bool:
    """验证 DataFrame 是否包含必要的 OHLCV 数据"""
    required_cols = ['open', 'high', 'low', 'close', 'volume']
    missing = [col for col in required_cols if col not in df.columns]
    
    if missing:
        logger.error(f"DataFrame 缺少必要列: {missing}")
        return False
    
    if len(df) < 20:
        logger.warning(f"数据量不足 ({len(df)} 行)，建议至少 20 行")
    
    return True


def calculate_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    计算所有技术指标
    
    Args:
        df: 包含 OHLCV 数据的 DataFrame
    
    Returns:
        添加技术指标列的 DataFrame
    """
    if not validate_dataframe(df):
        return df
    
    df = df.copy()
    
    # 提取 numpy 数组（提高性能）
    close = df['close'].values.astype(float)
    high = df['high'].values.astype(float)
    low = df['low'].values.astype(float)
    volume = df['volume'].values.astype(float)
    
    # ==================== 趋势指标 ====================
    
    # 移动平均线
    df['SMA_5'] = talib.SMA(close, timeperiod=5)
    df['SMA_10'] = talib.SMA(close, timeperiod=10)
    df['SMA_20'] = talib.SMA(close, timeperiod=20)
    df['SMA_60'] = talib.SMA(close, timeperiod=60)
    
    df['EMA_12'] = talib.EMA(close, timeperiod=12)
    df['EMA_26'] = talib.EMA(close, timeperiod=26)
    
    # MACD
    df['MACD'], df['MACD_SIGNAL'], df['MACD_HIST'] = talib.MACD(
        close, fastperiod=12, slowperiod=26, signalperiod=9
    )
    
    # ==================== 动量指标 ====================
    
    # RSI
    df['RSI_6'] = talib.RSI(close, timeperiod=6)
    df['RSI_12'] = talib.RSI(close, timeperiod=12)
    df['RSI_14'] = talib.RSI(close, timeperiod=14)
    df['RSI_24'] = talib.RSI(close, timeperiod=24)
    
    # KDJ (随机指标)
    df['K'], df['D'] = talib.STOCH(
        high, low, close,
        fastk_period=9, slowk_period=3, slowk_matype=0,
        slowd_period=3, slowd_matype=0
    )
    df['J'] = 3 * df['K'] - 2 * df['D']
    
    # CCI
    df['CCI_14'] = talib.CCI(high, low, close, timeperiod=14)
    
    # ==================== 波动率指标 ====================
    
    # 布林带
    df['BB_UPPER'], df['BB_MIDDLE'], df['BB_LOWER'] = talib.BBANDS(
        close, timeperiod=20, nbdevup=2, nbdevdn=2, matype=0
    )
    
    # ATR (平均真实波幅)
    df['ATR_14'] = talib.ATR(high, low, close, timeperiod=14)
    
    # ==================== 成交量指标 ====================
    
    # OBV (能量潮)
    df['OBV'] = talib.OBV(close, volume)
    
    # MFI (资金流量指标)
    df['MFI_14'] = talib.MFI(high, low, close, volume, timeperiod=14)
    
    # ==================== 其他指标 ====================
    
    # ADX (平均趋向指数)
    df['ADX_14'] = talib.ADX(high, low, close, timeperiod=14)
    
    # 威廉指标
    df['WILLR_14'] = talib.WILLR(high, low, close, timeperiod=14)
    
    # 乖离率
    if 'SMA_20' in df.columns:
        df['BIAS_20'] = (close - df['SMA_20']) / df['SMA_20'] * 100
    
    return df


def analyze_trend(df: pd.DataFrame) -> Dict[str, Any]:
    """趋势分析"""
    if len(df) < 2:
        return {"error": "数据不足"}
    
    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else latest
    
    close = latest['close']
    
    # 均线系统
    sma_20 = latest.get('SMA_20', close)
    sma_60 = latest.get('SMA_60', close)
    
    # 趋势判断
    trend = "震荡"
    if close > sma_20 > sma_60:
        trend = "上涨"
    elif close < sma_20 < sma_60:
        trend = "下跌"
    
    # 金叉死叉
    golden_cross = False
    death_cross = False
    
    if 'SMA_5' in latest and 'SMA_20' in latest:
        if prev['SMA_5'] <= prev['SMA_20'] and latest['SMA_5'] > latest['SMA_20']:
            golden_cross = True
        elif prev['SMA_5'] >= prev['SMA_20'] and latest['SMA_5'] < latest['SMA_20']:
            death_cross = True
    
    return {
        "direction": trend,
        "price_above_sma20": close > sma_20,
        "price_above_sma60": close > sma_60,
        "golden_cross": golden_cross,
        "death_cross": death_cross,
        "sma_20": round(sma_20, 2),
        "sma_60": round(sma_60, 2)
    }


def analyze_momentum(df: pd.DataFrame) -> Dict[str, Any]:
    """动量分析"""
    if len(df) < 2:
        return {"error": "数据不足"}
    
    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) > 1 else latest
    
    # RSI 分析
    rsi_14 = latest.get('RSI_14', 50)
    rsi_status = "中性"
    if rsi_14 > 70:
        rsi_status = "超买"
    elif rsi_14 < 30:
        rsi_status = "超卖"
    
    # MACD 分析
    macd = latest.get('MACD', 0)
    macd_signal = latest.get('MACD_SIGNAL', 0)
    prev_macd = prev.get('MACD', 0)
    prev_signal = prev.get('MACD_SIGNAL', 0)
    
    macd_cross = "中性"
    if macd > macd_signal and prev_macd <= prev_signal:
        macd_cross = "金叉"
    elif macd < macd_signal and prev_macd >= prev_signal:
        macd_cross = "死叉"
    
    # KDJ 分析
    k = latest.get('K', 50)
    d = latest.get('D', 50)
    j = latest.get('J', 50)
    
    kdj_status = "中性"
    if k > 80 and d > 80:
        kdj_status = "超买"
    elif k < 20 and d < 20:
        kdj_status = "超卖"
    
    return {
        "rsi_14": round(rsi_14, 2),
        "rsi_status": rsi_status,
        "macd": round(macd, 4),
        "macd_signal": round(macd_signal, 4),
        "macd_cross": macd_cross,
        "kdj_k": round(k, 2),
        "kdj_d": round(d, 2),
        "kdj_j": round(j, 2),
        "kdj_status": kdj_status
    }


def analyze_volatility(df: pd.DataFrame) -> Dict[str, Any]:
    """波动率分析"""
    if len(df) < 2:
        return {"error": "数据不足"}
    
    latest = df.iloc[-1]
    close = latest['close']
    
    # ATR 分析
    atr = latest.get('ATR_14', 0)
    atr_pct = (atr / close * 100) if close > 0 else 0
    
    volatility = "正常"
    if atr_pct > 5:
        volatility = "高波动"
    elif atr_pct < 2:
        volatility = "低波动"
    
    # 布林带分析
    bb_upper = latest.get('BB_UPPER', close)
    bb_lower = latest.get('BB_LOWER', close)
    bb_width = (bb_upper - bb_lower) / close * 100 if close > 0 else 0
    
    bb_position = "中轨附近"
    if close > bb_upper:
        bb_position = "上轨上方"
    elif close < bb_lower:
        bb_position = "下轨下方"
    
    return {
        "atr_14": round(atr, 2),
        "atr_pct": round(atr_pct, 2),
        "volatility_status": volatility,
        "bb_upper": round(bb_upper, 2),
        "bb_lower": round(bb_lower, 2),
        "bb_width_pct": round(bb_width, 2),
        "bb_position": bb_position
    }


def analyze_volume(df: pd.DataFrame) -> Dict[str, Any]:
    """成交量分析"""
    if len(df) < 20:
        return {"error": "数据不足"}
    
    latest = df.iloc[-1]
    
    # 成交量分析
    volume = latest['volume']
    avg_volume_20 = df['volume'].rolling(20).mean().iloc[-1]
    volume_ratio = volume / avg_volume_20 if avg_volume_20 > 0 else 1
    
    volume_status = "正常"
    if volume_ratio > 2:
        volume_status = "放量"
    elif volume_ratio < 0.5:
        volume_status = "缩量"
    
    # OBV 分析
    obv = latest.get('OBV', 0)
    obv_prev = df.iloc[-2].get('OBV', 0) if len(df) > 1 else obv
    obv_trend = "持平"
    if obv > obv_prev:
        obv_trend = "上升"
    elif obv < obv_prev:
        obv_trend = "下降"
    
    return {
        "volume": int(volume),
        "avg_volume_20": int(avg_volume_20),
        "volume_ratio": round(volume_ratio, 2),
        "volume_status": volume_status,
        "obv": int(obv),
        "obv_trend": obv_trend
    }


def get_indicator_summary(df: pd.DataFrame) -> Dict[str, Any]:
    """获取指标摘要"""
    return {
        "trend": analyze_trend(df),
        "momentum": analyze_momentum(df),
        "volatility": analyze_volatility(df),
        "volume": analyze_volume(df)
    }


@tool
def calculate_technical_indicators(kline_data: str) -> str:
    """
    计算技术指标
    
    Args:
        kline_data: JSON 格式的 K 线数据
        - 支持直接格式: {"symbol": "...", "klines": [...]}
        - 支持包装格式 (来自 get_cached_kline_daily): {"data": {"symbol": "...", "klines": [...]}, "stale": false, ...}
    
    Returns:
        JSON 格式的指标结果，包含：
        - indicators: 添加指标列后的数据摘要
        - summary: 指标分析摘要
        - latest_values: 最新指标值
    """
    import logging
    logger = logging.getLogger(__name__)
    logger.info(f"[calculate_technical_indicators] Called with data length: {len(kline_data)}")
    
    try:
        # 解析输入数据
        data = json.loads(kline_data)
        
        # 从 kline_cache 导入解析函数
        from .kline_cache import parse_kline_data
        
        # 处理包装格式 (来自 get_cached_kline_daily)
        if isinstance(data, dict) and 'data' in data:
            actual_data = data['data']
            logger.info(f"[calculate_technical_indicators] Using wrapped format, stale={data.get('stale', 'unknown')}")
        else:
            actual_data = data
            logger.info(f"[calculate_technical_indicators] Using direct format")
        
        # 解析 K 线数据
        df = parse_kline_data(actual_data)
        
        if df is None or len(df) == 0:
            logger.error("[calculate_technical_indicators] Failed to parse kline data")
            return json.dumps({
                "error": "无法解析 K 线数据",
                "input_data_keys": list(data.keys()) if isinstance(data, dict) else "not dict"
            }, ensure_ascii=False, indent=2)
        
        logger.info(f"[calculate_technical_indicators] Parsed {len(df)} rows of kline data")
        
        # 计算技术指标
        df_with_indicators = calculate_all_indicators(df)
        
        # 获取指标摘要
        summary = get_indicator_summary(df_with_indicators)
        
        # 提取最新值
        latest = df_with_indicators.iloc[-1] if len(df_with_indicators) > 0 else {}
        latest_values = {}
        
        for col in df_with_indicators.columns:
            if col not in ['open', 'high', 'low', 'close', 'volume']:
                value = latest.get(col)
                if pd.notna(value):
                    try:
                        # 确保值可以被 JSON 序列化
                        float_value = float(value)
                        if not np.isnan(float_value) and not np.isinf(float_value):
                            latest_values[col] = round(float_value, 4)
                    except (ValueError, TypeError):
                        continue
        
        logger.info(f"[calculate_technical_indicators] Calculated {len(latest_values)} indicators")
        
        # 准备返回结果
        result = {
            "data_summary": {
                "rows": len(df_with_indicators),
                "date_range": {
                    "start": df_with_indicators.index[0].strftime("%Y-%m-%d") if len(df_with_indicators) > 0 else None,
                    "end": df_with_indicators.index[-1].strftime("%Y-%m-%d") if len(df_with_indicators) > 0 else None
                },
                "latest_price": round(float(latest.get('close', 0)), 2) if len(df_with_indicators) > 0 else 0,
                "indicator_count": len(latest_values)
            },
            "summary": summary,
            "latest_indicators": latest_values,
            "available_indicators": list(latest_values.keys())
        }
        
        # 转换numpy类型为Python原生类型
        def convert_numpy(obj):
            import numpy as np
            if isinstance(obj, np.bool_):
                return bool(obj)
            elif isinstance(obj, np.integer):
                return int(obj)
            elif isinstance(obj, np.floating):
                return float(obj)
            elif isinstance(obj, np.ndarray):
                return obj.tolist()
            elif isinstance(obj, dict):
                return {k: convert_numpy(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [convert_numpy(i) for i in obj]
            return obj
        
        result = convert_numpy(result)
        result_str = json.dumps(result, ensure_ascii=False, indent=2)
        logger.info(f"[calculate_technical_indicators] Returning result with length: {len(result_str)}")
        return result_str
        
    except json.JSONDecodeError as e:
        return json.dumps({
            "error": f"JSON 解析失败: {str(e)}",
            "input_sample": kline_data[:100] + "..." if len(kline_data) > 100 else kline_data
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"计算技术指标失败: {str(e)}")
        return json.dumps({
            "error": str(e),
            "message": "技术指标计算失败"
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
    
    # 测试指标计算
    df_with_indicators = calculate_all_indicators(test_df)
    print(f"原始数据形状: {test_df.shape}")
    print(f"添加指标后形状: {df_with_indicators.shape}")
    print(f"指标列数: {len(df_with_indicators.columns) - 5}")
    
    # 测试摘要
    summary = get_indicator_summary(df_with_indicators)
    print("\n趋势分析:", summary['trend'])
    print("\n动量分析:", summary['momentum'])
    print("\n波动率分析:", summary['volatility'])
    print("\n成交量分析:", summary['volume'])