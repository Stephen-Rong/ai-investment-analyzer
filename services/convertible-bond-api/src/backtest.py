"""
回测模块
支持双低轮动和配售套利的历史回测
"""
import os
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
import pandas as pd
import numpy as np


@dataclass
class BacktestResult:
    """回测结果"""
    strategy_name: str
    start_date: str
    end_date: str
    initial_capital: float
    final_capital: float
    total_return: float
    annual_return: float
    max_drawdown: float
    win_rate: float
    total_trades: int
    profitable_trades: int
    losing_trades: int
    avg_win: float
    avg_loss: float
    trade_history: List[Dict] = field(default_factory=list)
    monthly_returns: Dict[str, float] = field(default_factory=dict)


class DualLowBacktest:
    """双低轮动回测"""

    def __init__(
        self,
        initial_capital: float = 100000,
        commission: float = 0.001,
        holding_count: int = 10,
        rotation_period: int = 14,
        price_threshold: float = 130,
        premium_threshold: float = 30
    ):
        self.initial_capital = initial_capital
        self.commission = commission
        self.holding_count = holding_count
        self.rotation_period = rotation_period
        self.price_threshold = price_threshold
        self.premium_threshold = premium_threshold

    def run(
        self,
        bonds_df: pd.DataFrame,
        start_date: str,
        end_date: str
    ) -> BacktestResult:
        """运行回测"""
        df = bonds_df.copy()
        df['date'] = pd.to_datetime(df['date'])
        df = df[(df['date'] >= start_date) & (df['date'] <= end_date)]

        if df.empty:
            return self._empty_result(start_date, end_date)

        capital = self.initial_capital
        positions = []
        trade_history = []
        peak_capital = capital
        max_drawdown = 0

        dates = sorted(df['date'].unique())

        for i, date in enumerate(dates):
            day_data = df[df['date'] == date].copy()

            if i % self.rotation_period == 0:
                positions = self._select_bonds(day_data)

            if positions:
                for pos in positions:
                    bond_data = day_data[day_data['code'] == pos['code']]
                    if not bond_data.empty:
                        current_price = bond_data['close'].iloc[0]
                        pos['price'] = current_price

                pnl = self._calculate_pnl(positions)
                capital += pnl

                if pnl != 0:
                    trade_history.append({
                        'date': str(date.date()),
                        'pnl': pnl,
                        'positions': len(positions)
                    })

            peak_capital = max(peak_capital, capital)
            drawdown = (peak_capital - capital) / peak_capital
            max_drawdown = max(max_drawdown, drawdown)

        total_return = (capital - self.initial_capital) / self.initial_capital * 100
        trades = [t for t in trade_history if t['pnl'] != 0]
        wins = [t for t in trades if t['pnl'] > 0]
        losses = [t for t in trades if t['pnl'] < 0]

        return BacktestResult(
            strategy_name="双低轮动",
            start_date=start_date,
            end_date=end_date,
            initial_capital=self.initial_capital,
            final_capital=capital,
            total_return=total_return,
            annual_return=total_return / max(1, len(dates) / 252) * 100,
            max_drawdown=max_drawdown * 100,
            win_rate=len(wins) / max(1, len(trades)) * 100,
            total_trades=len(trades),
            profitable_trades=len(wins),
            losing_trades=len(losses),
            avg_win=sum(w['pnl'] for w in wins) / max(1, len(wins)),
            avg_loss=sum(l['pnl'] for l in losses) / max(1, len(losses)),
            trade_history=trade_history
        )

    def _select_bonds(self, df: pd.DataFrame) -> List[Dict]:
        """选择双低债券"""
        df = df[
            (df['close'] <= self.price_threshold) &
            (df['premium_rate'] <= self.premium_threshold)
        ]
        df['dual_low'] = df['close'] + df['premium_rate'] * 100
        df = df.sort_values('dual_low').head(self.holding_count)

        return [{'code': row['code'], 'name': row['name']} for _, row in df.iterrows()]

    def _calculate_pnl(self, positions: List[Dict]) -> float:
        """计算盈亏"""
        return sum(pos.get('pnl', 0) for pos in positions)

    def _empty_result(self, start_date: str, end_date: str) -> BacktestResult:
        return BacktestResult(
            strategy_name="双低轮动",
            start_date=start_date,
            end_date=end_date,
            initial_capital=self.initial_capital,
            final_capital=self.initial_capital,
            total_return=0,
            annual_return=0,
            max_drawdown=0,
            win_rate=0,
            total_trades=0,
            profitable_trades=0,
            losing_trades=0,
            avg_win=0,
            avg_loss=0
        )


