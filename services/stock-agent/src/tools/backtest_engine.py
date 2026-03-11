"""
回测引擎模块 - 量化回测核心引擎

功能：
- 因子打分与股票排序
- 持仓管理
- 样本外验证（训练集/测试集分割）
- 绩效计算集成
"""

import json
import logging
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


DEFAULT_CONFIG = {
    'position_ratio': 0.3,      # 仓位比例 30%
    'top_n': 10,                 # 持仓股票数量
    'rebalance_period': 20,      # 调仓周期（交易日）
    'cost_rate': 0.001,         # 交易成本千分之一
    'train_ratio': 0.7,         # 训练集比例
    'benchmark': '000300'       # 默认基准：沪深300
}


class Position:
    """持仓类"""
    
    def __init__(self, symbol: str, shares: int, avg_cost: float):
        self.symbol = symbol
        self.shares = shares
        self.avg_cost = avg_cost
    
    def update(self, shares: int, price: float):
        """更新持仓"""
        if shares > 0:
            total_cost = self.shares * self.avg_cost + shares * price
            self.shares += shares
            self.avg_cost = total_cost / self.shares if self.shares > 0 else 0
        else:
            self.shares += shares
            if self.shares < 0:
                self.shares = 0
    
    def to_dict(self) -> Dict:
        return {
            'symbol': self.symbol,
            'shares': self.shares,
            'avg_cost': self.avg_cost
        }


class Trade:
    """交易记录类"""
    
    def __init__(self, date: str, symbol: str, action: str, shares: int, price: float, cost: float):
        self.date = date
        self.symbol = symbol
        self.action = action  # 'buy' or 'sell'
        self.shares = shares
        self.price = price
        self.cost = cost
        self.amount = shares * price
        self.total = self.amount + cost
    
    def to_dict(self) -> Dict:
        return {
            'date': self.date,
            'symbol': self.symbol,
            'action': self.action,
            'shares': self.shares,
            'price': self.price,
            'cost': self.cost,
            'amount': self.amount,
            'total': self.total
        }


