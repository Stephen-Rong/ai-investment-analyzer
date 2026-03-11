from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class BaseFetcher(ABC):
    """Base class for news fetchers"""
    
    def __init__(self, cache=None):
        self.cache = cache
    
    @abstractmethod
    def fetch(self, **kwargs) -> List[Dict[str, Any]]:
        """
        Fetch news from source
        
        Returns:
            List of news items with keys: title, content, publish_time, source, url
        """
        pass
    
    def normalize_news_item(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize news item to standard format"""
        return {
            'title': str(item.get('title', item.get('新闻标题', ''))),
            'content': str(item.get('content', item.get('新闻内容', item.get('summary', '')))),
            'publish_time': item.get('publish_time', item.get('发布时间', '')),
            'source': item.get('source', item.get('新闻来源', '')),
            'url': item.get('url', item.get('新闻链接', '')),
        }
    
    def get_cache_key(self, source: str, **kwargs) -> str:
        """Generate cache key for the fetch request"""
        params = '_'.join(f"{k}={v}" for k, v in sorted(kwargs.items()))
        return f"news:{source}:{params}" if params else f"news:{source}"
