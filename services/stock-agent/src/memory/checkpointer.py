"""LangGraph Checkpointer 配置"""

from typing import Optional
from pathlib import Path


def get_checkpointer(checkpointer_path: str = "data/checkpoints/checkpoints.db"):
    """获取 LangGraph Checkpointer"""
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        
        path = Path(checkpointer_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        return SqliteSaver.from_conn_string(str(path))
    except ImportError:
        raise ImportError("请安装 langgraph-checkpoint-sqlite")