class BacktestEngine:
    """回测引擎类"""
    
    def __init__(self, config: Dict = None):
        self.config = {**DEFAULT_CONFIG, **(config or {})}
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.portfolio_values: List[Dict] = []
        self.current_cash = 1000000  # 初始资金100万
        self.initial_cash = 1000000
        
    def reset(self):
        """重置回测状态"""
        self.positions = {}
        self.trades = []
        self.portfolio_values = []
        self.current_cash = self.initial_cash
    
    def calculate_position_value(self, prices: Dict[str, float]) -> float:
        """计算持仓市值"""
        value = 0
        for symbol, position in self.positions.items():
            price = prices.get(symbol, position.avg_cost)
            value += position.shares * price
        return value
    
    def get_total_value(self, prices: Dict[str, float]) -> float:
        """获取总资产"""
        return self.current_cash + self.calculate_position_value(prices)
    
    def rebalance(self, date: str, target_stocks: List[Tuple[str, float]], prices: Dict[str, float],
                  stock_data: Dict = None, date_idx: int = 0, factor_weights: Dict = None):
        """
        调仓
        
        Args:
            date: 交易日期
            target_stocks: 目标持仓 [(symbol, score), ...]
            prices: 当前价格 {symbol: price}
            stock_data: 股票数据（用于计算持仓股得分）
            date_idx: 日期索引（用于计算持仓股得分）
            factor_weights: 因子权重（用于计算持仓股得分）
        """
        top_n = self.config.get('top_n', 10)
        position_ratio = self.config.get('position_ratio', 0.3)
        cost_rate = self.config.get('cost_rate', 0.001)
        
        # 得分阈值：持仓股得分低于此值时卖出
        SCORE_THRESHOLD = 0.3
        
        target_stocks = target_stocks[:top_n]
        target_symbols = set(s[0] for s in target_stocks)
        
        current_symbols = set(self.positions.keys())
        
        # 卖出逻辑：
        # 1) 不在目标列表的 → 卖出
        # 2) 持仓股得分低于阈值(0.3) → 卖出
        sell_symbols = current_symbols - target_symbols
        
        # 检查持仓股的得分，如果得分太低则卖出
        if stock_data and factor_weights and hasattr(self, 'positions') and self.positions:
            holding_scores = self._calculate_scores(stock_data, date_idx, factor_weights)
            for symbol in list(self.positions.keys()):
                if symbol in holding_scores:
                    score = holding_scores[symbol]
                    # 得分低于阈值，卖出
                    if score < SCORE_THRESHOLD and symbol in self.positions and self.positions[symbol].shares > 0:
                        sell_symbols.add(symbol)
                        logger.info(f"日期 {date}, 股票 {symbol} 得分 {score:.3f} < 阈值 {SCORE_THRESHOLD}, 触发卖出")
        
        for symbol in sell_symbols:
            if symbol in self.positions and self.positions[symbol].shares > 0:
                position = self.positions[symbol]
                price = prices.get(symbol, position.avg_cost)
                shares = position.shares
                amount = shares * price
                cost = amount * cost_rate
                
                if cost < self.current_cash:
                    self.current_cash -= cost
                    self.current_cash += amount
                    
                    self.trades.append(Trade(date, symbol, 'sell', shares, price, cost))
                    self.positions[symbol].shares = 0
        
        total_value = self.get_total_value(prices)
        target_value = total_value * position_ratio
        
        # 按得分比例分配资金
        if target_stocks:
            total_score = sum(score for _, score in target_stocks)
        else:
            total_score = 0
        
        for symbol, score in target_stocks:
            if symbol not in prices:
                continue
            
            price = prices[symbol]
            
            # 按得分比例分配资金
            if total_score > 0 and len(target_stocks) > 0:
                weight = score / total_score
            else:
                weight = 1.0 / len(target_stocks) if target_stocks else 0
            
            position_value = target_value * weight
            shares_to_buy = int(position_value / price / 100) * 100  # 整手100股
            
            if shares_to_buy <= 0:
                continue
                
            amount = shares_to_buy * price
            cost = amount * cost_rate
            
            total_cost = amount + cost
            
            if total_cost <= self.current_cash:
                self.current_cash -= total_cost
                
                if symbol in self.positions and self.positions[symbol].shares > 0:
                    self.positions[symbol].update(shares_to_buy, price)
                else:
                    self.positions[symbol] = Position(symbol, shares_to_buy, price)
                
                self.trades.append(Trade(date, symbol, 'buy', shares_to_buy, price, cost))
    
    def record_portfolio_value(self, date: str, prices: Dict[str, float]):
        """记录组合市值"""
        total_value = self.get_total_value(prices)
        position_value = self.calculate_position_value(prices)
        
        self.portfolio_values.append({
            'date': date,
            'total_value': total_value,
            'cash': self.current_cash,
            'position_value': position_value,
            'return': (total_value - self.initial_cash) / self.initial_cash
        })
    
    def run(
        self,
        dates: List[str],
        stock_data: Dict[str, Dict],  # {symbol: {'prices': [], 'factors': {}}}
        factor_weights: Dict[str, float],
        benchmark_prices: List[float] = None
    ) -> Dict[str, Any]:
        """
        运行回测
        
        Args:
            dates: 日期列表
            stock_data: 股票数据 {symbol: {'prices': [price], 'factors': {...}}}}
            factor_weights: 因子权重
            benchmark_prices: 基准价格序列
        
        Returns:
            回测结果
        """
        self.reset()
        
        rebalance_period = self.config.get('rebalance_period', 20)
        
        for i, date in enumerate(dates):
            current_prices = {}
            for symbol, data in stock_data.items():
                prices = data.get('prices', [])
                if i < len(prices):
                    current_prices[symbol] = prices[i]
            
            self.record_portfolio_value(date, current_prices)
            
            if i > 0 and i % rebalance_period == 0:
                scores = self._calculate_scores(stock_data, i, factor_weights)
                sorted_stocks = sorted(scores.items(), key=lambda x: x[1], reverse=True)
                logger.info(f"日期 {date}, 因子权重: {factor_weights}, 得分排序: {sorted_stocks[:3]}")
                # 传递额外参数用于持仓股得分检查和按得分比例分配仓位
                self.rebalance(date, sorted_stocks, current_prices, stock_data, i, factor_weights)
        
        return self._generate_results(dates, benchmark_prices)
    
    def _calculate_scores(
        self,
        stock_data: Dict[str, Dict],
        date_idx: int,
        factor_weights: Dict[str, float]
    ) -> Dict[str, float]:
        """计算股票综合得分 - 使用归一化因子分数"""
        if not stock_data:
            return {}
        
        # 调试：打印传入的因子权重
        logger.info(f"[得分计算] 日期索引={date_idx}, 因子权重={factor_weights}")
        
        # 测试：打印第一个股票的因子结构
        first_symbol = list(stock_data.keys())[0]
        
        # 第一步：对每个因子类别，计算每只股票的原始分数
        raw_category_scores = {cat: {} for cat in factor_weights.keys()}
        
        for symbol, data in stock_data.items():
            factors = data.get('factors', {})
            if not factors:
                continue
            
            for category, weight in factor_weights.items():
                if weight <= 0:
                    continue
                
                category_factors = factors.get(category, {})
                
                category_score = 0
                count = 0
                for factor_name, value in category_factors.items():
                    if value is None or value == 0:
                        continue
                    
                    direction = self._get_factor_direction(category, factor_name)
                    if direction == 'lower':
                        adjusted_value = -value  # 值越低越好
                    else:
                        adjusted_value = value
                    
                    category_score += adjusted_value
                    count += 1
                
                if count > 0:
                    raw_category_scores[category][symbol] = category_score / count
                else:
                    raw_category_scores[category][symbol] = 0
        
        # DEBUG: 打印原始分数
        logger.info(f"原始因子分数: {raw_category_scores}")
        
        # 调试：打印每个类别的权重和因子数量
        for category, weight in factor_weights.items():
            if weight > 0:
                raw_vals = raw_category_scores.get(category, {})
                logger.info(f"类别 {category}: 权重={weight}, 股票数={len(raw_vals)}, 值={raw_vals}")
        
        # 第二步：对每个因子类别进行归一化（Z-score或Min-Max）
        normalized_scores = {}
        
        for category in raw_category_scores:
            if not raw_category_scores[category]:
                continue
            
            values = list(raw_category_scores[category].values())
            if not values:
                continue
            
            min_val = min(values)
            max_val = max(values)
            logger.info(f"类别 {category}: min={min_val}, max={max_val}, values={values}")
            
            # 使用Min-Max归一化到0-1区间
            for symbol, raw_val in raw_category_scores[category].items():
                if max_val > min_val:
                    normalized = (raw_val - min_val) / (max_val - min_val)
                else:
                    normalized = 0.5
                
                weight = factor_weights.get(category, 0)
                if weight > 0:
                    logger.info(f"  类别 {category}: weight={weight}, normalized={normalized:.4f}, contribution={normalized * weight:.4f}")
                if symbol not in normalized_scores:
                    normalized_scores[symbol] = 0
                normalized_scores[symbol] += normalized * weight
        
        logger.info(f"归一化后得分: {normalized_scores}")
        
        # 调试：打印最终得分排序
        sorted_final = sorted(normalized_scores.items(), key=lambda x: x[1], reverse=True)
        logger.info(f"最终得分排序: {sorted_final}")
        
        return normalized_scores
    
    def _get_factor_direction(self, category: str, factor: str) -> str:
        """获取因子方向"""
        from .factors.registry import get_registry
        reg = get_registry()
        return reg.get_factor_direction(category, factor)
    
    def _generate_results(self, dates: List[str], benchmark_prices: List[float] = None) -> Dict:
        """生成回测结果"""
        if not self.portfolio_values:
            return {'error': '无回测数据'}
        
        returns = []
        for i in range(1, len(self.portfolio_values)):
            prev_value = self.portfolio_values[i-1]['total_value']
            curr_value = self.portfolio_values[i]['total_value']
            daily_return = (curr_value - prev_value) / prev_value if prev_value > 0 else 0
            returns.append(daily_return)
        
        from .performance_metrics import calculate_performance
        
        result = {
            'config': self.config,
            'initial_cash': self.initial_cash,
            'final_value': self.portfolio_values[-1]['total_value'] if self.portfolio_values else self.initial_cash,
            'total_return': (self.portfolio_values[-1]['total_value'] - self.initial_cash) / self.initial_cash if self.portfolio_values else 0,
            'positions': {s: p.to_dict() for s, p in self.positions.items() if p.shares > 0},
            'trades': [t.to_dict() for t in self.trades],
            'portfolio_values': self.portfolio_values,
            'daily_returns': returns
        }
        
        if benchmark_prices and len(benchmark_prices) >= len(returns) + 1:
            benchmark_returns = []
            for i in range(1, len(benchmark_prices)):
                br = (benchmark_prices[i] - benchmark_prices[i-1]) / benchmark_prices[i-1]
                benchmark_returns.append(br)
            result['benchmark_returns'] = benchmark_returns
        
        return result


