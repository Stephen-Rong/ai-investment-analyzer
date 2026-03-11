"""
公告数据 Fetcher - 巨潮资讯网 (cninfo)
"""

from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import logging

from .base import BaseFetcher

logger = logging.getLogger(__name__)

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
except ImportError:
    AKSHARE_AVAILABLE = False


class AnnouncementFetcher(BaseFetcher):
    """Fetch company announcements from cninfo (巨潮资讯网)"""
    
    # 高优先级公告关键词
    HIGH_PRIORITY_KEYWORDS = [
        '亏损', '减少', '下降', '下滑', '暴雷',
        '退市', 'ST', '*ST', '终止上市',
        '重组', '并购', '收购', '重大资产重组',
        '增持', '减持', '转让', '质押', '冻结', '解禁',
        '立案调查', '处罚', '违规', '警示',
        '停牌', '复牌', '暂停上市',
    ]
    
    # 中优先级公告关键词
    MEDIUM_PRIORITY_KEYWORDS = [
        '业绩预告', '业绩快报', '年报', '季报', '半年报',
        '分红', '送转', '配股', '派息',
        '股权变动', '实控人变更', '高管变动',
        '股权激励', '回购', '增发',
    ]
    
    def __init__(self, cache=None):
        super().__init__(cache)
        self.available = AKSHARE_AVAILABLE
        self.source_name = "巨潮资讯网"
    
    def fetch(self, symbol: str = None, limit: int = 10, days: int = 30) -> List[Dict[str, Any]]:
        """
        Fetch company announcements
        
        Args:
            symbol: 股票代码 (e.g., "601398" or "601398.SH")
            limit: 返回数量限制
            days: 查询天数范围 (默认30天，公告时效性强)
        
        Returns:
            List of normalized announcement items with priority
        """
        if not self.available:
            logger.warning("akshare not available for announcements")
            return []
        
        if not symbol:
            logger.warning("No symbol provided for announcement fetch")
            return []
        
        try:
            # 去除市场后缀
            clean_symbol = symbol.split('.')[0] if '.' in symbol else symbol
            
            # 计算日期范围
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)
            
            start_str = start_date.strftime('%Y%m%d')
            end_str = end_date.strftime('%Y%m%d')
            
            logger.info(f"Fetching announcements for {clean_symbol} from {start_str} to {end_str}")
            
            # 调用 akshare 公告 API
            df = ak.stock_zh_a_disclosure_report_cninfo(
                symbol=clean_symbol,
                start_date=start_str,
                end_date=end_str
            )
            
            if df.empty:
                logger.info(f"No announcements found for {clean_symbol}")
                return []
            
            # 标准化处理（含优先级标记）
            announcements = self._normalize_announcements(df, limit)
            
            logger.info(f"Fetched {len(announcements)} announcements for {clean_symbol}")
            return announcements[:limit] if limit else announcements
            
        except Exception as e:
            logger.error(f"Failed to fetch announcements for {symbol}: {e}")
            return []
    
    def _normalize_announcements(self, df, limit: int) -> List[Dict[str, Any]]:
        """标准化公告数据并标记优先级"""
        announcements = []
        
        for _, row in df.iterrows():
            try:
                title = str(row.get('公告标题', ''))
                stock_code = str(row.get('代码', ''))
                stock_name = str(row.get('简称', ''))
                publish_time = str(row.get('公告时间', ''))
                url = str(row.get('公告链接', ''))
                
                # 确定优先级
                priority = self._determine_priority(title)
                
                announcement = {
                    'title': title,
                    'content': f"{stock_name}({stock_code}) - {title}",
                    'publish_time': publish_time,
                    'source': self.source_name,
                    'url': url,
                    'type': 'announcement',
                    'priority': priority,
                    'metadata': {
                        'stock_code': stock_code,
                        'stock_name': stock_name,
                    }
                }
                
                announcements.append(announcement)
                
            except Exception as e:
                logger.warning(f"Error normalizing announcement row: {e}")
                continue
        
        # 按优先级排序（高优先级在前）
        priority_order = {'high': 0, 'medium': 1, 'low': 2}
        announcements.sort(key=lambda x: priority_order.get(x.get('priority', 'low'), 2))
        
        return announcements
    
    def _determine_priority(self, title: str) -> str:
        """
        根据标题关键词确定公告优先级
        
        Returns:
            'high' | 'medium' | 'low'
        """
        title_lower = str(title).lower()
        
        # 检查高优先级关键词
        for keyword in self.HIGH_PRIORITY_KEYWORDS:
            if keyword.lower() in title_lower:
                return 'high'
        
        # 检查中优先级关键词
        for keyword in self.MEDIUM_PRIORITY_KEYWORDS:
            if keyword.lower() in title_lower:
                return 'medium'
        
        # 默认为低优先级
        return 'low'
    
    def get_priority_summary(self, announcements: List[Dict]) -> Dict[str, int]:
        """
        获取公告优先级统计
        
        Returns:
            {'high': x, 'medium': y, 'low': z}
        """
        summary = {'high': 0, 'medium': 0, 'low': 0}
        for ann in announcements:
            priority = ann.get('priority', 'low')
            summary[priority] = summary.get(priority, 0) + 1
        return summary
    
    def get_high_priority_announcements(self, announcements: List[Dict]) -> List[Dict]:
        """获取高优先级公告"""
        return [ann for ann in announcements if ann.get('priority') == 'high']


def create_announcement_fetcher(cache=None) -> AnnouncementFetcher:
    """Factory function to create announcement fetcher"""
    return AnnouncementFetcher(cache=cache)
