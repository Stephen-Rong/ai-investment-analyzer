"""
研报数据 Fetcher - 东方财富研报中心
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


class ResearchReportFetcher(BaseFetcher):
    """Fetch research reports from East Money (东方财富)"""
    
    def __init__(self, cache=None):
        super().__init__(cache)
        self.available = AKSHARE_AVAILABLE
        self.source_name = "东方财富研报中心"
    
    def fetch(self, symbol: str = None, limit: int = 10, days: int = 365) -> List[Dict[str, Any]]:
        """
        Fetch research reports for a stock
        
        Args:
            symbol: 股票代码 (e.g., "601398")
            limit: 返回数量限制
            days: 查询天数范围 (默认365天，研报频率较低)
        
        Returns:
            List of normalized research report items
        """
        if not self.available:
            logger.warning("akshare not available for research reports")
            return []
        
        if not symbol:
            logger.warning("No symbol provided for research report fetch")
            return []
        
        try:
            # 去除市场后缀
            clean_symbol = symbol.split('.')[0] if '.' in symbol else symbol
            
            logger.info(f"Fetching research reports for {clean_symbol} from East Money")
            
            # 调用 akshare 研报 API
            df = ak.stock_research_report_em(symbol=clean_symbol)
            
            if df.empty:
                logger.info(f"No research reports found for {clean_symbol}")
                return []
            
            # 标准化处理
            reports = self._normalize_reports(df, limit)
            
            logger.info(f"Fetched {len(reports)} research reports for {clean_symbol}")
            return reports[:limit] if limit else reports
            
        except Exception as e:
            logger.error(f"Failed to fetch research reports for {symbol}: {e}")
            return []
    
    def _normalize_reports(self, df, limit: int) -> List[Dict[str, Any]]:
        """标准化研报数据"""
        reports = []
        
        for _, row in df.head(limit * 2).iterrows():  # 多取一些用于去重
            try:
                # 提取关键字段
                title = str(row.get('报告名称', ''))
                stock_name = str(row.get('股票简称', ''))
                institution = str(row.get('机构', '未知机构'))
                rating = str(row.get('东财评级', '无评级'))
                report_date = str(row.get('日期', ''))
                pdf_url = str(row.get('报告PDF链接', ''))
                
                # 构建内容摘要
                eps_2025 = row.get('2025-盈利预测-收益', 'N/A')
                pe_2025 = row.get('2025-盈利预测-市盈率', 'N/A')
                eps_2026 = row.get('2026-盈利预测-收益', 'N/A')
                pe_2026 = row.get('2026-盈利预测-市盈率', 'N/A')
                
                content_parts = [
                    f"机构评级: {rating}",
                    f"2025预测: EPS={eps_2025}, PE={pe_2025}",
                    f"2026预测: EPS={eps_2026}, PE={pe_2026}",
                ]
                content = ' | '.join(filter(lambda x: 'N/A' not in x, content_parts))
                
                report = {
                    'title': f"【{institution}】{title}",
                    'content': content if content else f"评级: {rating}",
                    'publish_time': report_date,
                    'source': f"{institution}-{self.source_name}",
                    'url': pdf_url,
                    'type': 'research_report',
                    'priority': self._get_priority_by_rating(rating),
                    'metadata': {
                        'institution': institution,
                        'rating': rating,
                        'stock_name': stock_name,
                        'eps_2025': eps_2025,
                        'pe_2025': pe_2025,
                    }
                }
                
                reports.append(report)
                
            except Exception as e:
                logger.warning(f"Error normalizing report row: {e}")
                continue
        
        # 去重（基于 URL）
        unique_reports = self._deduplicate(reports, key='url')
        
        return unique_reports
    
    def _get_priority_by_rating(self, rating: str) -> str:
        """根据评级确定优先级"""
        rating = str(rating).strip()
        
        high_priority = ['买入', '强烈推荐', '增持']
        low_priority = ['减持', '卖出', '中性']
        
        if any(keyword in rating for keyword in high_priority):
            return 'high'
        elif any(keyword in rating for keyword in low_priority):
            return 'low'
        else:
            return 'medium'
    
    def _deduplicate(self, items: List[Dict], key: str = 'url') -> List[Dict]:
        """去重"""
        seen = set()
        result = []
        for item in items:
            value = item.get(key, '')
            if value and value not in seen:
                seen.add(value)
                result.append(item)
        return result


def create_research_report_fetcher(cache=None) -> ResearchReportFetcher:
    """Factory function to create research report fetcher"""
    return ResearchReportFetcher(cache=cache)
