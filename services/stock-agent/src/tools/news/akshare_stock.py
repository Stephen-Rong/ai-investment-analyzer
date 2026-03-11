from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import logging
import random

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
except ImportError:
    AKSHARE_AVAILABLE = False

from .base import BaseFetcher

logger = logging.getLogger(__name__)


class AkshareStockFetcher(BaseFetcher):
    """Fetch stock news from akshare"""
    
    def __init__(self, cache=None):
        super().__init__(cache)
        self.available = AKSHARE_AVAILABLE
    
    def fetch(self, symbol: Optional[str] = None, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Fetch stock news
        
        Args:
            symbol: 股票代码 (e.g., "000001")
            limit: 返回数量限制
        
        Returns:
            List of normalized news items
        """
        if not self.available:
            logger.warning("akshare not available")
            return []
        
        news_items = []
        
        if symbol:
            news_items.extend(self._fetch_stock_news(symbol, limit))
        
        news_items.extend(self._fetch_main_news(limit))
        
        unique_news = self._deduplicate(news_items, key='url')
        
        return unique_news[:limit] if limit else unique_news
    
    def _fetch_stock_news(self, symbol: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Fetch news for specific stock"""
        try:
            df = ak.stock_news_em(symbol=symbol)
            news = []
            for _, row in df.head(limit).iterrows():
                # 关键词列包含股票代码
                keyword = row.get('关键词', '')
                news_symbol = keyword if keyword and len(keyword) in [6, 7] else symbol
                news.append({
                    'title': row.get('关键词', '') + ' ' + row.get('新闻标题', ''),
                    'content': row.get('新闻内容', ''),
                    'publish_time': row.get('发布时间', ''),
                    'source': row.get('新闻来源', '东方财富'),
                    'url': row.get('新闻链接', ''),
                    'symbol': news_symbol,  # 使用关键词中的股票代码
                })
            logger.info(f"Fetched {len(news)} news for {symbol} from akshare")
            return news
        except Exception as e:
            logger.error(f"Failed to fetch stock news for {symbol}: {e}")
            return []
    
    def _fetch_main_news(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Fetch main stock news"""
        try:
            df = ak.stock_news_main_cx()
            news = []
            for _, row in df.head(limit).iterrows():
                news.append({
                    'title': row.get('标题', ''),
                    'content': row.get('内容', row.get('概要', '')),
                    'publish_time': row.get('发布时间', ''),
                    'source': row.get('来源', '财经网'),
                    'url': row.get('链接', ''),
                    'symbol': 'MACRO',  # 市场新闻设置为 MACRO
                })
            logger.info(f"Fetched {len(news)} main news from akshare")
            return news
        except Exception as e:
            logger.error(f"Failed to fetch main news: {e}")
            return []
    
    def _deduplicate(self, news_list: List[Dict], key: str = 'url') -> List[Dict]:
        """Remove duplicate news items"""
        seen = set()
        result = []
        for item in news_list:
            value = item.get(key, '')
            if value and value not in seen:
                seen.add(value)
                result.append(item)
        return result


def create_stock_fetcher(cache=None) -> AkshareStockFetcher:
    """Factory function to create stock fetcher"""
    return AkshareStockFetcher(cache=cache)
