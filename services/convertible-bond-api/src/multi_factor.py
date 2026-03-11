"""
可转债量化多因子策略模块

因子配置（平衡型）:
- 双低值: 40% (负向，越低越好)
- 20日动量: 25% (正向，越高越好)
- 历史波动率(HV): 25% (负向，低HV更有利)
- 剩余期限: 10% (正向，越长越好)

三层漏斗筛选:
- Tier1: 信用安全筛（价格≥80、纯债比≤0.9、资产负债率<80%、非ST）
- Tier2: 条款博弈筛（双低值<130、剩余期限<3年、余额<10亿）
- Tier3: 正股质量筛（20日涨幅>-15%、成交额>3000万）

Web迁移标记: _calculate_all_factors_parallel 使用 ThreadPoolExecutor，
Web阶段可替换为 FastAPI 的异步IO (asyncio)
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading
import multiprocessing
import json
import os

import pandas as pd
import numpy as np

from .config import get_config


@dataclass
class FactorResult:
    """因子计算结果"""
    bond_code: str
    bond_name: str
    dual_low_value: float = 0.0
    momentum_20d: float = 0.0
    hv_20d: float = 0.0
    remaining_years: float = 0.0
    composite_score: float = 0.0
    rank: int = 0
    
    # 原始因子值
    price: float = 0.0
    premium_rate: float = 0.0
    conversion_value: float = 0.0
    daily_amount: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'bond_code': self.bond_code,
            'bond_name': self.bond_name,
            'dual_low_value': self.dual_low_value,
            'momentum_20d': self.momentum_20d,
            'hv_20d': self.hv_20d,
            'remaining_years': self.remaining_years,
            'composite_score': self.composite_score,
            'rank': self.rank,
            'price': self.price,
            'premium_rate': self.premium_rate,
            'conversion_value': self.conversion_value,
            'daily_amount': self.daily_amount,
        }


@dataclass
class MultiFactorResult:
    """多因子策略结果"""
    run_time: str
    total_bonds: int
    after_tier1: int
    after_tier2: int
    after_tier3: int
    final_selections: List[FactorResult]
    config: Dict[str, Any]
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'run_time': self.run_time,
            'total_bonds': self.total_bonds,
            'after_tier1': self.after_tier1,
            'after_tier2': self.after_tier2,
            'after_tier3': self.after_tier3,
            'final_selections': [r.to_dict() for r in self.final_selections],
            'config': self.config,
        }


class MultiFactorStrategy:
    """可转债量化多因子策略"""
    
    # Web迁移标记: 并发worker数量配置，Web阶段可调整为异步IO并发数
    MAX_WORKERS = min(8, multiprocessing.cpu_count())
    
    def __init__(self, config_path: str = None):
        self.config = get_config(config_path)
        self.strategy_config = self.config.get('multi_factor', {})
        
        # 因子权重配置（平衡型）
        self.weights = {
            'dual_low': 0.40,
            'momentum': 0.25,
            'hv': 0.25,
            'remaining': 0.10,
        }
        
        # 缓存目录
        self.cache_dir = Path('data/cache/hv_cache')
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        
        # 持仓数量
        self.holding_count = self.strategy_config.get('holding_count', 20)
        
    def get_cache_path(self, bond_code: str) -> Path:
        """获取HV缓存文件路径"""
        return self.cache_dir / f"{bond_code}_hv.json"
    
    def get_hv_from_cache(self, bond_code: str) -> Optional[float]:
        """从缓存获取HV"""
        cache_path = self.get_cache_path(bond_code)
        if not cache_path.exists():
            return None
            
        try:
            with open(cache_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                
            # 检查是否过期（1天）
            cache_time = datetime.fromisoformat(data.get('cache_time', ''))
            if (datetime.now() - cache_time).total_seconds() > 86400:
                return None
                
            return data.get('hv')
        except Exception:
            return None
    
    def save_hv_to_cache(self, bond_code: str, hv: float) -> None:
        """保存HV到缓存"""
        cache_path = self.get_cache_path(bond_code)
        data = {
            'bond_code': bond_code,
            'hv': hv,
            'cache_time': datetime.now().isoformat(),
        }
        try:
            with open(cache_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
        except Exception:
            pass
    
    def clear_hv_cache(self) -> int:
        """清除HV缓存"""
        count = 0
        for f in self.cache_dir.glob('*_hv.json'):
            f.unlink()
            count += 1
        return count
    
    def calculate_momentum(
        self,
        stock_code: str,
        days: int = 20,
        max_retries: int = 3
    ) -> float:
        """计算20日动量因子
        
        Args:
            stock_code: 正股代码（如 '000001'）
            days: 回溯天数，默认20天
            max_retries: 最大重试次数
        
        Returns:
            动量因子（20日收益率%）
        """
        import time
        
        for attempt in range(max_retries):
            try:
                import akshare as ak
                
                # 计算日期范围
                end_date = datetime.now().strftime('%Y%m%d')
                start_date = (datetime.now() - timedelta(days=days + 30)).strftime('%Y%m%d')
                
                # 获取历史数据
                df = ak.stock_zh_a_hist(
                    symbol=stock_code,
                    start_date=start_date,
                    end_date=end_date,
                    adjust="qfq"
                )
                
                if df is None or df.empty or len(df) < days:
                    return 0.0
                
                # 取最近days天的数据
                df = df.tail(days)
                
                # 计算收益率
                start_price = df['收盘'].iloc[0]
                end_price = df['收盘'].iloc[-1]
                
                if start_price <= 0:
                    return 0.0
                
                momentum = (end_price / start_price - 1) * 100
                return round(momentum, 2)
                
            except Exception as e:
                if attempt < max_retries - 1:
                    # 添加延迟后重试
                    time.sleep(0.5 * (attempt + 1))
                else:
                    # 最后一次尝试失败，返回0
                    return 0.0
        
        return 0.0
    
    def calculate_historical_volatility(
        self,
        stock_code: str,
        days: int = 20,
        force_recalculate: bool = False
    ) -> float:
        """计算历史波动率 (HV)
        
        HV = 日收益率标准差 × √252（年化）
        
        Args:
            stock_code: 正股代码
            days: 回溯天数，默认20天
            force_recalculate: 是否强制重算
        
        Returns:
            历史波动率（年化%）
        """
        # 尝试从缓存获取
        if not force_recalculate:
            cached_hv = self.get_hv_from_cache(stock_code)
            if cached_hv is not None:
                return cached_hv
        
        try:
            import akshare as ak
            
            # 计算日期范围（多取一些天数以确保有足够数据）
            end_date = datetime.now().strftime('%Y%m%d')
            start_date = (datetime.now() - timedelta(days=days + 30)).strftime('%Y%m%d')
            
            # 获取历史数据
            df = ak.stock_zh_a_hist(
                symbol=stock_code,
                start_date=start_date,
                end_date=end_date,
                adjust="qfq"
            )
            
            if df is None or df.empty or len(df) < days:
                return 0.0
            
            # 取最近days天的数据
            df = df.tail(days).copy()
            
            # 计算日收益率
            df['returns'] = df['收盘'].pct_change()
            
            # 去除NaN
            returns = df['returns'].dropna()
            
            if len(returns) < 5:
                return 0.0
            
            # 计算标准差并年化
            daily_std = returns.std()
            hv = daily_std * np.sqrt(252) * 100  # 转换为百分比
            
            hv = round(hv, 2)
            
            # 保存到缓存
            self.save_hv_to_cache(stock_code, hv)
            
            return hv
            
        except Exception:
            return 0.0
    
    def _calculate_all_factors(
        self,
        df: pd.DataFrame,
        force_recalculate: bool = False,
        use_parallel: bool = False
    ) -> pd.DataFrame:
        """
        计算所有因子（并行优化版）
        
        原方案：串行计算 = 200次API调用 = 3-6分钟
        新方案：8个worker并发 = 200/8 = 25批 = 1-2分钟
        
        Web迁移说明：
        - 当前使用 ThreadPoolExecutor（多线程）
        - Web阶段可替换为 FastAPI 的异步IO（asyncio）
        - 计算逻辑保持不变，只需替换并发框架
        """
        from .dual_low import DualLowStrategy
        
        df = df.copy()
        
        # 1. 计算双低值（复用 dual_low 模块）
        if 'dual_low_value' not in df.columns:
            dual_low_strategy = DualLowStrategy()
            df = dual_low_strategy.calculate_dual_low(df)
            df['dual_low_value'] = df['双低值']
        
        # 2. 并行计算动量和HV（需要正股数据）
        if 'stock_code' in df.columns:
            stock_codes = df['stock_code'].dropna().unique().tolist()
            stock_codes = [code for code in stock_codes if code and str(code) != 'nan']
            
            if stock_codes:
                print(f"   正在计算 {len(stock_codes)} 只正股的因子...")
                
                results = {}
                
                if use_parallel:
                    # 并行计算模式
                    print(f"   使用并行模式（{self.MAX_WORKERS} workers）...")
                    lock = threading.Lock()
                    
                    def calc_single(stock_code: str):
                        """计算单只正股的因子"""
                        if not stock_code or stock_code == 'nan':
                            return
                        
                        # 检查缓存（避免重复计算）
                        if not force_recalculate:
                            cached_momentum = None
                            cached_hv = self.get_hv_from_cache(stock_code)
                        else:
                            cached_momentum = None
                            cached_hv = None
                        
                        # 计算动量因子（API调用）
                        if cached_momentum is None:
                            momentum = self.calculate_momentum(stock_code, days=20)
                        else:
                            momentum = cached_momentum
                        
                        # 计算HV因子（API调用）
                        if cached_hv is None:
                            hv = self.calculate_historical_volatility(
                                stock_code, days=20, force_recalculate=force_recalculate
                            )
                        else:
                            hv = cached_hv
                        
                        # 线程安全地更新结果
                        with lock:
                            results[stock_code] = {
                                'momentum_20d': momentum,
                                'hv_20d': hv
                            }
                    
                    # 使用线程池并行计算（IO密集型，适合多线程）
                    with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
                        list(executor.map(calc_single, stock_codes))
                else:
                    # 串行计算模式（避免AKShare并发限制）
                    print(f"   使用串行模式...")
                    for i, stock_code in enumerate(stock_codes):
                        if not stock_code or stock_code == 'nan':
                            continue
                        
                        # 检查缓存（避免重复计算）
                        if not force_recalculate:
                            cached_momentum = None
                            cached_hv = self.get_hv_from_cache(stock_code)
                        else:
                            cached_momentum = None
                            cached_hv = None
                        
                        # 计算动量因子（API调用）
                        if cached_momentum is None:
                            momentum = self.calculate_momentum(stock_code, days=20)
                        else:
                            momentum = cached_momentum
                        
                        # 计算HV因子（API调用）
                        if cached_hv is None:
                            hv = self.calculate_historical_volatility(
                                stock_code, days=20, force_recalculate=force_recalculate
                            )
                        else:
                            hv = cached_hv
                        
                        results[stock_code] = {
                            'momentum_20d': momentum,
                            'hv_20d': hv
                        }
                        
                        # 每10只股票打印一次进度
                        if (i + 1) % 10 == 0:
                            print(f"     已完成 {i+1}/{len(stock_codes)}")
                
                # 更新DataFrame（单线程，避免竞态条件）
                for idx, row in df.iterrows():
                    stock_code = str(row.get('stock_code', ''))
                    if stock_code in results:
                        df.at[idx, 'momentum_20d'] = results[stock_code]['momentum_20d']
                        df.at[idx, 'hv_20d'] = results[stock_code]['hv_20d']
        
        # 3. 剩余期限（从数据中获取）
        if 'remaining_years' not in df.columns:
            df['remaining_years'] = 0.0
        
        # 填充缺失值
        df['momentum_20d'] = df['momentum_20d'].fillna(0)
        df['hv_20d'] = df['hv_20d'].fillna(0)
        df['dual_low_value'] = df['dual_low_value'].fillna(999)
        df['remaining_years'] = df['remaining_years'].fillna(0)
        
        return df
    
    def apply_funnel_filters(
        self,
        df: pd.DataFrame,
        force_recalculate: bool = False
    ) -> pd.DataFrame:
        """三层漏斗筛选
        
        Tier1: 信用安全筛（价格≥80、纯债比≤0.9、资产负债率<80%、非ST）
        Tier2: 条款博弈筛（双低值<130、剩余期限<3年、余额<10亿）
        Tier3: 正股质量筛（20日涨幅>-15%、成交额>3000万）
        """
        funnel_config = self.strategy_config.get('funnel_filter', {})
        
        # Tier 1: 信用安全筛
        tier1_config = funnel_config.get('tier1_credit', {})
        if tier1_config.get('enabled', True):
            df = self.credit_filter_tier1(df, tier1_config)
            print(f"   Tier1 信用安全筛后: {len(df)} 只")
        
        # Tier 2: 条款博弈筛
        tier2_config = funnel_config.get('tier2_clause', {})
        if tier2_config.get('enabled', True):
            df = self.clause_filter_tier2(df, tier2_config)
            print(f"   Tier2 条款博弈筛后: {len(df)} 只")
        
        # Tier 3: 正股质量筛
        tier3_config = funnel_config.get('tier3_quality', {})
        if tier3_config.get('enabled', True):
            df = self.quality_filter_tier3(df, tier3_config, force_recalculate)
            print(f"   Tier3 正股质量筛后: {len(df)} 只")
        
        return df
    
    def credit_filter_tier1(
        self,
        df: pd.DataFrame,
        config: Dict[str, Any]
    ) -> pd.DataFrame:
        """Tier 1: 信用安全筛
        
        条件：
        - 价格 > 100元（排除未上市/面值未更新）
        - 纯债价值/价格 ≤ 0.9
        - 资产负债率 < 80%
        - 排除 ST/*ST
        """
        if df.empty:
            return df
        
        filtered = df.copy()
        
        # 价格 > 100（排除未上市/面值未更新）
        # 同时排除价格异常高的情况
        filtered = filtered[filtered['cb_price'] > 100]
        filtered = filtered[filtered['cb_price'] < 200]
        
        # 溢价率 > 0（排除未上市/数据异常）
        filtered = filtered[filtered['premium_rate'] > 0]
        
        # 纯债价值/价格 ≤ 0.9（如果有纯债价值数据）
        max_pure_bond_ratio = config.get('max_pure_bond_ratio', 0.9)
        if 'pure_bond_value' in filtered.columns:
            filtered['pure_bond_ratio'] = filtered['pure_bond_value'] / filtered['cb_price']
            filtered = filtered[filtered['pure_bond_ratio'] <= max_pure_bond_ratio]
        
        # 资产负债率 < 80%（如果有数据）
        max_debt_ratio = config.get('max_debt_ratio', 80)
        if 'debt_ratio' in filtered.columns:
            filtered = filtered[filtered['debt_ratio'] < max_debt_ratio]
        
        # 排除 ST/*ST
        if config.get('exclude_st', True):
            if 'bond_name' in filtered.columns:
                filtered = filtered[~filtered['bond_name'].str.contains('ST|退', na=False)]
        
        return filtered
    
    def clause_filter_tier2(
        self,
        df: pd.DataFrame,
        config: Dict[str, Any]
    ) -> pd.DataFrame:
        """Tier 2: 条款博弈筛
        
        条件（从配置读取）：
        - 双低值 < max_dual_low
        - 剩余年限 > min_remaining_years
        - 余额 < max_bond_balance
        """
        if df.empty:
            return df
        
        filtered = df.copy()
        
        # 复用 dual_low.py 的计算方法（保持与原功能一致）
        from .dual_low import DualLowStrategy
        dual_low_strategy = DualLowStrategy()
        filtered = dual_low_strategy.calculate_dual_low(filtered)
        
        # 使用 'cb_price' 字段（_prepare_data 中已将 price 重命名为 cb_price）
        if 'cb_price' in filtered.columns and 'premium_rate' in filtered.columns:
            filtered['dual_low_value'] = filtered['cb_price'] + filtered['premium_rate']
        
        # 从配置读取参数
        max_dual_low = config.get('max_dual_low', 180)
        if 'dual_low_value' in filtered.columns:
            filtered = filtered[filtered['dual_low_value'] < max_dual_low]
        
        # 剩余年限 > min_remaining_years
        min_remaining_years = config.get('min_remaining_years', 0.5)
        if 'remaining_years' in filtered.columns:
            mask = (filtered['remaining_years'] > min_remaining_years) | (filtered['remaining_years'].isna())
            filtered = filtered[mask]
        
        # 余额 < max_bond_balance
        max_bond_balance = config.get('max_bond_balance', 10)
        if 'bond_balance' in filtered.columns:
            filtered = filtered[filtered['bond_balance'] < max_bond_balance]
        
        return filtered
    
    def quality_filter_tier3(
        self,
        df: pd.DataFrame,
        config: Dict[str, Any],
        force_recalculate: bool = False
    ) -> pd.DataFrame:
        """Tier 3: 正股质量筛
        
        条件：
        - 20日涨幅 > -15%
        - 成交额 > 3000万
        """
        if df.empty:
            return df
        
        filtered = df.copy()
        
        # 20日涨幅 > -15%
        min_momentum = config.get('min_momentum', -15)
        
        # 如果没有动量数据，先计算
        if 'momentum_20d' not in filtered.columns or filtered['momentum_20d'].isna().all():
            if 'stock_code' in filtered.columns:
                print(f"   正在计算Tier3动量因子（{len(filtered)}只）...")
                for idx, row in filtered.iterrows():
                    stock_code = str(row.get('stock_code', ''))
                    if stock_code and stock_code != 'nan':
                        momentum = self.calculate_momentum(stock_code, days=20)
                        filtered.at[idx, 'momentum_20d'] = momentum
        
        filtered['momentum_20d'] = filtered['momentum_20d'].fillna(0)
        filtered = filtered[filtered['momentum_20d'] > min_momentum]
        
        # 成交额 > 3000万
        min_daily_amount = config.get('min_daily_amount', 30000000)
        if 'daily_amount' in filtered.columns:
            filtered = filtered[filtered['daily_amount'] >= min_daily_amount]
        
        return filtered
    
    def normalize_factors(self, df: pd.DataFrame) -> pd.DataFrame:
        """因子标准化 - Z-score + 极端值裁剪"""
        if df.empty:
            return df
        
        df = df.copy()
        
        # 需要标准化的因子
        factors = ['dual_low_value', 'momentum_20d', 'hv_20d', 'remaining_years']
        
        for factor in factors:
            if factor not in df.columns:
                continue
            
            series = df[factor].replace([np.inf, -np.inf], np.nan).fillna(0)
            
            # 极端值裁剪 (winsorize) - 1% 和 99% 分位数
            q01 = series.quantile(0.01)
            q99 = series.quantile(0.99)
            series = series.clip(q01, q99)
            
            # Z-score 标准化
            mean = series.mean()
            std = series.std()
            
            if std > 0:
                df[f'{factor}_norm'] = (series - mean) / std
            else:
                df[f'{factor}_norm'] = 0
        
        return df
    
    def calculate_composite_score(self, df: pd.DataFrame) -> pd.DataFrame:
        """计算综合得分
        
        权重配置（平衡型）：
        - 双低值: 40% (负向)
        - 动量: 25% (正向)
        - HV: 25% (负向)
        - 剩余期限: 10% (正向)
        """
        if df.empty:
            return df
        
        df = df.copy()
        
        # 因子方向调整
        # 负向因子取反（双低值、HV越低越好）
        # 正向因子保持原样（动量、剩余期限越高越好）
        
        weights = self.weights
        
        df['composite_score'] = 0
        
        # 双低值（负向）
        if 'dual_low_value_norm' in df.columns:
            df['composite_score'] += weights['dual_low'] * (-df['dual_low_value_norm'])
        
        # 动量（正向）
        if 'momentum_20d_norm' in df.columns:
            df['composite_score'] += weights['momentum'] * df['momentum_20d_norm']
        
        # HV（负向）
        if 'hv_20d_norm' in df.columns:
            df['composite_score'] += weights['hv'] * (-df['hv_20d_norm'])
        
        # 剩余期限（正向）
        if 'remaining_years_norm' in df.columns:
            df['composite_score'] += weights['remaining'] * df['remaining_years_norm']
        
        return df
    
    def select_bonds(
        self,
        df: pd.DataFrame,
        holding_count: int = None
    ) -> List[FactorResult]:
        """选债 - 按综合得分排序"""
        if df.empty:
            return []
        
        if holding_count is None:
            holding_count = self.holding_count
        
        # 按综合得分降序排序
        df = df.sort_values('composite_score', ascending=False)
        
        selections = []
        for rank, (idx, row) in enumerate(df.head(holding_count).iterrows(), 1):
            selection = FactorResult(
                bond_code=str(row.get('bond_code', '')),
                bond_name=str(row.get('bond_name', '')),
                dual_low_value=float(row.get('dual_low_value', 0)),
                momentum_20d=float(row.get('momentum_20d', 0)),
                hv_20d=float(row.get('hv_20d', 0)),
                remaining_years=float(row.get('remaining_years', 0)),
                composite_score=float(row.get('composite_score', 0)),
                rank=rank,
                price=float(row.get('cb_price', 0)),
                premium_rate=float(row.get('premium_rate', 0)),
                conversion_value=float(row.get('conversion_value', 0)),
                daily_amount=float(row.get('daily_amount', 0)),
            )
            selections.append(selection)
        
        return selections
    
    def run(
        self,
        bonds_df: pd.DataFrame,
        force_recalculate: bool = False
    ) -> MultiFactorResult:
        """运行多因子策略"""
        from .data_fetcher import BondDataFetcher
        
        # 获取转债数据（如果未提供）
        if bonds_df is None or bonds_df.empty:
            fetcher = BondDataFetcher()
            bonds_df = fetcher.get_bond_list()
        
        run_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # Step 1: 数据预处理 - 统一字段名
        df = self._prepare_data(bonds_df)
        
        # 过滤掉未上市/已退市的转债（价格和溢价率异常）
        df = df[(df['cb_price'] > 100) & (df['cb_price'] < 200) & (df['premium_rate'] > 0)]
        total_bonds = len(df)
        
        # Step 2: 三层漏斗筛选 - 分别统计每层结果
        funnel_config = self.strategy_config.get('funnel_filter', {})
        
        # Tier 1
        tier1_config = funnel_config.get('tier1_credit', {})
        if tier1_config.get('enabled', True):
            df = self.credit_filter_tier1(df, tier1_config)
        after_tier1 = len(df)
        
        # Tier 2
        tier2_config = funnel_config.get('tier2_clause', {})
        if tier2_config.get('enabled', True):
            df = self.clause_filter_tier2(df, tier2_config)
        after_tier2 = len(df)
        
        # Tier 3
        tier3_config = funnel_config.get('tier3_quality', {})
        if tier3_config.get('enabled', True):
            df = self.quality_filter_tier3(df, tier3_config, force_recalculate)
        after_tier3 = len(df)
        
        # Step 3: 因子计算（使用串行模式避免并发问题）
        if not df.empty:
            print(f"   正在计算 {len(df)} 只债券的因子...")
            df = self._calculate_all_factors(df, force_recalculate, use_parallel=False)
        
        # Step 4: 因子标准化与合成
        if not df.empty:
            df = self.normalize_factors(df)
            df = self.calculate_composite_score(df)
        
        # Step 5: 选债
        selections = self.select_bonds(df, self.holding_count)
        
        # 构建结果
        config_info = {
            'weights': self.weights,
            'holding_count': self.holding_count,
        }
        
        return MultiFactorResult(
            run_time=run_time,
            total_bonds=total_bonds,
            after_tier1=after_tier1,
            after_tier2=after_tier2,
            after_tier3=after_tier3,
            final_selections=selections,
            config=config_info,
        )
    
    def _prepare_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """数据预处理 - 统一字段名"""
        df = df.copy()
        
        # 统一字段名（适配不同数据源）
        field_mapping = {
            'code': 'bond_code',
            'bond_id': 'bond_code',
            '转债代码': 'bond_code',
            'name': 'bond_name',
            'bond_nm': 'bond_name',
            '转债名称': 'bond_name',
            'price': 'cb_price',
            'cb_price': 'cb_price',
            '正股代码': 'stock_code',
            'stock_code': 'stock_code',
            '正股名称': 'stock_name',
            'stock_name': 'stock_name',
            'premium_rate': 'premium_rate',
            'premium_rt': 'premium_rate',
            '转股溢价率': 'premium_rate',
            'conversion_value': 'conversion_value',
            'conv_value': 'conversion_value',
            '转股价值': 'conversion_value',
            'amount': 'daily_amount',
            '成交额': 'daily_amount',
            'remaining_years': 'remaining_years',
            '剩余年限': 'remaining_years',
            'maturity_yr': 'remaining_years',
        }
        
        # 重命名字段
        for old_name, new_name in field_mapping.items():
            if old_name in df.columns and old_name != new_name:
                df.rename(columns={old_name: new_name}, inplace=True)
        
        # 确保必需字段存在
        required_fields = ['bond_code', 'bond_name', 'cb_price', 'premium_rate']
        for field in required_fields:
            if field not in df.columns:
                df[field] = None
        
        # 数值类型转换
        numeric_fields = ['cb_price', 'premium_rate', 'conversion_value', 'daily_amount', 'remaining_years']
        for field in numeric_fields:
            if field in df.columns:
                df[field] = pd.to_numeric(df[field], errors='coerce')
        
        return df


def run_multi_factor_strategy(
    bonds_df: pd.DataFrame,
    force_recalculate: bool = False,
    use_parallel: bool = False
) -> MultiFactorResult:
    """运行多因子策略（入口函数）"""
    strategy = MultiFactorStrategy()
    return strategy.run(bonds_df, force_recalculate, use_parallel)
