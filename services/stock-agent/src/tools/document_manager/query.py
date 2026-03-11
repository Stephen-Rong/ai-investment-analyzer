"""
文档查询模块 - 提供文档检索和查询功能
"""

import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)


class DocumentQuery:
    """文档查询器"""
    
    def __init__(self):
        pass
    
    async def search_by_symbol(
        self,
        symbol: str,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """按股票代码查询"""
        from .base import Document
        
        dm = DocumentManager()
        docs = await dm.get_report_history(symbol, limit)
        
        return [
            {
                'document_id': doc.id,
                'symbol': doc.symbol,
                'title': doc.title,
                'version': doc.version,
                'created_at': doc.created_at,
                'risk_level': doc.metadata_obj.risk_level,
                'confidence': doc.metadata_obj.confidence
            }
            for doc in docs
        ]
    
    async def search_by_keyword(
        self,
        keyword: str,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """按关键词搜索"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.search_documents(query=keyword, limit=limit)
        
        return [
            {
                'document_id': doc['id'],
                'symbol': doc['symbol'],
                'title': doc['title'],
                'version': doc['version'],
                'created_at': doc['created_at']
            }
            for doc in docs
        ]
    
    async def search_by_date_range(
        self,
        date_from: str,
        date_to: str,
        symbol: Optional[str] = None,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """按日期范围查询"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.search_documents(
            symbol=symbol,
            date_from=date_from,
            date_to=date_to,
            limit=limit
        )
        
        return [
            {
                'document_id': doc['id'],
                'symbol': doc['symbol'],
                'title': doc['title'],
                'version': doc['version'],
                'created_at': doc['created_at']
            }
            for doc in docs
        ]
    
    async def search_by_tags(
        self,
        tags: List[str],
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """按标签查询"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.search_documents(tags=tags, limit=limit)
        
        return [
            {
                'document_id': doc['id'],
                'symbol': doc['symbol'],
                'title': doc['title'],
                'version': doc['version'],
                'created_at': doc['created_at'],
                'tags': doc.get('tags')
            }
            for doc in docs
        ]
    
    async def get_document_detail(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """获取文档详情"""
        from .database import DocumentDatabase
        from .base import Document
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        doc_dict = await db.get_document(doc_id)
        if doc_dict:
            return Document(**doc_dict).to_dict()
        return None
    
    async def get_all_symbols(self) -> List[str]:
        """获取所有有报告的股票代码"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        async with aiosqlite.connect(db.db_path) as conn:
            cursor = await conn.execute("""
                SELECT DISTINCT symbol 
                FROM documents 
                WHERE status = 'active' AND is_archived = 0
                ORDER BY updated_at DESC
            """)
            rows = await cursor.fetchall()
            return [row[0] for row in rows]


from .base import DocumentManager
import aiosqlite
