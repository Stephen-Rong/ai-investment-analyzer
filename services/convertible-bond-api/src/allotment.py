"""
配售套利策略模块
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import pandas as pd
from .config import get_config


@dataclass
class AllotmentOpportunity:
    """配售机会"""
    bond_symbol: str
    bond_name: str
    stock_symbol: str
    stock_name: str
    allotment_date: str
    listing_date: str
    bond_price_estimate: float
    allotment_ratio: float
    expected_return: float
    risk_level: str
    rights_per_100yuan: float = 0  # 百元股票含权（元）
    reason: str = ""


class AllotmentStrategy:
    """配售套利策略"""

    def __init__(self, config_path: str = None):
        self.config = get_config(config_path)
        self.strategy_config = self.config.allotment

    def calculate_allotment_ratio(
        self,
        bond_face_value: float,
        allotment_per_share: float,
        stock_price: float
    ) -> float:
        """计算配售比例（每股获配金额/股价）"""
        return allotment_per_share / stock_price

    def calculate_expected_return(
        self,
        bond_listing_price: float,
        stock_purchase_price: float,
        allotment_ratio: float,
        commission: float = 0.001
    ) -> float:
        """计算配售预期收益率
        收益 = (转债上市价 - 面值) × 配售比例 - 股票买入手续费 - 股票卖出手续费
        收益率 = 收益 / (股票买入价 × 配售比例)
        """
        bond_profit = (bond_listing_price - 100) * allotment_ratio
        stock_commission = stock_purchase_price * allotment_ratio * commission * 2

        net_profit = bond_profit - stock_commission
        investment = stock_purchase_price * allotment_ratio

        if investment > 0:
            return net_profit / investment * 100
        return 0

    def calculate_stock_stop_loss(
        self,
        purchase_price: float,
        stop_loss_percent: float = None
    ) -> float:
        """计算止损价"""
        if stop_loss_percent is None:
            stop_loss_percent = self.strategy_config.get('stock_stop_loss', 5)
        return purchase_price * (1 - stop_loss_percent / 100)

    def find_allotment_opportunities(
        self,
        allotment_df: pd.DataFrame,
        stock_data: Dict[str, pd.DataFrame]
    ) -> List[AllotmentOpportunity]:
        """查找配售机会（只筛选未来配售的转债）"""
        from datetime import datetime, timedelta

        opportunities = []
        today = datetime.now().strftime('%Y-%m-%d')

        for _, row in allotment_df.iterrows():
            bond_symbol = row.get('债券代码', '')
            bond_name = row.get('债券简称', '')
            stock_symbol = row.get('正股代码', '')
            stock_name = row.get('正股简称', '')
            allotment_date = row.get('配售日', '')
            listing_date = row.get('上市日', '')

            # 跳过没有配售日期或配售日期已过的转债
            if not allotment_date or allotment_date == '':
                continue
            try:
                allot_date = pd.to_datetime(allotment_date)
                today_dt = pd.to_datetime(today)
                if allot_date < today_dt:
                    continue  # 配售日已过
            except:
                continue

            # 跳过没有正股代码的转债
            if not bond_symbol or not stock_symbol:
                continue

            # 转换数据类型，处理None和字符串
            current_price_raw = row.get('正股价', 0)
            current_price = float(current_price_raw) if current_price_raw is not None and current_price_raw != '' else 0

            allotment_per_share_raw = row.get('每股获配面值')
            allotment_per_share = float(allotment_per_share_raw) if allotment_per_share_raw is not None and allotment_per_share_raw != '' else 0

            # 获取预估上市价（从config读取）
            config = get_config()
            default_listing_price = config.get('bond_progress.bond_listing_price_estimate', 135)
            
            bond_price_estimate_raw = row.get('预估上市价', default_listing_price)
            bond_price_estimate = float(bond_price_estimate_raw) if bond_price_estimate_raw is not None and bond_price_estimate_raw != '' else default_listing_price

            if current_price <= 0:
                continue

            ratio = self.calculate_allotment_ratio(100, allotment_per_share, current_price)

            # 计算百元股票含权（元）= 每股获配面值 / 股价 * 100
            rights_per_100yuan = (allotment_per_share / current_price * 100) if current_price > 0 and allotment_per_share > 0 else 0

            expected_return = self.calculate_expected_return(
                bond_price_estimate,
                current_price,
                ratio
            )

            min_return = self.strategy_config.get('min_return', 2)
            if expected_return < min_return:
                continue

            risk_level = self._assess_risk(stock_symbol, stock_data)

            opportunity = AllotmentOpportunity(
                bond_symbol=bond_symbol,
                bond_name=bond_name,
                stock_symbol=stock_symbol,
                stock_name=stock_name,
                allotment_date=allotment_date,
                listing_date=listing_date,
                bond_price_estimate=bond_price_estimate,
                allotment_ratio=ratio,
                expected_return=expected_return,
                risk_level=risk_level,
                rights_per_100yuan=rights_per_100yuan,
                reason=f"预期收益率 {expected_return:.2f}%，百元含权 {rights_per_100yuan:.2f}元"
            )
            opportunities.append(opportunity)

        opportunities.sort(key=lambda x: x.expected_return, reverse=True)
        return opportunities

    def _assess_risk(
        self,
        stock_symbol: str,
        stock_data: Dict[str, pd.DataFrame]
    ) -> str:
        """评估风险等级"""
        if stock_symbol not in stock_data:
            return "未知"

        df = stock_data[stock_symbol]
        if df.empty:
            return "未知"

        recent_df = df.tail(20)
        price_change = (recent_df['close'].iloc[-1] - recent_df['close'].iloc[0]) / recent_df['close'].iloc[0] * 100

        if price_change > 10:
            return "高"  # 短期涨幅过大
        elif price_change > 5:
            return "中"
        else:
            return "低"

    def get_trading_plan(
        self,
        opportunity: AllotmentOpportunity
    ) -> Dict[str, str]:
        """生成交易计划"""
        today = datetime.now().strftime('%Y-%m-%d')

        return {
            'today': today,
            'buy_stock_date': today,
            'buy_stock_symbol': opportunity.stock_symbol,
            'buy_stock_price': 'T日收盘价或次日开盘价',
            'allotment_date': opportunity.allotment_date,
            'sell_stock_date': f"{opportunity.allotment_date} 开盘",
            'sell_stock_reason': '配售完成，卖出正股',
            'sell_bond_date': f"{opportunity.listing_date} 开盘",
            'sell_bond_reason': '上市首日卖出',
            'stop_loss_price': f"正股亏损达{self.strategy_config.get('stock_stop_loss', 5)}%止损"
        }

    def filter_opportunities(
        self,
        opportunities: List[AllotmentOpportunity],
        min_return: float = None,
        max_risk: str = None
    ) -> List[AllotmentOpportunity]:
        """筛选配售机会"""
        if min_return is None:
            min_return = self.strategy_config.get('min_return', 2)
        if max_risk is None:
            max_risk = '高'

        risk_levels = {'低': 0, '中': 1, '高': 2, '未知': 3}
        max_risk_level = risk_levels.get(max_risk, 2)

        filtered = [
            o for o in opportunities
            if o.expected_return >= min_return and risk_levels.get(o.risk_level, 3) <= max_risk_level
        ]

        return filtered


def run_allotment_analysis(
    allotment_df: pd.DataFrame,
    stock_data: Dict[str, pd.DataFrame]
) -> Dict[str, Any]:
    """运行配售分析"""
    strategy = AllotmentStrategy()
    opportunities = strategy.find_allotment_opportunities(allotment_df, stock_data)
    filtered = strategy.filter_opportunities(opportunities)

    return {
        'opportunities': filtered,
        'total_count': len(opportunities),
        'qualified_count': len(filtered),
        'run_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
