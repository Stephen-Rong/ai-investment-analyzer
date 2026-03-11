"""
版本管理模块 - 管理文档版本历史
"""

import logging
from typing import Optional, List, Dict, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class VersionManager:
    """文档版本管理器"""
    
    def __init__(self, max_versions: int = 5):
        self.max_versions = max_versions
    
    async def get_next_version(self, symbol: str) -> int:
        """获取下一个版本号"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.get_versions_by_symbol(symbol, limit=1)
        
        if docs:
            return docs[0]['version'] + 1
        return 1
    
    async def get_version_history(
        self,
        symbol: str,
        limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """获取版本历史"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        if limit is None:
            limit = self.max_versions
        
        docs = await db.get_versions_by_symbol(symbol, limit)
        
        return [
            {
                'version': doc['version'],
                'title': doc['title'],
                'created_at': doc['created_at'],
                'document_id': doc['id']
            }
            for doc in docs
        ]
    
    async def compare_versions(
        self,
        symbol: str,
        version1: int,
        version2: int
    ) -> Optional[Dict[str, Any]]:
        """比较两个版本的差异"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.get_versions_by_symbol(symbol, limit=100)
        
        v1_doc = None
        v2_doc = None
        
        for doc in docs:
            if doc['version'] == version1:
                v1_doc = doc
            if doc['version'] == version2:
                v2_doc = doc
        
        if not v1_doc or not v2_doc:
            return None
        
        return {
            'symbol': symbol,
            'version1': version1,
            'version2': version2,
            'v1_created_at': v1_doc['created_at'],
            'v2_created_at': v2_doc['created_at'],
            'v1_title': v1_doc['title'],
            'v2_title': v2_doc['title'],
            'v1_action': v1_doc.get('content_json', ''),
            'v2_action': v2_doc.get('content_json', '')
        }
    
    async def cleanup_old_versions(self, symbol: str) -> int:
        """清理旧版本"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        return await db.cleanup_old_versions(symbol, self.max_versions)
