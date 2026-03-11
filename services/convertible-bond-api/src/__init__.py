"""
可转债套利分析程序
"""
from .config import Config, get_config
from .data_fetcher import BondDataFetcher, DataManager
from .dual_low import DualLowStrategy, BondSelection
from .allotment import AllotmentStrategy, AllotmentOpportunity

__version__ = '1.0.0'
__all__ = [
    'Config',
    'get_config',
    'BondDataFetcher',
    'DataManager',
    'DualLowStrategy',
    'BondSelection',
    'AllotmentStrategy',
    'AllotmentOpportunity',
]
