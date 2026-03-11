"""
策略服务层

复用 src/ 下的策略模块
"""
from typing import Dict, Any, Optional
import sys
import os
import asyncio
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app.services.cache import SQLiteCache, get_cache
from app.services.bond_service import CACHE_TTL


def _to_dict(obj: Any) -> Any:
    """将对象转换为JSON可序列化的字典"""
    from enum import Enum
    import dataclasses
    
    if obj is None:
        return None
    elif isinstance(obj, Enum):
        return obj.value
    elif hasattr(obj, 'to_dict'):
        return _to_dict(obj.to_dict())
    elif hasattr(obj, 'asdict'):
        return _to_dict(obj.asdict())
    elif hasattr(obj, '__dataclass_fields__'):
        import dataclasses
        return _to_dict(dataclasses.asdict(obj))
    elif hasattr(obj, 'model_dump'):
        return _to_dict(obj.model_dump())
    elif isinstance(obj, pd.DataFrame):
        return obj.to_dict('records')
    elif isinstance(obj, pd.Series):
        return obj.to_dict()
    elif isinstance(obj, dict):
        return {str(k): _to_dict(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [_to_dict(item) for item in obj]
    elif isinstance(obj, (int, float, str, bool)):
        return obj
    else:
        try:
            return str(obj)
        except:
            return None


class StrategyService:
    """策略服务（单例模式）"""
    
    _instance: Optional['StrategyService'] = None
    _initialized: bool = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if StrategyService._initialized:
            return
        
        self._cache: SQLiteCache = get_cache()
        from app.services.bond_service import BondService
        self._bond_service = BondService()
        
        StrategyService._initialized = True
    
    async def get_dual_low_strategy(self, scenario: str = "balanced", force_refresh: bool = False) -> Dict:
        """获取双低轮动策略"""
        cache_key = f"dual_low_{scenario}"
        
        if force_refresh:
            self._cache.delete(cache_key)
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        
        from src.dual_low import run_all_scenarios
        
        bond_data = await self._bond_service.get_bond_list(force_refresh=force_refresh)
        bonds = pd.DataFrame(bond_data)
        
        result = run_all_scenarios(bonds)
        result_dict = _to_dict(result)
        
        self._cache.set(cache_key, result_dict, ttl=CACHE_TTL["dual_low"])
        return result_dict
    
    async def get_multi_factor_strategy(self, force_refresh: bool = False) -> Dict:
        """获取多因子策略"""
        cache_key = "multi_factor"
        
        if force_refresh:
            self._cache.delete(cache_key)
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            # 检查缓存数据是否有效
            final_count = len(cached.get("final_selections", []))
            after_tier3 = cached.get("after_tier3", 0)
            if final_count > 0 and after_tier3 > 0:
                return cached
            # 如果缓存数据无效，删除缓存并重新计算
            self._cache.delete(cache_key)
        
        from src.multi_factor import MultiFactorStrategy
        
        bond_data = await self._bond_service.get_bond_list(force_refresh=force_refresh)
        bonds = pd.DataFrame(bond_data)
        
        # 使用串行计算避免AKShare并发限制
        strategy = MultiFactorStrategy()
        result = strategy.run(bonds, force_refresh)
        result_dict = _to_dict(result)
        
        # 检查结果是否有效
        final_count = len(result_dict.get("final_selections", []))
        after_tier3 = result_dict.get("after_tier3", 0)
        
        self._cache.set(cache_key, result_dict, ttl=CACHE_TTL["dual_low"])
        return result_dict
    
    async def get_allotment_strategy(self, force_refresh: bool = False) -> Dict:
        """获取配售套利策略"""
        cache_key = "allotment"
        
        if force_refresh:
            self._cache.delete(cache_key)
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        
        from src.allotment import AllotmentStrategy, run_allotment_analysis
        
        bond_data = await self._bond_service.get_bond_list(force_refresh=force_refresh)
        bonds = pd.DataFrame(bond_data)
        
        result = run_allotment_analysis(bonds, {})
        result_dict = _to_dict(result)
        
        self._cache.set(cache_key, result_dict, ttl=CACHE_TTL["dual_low"])
        return result_dict
    
    async def get_redemption_strategy(self, force_refresh: bool = False) -> Dict:
        """获取强赎博弈策略"""
        cache_key = "redemption"
        
        if force_refresh:
            self._cache.delete(cache_key)
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        
        from src.strong_redemption import run_redemption_analysis
        
        bond_data = await self._bond_service.get_bond_list(force_refresh=force_refresh)
        bonds = pd.DataFrame(bond_data)
        
        result = run_redemption_analysis(bonds)
        result_dict = _to_dict(result)
        
        self._cache.set(cache_key, result_dict, ttl=CACHE_TTL["dual_low"])
        return result_dict
    
    async def get_stock_hunting_strategy(self, force_refresh: bool = False) -> Dict:
        """获取抢权博弈策略"""
        cache_key = "stock_hunting"
        
        try:
            if force_refresh:
                self._cache.delete(cache_key)
        except:
            pass
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        
        try:
            from src.stock_hunting import run_stock_hunting_analysis
            
            approval_data = await self._bond_service.get_bond_approval_data(force_refresh=force_refresh)
            approval_df = pd.DataFrame(approval_data)
            
            stock_codes = approval_df['正股代码'].dropna().unique().tolist()
            stock_codes = [str(c) for c in stock_codes if c]
            
            if stock_codes:
                from src.data_fetcher import BondDataFetcher
                fetcher = BondDataFetcher()
                valuation_df = fetcher.aksharer.get_stock_valuation(stock_codes)
                if not valuation_df.empty and 'market_cap' in valuation_df.columns:
                    approval_df = approval_df.merge(
                        valuation_df[['stock_code', 'market_cap']],
                        left_on='正股代码',
                        right_on='stock_code',
                        how='left'
                    )
            
            result = run_stock_hunting_analysis(approval_df, {})
            result_dict = _to_dict(result)
            
            import json
            test_json = json.dumps(result_dict, default=str)
            
            self._cache.set(cache_key, result_dict, ttl=CACHE_TTL["dual_low"])
            return result_dict
        except Exception as e:
            import traceback
            traceback.print_exc()
            return {"error": str(e), "detail": traceback.format_exc()}
    
    async def get_bond_progress(self, force_refresh: bool = False) -> Dict:
        """获取转债发行进度"""
        cache_key = "bond_progress"
        
        if force_refresh:
            self._cache.delete(cache_key)
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        
        from src.bond_progress import run_progress_monitor
        
        result = run_progress_monitor()
        result_dict = _to_dict(result)
        
        self._cache.set(cache_key, result_dict, ttl=CACHE_TTL["dual_low"])
        return result_dict
    
    async def run_all_strategies(self) -> Dict:
        """运行所有策略"""
        results = {}
        
        # 并行运行所有策略
        tasks = [
            self.get_dual_low_strategy(),
            self.get_multi_factor_strategy(),
            self.get_allotment_strategy(),
            self.get_redemption_strategy(),
            self.get_stock_hunting_strategy()
        ]
        
        results_list = await asyncio.gather(*tasks, return_exceptions=True)
        
        results['dual_low'] = results_list[0]
        results['multi_factor'] = results_list[1]
        results['allotment'] = results_list[2]
        results['redemption'] = results_list[3]
        results['stock_hunting'] = results_list[4]
        
        return results
