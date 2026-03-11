"""
转债数据服务层

复用 src/data_fetcher.py 的逻辑，添加缓存层
"""
from typing import Optional, Dict, Any, List
import sys
import os
import math
import time
import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.data_fetcher import BondDataFetcher
from app.services.cache import SQLiteCache, get_cache

# 缓存TTL配置（单位：秒）
CACHE_TTL = {
    "bond_list": 3600,        # 1小时
    "bond_approval": 7200,    # 2小时
    "bond_spot": 1800,        # 30分钟
    "dual_low": 3600,         # 1小时
    "multi_factor": 3600,     # 1小时
    "allotment": 3600,        # 1小时
    "redemption": 3600,       # 1小时
    "stock_hunting": 3600,   # 1小时
}


def _convert_nan_to_none(value):
    """将NaN和Inf转换为None，将datetime转换为字符串"""
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
    if isinstance(value, dict):
        return {k: _convert_nan_to_none(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_convert_nan_to_none(item) for item in value]
    # 处理datetime/date对象
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    # 处理pandas Timestamp和NaT
    try:
        import pandas as pd
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        if value is pd.NaT:
            return None
    except ImportError:
        pass
    return value


def _clean_record(record: Dict) -> Dict:
    """清理记录中的NaN值"""
    return {k: _convert_nan_to_none(v) for k, v in record.items()}


class BondService:
    """转债数据服务（单例模式）"""
    
    _instance: Optional['BondService'] = None
    _initialized: bool = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if BondService._initialized:
            return
        
        self.fetcher = BondDataFetcher()
        self._cache: SQLiteCache = get_cache()
        self._bond_list_cache: Optional[List[Dict]] = None
        self._approval_cache: Optional[List[Dict]] = None
        self._cache_timestamps: Dict[str, float] = {}
        
        BondService._initialized = True
    
    async def get_bond_list(self, force_refresh: bool = False) -> List[Dict]:
        """
        获取转债列表（带缓存）
        
        缓存策略：
        - 内存缓存（优先，检查TTL）
        - SQLite缓存（备选）
        - 强制刷新时同时更新两种缓存
        """
        cache_key = "bond_list"
        ttl = CACHE_TTL["bond_list"]
        
        if not force_refresh:
            if self._bond_list_cache is not None:
                ts = self._cache_timestamps.get(cache_key, 0)
                if time.time() - ts < ttl:
                    return [_clean_record(r) for r in self._bond_list_cache]
            
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._bond_list_cache = cached
                self._cache_timestamps[cache_key] = time.time()
                return [_clean_record(r) for r in cached]
        
        df = self.fetcher.get_bond_list()
        
        bonds = [_clean_record(r) for r in (df.to_dict('records') if not df.empty else [])]
        
        self._cache.set(cache_key, bonds, ttl=ttl)
        self._bond_list_cache = bonds
        self._cache_timestamps[cache_key] = time.time()
        
        return bonds
    
    async def get_bond_spot(self) -> List[Dict]:
        """获取实时行情"""
        cache_key = "bond_spot"
        ttl = CACHE_TTL["bond_spot"]
        
        cached = self._cache.get(cache_key)
        if cached is not None:
            return [_clean_record(r) for r in cached]
        
        df = self.fetcher.aksharer.get_bond_spot()
        result = [_clean_record(r) for r in (df.to_dict('records') if not df.empty else [])]
        
        self._cache.set(cache_key, result, ttl=ttl)
        return result
    
    async def get_bond_approval_data(self, force_refresh: bool = False) -> List[Dict]:
        """
        获取转债审批进度数据（带缓存）
        
        缓存策略：内存缓存 + SQLite缓存
        """
        cache_key = "bond_approval"
        ttl = CACHE_TTL["bond_approval"]
        
        if not force_refresh:
            if self._approval_cache is not None:
                ts = self._cache_timestamps.get(cache_key, 0)
                if time.time() - ts < ttl:
                    return [_clean_record(r) for r in self._approval_cache]
            
            cached = self._cache.get(cache_key)
            if cached is not None:
                self._approval_cache = cached
                self._cache_timestamps[cache_key] = time.time()
                return [_clean_record(r) for r in cached]
        
        df = self.fetcher.get_bond_approval_data()
        
        result = [_clean_record(r) for r in (df.to_dict('records') if not df.empty else [])]
        
        self._cache.set(cache_key, result, ttl=ttl)
        self._approval_cache = result
        self._cache_timestamps[cache_key] = time.time()
        
        return result
    
    async def get_bond_detail(self, bond_code: str) -> Optional[Dict]:
        """获取单个转债详情"""
        bonds = await self.get_bond_list()
        
        for bond in bonds:
            if bond.get('code') == bond_code or bond.get('bond_code') == bond_code:
                return bond
        
        return None
