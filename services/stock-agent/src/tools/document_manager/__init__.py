"""
文档管理器模块 - 管理投资分析报告的存储、检索和版本控制
"""

from .database import DocumentDatabase
from .base import DocumentManager, Document, DocumentVersion, DocumentMetadata
from .markdown_saver import MarkdownSaver
from .json_saver import JsonSaver
from .version_manager import VersionManager
from .query import DocumentQuery

__all__ = [
    "DocumentDatabase",
    "DocumentManager",
    "Document",
    "DocumentVersion", 
    "DocumentMetadata",
    "MarkdownSaver",
    "JsonSaver",
    "VersionManager",
    "DocumentQuery",
]
