"""向量存储 - ChromaDB 封装"""

from typing import List, Dict, Optional
from pathlib import Path

try:
    import chromadb
    from chromadb.config import Settings
except ImportError:
    chromadb = None


class VectorStore:
    """向量存储 - 用于长期记忆"""
    
    def __init__(self, persist_directory: str = "data/memory"):
        if chromadb is None:
            raise ImportError("请安装 chromadb: pip install chromadb")
        
        self.persist_directory = Path(persist_directory)
        self.persist_directory.mkdir(parents=True, exist_ok=True)
        
        self.client = chromadb.Client(Settings(
            chroma_db_impl="duckdb+parquet",
            persist_directory=str(self.persist_directory)
        ))
        
        self.collection = self.client.get_or_create_collection(
            name="agent_memory",
            metadata={"hnsw:space": "cosine"}
        )
    
    def add(self, text: str, metadata: Optional[Dict] = None, doc_id: Optional[str] = None):
        """添加文档"""
        import uuid
        
        if doc_id is None:
            doc_id = str(uuid.uuid4())
        
        self.collection.add(
            documents=[text],
            metadatas=[metadata or {}],
            ids=[doc_id]
        )
        
        return doc_id
    
    def search(self, query: str, n_results: int = 5) -> List[Dict]:
        """搜索相似文档"""
        results = self.collection.query(
            query_texts=[query],
            n_results=n_results
        )
        
        documents = []
        if results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                documents.append({
                    "text": doc,
                    "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                    "distance": results["distances"][0][i] if results["distances"] else None
                })
        
        return documents
    
    def delete(self, doc_id: str):
        """删除文档"""
        self.collection.delete(ids=[doc_id])
    
    def clear(self):
        """清空所有文档"""
        self.client.delete_collection("agent_memory")
        self.collection = self.client.get_or_create_collection(
            name="agent_memory",
            metadata={"hnsw:space": "cosine"}
        )
    
    def count(self) -> int:
        """文档数量"""
        return self.collection.count()
