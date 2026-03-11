"""
JSON结构化数据保存器 - 专门处理JSON格式的报告保存
"""

import json
import logging
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class JsonSaver:
    """JSON结构化数据保存器"""
    
    def __init__(self, base_dir: Optional[str] = None):
        if base_dir is None:
            from ..base import DocumentManager
            self.base_dir = Path(DocumentManager().reports_dir) / "structured"
        else:
            self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
    
    def _generate_filename(self, symbol: str, version: int = None) -> str:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        if version:
            return f"{symbol.replace('.', '_')}_{timestamp}_v{version}.json"
        return f"{symbol.replace('.', '_')}_{timestamp}.json"
    
    def save(
        self,
        symbol: str,
        data: Dict[str, Any],
        version: Optional[int] = None,
        pretty: bool = True
    ) -> str:
        """保存JSON文件"""
        filename = self._generate_filename(symbol, version)
        filepath = self.base_dir / filename
        
        if pretty:
            content = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        else:
            content = json.dumps(data, ensure_ascii=False, default=str)
        
        filepath.write_text(content, encoding='utf-8')
        
        logger.info(f"JSON report saved: {filepath}")
        return str(filepath)
    
    def load(self, filepath: str) -> Optional[Dict[str, Any]]:
        """加载JSON文件"""
        path = Path(filepath)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding='utf-8'))
            except json.JSONDecodeError:
                logger.error(f"Failed to parse JSON: {filepath}")
        return None
    
    def save_with_metadata(
        self,
        symbol: str,
        report_data: Dict[str, Any],
        metadata: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None
    ) -> str:
        """保存带元数据的JSON"""
        full_data = {
            "report": report_data,
            "metadata": metadata or {},
            "saved_at": datetime.now().isoformat()
        }
        
        return self.save(symbol, full_data, version)
    
    def list_files(self, symbol: Optional[str] = None) -> list:
        """列出JSON文件"""
        files = list(self.base_dir.glob("*.json"))
        
        if symbol:
            symbol_pattern = symbol.replace('.', '_')
            files = [f for f in files if symbol_pattern in f.name]
        
        return sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)
