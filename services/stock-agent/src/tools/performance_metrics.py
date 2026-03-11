"""
绩效指标计算模块 - 计算策略绩效指标和可视化数据

功能：
- 计算收益指标（累计、年化、超额收益）
- 计算风险指标（最大回撤、波动率、下行风险）
- 计算风险调整收益（Sharpe、Sortino、Calmar）
- 生成可视化数据（资金曲线、回撤曲线、月度收益）
"""

import json
import logging
from typing import Dict, List, Any, Optional
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def safe_float(value, default=0.0):
    """安全转换为浮点数"""
    if value is None or value == '-' or value == '' or value == 'nan':
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def calculate_cumulative_returns(prices: List[float]) -> List[float]:
    """计算累计收益率序列"""
    if not prices or len(prices) < 2:
        return []
    
    returns = []
    initial = prices[0]
    for price in prices:
        if initial > 0:
            cumulative = (price - initial) / initial
            returns.append(cumulative)
        else:
            returns.append(0.0)
    return returns


def calculate_daily_returns(prices: List[float]) -> List[float]:
    """计算日收益率序列"""
    if not prices or len(prices) < 2:
        return []
    
    returns = []
    for i in range(1, len(prices)):
        if prices[i-1] > 0:
            daily_return = (prices[i] - prices[i-1]) / prices[i-1]
            returns.append(daily_return)
        else:
            returns.append(0.0)
    return returns


def calculate_max_drawdown(returns: List[float]) -> float:
    """计算最大回撤"""
    if not returns:
        return 0.0
    
    cumulative = [1.0]
    for r in returns:
        cumulative.append(cumulative[-1] * (1 + r))
    
    max_dd = 0.0
    peak = cumulative[0]
    
    for value in cumulative:
        if value > peak:
            peak = value
        dd = (peak - value) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd
    
    return -max_dd


def calculate_volatility(returns: List[float], annualize: bool = True) -> float:
    """计算波动率"""
    if not returns or len(returns) < 2:
        return 0.0
    
    import numpy as np
    vol = np.std(returns)
    
    if annualize:
        vol = vol * (252 ** 0.5)  # 年化波动率
    
    return vol


def calculate_sharpe_ratio(returns: List[float], risk_free_rate: float = 0.03) -> float:
    """计算夏普比率"""
    if not returns or len(returns) < 2:
        return 0.0
    
    import numpy as np
    
    mean_return = np.mean(returns)
    std_return = np.std(returns)
    
    if std_return == 0:
        return 0.0
    
    # 年化
    annual_return = mean_return * 252
    annual_vol = std_return * (252 ** 0.5)
    
    sharpe = (annual_return - risk_free_rate) / annual_vol
    
    return sharpe


def calculate_sortino_ratio(returns: List[float], risk_free_rate: float = 0.03) -> float:
    """计算索提诺比率"""
    if not returns or len(returns) < 2:
        return 0.0
    
    import numpy as np
    
    mean_return = np.mean(returns)
    
    # 下行波动率
    negative_returns = [r for r in returns if r < 0]
    if not negative_returns:
        return 0.0
    
    downside_std = np.std(negative_returns)
    
    if downside_std == 0:
        return 0.0
    
    # 年化
    annual_return = mean_return * 252
    downside_vol = downside_std * (252 ** 0.5)
    
    sortino = (annual_return - risk_free_rate) / downside_vol
    
    return sortino


def calculate_calmar_ratio(returns: List[float]) -> float:
    """计算卡玛比率（收益/最大回撤）"""
    if not returns:
        return 0.0
    
    import numpy as np
    
    # 年化收益率
    annual_return = np.mean(returns) * 252
    
    # 最大回撤
    max_dd = calculate_max_drawdown(returns)
    
    if max_dd == 0:
        return 0.0
    
    calmar = annual_return / abs(max_dd)
    
    return calmar


def calculate_win_rate(returns: List[float]) -> float:
    """计算胜率"""
    if not returns:
        return 0.0
    
    wins = sum(1 for r in returns if r > 0)
    return wins / len(returns)


