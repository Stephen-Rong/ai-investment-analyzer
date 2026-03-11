import requests
import logging
from typing import List, Dict, Any, Optional
from datetime import datetime

from .base import BaseFetcher
from .rate_limiter import get_rate_limiter

logger = logging.getLogger(__name__)

RSSHUB_BASE_URL = "http://localhost:1200"


RSS_SOURCES = {
    "东方财富_股票": "/eastmoney/search/股票",
    "东方财富_财经": "/eastmoney/search/财经",
    "财新网": "/caixin/latest",
}


class RSSHubFetcher(BaseFetcher):
    """Fetch news from RSSHub"""
    
    def __init__(self, base_url: str = RSSHUB_BASE_URL, cache=None):
        super().__init__(cache)
        self.base_url = base_url
        self.rate_limiter = get_rate_limiter()
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        })
    
    def fetch(self, sources: Optional[List[str]] = None, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Fetch news from RSSHub sources
        
        Args:
            sources: RSS源列表，默认使用所有配置的源
            limit: 返回数量限制
        
        Returns:
            List of normalized news items
        """
        if sources is None:
            sources = list(RSS_SOURCES.keys())
        
        all_news = []
        
        for source_name in sources:
            if source_name not in RSS_SOURCES:
                logger.warning(f"Unknown RSS source: {source_name}")
                continue
            
            self.rate_limiter.sync_wait(source_name)
            
            try:
                route = RSS_SOURCES[source_name]
                url = f"{self.base_url}{route}"
                
                logger.info(f"Fetching RSS from {source_name}: {url}")
                response = self.session.get(url)
                response.raise_for_status()
                
                items = self._parse_rss(response.text, source_name)
                all_news.extend(items)
                logger.info(f"Fetched {len(items)} items from {source_name}")
                
            except Exception as e:
                logger.error(f"Failed to fetch RSS from {source_name}: {e}")
                continue
        
        unique_news = self._deduplicate(all_news, key='url')
        
        return unique_news[:limit] if limit else unique_news
    
    def _parse_rss(self, xml_content: str, source: str) -> List[Dict[str, Any]]:
        """Parse RSS XML content"""
        import xml.etree.ElementTree as ET
        
        news_items = []
        
        try:
            root = ET.fromstring(xml_content)
            
            for item in root.findall('.//item'):
                title = item.findtext('title', '')
                link = item.findtext('link', '')
                description = item.findtext('description', '')
                pub_date = item.findtext('pubDate', '')
                
                news_items.append({
                    'title': self._clean_html(title),
                    'content': self._clean_html(description),
                    'publish_time': self._parse_date(pub_date),
                    'source': source,
                    'url': link,
                })
            
        except ET.ParseError as e:
            logger.error(f"Failed to parse RSS XML: {e}")
        
        return news_items
    
    def _clean_html(self, text: str) -> str:
        """Remove HTML tags from text"""
        import re
        if not text:
            return ''
        text = re.sub(r'<[^>]+>', '', text)
        text = text.replace('&nbsp;', ' ')
        text = text.replace('&amp;', '&')
        text = text.replace('&lt;', '<')
        text = text.replace('&gt;', '>')
        text = text.replace('&quot;', '"')
        return text.strip()
    
    def _parse_date(self, date_str: str) -> str:
        """Parse various date formats to ISO format"""
        if not date_str:
            return datetime.now().isoformat()
        
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(date_str)
            return dt.isoformat()
        except Exception:
            return date_str
    
    def _deduplicate(self, news_list: List[Dict], key: str = 'url') -> List[Dict]:
        """Remove duplicate news items"""
        seen = set()
        result = []
        for item in news_list:
            value = item.get(key, '')
            if value and value in seen:
                continue
            if value:
                seen.add(value)
            result.append(item)
        return result
    
    def close(self):
        """Close HTTP client"""
        self.session.close()


def create_rsshub_fetcher(base_url: str = RSSHUB_BASE_URL, cache=None) -> RSSHubFetcher:
    """Factory function to create RSSHub fetcher"""
    return RSSHubFetcher(base_url=base_url, cache=cache)
