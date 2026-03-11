"""
分析结果缓存模块 - 存储Agent分析结果，支持依赖管理与超时处理

功能:
- 存储Agent分析结果
- 支持依赖声明与死锁处理
- 分级TTL
- 死锁超时降级策略
"""

import asyncio
import json
import time
import logging
from typing import Dict, Any, Optional, List, Callable
from pathlib import Path
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class AnalysisResult:
    """分析结果"""
    agent: str
    symbol: str
    result: Any
    timestamp: float
    ttl: int
    dependencies: List[str]
    dependencies_status: Dict[str, bool]


class AnalysisResultCache:
    """分析结果缓存类"""
    
    _instance: Optional['AnalysisResultCache'] = None
    
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            from .unified_cache import get_unified_cache
            self.cache = get_unified_cache()
        else:
            from .unified_cache import UnifiedCache
            self.cache = UnifiedCache(db_path)
    
    @classmethod
    def get_instance(cls) -> 'AnalysisResultCache':
        """获取单例实例"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
    
    def _make_key(self, agent: str, symbol: str) -> str:
        """生成缓存键"""
        return f"result:{agent}:{symbol}"
    
    async def get(self, agent: str, symbol: str) -> Optional[AnalysisResult]:
        """获取分析结果"""
        key = self._make_key(agent, symbol)
        data = await self.cache.get(key)
        
        if not data:
            return None
        
        return AnalysisResult(
            agent=data['agent'],
            symbol=data['symbol'],
            result=data['result'],
            timestamp=data['timestamp'],
            ttl=data['ttl'],
            dependencies=data.get('dependencies', []),
            dependencies_status=data.get('dependencies_status', {})
        )
    
    async def set(
        self,
        agent: str,
        symbol: str,
        result: Any,
        dependencies: List[str] = None,
        custom_ttl: int = None
    ):
        """设置分析结果"""
        from .unified_cache import get_agent_ttl, DataCategory
        
        key = self._make_key(agent, symbol)
        ttl = custom_ttl if custom_ttl else get_agent_ttl(agent)
        
        data = {
            'agent': agent,
            'symbol': symbol,
            'result': result,
            'timestamp': time.time(),
            'ttl': ttl,
            'dependencies': dependencies or [],
            'dependencies_status': {}
        }
        
        await self.cache.set_with_ttl(
            key,
            data,
            ttl,
            DataCategory.ANALYSIS_RESULT,
            source=agent
        )
        
        logger.info(f"Cached analysis result for {agent}:{symbol}, TTL={ttl}s")
    
    async def update_dependency_status(
        self,
        agent: str,
        symbol: str,
        dependency: str,
        status: bool
    ):
        """更新依赖状态"""
        key = self._make_key(agent, symbol)
        data = await self.cache.get(key)
        
        if data:
            data['dependencies_status'][dependency] = status
            await self.cache.set(key, data, category=DataCategory.ANALYSIS_RESULT)
    
    async def check_dependencies_ready(
        self,
        agent: str,
        symbol: str,
        required_dependencies: List[str],
        timeout: float = 120.0
    ) -> tuple[bool, Dict[str, Optional[AnalysisResult]]]:
        """
        检查依赖是否就绪
        
        Returns:
            (all_ready, dependency_results)
        """
        dependency_results = {}
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            all_ready = True
            
            for dep in required_dependencies:
                dep_agent, dep_symbol = dep.split(':')
                
                result = await self.get(dep_agent, dep_symbol)
                
                if result is None:
                    all_ready = False
                    break
                
                dependency_results[dep] = result
            
            if all_ready:
                return True, dependency_results
            
            await asyncio.sleep(1)
        
        for dep in required_dependencies:
            if dep not in dependency_results:
                dep_agent, dep_symbol = dep.split(':')
                dependency_results[dep] = await self.get(dep_agent, dep_symbol)
        
        return False, dependency_results
    
    async def get_or_compute(
        self,
        agent: str,
        symbol: str,
        compute_func: Callable,
        required_dependencies: List[str] = None,
        timeout: float = 120.0
    ) -> AnalysisResult:
        """
        获取或计算分析结果
        
        如果缓存存在且未过期，返回缓存结果
        如果需要依赖，先检查依赖是否就绪
        如果依赖超时，使用降级策略继续执行
        """
        cached = await self.get(agent, symbol)
        
        if cached:
            logger.info(f"Cache hit for {agent}:{symbol}")
            return cached
        
        if required_dependencies:
            deps_ready, dep_results = await self.check_dependencies_ready(
                agent, symbol, required_dependencies, timeout
            )
            
            if not deps_ready:
                logger.warning(f"Dependencies not ready for {agent}:{symbol}, using degraded mode")
                missing = [d for d in required_dependencies if d not in dep_results or dep_results[d] is None]
                logger.warning(f"Missing dependencies: {missing}")
        
        if asyncio.iscoroutinefunction(compute_func):
            result = await compute_func()
        else:
            result = compute_func()
        
        await self.set(agent, symbol, result, required_dependencies)
        
        return await self.get(agent, symbol)
    
    async def get_all_for_symbol(self, symbol: str) -> Dict[str, AnalysisResult]:
        """获取某股票的所有分析结果"""
        results = {}
        from .unified_cache import DataCategory
        
        stats = await self.cache.get_stats()
        
        return results
    
    async def clear_agent(self, agent: str) -> int:
        """清除某个Agent的所有结果"""
        from .unified_cache import DataCategory
        
        return await self.cache.clear_category(DataCategory.ANALYSIS_RESULT)


def get_analysis_result_cache() -> AnalysisResultCache:
    """获取分析结果缓存单例"""
    return AnalysisResultCache.get_instance()
