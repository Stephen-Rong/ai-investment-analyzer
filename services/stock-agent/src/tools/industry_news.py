"""
行业新闻抓取模块 - 多数据源

数据源:
- RSSHub 东方财富搜索
- akshare 个股新闻(按关键字搜索)
"""

import logging
import time
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

AKSHARE_AVAILABLE = False

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
    logger.info("akshare available for industry news")
except ImportError:
    logger.warning("akshare not available for industry news")


class IndustryNewsFetcher:
    """行业新闻抓取器 - 多数据源"""
    
    def __init__(self):
        self.akshare_available = AKSHARE_AVAILABLE
        self._init_rsshub()
    
    def _init_rsshub(self):
        """初始化RSSHub"""
        self.rsshub_base_url = "http://localhost:1200"
        self.rsshub_available = False
        
        try:
            import requests
            self.session = requests.Session()
            self.session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
            })
            response = self.session.get(self.rsshub_base_url, timeout=5)
            if response.status_code == 200:
                self.rsshub_available = True
                logger.info("RSSHub available for industry news")
            else:
                logger.warning(f"RSSHub returned status {response.status_code}")
        except Exception as e:
            logger.warning(f"RSSHub not available: {e}")
    
    def fetch_industry_news(
        self, 
        industry: str, 
        keywords: List[str],
        limit: int = 30
    ) -> List[Dict[str, Any]]:
        """
        抓取指定行业的新闻
        
        Args:
            industry: 行业名称
            keywords: 关键字列表
            limit: 返回数量限制
        
        Returns:
            新闻列表
        """
        all_news = []
        
        for keyword in keywords:
            keyword_limit = max(limit // len(keywords), 5)
            news = self._fetch_by_keyword(keyword, keyword_limit)
            all_news.extend(news)
        
        unique_news = self._deduplicate(all_news)
        result = unique_news[:limit]
        
        if result:
            self._save_to_cache(industry, result)
        
        return result
    
    def _fetch_by_keyword(self, keyword: str, limit: int = 10) -> List[Dict[str, Any]]:
        """按关键字抓取新闻"""
        results = []
        
        if self.rsshub_available:
            results.extend(self._fetch_from_rsshub(keyword, limit))
        
        if self.akshare_available and len(results) < limit:
            results.extend(self._fetch_from_akshare(keyword, limit // 2))
        
        return results
    
    def _fetch_from_rsshub(self, keyword: str, limit: int = 10) -> List[Dict[str, Any]]:
        """从RSSHub获取新闻"""
        try:
            from urllib.parse import quote
            encoded_keyword = quote(keyword)
            url = f"{self.rsshub_base_url}/eastmoney/search/{encoded_keyword}"
            response = self.session.get(url, timeout=10)
            response.raise_for_status()
            
            items = self._parse_rss(response.text, f"东方财富_{keyword}")
            logger.info(f"RSSHub fetched {len(items)} items for keyword: {keyword}")
            return items[:limit]
            
        except Exception as e:
            logger.warning(f"Failed to fetch from RSSHub for '{keyword}': {e}")
            return []
    
    def _fetch_from_akshare(self, keyword: str, limit: int = 10) -> List[Dict[str, Any]]:
        """从akshare获取新闻"""
        try:
            import pandas as pd
            
            df = ak.stock_news_em(symbol=keyword)
            
            if df is None or df.empty:
                return []
            
            news_items = []
            for _, row in df.head(limit).iterrows():
                news_items.append({
                    'title': row.get('关键词', '') + ' ' + row.get('新闻标题', ''),
                    'content': row.get('新闻内容', ''),
                    'publish_time': row.get('发布时间', ''),
                    'source': row.get('新闻来源', '东方财富'),
                    'url': row.get('新闻链接', ''),
                    'keyword': keyword,
                })
            
            logger.info(f"AkShare fetched {len(news_items)} items for keyword: {keyword}")
            return news_items
            
        except Exception as e:
            logger.warning(f"Failed to fetch from AkShare for '{keyword}': {e}")
            return []
    
    def _parse_rss(self, xml_content: str, source: str) -> List[Dict[str, Any]]:
        """解析RSS内容"""
        import re
        
        news_items = []
        
        try:
            import xml.etree.ElementTree as ET
            root = ET.fromstring(xml_content)
            
            for item in root.findall('.//item'):
                title = item.findtext('title', '')
                link = item.findtext('link', '')
                description = item.findtext('description', '')
                pub_date = item.findtext('pubDate', '')
                
                if title:
                    news_items.append({
                        'title': self._clean_html(title),
                        'content': self._clean_html(description),
                        'publish_time': self._parse_date(pub_date),
                        'source': source,
                        'url': link,
                    })
                    
        except ET.ParseError as e:
            logger.warning(f"Failed to parse RSS XML: {e}")
        except Exception as e:
            logger.warning(f"Error parsing RSS: {e}")
        
        return news_items
    
    def _clean_html(self, text: str) -> str:
        """清理HTML标签"""
        if not text:
            return ''
        import re
        text = re.sub(r'<[^>]+>', '', text)
        text = text.replace('&nbsp;', ' ')
        text = text.replace('&amp;', '&')
        text = text.replace('&lt;', '<')
        text = text.replace('&gt;', '>')
        text = text.replace('&quot;', '"')
        return text.strip()
    
    def _parse_date(self, date_str: str) -> str:
        """解析日期"""
        if not date_str:
            return str(time.time())
        
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(date_str)
            return dt.isoformat()
        except Exception:
            return date_str
    
    def _deduplicate(self, news_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """去重"""
        seen_urls = set()
        seen_titles = set()
        result = []
        
        for item in news_list:
            url = item.get('url', '')
            title = item.get('title', '')
            
            if url and url in seen_urls:
                continue
            if title and title in seen_titles:
                continue
            
            if url:
                seen_urls.add(url)
            if title:
                seen_titles.add(title)
            
            result.append(item)
        
        return result
    
    def _save_to_cache(self, industry: str, news_items: List[Dict[str, Any]]):
        """保存到统一缓存"""
        try:
            from .unified_cache import get_unified_cache, DataCategory
            import asyncio
            
            cache = get_unified_cache()
            
            symbol = f"industry:{industry}"
            
            async def _save():
                await cache.add_news_batch(symbol, news_items)
            
            try:
                asyncio.run(_save())
                logger.info(f"Saved {len(news_items)} industry news to cache for {industry}")
            except RuntimeError as e:
                if "event loop is already running" in str(e):
                    pass
                else:
                    raise
                
        except Exception as e:
            logger.warning(f"Failed to save industry news to cache: {e}")
    
    def close(self):
        """关闭连接"""
        if hasattr(self, 'session'):
            self.session.close()


_industry_news_fetcher: Optional[IndustryNewsFetcher] = None


def get_industry_news_fetcher() -> IndustryNewsFetcher:
    """获取行业新闻抓取器单例"""
    global _industry_news_fetcher
    if _industry_news_fetcher is None:
        _industry_news_fetcher = IndustryNewsFetcher()
    return _industry_news_fetcher
