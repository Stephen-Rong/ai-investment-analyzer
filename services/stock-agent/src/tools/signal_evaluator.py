"""
信号评估工具 - 基于历史K线数据评估投资信号的表现

功能：
- 读取756天历史K线数据
- 模拟信号执行，计算胜率、盈亏比、平均收益
- 支持短线(5天)、中线(20天)、长线(60天)、超长(1年/250天)多个周期
"""

import json
import logging
from typing import Dict, List, Any, Optional
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


@tool
async def evaluate_signal_performance(
    symbol: str,
    action: str,
    confidence: int,
    buy_zone: Optional[List] = None,
    target_price: Optional[float] = None,
    stop_loss: Optional[float] = None
) -> str:
    """
    评估当前投资信号的历史表现，为置信度提供参考依据。

    回测逻辑：
    - 读取756天历史K线数据
    - 模拟信号执行：假设在历史各日期执行该信号，N天后卖出
    - 分别计算5天/20天/60天/250天的胜率、盈亏比、平均收益

    Args:
        symbol: 股票代码 (例如: 600519, 300274)
        action: 投资信号 (BUY/SELL/HOLD)
        confidence: 置信度 (0-100)，用于判断是否执行回测
        buy_zone: 买入区间 [下限, 上限] (可选)
        target_price: 目标价 (可选)
        stop_loss: 止损价 (可选)

    Returns:
        JSON格式的回测结果，包含各周期的胜率、盈亏比、平均收益等指标
    """
    try:
        from src.tools.unified_cache import get_unified_cache
        
        symbol_norm = symbol.replace('.SH', '').replace('.SZ', '').replace('.HK', '')
        cache = get_unified_cache()
        data = await cache.get(f"kline:{symbol_norm}:daily:756")
        
        if not data:
            return json.dumps({
                "error": True,
                "message": f"无法获取{symbol}的K线数据，回测无法执行",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        raw_data = data.get("data")
        if isinstance(raw_data, dict):
            klines = raw_data.get("klines", [])
        elif isinstance(raw_data, list):
            klines = raw_data
        else:
            klines = data.get("klines", [])
        
        if not klines or len(klines) < 60:
            return json.dumps({
                "error": True,
                "message": f"K线数据不足756天，当前仅{len(klines) if klines else 0}天",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        prices = [float(k.get("close", 0)) for k in klines if k.get("close")]
        
        if len(prices) < 60:
            return json.dumps({
                "error": True,
                "message": "有效价格数据不足",
                "symbol": symbol
            }, ensure_ascii=False, indent=2)
        
        holding_periods = {
            "短线(5天)": 5,
            "中线(20天)": 20,
            "长线(60天)": 60,
            "超长(1年)": 250
        }
        
        results = {}
        
        for period_name, holding_days in holding_periods.items():
            if len(prices) <= holding_days:
                continue
            
            returns = _calculate_period_returns(prices, holding_days, action)
            
            if not returns:
                continue
            
            winning = [r for r in returns if r > 0]
            losing = [r for r in returns if r <= 0]
            
            win_rate = len(winning) / len(returns) * 100 if returns else 0
            avg_return = sum(returns) / len(returns) * 100 if returns else 0
            avg_win = sum(winning) / len(winning) * 100 if winning else 0
            avg_loss = abs(sum(losing) / len(losing) * 100) if losing else 0.01
            profit_loss_ratio = avg_win / avg_loss if avg_loss > 0 else 0
            
            results[period_name] = {
                "win_rate": f"{win_rate:.1f}%",
                "profit_loss_ratio": f"{profit_loss_ratio:.2f}:1",
                "avg_return": f"{avg_return:+.2f}%",
                "max_return": f"{max(returns) * 100:+.2f}%",
                "max_loss": f"{min(returns) * 100:+.2f}%",
                "sample_count": len(returns),
                "winning_count": len(winning),
                "losing_count": len(losing)
            }
        
        output = {
            "symbol": symbol,
            "action": action,
            "confidence": confidence,
            "data_days": len(prices),
            "backtest_periods": results,
            "note": "基于历史数据回测，仅供参考，不构成投资建议"
        }
        
        return json.dumps(output, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"evaluate_signal_performance 异常: {symbol}, 错误: {e}")
        return json.dumps({
            "error": True,
            "message": f"回测执行失败: {str(e)}",
            "symbol": symbol
        }, ensure_ascii=False, indent=2)


def _calculate_period_returns(prices: List[float], holding_days: int, action: str) -> List[float]:
    """
    计算指定持有期的收益率序列
    
    Args:
        prices: 价格序列（从旧到新）
        holding_days: 持有天数
        action: BUY/SELL/HOLD
    
    Returns:
        收益率序列
    """
    returns = []
    
    for i in range(len(prices) - holding_days):
        entry_price = prices[i]
        exit_price = prices[i + holding_days]
        
        if entry_price <= 0:
            continue
        
        if action == "BUY":
            ret = (exit_price - entry_price) / entry_price
        elif action == "SELL":
            ret = (entry_price - exit_price) / entry_price
        elif action == "HOLD":
            ret = (exit_price - entry_price) / entry_price
        else:
            continue
        
        returns.append(ret)
    
    return returns
