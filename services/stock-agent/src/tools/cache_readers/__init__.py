"""
缓存读取器模块 - 从统一缓存读取数据的工具

提供标准化的缓存读取接口:
- get_cached_market_data: 实时行情
- get_cached_kline_daily: 日K线
- get_cached_kline_intraday: 分钟K线
- get_cached_financial_reports: 财务报告
- get_cached_news: 新闻数据
- get_cached_macro_data: 宏观数据
- get_cached_reference_data: 参考数据
"""

from .market_data_reader import get_cached_market_data
from .kline_daily_reader import get_cached_kline_daily
from .kline_intraday_reader import get_cached_kline_intraday
from .financial_reader import get_cached_financial_reports
from .news_reader import get_cached_news
from .macro_reader import get_cached_macro_data
from .reference_reader import get_cached_reference_data

__all__ = [
    'get_cached_market_data',
    'get_cached_kline_daily',
    'get_cached_kline_intraday',
    'get_cached_financial_reports',
    'get_cached_news',
    'get_cached_macro_data',
    'get_cached_reference_data',
]