def calculate_profit_loss_ratio(returns: List[float]) -> float:
    """计算盈亏比"""
    if not returns:
        return 0.0
    
    gains = [r for r in returns if r > 0]
    losses = [abs(r) for r in returns if r < 0]
    
    if not gains or not losses:
        return 0.0
    
    avg_gain = sum(gains) / len(gains)
    avg_loss = sum(losses) / len(losses)
    
    if avg_loss == 0:
        return 0.0
    
    return avg_gain / avg_loss


def calculate_turnover(trades: List[Dict]) -> float:
    """计算换手率"""
    if not trades:
        return 0.0
    
    total_volume = sum(trade.get('volume', 0) for trade in trades)
    # 简化计算：假设每年252个交易日
    # 实际应该根据持仓天数计算
    annual_turnover = total_volume / len(trades) if trades else 0
    
    return annual_turnover


def generate_cumulative_curve(returns: List[float]) -> List[Dict]:
    """生成累计收益曲线数据"""
    if not returns:
        return []
    
    curve = []
    cumulative = 1.0
    
    for i, r in enumerate(returns):
        cumulative = cumulative * (1 + r)
        curve.append({
            'day': i + 1,
            'value': cumulative,
            'return': cumulative - 1
        })
    
    return curve


def generate_drawdown_curve(prices: List[float]) -> List[Dict]:
    """生成回撤曲线数据"""
    if not prices or len(prices) < 2:
        return []
    
    curve = []
    peak = prices[0]
    
    for i, price in enumerate(prices):
        if price > peak:
            peak = price
        drawdown = (peak - price) / peak if peak > 0 else 0
        curve.append({
            'day': i + 1,
            'drawdown': -drawdown
        })
    
    return curve


def generate_monthly_returns(returns: List[float], dates: List[str] = None) -> Dict[str, float]:
    """生成月度收益数据"""
    if not returns:
        return {}
    
    # 简化：按天数分割
    # 实际应该按月份分割
    monthly = {}
    
    num_months = len(returns) // 20 + 1  # 假设每月约20个交易日
    
    for month in range(num_months):
        start = month * 20
        end = min((month + 1) * 20, len(returns))
        
        if start >= len(returns):
            break
        
        month_returns = returns[start:end]
        
        if month_returns:
            month_return = 1.0
            for r in month_returns:
                month_return *= (1 + r)
            
            monthly[f'2024-{(month % 12) + 1:02d}'] = month_return - 1
    
    return monthly