def split_train_test(dates: List[str], stock_data: Dict, train_ratio: float = 0.7) -> Tuple[Dict, Dict]:
    """
    分割训练集和测试集
    
    Args:
        dates: 日期列表
        stock_data: 股票数据
        train_ratio: 训练集比例
    
    Returns:
        (train_data, test_data)
    """
    n = len(dates)
    split_idx = int(n * train_ratio)
    
    train_dates = dates[:split_idx]
    test_dates = dates[split_idx:]
    
    train_data = {symbol: {} for symbol in stock_data}
    test_data = {symbol: {} for symbol in stock_data}
    
    for symbol, data in stock_data.items():
        prices = data.get('prices', [])
        
        if len(prices) >= split_idx:
            train_data[symbol]['prices'] = prices[:split_idx]
            test_data[symbol]['prices'] = prices[split_idx:]
            train_data[symbol]['factors'] = data.get('factors', {})
            test_data[symbol]['factors'] = data.get('factors', {})
    
    return {
        'dates': train_dates,
        'stock_data': train_data
    }, {
        'dates': test_dates,
        'stock_data': test_data
    }


@tool
def run_backtest(
    symbol_list: str,
    kline_data_dict: str,
    factor_weights: str,
    config: str = "{}"
) -> str:
    """
    运行回测
    
    输入：
    - symbol_list: 股票代码列表 (JSON格式的List[str])
    - kline_data_dict: K线数据字典 {symbol: [price_list]} (JSON格式)
    - factor_weights: 因子权重 {category: weight} (JSON格式)
    - config: 回测配置 (JSON格式，可选)
    
    返回：
    JSON格式的回测结果
    """
    try:
        symbols = json.loads(symbol_list) if isinstance(symbol_list, str) else symbol_list
        kline_dict = json.loads(kline_data_dict) if isinstance(kline_data_dict, str) else kline_data_dict
        weights = json.loads(factor_weights) if isinstance(factor_weights, str) else factor_weights
        cfg = json.loads(config) if isinstance(config, str) else config
        
        stock_data = {}
        dates = []
        
        for symbol in symbols:
            if symbol not in kline_dict:
                continue
            
            klines = kline_dict[symbol]
            if not klines or len(klines) < 60:
                continue
            
            prices = []
            for kline in klines:
                if isinstance(kline, dict):
                    prices.append(float(kline.get('close', 0)))
                else:
                    prices.append(float(kline))
            
            if not dates:
                dates = [f"2024-{i//20+1:02d}-{i%20+1:02d}" for i in range(len(prices))]
            
            stock_data[symbol] = {
                'prices': prices,
                'factors': {}
            }
        
        if not stock_data:
            return json.dumps({
                'error': '股票数据不足'
            }, ensure_ascii=False, indent=2)
        
        engine = BacktestEngine(cfg)
        result = engine.run(dates, stock_data, weights)
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"回测失败: {e}")
        return json.dumps({
            'error': f'回测失败: {str(e)}'
        }, ensure_ascii=False, indent=2)


