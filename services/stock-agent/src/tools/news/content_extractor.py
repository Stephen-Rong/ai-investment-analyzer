import httpx
import logging
import re
from typing import List, Dict, Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

HIGH_VALUE_KEYWORDS = [
    '财报', '年报', '季报', '业绩', '盈利', '亏损', '营收', '利润',
    '涨停', '跌停', '停牌', '复牌', '退市', '上市', 'IPO',
    '并购', '重组', '定增', '配股', '分红', '送股', '增减持',
    '制裁', '禁令', '调查', '处罚', '诉讼', '违规',
    '政策', '利好', '利空', '央行', '证监会', '银保监会',
    '突破', '创新', '新技术', '新产品', '签订', '合作',
    '大幅', '暴涨', '暴跌', '飙升', '骤降',
]


class ContentExtractor:
    """Extract full content from news URLs (20% trigger rate)"""
    
    def __init__(self, cache=None):
        self.cache = cache
        self.client = httpx.Client(timeout=15.0, headers={
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        })
    
    def should_extract(self, title: str, content: str = '') -> bool:
        """Determine if full content should be extracted (20% trigger)"""
        text = (title + ' ' + content).lower()
        
        for keyword in HIGH_VALUE_KEYWORDS:
            if keyword.lower() in text:
                return True
        
        return False
    
    async def extract_content(self, url: str, title: str) -> Optional[str]:
        """Extract full content from URL"""
        if not url:
            return None
        
        if self.cache:
            cached = await self.cache.get_content(url)
            if cached:
                logger.info(f"Content cache hit for {url}")
                return cached
        
        try:
            logger.info(f"Extracting content from {url}")
            response = self.client.get(url)
            response.raise_for_status()
            
            content = self._extract_text(response.text, url)
            
            if content and self.cache:
                await self.cache.set_content(url, content)
            
            return content
            
        except Exception as e:
            logger.error(f"Failed to extract content from {url}: {e}")
            return None
    
    def _extract_text(self, html: str, url: str) -> str:
        """Extract readable text from HTML"""
        import re
        
        text = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<nav[^>]*>.*?</nav>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<footer[^>]*>.*?</footer>', '', text, flags=re.DOTALL | re.IGNORECASE)
        text = re.sub(r'<header[^>]*>.*?</header>', '', text, flags=re.DOTALL | re.IGNORECASE)
        
        text = re.sub(r'<[^>]+>', ' ', text)
        
        text = re.sub(r'\s+', ' ', text)
        
        entities = {
            '&nbsp;': ' ',
            '&amp;': '&',
            '&lt;': '<',
            '&gt;': '>',
            '&quot;': '"',
            '&#39;': "'",
            '&mdash;': '—',
            '&ndash;': '–',
        }
        for entity, char in entities.items():
            text = text.replace(entity, char)
        
        text = text.strip()
        
        return text[:5000]
    
    def process_news_list(self, news_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Process news list - extract full content for ~20% high-value items"""
        import asyncio
        
        results = []
        extract_count = 0
        total = len(news_list)
        
        for item in news_list:
            title = item.get('title', '')
            content = item.get('content', '')
            url = item.get('url', '')
            
            if self.should_extract(title, content):
                extract_count += 1
                item['content_type'] = 'full'
            else:
                item['content_type'] = 'summary'
            
            results.append(item)
        
        logger.info(f"Content extraction: {extract_count}/{total} ({extract_count*100//total}%) marked for full extraction")
        
        return results
    
    def close(self):
        """Close HTTP client"""
        self.client.close()


_content_extractor: Optional[ContentExtractor] = None


def get_content_extractor(cache=None) -> ContentExtractor:
    """Get singleton content extractor"""
    global _content_extractor
    if _content_extractor is None:
        _content_extractor = ContentExtractor(cache=cache)
    return _content_extractor