class AllotmentBacktest:
    """配售套利回测"""

    def __init__(
        self,
        initial_capital: float = 100000,
        commission: float = 0.001,
        stop_loss: float = 0.05,
        min_return: float = 0.02
    ):
        self.initial_capital = initial_capital
        self.commission = commission
        self.stop_loss = stop_loss
        self.min_return = min_return

    def run(
        self,
        allotment_history: pd.DataFrame,
        start_date: str,
        end_date: str
    ) -> BacktestResult:
        """运行配售回测"""
        if allotment_history.empty:
            return self._empty_result(start_date, end_date)

        capital = self.initial_capital
        trade_history = []
        peak_capital = capital
        max_drawdown = 0

        for _, row in allotment_history.iterrows():
            listing_date = str(row.get('listing_date', ''))
            if listing_date < start_date or listing_date > end_date:
                continue

            expected_return = row.get('expected_return', 0) / 100
            if expected_return < self.min_return:
                continue

            pnl = expected_return * capital * 0.1
            capital += pnl

            trade_history.append({
                'date': listing_date,
                'bond': row.get('bond_name', ''),
                'stock': row.get('stock_name', ''),
                'pnl': pnl,
                'return': expected_return * 100
            })

            peak_capital = max(peak_capital, capital)
            drawdown = (peak_capital - capital) / peak_capital
            max_drawdown = max(max_drawdown, drawdown)

        total_return = (capital - self.initial_capital) / self.initial_capital * 100
        wins = [t for t in trade_history if t['pnl'] > 0]

        return BacktestResult(
            strategy_name="配售套利",
            start_date=start_date,
            end_date=end_date,
            initial_capital=self.initial_capital,
            final_capital=capital,
            total_return=total_return,
            annual_return=0,
            max_drawdown=max_drawdown * 100,
            win_rate=len(wins) / max(1, len(trade_history)) * 100,
            total_trades=len(trade_history),
            profitable_trades=len(wins),
            losing_trades=len(trade_history) - len(wins),
            avg_win=sum(w['pnl'] for w in wins) / max(1, len(wins)),
            avg_loss=0,
            trade_history=trade_history
        )

    def _empty_result(self, start_date: str, end_date: str) -> BacktestResult:
        return BacktestResult(
            strategy_name="配售套利",
            start_date=start_date,
            end_date=end_date,
            initial_capital=self.initial_capital,
            final_capital=self.initial_capital,
            total_return=0,
            annual_return=0,
            max_drawdown=0,
            win_rate=0,
            total_trades=0,
            profitable_trades=0,
            losing_trades=0,
            avg_win=0,
            avg_loss=0
        )


def run_backtest(
    bonds_data: pd.DataFrame = None,
    allotment_data: pd.DataFrame = None,
    start_date: str = "2020-01-01",
    end_date: str = "2024-12-31",
    initial_capital: float = 100000
) -> Dict[str, Any]:
    """运行完整回测"""
    results = {}

    if bonds_data is not None:
        print("运行双低轮动回测...")
        dual_low = DualLowBacktest(initial_capital=initial_capital)
        results['dual_low'] = dual_low.run(bonds_data, start_date, end_date)

    if allotment_data is not None:
        print("运行配售套利回测...")
        allotment = AllotmentBacktest(initial_capital=initial_capital)
        results['allotment'] = allotment.run(allotment_data, start_date, end_date)

    return results


def print_backtest_summary(results: Dict[str, BacktestResult]):
    """打印回测摘要"""
    for name, result in results.items():
        print(f"\n{'='*60}")
        print(f"{result.strategy_name} 回测结果")
        print(f"{'='*60}")
        print(f"回测期间: {result.start_date} ~ {result.end_date}")
        print(f"初始资金: ¥{result.initial_capital:,.0f}")
        print(f"最终资金: ¥{result.final_capital:,.0f}")
        print(f"总收益率: {result.total_return:.2f}%")
        print(f"年化收益率: {result.annual_return:.2f}%")
        print(f"最大回撤: {result.max_drawdown:.2f}%")
        print(f"胜率: {result.win_rate:.1f}%")
        print(f"总交易次数: {result.total_trades}")
        print(f"盈利次数: {result.profitable_trades}")
        print(f"亏损次数: {result.losing_trades}")