@tool
def run_backtest_with_validation(
    symbol_list: str,
    kline_data_dict: str,
    factor_weights: str,
    config: str = "{}"
) -> str:
    """
    运行带样本外验证的回测
    
    输入：
    - symbol_list: 股票代码列表 (JSON格式的List[str])
    - kline_data_dict: K线数据字典 {symbol: [price_list]} (JSON格式)
    - factor_weights: 因子权重 {category: weight} (JSON格式)
    - config: 回测配置 (JSON格式，可选)
    
    返回：
    JSON格式的回测结果，包含样本内和样本外绩效
    """
    try:
        symbols = json.loads(symbol_list) if isinstance(symbol_list, str) else symbol_list
        kline_dict = json.loads(kline_data_dict) if isinstance(kline_data_dict, str) else kline_data_dict
        weights = json.loads(factor_weights) if isinstance(factor_weights, str) else factor_weights
        cfg = json.loads(config) if isinstance(config, str) else config
        
        train_ratio = cfg.get('train_ratio', 0.7)
        
        stock_data = {}
        dates = []
        
        for symbol in symbols:
            if symbol not in kline_dict:
                continue
            
            klines = kline_dict[symbol]
            if not klines or len(klines) < 120:
                continue
            
            prices = []
            for kline in klines:
                if isinstance(kline, dict):
                    prices.append(float(kline.get('close', 0)))
                else:
                    prices.append(float(kline))
            
            if not dates:
                dates = [f"2024-{i//20+1:02d}-{i%20+1:02d}" for i in range(len(prices))]
            
            stock_data[symbol] = {
                'prices': prices,
                'factors': {}
            }
        
        if not stock_data:
            return json.dumps({
                'error': '股票数据不足'
            }, ensure_ascii=False, indent=2)
        
        train, test = split_train_test(dates, stock_data, train_ratio)
        
        engine = BacktestEngine(cfg)
        
        train_result = engine.run(train['dates'], train['stock_data'], weights)
        
        engine.reset()
        test_result = engine.run(test['dates'], test['stock_data'], weights)
        
        full_result = {
            'train': {
                'dates': train['dates'],
                'period': f"{train['dates'][0]} ~ {train['dates'][-1]}",
                'final_value': train_result.get('final_value', 0),
                'total_return': train_result.get('total_return', 0),
                'trades_count': len(train_result.get('trades', []))
            },
            'test': {
                'dates': test['dates'],
                'period': f"{test['dates'][0]} ~ {test['dates'][-1]}",
                'final_value': test_result.get('final_value', 0),
                'total_return': test_result.get('total_return', 0),
                'trades_count': len(test_result.get('trades', []))
            },
            'comparison': {
                'train_return': train_result.get('total_return', 0),
                'test_return': test_result.get('total_return', 0),
                'overfitting_risk': '高' if train_result.get('total_return', 0) > test_result.get('total_return', 0) * 2 else '低'
            }
        }
        
        return json.dumps(full_result, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"回测失败: {e}")
        return json.dumps({
            'error': f'回测失败: {str(e)}'
        }, ensure_ascii=False, indent=2)
