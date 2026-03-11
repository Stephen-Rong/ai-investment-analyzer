"""
SQLite缓存层

提供基于SQLite的缓存功能，支持TTL过期
"""
import sqlite3
import json
import time
import os
from datetime import date, datetime
from typing import Any, Optional


class DateTimeEncoder(json.JSONEncoder):
    """支持date/datetime的JSON编码器"""
    def default(self, obj):
        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        return super().default(obj)


class SQLiteCache:
    """SQLite缓存类"""
    
    def __init__(self, db_path: str = "data/cache/app.db", table_name: str = "app_cache"):
        self.db_path = db_path
        self.table_name = table_name
        self._init_table()
    
    def _init_table(self):
        """初始化缓存表"""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.table_name} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cache_key TEXT UNIQUE NOT NULL,
                value TEXT NOT NULL,
                ttl INTEGER NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)
        
        conn.commit()
        conn.close()
    
    def _get_connection(self) -> sqlite3.Connection:
        """获取数据库连接"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    def get(self, key: str) -> Optional[Any]:
        """
        获取缓存值
        
        Args:
            key: 缓存键
            
        Returns:
            缓存值，如果不存在或已过期返回None
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        current_time = time.time()
        
        cursor.execute(
            f"SELECT value, ttl, created_at FROM {self.table_name} WHERE cache_key = ?",
            (key,)
        )
        row = cursor.fetchone()
        conn.close()
        
        if row is None:
            return None
        
        value, ttl, created_at = row
        
        if ttl > 0 and (current_time - created_at) > ttl:
            self.delete(key)
            return None
        
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    
    def set(self, key: str, value: Any, ttl: int = 3600):
        """
        设置缓存值
        
        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒），0表示永不过期
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        current_time = time.time()
        
        if isinstance(value, (dict, list)):
            value_str = json.dumps(value, ensure_ascii=False, cls=DateTimeEncoder)
        else:
            value_str = str(value)
        
        cursor.execute(f"""
            INSERT OR REPLACE INTO {self.table_name} 
            (cache_key, value, ttl, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
        """, (key, value_str, ttl, current_time, current_time))
        
        conn.commit()
        conn.close()
    
    def delete(self, key: str):
        """删除缓存"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute(f"DELETE FROM {self.table_name} WHERE cache_key = ?", (key,))
        
        conn.commit()
        conn.close()
    
    def clear(self):
        """清空所有缓存"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        cursor.execute(f"DELETE FROM {self.table_name}")
        
        conn.commit()
        conn.close()
    
    def cleanup_expired(self):
        """清理过期缓存"""
        conn = self._get_connection()
        cursor = conn.cursor()
        
        current_time = time.time()
        
        cursor.execute(f"""
            DELETE FROM {self.table_name}
            WHERE ttl > 0 AND (created_at + ttl) < ?
        """, (current_time,))
        
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        
        return deleted


# 全局缓存实例
_cache_instance: Optional[SQLiteCache] = None


def get_cache() -> SQLiteCache:
    """获取全局缓存实例"""
    global _cache_instance
    if _cache_instance is None:
        _cache_instance = SQLiteCache()
    return _cache_instance
