from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import logging

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
except ImportError:
    AKSHARE_AVAILABLE = False

from .base import BaseFetcher

logger = logging.getLogger(__name__)


class AkshareMacroFetcher(BaseFetcher):
    """Fetch macro/economic news from akshare"""
    
    def __init__(self, cache=None):
        super().__init__(cache)
        self.available = AKSHARE_AVAILABLE
    
    def fetch(self, date: Optional[str] = None, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Fetch macro/economic news
        
        Args:
            date: 日期字符串 (YYYYMMDD), 默认为今天
            limit: 返回数量限制
        
        Returns:
            List of normalized news items
        """
        if not self.available:
            logger.warning("akshare not available")
            return []
        
        if not date:
            date = datetime.now().strftime('%Y%m%d')
        
        news_items = []
        
        news_items.extend(self._fetch_cctv_news(date, limit))
        
        news_items.extend(self._fetch_economic_calendar(date, limit))
        
        unique_news = self._deduplicate(news_items, key='url')
        
        return unique_news[:limit] if limit else unique_news
    
    def _fetch_cctv_news(self, date: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Fetch CCTV news"""
        try:
            df = ak.news_cctv(date=date)
            news = []
            for _, row in df.head(limit).iterrows():
                news.append({
                    'title': row.get('标题', ''),
                    'content': row.get('内容', row.get('概要', '')),
                    'publish_time': row.get('发布时间', ''),
                    'source': 'CCTV',
                    'url': row.get('链接', ''),
                })
            logger.info(f"Fetched {len(news)} CCTV news for {date}")
            return news
        except Exception as e:
            logger.error(f"Failed to fetch CCTV news: {e}")
            return []
    
    def _fetch_economic_calendar(self, date: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Fetch economic calendar from Baidu"""
        try:
            df = ak.news_economic_baidu(date=date)
            news = []
            for _, row in df.head(limit).iterrows():
                title = f"{row.get('时间', '')} {row.get('事件', '')}"
                news.append({
                    'title': title,
                    'content': row.get('影响', ''),
                    'publish_time': row.get('发布时间', date),
                    'source': '百度财经',
                    'url': '',
                })
            logger.info(f"Fetched {len(news)} economic calendar items for {date}")
            return news
        except Exception as e:
            logger.error(f"Failed to fetch economic calendar: {e}")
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


def create_macro_fetcher(cache=None) -> AkshareMacroFetcher:
    """Factory function to create macro fetcher"""
    return AkshareMacroFetcher(cache=cache)
