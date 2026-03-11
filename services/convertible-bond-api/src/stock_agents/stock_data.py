"""
股票数据获取模块
基于 efinance 库获取 A 股和港股通数据
"""
import sys
import os
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import logging

# 添加 efinance 到路径（如果需要本地安装）
# efinance_path = os.environ.get("EFINANCE_PATH", "./efinance")
# if os.path.exists(efinance_path) and efinance_path not in sys.path:
#     sys.path.insert(0, efinance_path)

ef = None
EFINANCE_AVAILABLE = False

try:
    import efinance
    ef = efinance
    EFINANCE_AVAILABLE = True
    logging.info("efinance 库导入成功")
except ImportError as e:
    logging.warning(f"efinance 不可用: {e}")
    # 创建模拟ef对象以避免后续错误
    class MockEfinance:
        class stock:
            @staticmethod
            def get_realtime_quotes(*args, **kwargs):
                return None
            @staticmethod
            def get_quote_history(*args, **kwargs):
                return None
    ef = MockEfinance()

logger = logging.getLogger(__name__)


class StockDataFetcher:
    """股票数据获取器"""
    
    def __init__(self):
        if not EFINANCE_AVAILABLE:
            raise ImportError("efinance 库不可用，请安装或配置路径")
    
    def get_stock_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        获取股票实时行情
        
        Args:
            symbol: 股票代码 (格式: 000001.SZ, 00700.HK)
        
        Returns:
            股票行情字典或None
        """
        if ef is None:
            logger.warning("efinance不可用，无法获取行情")
            return None
            
        try:
            # efinance 支持的格式: '000001' (自动识别市场) 或 '000001.SZ'
            clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
            
            # 获取实时行情
            df = ef.stock.get_realtime_quotes(clean_symbol)
            if df is None:
                logger.warning(f"无法获取股票行情: {symbol}")
                return None
            
            # 检查是否为空
            if hasattr(df, 'empty') and df.empty:
                logger.warning(f"股票行情数据为空: {symbol}")
                return None
            
            # 转换为字典
            quote = df.iloc[0].to_dict()
            
            # 标准化字段名
            return {
                'symbol': symbol,
                'name': quote.get('股票名称', ''),
                'price': float(quote.get('最新价', 0)),
                'change': float(quote.get('涨跌幅', 0)),
                'change_pct': float(quote.get('涨跌幅', 0)),
                'volume': int(quote.get('成交量', 0)),
                'amount': float(quote.get('成交额', 0)),
                'high': float(quote.get('最高', 0)),
                'low': float(quote.get('最低', 0)),
                'open': float(quote.get('今开', 0)),
                'pre_close': float(quote.get('昨收', 0)),
                'market_cap': float(quote.get('总市值', 0)),
                'pe_ratio': float(quote.get('市盈率', 0)),
                'pb_ratio': float(quote.get('市净率', 0)),
                'timestamp': datetime.now().isoformat()
            }
            
        except Exception as e:
            logger.error(f"获取股票行情失败 {symbol}: {e}")
            return None
    
    def get_stock_history(self, symbol: str, period: str = '1y') -> Optional[pd.DataFrame]:
        """
        获取股票历史数据
        
        Args:
            symbol: 股票代码
            period: 时间周期 ('1d', '5d', '1m', '3m', '6m', '1y', '2y', '5y')
        
        Returns:
            DataFrame 历史数据
        """
        if ef is None:
            logger.warning("efinance不可用，无法获取历史数据")
            return None
            
        try:
            clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
            
            # 计算开始日期
            end_date = datetime.now()
            if period == '1d':
                start_date = end_date - timedelta(days=1)
            elif period == '5d':
                start_date = end_date - timedelta(days=5)
            elif period == '1m':
                start_date = end_date - timedelta(days=30)
            elif period == '3m':
                start_date = end_date - timedelta(days=90)
            elif period == '6m':
                start_date = end_date - timedelta(days=180)
            elif period == '1y':
                start_date = end_date - timedelta(days=365)
            elif period == '2y':
                start_date = end_date - timedelta(days=730)
            elif period == '5y':
                start_date = end_date - timedelta(days=1825)
            else:
                start_date = end_date - timedelta(days=365)  # 默认1年
            
            # 获取历史数据
            # 注意：efinance的get_quote_history参数可能需要调整
            df = ef.stock.get_quote_history(
                stock_codes=clean_symbol,
                beg=start_date.strftime('%Y%m%d'),
                end=end_date.strftime('%Y%m%d'),
                klt=101  # 日线，根据efinance文档调整
            )
            
            if df is None:
                logger.warning(f"无法获取历史数据: {symbol}")
                return None
            
            # 检查DataFrame是否为空
            if hasattr(df, 'empty') and df.empty:
                logger.warning(f"历史数据为空: {symbol}")
                return None
            
            return df
            
        except Exception as e:
            logger.error(f"获取股票历史数据失败 {symbol}: {e}")
            return None
    
    def get_stock_fundamentals(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        获取股票基本面数据
        
        Args:
            symbol: 股票代码
        
        Returns:
            基本面数据字典
        """
        try:
            # 获取财务数据
            clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
            
            # efinance 财务数据接口
            # 这里需要根据实际API调整
            quote = self.get_stock_quote(symbol)
            if not quote:
                return None
            
            # 从行情数据中提取基本面指标
            fundamentals = {
                'symbol': symbol,
                'pe_ratio': quote.get('pe_ratio'),
                'pb_ratio': quote.get('pb_ratio'),
                'market_cap': quote.get('market_cap'),
                'dividend_yield': 0,  # 需要具体API
                'roe': 0,  # 需要具体API
                'debt_ratio': 0,  # 需要具体API
                'revenue_growth': 0,  # 需要具体API
                'profit_growth': 0,  # 需要具体API
                'timestamp': datetime.now().isoformat()
            }
            
            return fundamentals
            
        except Exception as e:
            logger.error(f"获取股票基本面数据失败 {symbol}: {e}")
            return None
    
    def search_stocks(self, keyword: str) -> List[Dict[str, Any]]:
        """
        搜索股票
        
        Args:
            keyword: 搜索关键词（代码或名称）
        
        Returns:
            股票列表
        """
        if ef is None:
            logger.warning("efinance不可用，无法搜索股票")
            return []
            
        try:
            # efinance 搜索功能
            df = ef.stock.get_realtime_quotes()
            if df is None:
                return []
            
            # 检查是否为空
            if hasattr(df, 'empty') and df.empty:
                return []
            
            # 过滤搜索结果
            keyword_lower = keyword.lower()
            results = []
            
            for _, row in df.iterrows():
                stock_code = str(row.get('股票代码', ''))
                stock_name = str(row.get('股票名称', ''))
                
                if (keyword_lower in stock_code.lower() or 
                    keyword_lower in stock_name.lower()):
                    
                    result = {
                        'symbol': stock_code,
                        'name': stock_name,
                        'price': float(row.get('最新价', 0)),
                        'change': float(row.get('涨跌幅', 0)),
                        'market': self._detect_market(stock_code)
                    }
                    results.append(result)
            
            return results[:10]  # 返回前10个结果
            
        except Exception as e:
            logger.error(f"搜索股票失败 {keyword}: {e}")
            return []
    
    def _detect_market(self, symbol: str) -> str:
        """检测股票市场"""
        if symbol.endswith('.SZ'):
            return '深圳'
        elif symbol.endswith('.SH'):
            return '上海'
        elif symbol.endswith('.HK'):
            return '香港'
        elif symbol.startswith('00') or symbol.startswith('30'):
            return '深圳'
        elif symbol.startswith('60'):
            return '上海'
        elif symbol.startswith('90'):
            return '科创板'
        elif symbol.startswith('688'):
            return '科创板'
        else:
            return '未知'


# 单例实例
_stock_fetcher_instance = None

def get_stock_fetcher() -> StockDataFetcher:
    """获取股票数据获取器单例"""
    global _stock_fetcher_instance
    if _stock_fetcher_instance is None:
        _stock_fetcher_instance = StockDataFetcher()
    return _stock_fetcher_instance