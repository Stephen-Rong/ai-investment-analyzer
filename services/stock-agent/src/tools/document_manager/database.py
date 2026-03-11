"""
文档数据库模块 - 管理文档存储的SQLite数据库
"""

import aiosqlite
import json
import uuid
import logging
from typing import Optional, List, Dict, Any
from pathlib import Path
from datetime import datetime

logger = logging.getLogger(__name__)


class DocumentDatabase:
    """文档数据库管理类"""
    
    _instance: Optional['DocumentDatabase'] = None
    
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            base_dir = Path(__file__).parent.parent.parent.parent
            data_dir = base_dir / "data"
            data_dir.mkdir(exist_ok=True)
            db_path = str(data_dir / "reports.db")
        
        self.db_path = db_path
        self._initialized = False
    
    @classmethod
    def get_instance(cls, db_path: Optional[str] = None) -> 'DocumentDatabase':
        """获取单例实例"""
        if cls._instance is None:
            cls._instance = cls(db_path)
        return cls._instance
    
    async def initialize(self):
        """初始化数据库表"""
        if self._initialized:
            return
        
        async with aiosqlite.connect(self.db_path) as db:
            # 创建文档主表
            await db.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content_json TEXT,
                    content_markdown TEXT,
                    version INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    metadata TEXT,
                    tags TEXT,
                    status TEXT DEFAULT 'active',
                    is_archived INTEGER DEFAULT 0
                )
            """)
            
            # 创建版本历史表
            await db.execute("""
                CREATE TABLE IF NOT EXISTS document_versions (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    content_json TEXT,
                    content_markdown TEXT,
                    created_at TEXT NOT NULL,
                    change_summary TEXT,
                    FOREIGN KEY (document_id) REFERENCES documents(id)
                )
            """)
            
            # 创建索引
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_documents_symbol 
                ON documents(symbol)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_documents_created 
                ON documents(created_at)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_documents_status 
                ON documents(status)
            """)
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_document_versions_doc_id 
                ON document_versions(document_id)
            """)
            
            await db.commit()
        
        self._initialized = True
        logger.info(f"DocumentDatabase initialized at {self.db_path}")
    
    async def insert_document(self, document: Dict[str, Any]) -> str:
        """插入新文档"""
        await self.initialize()
        
        doc_id = document.get('id', str(uuid.uuid4()))
        now = datetime.now().isoformat()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO documents (
                    id, symbol, title, content_json, content_markdown,
                    version, created_at, updated_at, metadata, tags, status, is_archived
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                doc_id,
                document.get('symbol'),
                document.get('title'),
                document.get('content_json'),
                document.get('content_markdown'),
                document.get('version', 1),
                now,
                now,
                document.get('metadata'),
                document.get('tags'),
                document.get('status', 'active'),
                0
            ))
            
            # 同时插入版本记录
            await db.execute("""
                INSERT INTO document_versions (
                    id, document_id, version, content_json, content_markdown,
                    created_at, change_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                str(uuid.uuid4()),
                doc_id,
                document.get('version', 1),
                document.get('content_json'),
                document.get('content_markdown'),
                now,
                document.get('change_summary', 'Initial version')
            ))
            
            await db.commit()
        
        logger.info(f"Document created: {doc_id} for symbol {document.get('symbol')}")
        return doc_id
    
    async def update_document(self, doc_id: str, updates: Dict[str, Any]) -> bool:
        """更新文档"""
        await self.initialize()
        
        now = datetime.now().isoformat()
        version = updates.get('version', 1)
        
        async with aiosqlite.connect(self.db_path) as db:
            # 更新主文档
            set_clauses = ["updated_at = ?", "version = ?"]
            values = [now, version]
            
            if 'content_json' in updates:
                set_clauses.append("content_json = ?")
                values.append(updates['content_json'])
            if 'content_markdown' in updates:
                set_clauses.append("content_markdown = ?")
                values.append(updates['content_markdown'])
            if 'title' in updates:
                set_clauses.append("title = ?")
                values.append(updates['title'])
            if 'metadata' in updates:
                set_clauses.append("metadata = ?")
                values.append(updates['metadata'])
            if 'tags' in updates:
                set_clauses.append("tags = ?")
                values.append(updates['tags'])
            if 'status' in updates:
                set_clauses.append("status = ?")
                values.append(updates['status'])
            if 'is_archived' in updates:
                set_clauses.append("is_archived = ?")
                values.append(updates['is_archived'])
            
            values.append(doc_id)
            
            await db.execute(f"""
                UPDATE documents 
                SET {', '.join(set_clauses)}
                WHERE id = ?
            """, values)
            
            # 插入新版本记录
            await db.execute("""
                INSERT INTO document_versions (
                    id, document_id, version, content_json, content_markdown,
                    created_at, change_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                str(uuid.uuid4()),
                doc_id,
                version,
                updates.get('content_json'),
                updates.get('content_markdown'),
                now,
                updates.get('change_summary', f'Updated to version {version}')
            ))
            
            await db.commit()
        
        logger.info(f"Document updated: {doc_id}")
        return True
    
    async def get_document(self, doc_id: str) -> Optional[Dict[str, Any]]:
        """获取文档"""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM documents WHERE id = ?", (doc_id,)
            ) as cursor:
                row = await cursor.fetchone()
                if row:
                    return dict(row)
        return None
    
    async def get_latest_by_symbol(self, symbol: str, include_archived: bool = False) -> Optional[Dict[str, Any]]:
        """获取指定股票的最新文档"""
        await self.initialize()
        
        query = "SELECT * FROM documents WHERE symbol = ?"
        if not include_archived:
            query += " AND is_archived = 0"
        query += " ORDER BY version DESC LIMIT 1"
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, (symbol,)) as cursor:
                row = await cursor.fetchone()
                if row:
                    return dict(row)
        return None
    
    async def get_versions_by_symbol(self, symbol: str, limit: int = 5) -> List[Dict[str, Any]]:
        """获取指定股票的历史版本"""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM documents 
                WHERE symbol = ? AND is_archived = 0
                ORDER BY version DESC
                LIMIT ?
            """, (symbol, limit)) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
    
    async def search_documents(
        self,
        symbol: Optional[str] = None,
        query: Optional[str] = None,
        tags: Optional[List[str]] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 20,
        include_archived: bool = False
    ) -> List[Dict[str, Any]]:
        """搜索文档"""
        await self.initialize()
        
        conditions = ["status = 'active'"]
        params = []
        
        if symbol:
            conditions.append("symbol = ?")
            params.append(symbol)
        
        if not include_archived:
            conditions.append("is_archived = 0")
        
        if query:
            conditions.append("(title LIKE ? OR content_markdown LIKE ? OR content_json LIKE ?)")
            search_term = f"%{query}%"
            params.extend([search_term, search_term, search_term])
        
        if tags:
            for tag in tags:
                conditions.append("tags LIKE ?")
                params.append(f"%{tag}%")
        
        if date_from:
            conditions.append("created_at >= ?")
            params.append(date_from)
        
        if date_to:
            conditions.append("created_at <= ?")
            params.append(date_to)
        
        params.append(limit)
        
        query = f"""
            SELECT * FROM documents 
            WHERE {' AND '.join(conditions)}
            ORDER BY created_at DESC
            LIMIT ?
        """
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
    
    async def archive_old_documents(self, days: int = 30) -> int:
        """归档旧文档"""
        await self.initialize()
        
        from datetime import timedelta
        cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("""
                UPDATE documents 
                SET is_archived = 1, status = 'archived'
                WHERE created_at < ? AND is_archived = 0
            """, (cutoff_date,))
            await db.commit()
            
            affected = cursor.rowcount
            logger.info(f"Archived {affected} documents older than {days} days")
            return affected
    
    async def cleanup_old_versions(self, symbol: str, keep_count: int = 5) -> int:
        """清理旧版本，保留最新N个版本"""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            # 获取需要保留的版本ID
            cursor = await db.execute("""
                SELECT id FROM documents 
                WHERE symbol = ? AND is_archived = 0
                ORDER BY version DESC
                LIMIT ?
            """, (symbol, keep_count))
            keep_ids = [row[0] for row in await cursor.fetchall()]
            
            if not keep_ids:
                return 0
            
            # 删除不在保留列表中的版本
            placeholders = ','.join('?' * len(keep_ids))
            cursor = await db.execute(f"""
                UPDATE documents 
                SET status = 'deleted', is_archived = 1
                WHERE symbol = ? AND id NOT IN ({placeholders})
            """, [symbol] + keep_ids)
            await db.commit()
            
            affected = cursor.rowcount
            logger.info(f"Cleaned up {affected} old versions for {symbol}, kept {len(keep_ids)}")
            return affected
    
    async def delete_document(self, doc_id: str) -> bool:
        """删除文档"""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE documents SET status = 'deleted' WHERE id = ?",
                (doc_id,)
            )
            await db.commit()
        
        logger.info(f"Document deleted: {doc_id}")
        return True
    
    async def get_document_count(self, symbol: Optional[str] = None) -> int:
        """获取文档数量"""
        await self.initialize()
        
        query = "SELECT COUNT(*) FROM documents WHERE status = 'active'"
        params = []
        
        if symbol:
            query += " AND symbol = ?"
            params.append(symbol)
        
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(query, params)
            return (await cursor.fetchone())[0]
    
    async def get_version_history(self, doc_id: str) -> List[Dict[str, Any]]:
        """获取文档的版本历史"""
        await self.initialize()
        
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("""
                SELECT * FROM document_versions 
                WHERE document_id = ?
                ORDER BY version DESC
            """, (doc_id,)) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