@tool
def calculate_performance(
    portfolio_returns: str,
    benchmark_returns: str = "[]",
    trades: str = "[]"
) -> str:
    """
    计算策略绩效指标
    
    输入：
    - portfolio_returns: 策略日收益率列表 (JSON格式的List[float])
    - benchmark_returns: 基准日收益率列表 (JSON格式的List[float]，可选)
    - trades: 交易记录列表 (JSON格式的List[Dict]，可选)
    
    返回：
    JSON格式的绩效指标报告
    """
    try:
        # 解析输入
        returns = json.loads(portfolio_returns) if isinstance(portfolio_returns, str) else portfolio_returns
        benchmark = json.loads(benchmark_returns) if isinstance(benchmark_returns, str) else benchmark_returns
        trade_list = json.loads(trades) if isinstance(trades, str) else trades
        
        if not returns:
            return json.dumps({
                "error": "收益率数据不能为空"
            }, ensure_ascii=False, indent=2)
        
        import numpy as np
        
        # ==================== 收益指标 ====================
        total_return = np.prod([1 + r for r in returns]) - 1
        annual_return = (1 + total_return) ** (252 / len(returns)) - 1 if len(returns) > 0 else 0
        
        # 超额收益
        excess_return = 0.0
        if benchmark and len(benchmark) == len(returns):
            benchmark_total = np.prod([1 + r for r in benchmark]) - 1
            excess_return = total_return - benchmark_total
        
        # ==================== 风险指标 ====================
        max_drawdown = calculate_max_drawdown(returns)
        volatility = calculate_volatility(returns, annualize=True)
        
        # 下行风险
        negative_returns = [r for r in returns if r < 0]
        downside_risk = np.std(negative_returns) * (252 ** 0.5) if negative_returns else 0.0
        
        # ==================== 风险调整收益 ====================
        sharpe_ratio = calculate_sharpe_ratio(returns)
        sortino_ratio = calculate_sortino_ratio(returns)
        calmar_ratio = calculate_calmar_ratio(returns)
        
        # ==================== 交易指标 ====================
        win_rate = calculate_win_rate(returns)
        profit_loss_ratio = calculate_profit_loss_ratio(returns)
        turnover = calculate_turnover(trade_list) if trade_list else 0.0
        
        # ==================== 可视化数据 ====================
        # 生成假设的价格序列用于曲线计算
        prices = [1.0]
        for r in returns:
            prices.append(prices[-1] * (1 + r))
        
        cumulative_curve = generate_cumulative_curve(returns)
        drawdown_curve = generate_drawdown_curve(prices)
        monthly_returns = generate_monthly_returns(returns)
        
        # 构建结果
        result = {
            "returns": {
                "total_return": round(total_return, 4),
                "annualized_return": round(annual_return, 4),
                "excess_return": round(excess_return, 4) if excess_return != 0 else None
            },
            "risk": {
                "max_drawdown": round(max_drawdown, 4),
                "volatility": round(volatility, 4),
                "downside_risk": round(downside_risk, 4)
            },
            "risk_adjusted": {
                "sharpe_ratio": round(sharpe_ratio, 2),
                "sortino_ratio": round(sortino_ratio, 2),
                "calmar_ratio": round(calmar_ratio, 2)
            },
            "trading": {
                "win_rate": round(win_rate, 2),
                "profit_loss_ratio": round(profit_loss_ratio, 2),
                "turnover": round(turnover, 2) if turnover > 0 else None,
                "total_trades": len(trade_list) if trade_list else 0
            },
            "visualization": {
                "cumulative_curve": cumulative_curve,
                "drawdown_curve": drawdown_curve,
                "monthly_returns": monthly_returns
            },
            "summary": {
                "total_days": len(returns),
                "winning_days": sum(1 for r in returns if r > 0),
                "losing_days": sum(1 for r in returns if r < 0)
            }
        }
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except json.JSONDecodeError as e:
        return json.dumps({
            "error": f"JSON解析失败: {str(e)}"
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"绩效计算失败: {e}")
        return json.dumps({
            "error": f"绩效计算失败: {str(e)}"
        }, ensure_ascii=False, indent=2)


@tool
def calculate_performance_with_price(
    prices: str,
    benchmark_prices: str = "[]",
    trades: str = "[]"
) -> str:
    """
    使用价格数据计算策略绩效指标（更常用）
    
    输入：
    - prices: 策略价格序列 (JSON格式的List[float])
    - benchmark_prices: 基准价格序列 (JSON格式的List[float]，可选)
    - trades: 交易记录列表 (JSON格式的List[Dict]，可选)
    
    返回：
    JSON格式的绩效指标报告
    """
    try:
        # 解析输入
        price_list = json.loads(prices) if isinstance(prices, str) else prices
        benchmark = json.loads(benchmark_prices) if isinstance(benchmark_prices, str) else benchmark_prices
        trade_list = json.loads(trades) if isinstance(trades, str) else trades
        
        if not price_list or len(price_list) < 2:
            return json.dumps({
                "error": "价格数据不足，需要至少2个数据点"
            }, ensure_ascii=False, indent=2)
        
        # 计算收益率
        returns = calculate_daily_returns(price_list)
        benchmark_returns = calculate_daily_returns(benchmark) if benchmark else []
        
        # 复用已有的计算逻辑
        return calculate_performance.invoke(
            portfolio_returns=json.dumps(returns),
            benchmark_returns=json.dumps(benchmark_returns) if benchmark_returns else "[]",
            trades=json.dumps(trade_list) if trade_list else "[]"
        )
        
    except Exception as e:
        logger.error(f"价格数据绩效计算失败: {e}")
        return json.dumps({
            "error": f"绩效计算失败: {str(e)}"
        }, ensure_ascii=False, indent=2)
