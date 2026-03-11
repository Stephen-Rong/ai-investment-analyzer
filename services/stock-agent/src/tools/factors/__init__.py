"""
因子模块 - 量化选股因子计算和管理
"""

from .registry import (
    FactorRegistry,
    get_registry,
    get_factor_config,
    get_available_strategies,
    get_strategy_description,
    registry
)

__all__ = [
    'FactorRegistry',
    'get_registry',
    'get_factor_config',
    'get_available_strategies',
    'get_strategy_description',
    'registry'
]
