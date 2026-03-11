"""
双低轮动策略模块
支持 AKShare 和 集思录数据源
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Any
import pandas as pd
from .config import get_config


FIELD_MAPPING = {
    'jsl': {  # 集思录（通过AKShare）
        'price': 'price',
        'amount': 'amount',
        'premium_rate': 'premium_rate',
        'conversion_value': 'conversion_value',
        'name': 'name',
        'code': 'code',
    },
    'akshare': {
        'price': 'price',
        'amount': 'amount',
        'premium_rate': 'premium_rate',
        'conversion_value': 'conversion_value',
        'name': 'name',
        'code': 'code',
    },
    'eastmoney': {
        'price': 'price',
        'amount': 'amount',
        'premium_rate': 'premium_rate',
        'conversion_value': 'conversion_value',
        'name': 'name',
        'code': 'code',
    },
    'jisilu': {
        'price': 'price',
        'amount': 'amount',
        'premium_rate': 'premium_rt',
        'conversion_value': 'conv_value',
        'name': 'bond_nm',
        'code': 'bond_id',
    }
}


@dataclass
class BondSelection:
    """债券选择结果"""
    symbol: str
    name: str
    price: float
    premium_rate: float
    dual_low_value: float
    amount: float
    conversion_value: float
    remaining_years: float
    reason: str = ""


class DualLowStrategy:
    """双低轮动策略"""

    def __init__(self, config_path: str = None, data_source: str = 'akshare'):
        self.config = get_config(config_path)
        self.strategy_config = self.config.dual_low
        self.data_source = data_source
        self.fields = FIELD_MAPPING.get(data_source, FIELD_MAPPING['akshare'])

    def calculate_dual_low(self, bonds: pd.DataFrame) -> pd.DataFrame:
        """计算双低值
        双低值 = 转债价格 + 转股溢价率
        """
        df = bonds.copy()
        if df.empty:
            return df

        price_col = self.fields['price']
        premium_col = self.fields['premium_rate']
        conv_col = self.fields['conversion_value']

        # 安全获取列，如果列不存在则创建全0列
        if price_col in df.columns:
            df['price'] = pd.to_numeric(df[price_col], errors='coerce').fillna(0)
        else:
            df['price'] = 0
            
        if premium_col in df.columns:
            df['premium_rate'] = pd.to_numeric(df[premium_col], errors='coerce').fillna(0)
        else:
            df['premium_rate'] = 0
            
        if conv_col in df.columns:
            df['conversion_value'] = pd.to_numeric(df[conv_col], errors='coerce').fillna(0)
        else:
            df['conversion_value'] = 0

        # 双低值 = 转债价格 + 转股溢价率
        df['双低值'] = df['price'] + df['premium_rate']
        return df

    def filter_bonds(self, bonds: pd.DataFrame) -> pd.DataFrame:
        """筛选符合条件的可转债
        核心筛选条件（均衡型）：
        - 价格 ≥ 90元（排除面值未更新或退市）
        - 价格 ≤ 130元
        - 溢价率 ≤ 30%
        - 成交额 ≥ 500万
        - 剩余年限 ≥ 30天
        - 已上市（排除未上市/已退市转债）
        """
        from datetime import datetime

        df = bonds.copy()
        if df.empty:
            return df

        price_threshold = self.strategy_config.get('price_threshold', 130)
        premium_threshold = self.strategy_config.get('premium_rate_threshold', 30)
        min_amount = self.strategy_config.get('min_daily_amount', 500)
        min_remaining_days = self.strategy_config.get('min_remaining_days', 30)
        min_remaining_years = min_remaining_days / 365

        # 安全获取列
        price_col = self.fields['price']
        premium_col = self.fields['premium_rate']
        amount_col = self.fields['amount']
        
        if price_col in df.columns:
            df['price'] = pd.to_numeric(df[price_col], errors='coerce').fillna(0)
        else:
            df['price'] = 0
            
        if premium_col in df.columns:
            df['premium_rate'] = pd.to_numeric(df[premium_col], errors='coerce').fillna(0)
        else:
            df['premium_rate'] = 0
            
        if amount_col in df.columns:
            df['amount'] = pd.to_numeric(df[amount_col], errors='coerce').fillna(0)
        else:
            df['amount'] = 0

        # 获取剩余年限列
        remaining_col = None
        for col in ['remaining_years', '剩余年限', 'maturity_yr', 'maturity_year', 'remain_year']:
            if col in df.columns:
                remaining_col = col
                break
        
        if remaining_col:
            df['remaining_years'] = pd.to_numeric(df[remaining_col], errors='coerce').fillna(999)
        else:
            df['remaining_years'] = 999

        # 排除未上市/已退市的转债
        # 条件1：价格=100 且 溢价率<=0 的排除（可能是未更新数据）
        # 条件2：上市时间为空或未来时间的排除
        # 条件3：名称中包含"退"字的排除（退市转债）
        df['is_valid'] = True
        today = datetime.now()

        # 检查上市时间
        for col in ['上市时间', 'list_date', 'listing_date']:
            if col in df.columns:
                try:
                    df['list_date'] = pd.to_datetime(df[col], errors='coerce')
                    # 排除上市时间为空或未来时间的
                    df.loc[(df['list_date'].isna()) | (df['list_date'] > today), 'is_valid'] = False
                    break
                except:
                    pass

        # 排除价格=100且溢价率<=0的（未更新数据）
        df.loc[(df['price'] == 100) & (df['premium_rate'] <= 0), 'is_valid'] = False

        # 排除名称中包含"退"字的（退市转债）
        df.loc[df['name'].str.contains('退', na=False), 'is_valid'] = False

        # 排除转股价值为0的转债（数据无效/已停止交易）
        df.loc[df['conversion_value'] <= 0, 'is_valid'] = False

        # 排除已触发或已公布强赎的转债（标准双低轮动风控）
        # redeem_status 来自 Jisilu API，实际可能的值：
        # - 空/NaN: 无强赎记录（可保留）
        # - '已公告强赎': 已公布强赎（排除）
        # - '公告要强赎': 公告要强赎（排除）
        # - '已满足强赎条件': 已触发强赎条件（排除）
        # - '公告不强赎': 公告不强赎（可保留）
        if 'redeem_status' in df.columns:
            # 排除已触发或已公布强赎的转债
            exclude_patterns = ['已公告强赎', '公告要强赎', '已满足强赎条件', '已强赎', '强赎']
            for pattern in exclude_patterns:
                mask = df['redeem_status'].astype(str).str.contains(pattern, na=False)
                df.loc[mask, 'is_valid'] = False

        # 成交额筛选：如果amount列不存在或全为0，跳过成交额筛选
        has_amount = 'amount' in df.columns and df['amount'].sum() > 0

        # 基础筛选
        # 价格范围: >0 且 <= 阈值（排除面值未更新或退市）
        filtered = df[
            (df['is_valid']) &
            (df['price'] > 0) &
            (df['price'] <= price_threshold) &
            (df['premium_rate'] <= premium_threshold) &
            (df['remaining_years'] >= min_remaining_years)
        ]

        # 成交额筛选（如果数据可用）
        if has_amount:
            filtered = filtered[filtered['amount'] >= min_amount * 10000]

        filtered = filtered.sort_values('双低值')
        return filtered

    def select_bonds(
        self,
        bonds: pd.DataFrame,
        holding_count: int = None
    ) -> List[BondSelection]:
        """选择双低债券"""
        if bonds.empty:
            return []

        if holding_count is None:
            holding_count = self.strategy_config.get('holding_count', 10)

        df = self.calculate_dual_low(bonds)
        filtered = self.filter_bonds(df)

        selections = []
        for _, row in filtered.head(holding_count).iterrows():
            selection = BondSelection(
                symbol=str(row.get(self.fields['code'], '')),
                name=str(row.get(self.fields['name'], '')),
                price=float(row.get('price', 0)),
                premium_rate=float(row.get('premium_rate', 0)),
                dual_low_value=float(row.get('双低值', 0)),
                amount=float(row.get(self.fields['amount'], 0)),
                conversion_value=float(row.get(self.fields['conversion_value'], 0)),
                remaining_years=float(row.get('remaining_years', 999)),
                reason="双低值最优"
            )
            selections.append(selection)

        return selections

    def get_rotation_suggestion(
        self,
        current_holdings: List[str],
        new_selections: List[BondSelection]
    ) -> Dict[str, List[str]]:
        """获取轮动建议"""
        keep = [s for s in new_selections if s.symbol in current_holdings]
        buy = [s for s in new_selections if s.symbol not in current_holdings]
        sell = [s for s in current_holdings if s not in [x.symbol for x in new_selections]]

        return {
            'keep': [s.symbol for s in keep],
            'buy': [s.symbol for s in buy[:len(sell)]],
            'sell': sell
        }

    def calculate_portfolio_stats(
        self,
        selections: List[BondSelection]
    ) -> Dict[str, Any]:
        """计算组合统计"""
        if not selections:
            return {
                'count': 0,
                'avg_price': 0,
                'avg_premium': 0,
                'avg_dual_low': 0,
                'total_amount': 0,
                'avg_conversion_value': 0
            }

        return {
            'count': len(selections),
            'avg_price': sum(s.price for s in selections) / len(selections),
            'avg_premium': sum(s.premium_rate for s in selections) / len(selections),
            'avg_dual_low': sum(s.dual_low_value for s in selections) / len(selections),
            'total_amount': sum(s.amount for s in selections),
            'avg_conversion_value': sum(s.conversion_value for s in selections) / len(selections)
        }


    def run_scenario(self, bonds: pd.DataFrame, scenario_config: Dict[str, Any]) -> Dict[str, Any]:
        """运行特定方案"""
        # 临时保存原配置
        original_config = self.strategy_config.copy()
        
        # 应用方案配置
        self.strategy_config.update(scenario_config)
        
        # 运行分析
        df = self.calculate_dual_low(bonds)
        filtered = self.filter_bonds(df)
        selections = []
        
        holding_count = self.strategy_config.get('holding_count', 10)
        for _, row in filtered.head(holding_count).iterrows():
            selection = BondSelection(
                symbol=str(row.get(self.fields['code'], '')),
                name=str(row.get(self.fields['name'], '')),
                price=float(row.get('price', 0)),
                premium_rate=float(row.get('premium_rate', 0)),
                dual_low_value=float(row.get('双低值', 0)),
                amount=float(row.get(self.fields['amount'], 0)),
                conversion_value=float(row.get(self.fields['conversion_value'], 0)),
                remaining_years=float(row.get('remaining_years', 999)),
                reason="双低值最优"
            )
            selections.append(selection)
        
        stats = self.calculate_portfolio_stats(selections)
        
        # 恢复原配置
        self.strategy_config = original_config
        
        return {
            'selections': selections,
            'stats': stats,
            'scenario_name': scenario_config.get('name', '未命名'),
            'scenario_desc': scenario_config.get('description', ''),
            'config': {
                'price_threshold': scenario_config.get('price_threshold'),
                'premium_rate_threshold': scenario_config.get('premium_rate_threshold'),
                'min_daily_amount': scenario_config.get('min_daily_amount')
            }
        }


def run_all_scenarios(bonds_data: pd.DataFrame, config_path: str = None, data_source: str = 'akshare') -> Dict[str, Any]:
    """运行所有方案分析"""
    strategy = DualLowStrategy(config_path=config_path, data_source=data_source)
    
    # 获取所有方案配置
    scenarios_config = strategy.strategy_config.get('scenarios', {})
    
    results = {}
    for scenario_key, scenario_config in scenarios_config.items():
        print(f"\n  正在分析【{scenario_config.get('name', scenario_key)}】...")
        result = strategy.run_scenario(bonds_data, scenario_config)
        results[scenario_key] = result
        print(f"    ✅ 选出 {len(result['selections'])} 只转债")
    
    return {
        'scenarios': results,
        'run_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'total_bonds': len(bonds_data)
    }


def run_dual_low_analysis(bonds_data: pd.DataFrame, data_source: str = 'akshare') -> Dict[str, Any]:
    """运行双低分析（向后兼容）"""
    return run_all_scenarios(bonds_data, data_source=data_source)
