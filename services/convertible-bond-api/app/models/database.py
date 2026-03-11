"""
数据库模型

SQLite 数据库初始化
"""
import sqlite3
import os
from typing import Optional

DB_PATH = "data/cache/app.db"


def get_db_connection() -> sqlite3.Connection:
    """获取数据库连接"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """初始化数据库表"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 可转债缓存表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bond_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bond_code TEXT UNIQUE NOT NULL,
            data TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # 策略结果缓存表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS strategy_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            strategy_name TEXT NOT NULL,
            result_data TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    conn.commit()
    conn.close()
    print("✅ 数据库初始化完成 (optimized - no task logs)")


def get_cached_bond(bond_code: str) -> Optional[dict]:
    """获取缓存的可转债数据"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute(
        "SELECT data, updated_at FROM bond_cache WHERE bond_code = ?",
        (bond_code,)
    )
    row = cursor.fetchone()
    conn.close()
    
    if row:
        import json
        return {"data": json.loads(row[0]), "updated_at": row[1]}
    return None


def save_bond_cache(bond_code: str, data: dict):
    """保存可转债缓存"""
    import json
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        INSERT OR REPLACE INTO bond_cache (bond_code, data, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
    """, (bond_code, json.dumps(data)))
    
    conn.commit()
    conn.close()
