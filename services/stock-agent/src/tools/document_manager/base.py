"""
文档管理基础模块 - 定义核心数据结构和DocumentManager类
"""

import json
import uuid
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class DocumentMetadata:
    """文档元数据"""
    audience: str = "retail"
    generated_by: str = "reporter"
    data_version: Optional[str] = None
    analysis_agents: List[str] = field(default_factory=list)
    confidence: Optional[float] = None
    risk_level: Optional[str] = None
    custom: Dict[str, Any] = field(default_factory=dict)
    
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, default=str)
    
    @classmethod
    def from_json(cls, json_str: str) -> 'DocumentMetadata':
        if not json_str:
            return cls()
        data = json.loads(json_str)
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class DocumentVersion:
    """文档版本"""
    id: str
    document_id: str
    version: int
    content_json: Optional[str]
    content_markdown: Optional[str]
    created_at: str
    change_summary: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Document:
    """文档实体"""
    id: str
    symbol: str
    title: str
    content_json: Optional[str] = None
    content_markdown: Optional[str] = None
    version: int = 1
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    metadata: Optional[str] = None
    tags: Optional[str] = None
    status: str = "active"
    is_archived: bool = False
    
    @property
    def metadata_obj(self) -> DocumentMetadata:
        if self.metadata:
            return DocumentMetadata.from_json(self.metadata)
        return DocumentMetadata()
    
    @property
    def tags_list(self) -> List[str]:
        if self.tags:
            try:
                return json.loads(self.tags)
            except:
                return []
        return []
    
    @property
    def content_dict(self) -> Optional[Dict[str, Any]]:
        if self.content_json:
            try:
                return json.loads(self.content_json)
            except:
                return None
        return None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class DocumentManager:
    """文档管理器 - 统一管理文档的保存、检索和版本控制"""
    
    def __init__(self, reports_dir: Optional[str] = None):
        if reports_dir is None:
            base_dir = Path(__file__).parent.parent.parent.parent
            reports_dir = str(base_dir / "data" / "reports")
        
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        
        self.archive_dir = self.reports_dir / "archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        
        self.json_dir = self.reports_dir / "structured"
        self.json_dir.mkdir(parents=True, exist_ok=True)
        
        self.max_versions_per_symbol = 5
        self.archive_days = 30
        
        logger.info(f"DocumentManager initialized with reports_dir: {self.reports_dir}")
    
    def _generate_filename(self, symbol: str, extension: str, version: int = None) -> str:
        """生成文件名"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        if version:
            return f"{symbol.replace('.', '_')}_{timestamp}_v{version}.{extension}"
        return f"{symbol.replace('.', '_')}_{timestamp}.{extension}"
    
    def _parse_filename(self, filename: str) -> Dict[str, Any]:
        """解析文件名获取信息"""
        import re
        pattern = r'([A-Z0-9]+_[A-Z]+)_(\d{8}_\d{6})(?:_v(\d+))?'
        match = re.match(pattern, filename)
        if match:
            return {
                'symbol': match.group(1).replace('_', '.'),
                'timestamp': match.group(2),
                'version': int(match.group(3)) if match.group(3) else 1
            }
        return {}
    
    def generate_markdown_report(
        self,
        symbol: str,
        report_data: Dict[str, Any],
        title: Optional[str] = None
    ) -> str:
        """生成Markdown格式报告"""
        lines = []
        
        report_title = title or f"{symbol} 投资分析报告"
        lines.append(f"# {report_title}")
        lines.append("")
        
        lines.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"**股票代码**: {symbol}")
        lines.append("")
        
        if 'report_meta' in report_data:
            meta = report_data['report_meta']
            if 'data_version' in meta:
                lines.append(f"**数据版本**: {meta['data_version']}")
            if 'audience' in meta:
                lines.append(f"**受众**: {meta['audience']}")
            lines.append("")
        
        lines.append("---")
        lines.append("")
        
        if 'executive_summary' in report_data:
            lines.append("## 执行摘要")
            lines.append("")
            lines.append(report_data['executive_summary'])
            lines.append("")
        
        if 'investment_recommendation' in report_data:
            lines.append("## 投资建议")
            lines.append("")
            rec = report_data['investment_recommendation']
            action = rec.get('action', 'N/A')
            confidence = rec.get('confidence', 'N/A')
            position = rec.get('position_suggestion', 'N/A')
            
            lines.append(f"- **操作建议**: {action}")
            lines.append(f"- **置信度**: {confidence}")
            lines.append(f"- **建议仓位**: {position}")
            
            if 'price_strategy' in rec:
                ps = rec['price_strategy']
                lines.append(f"- **买入区间**: {ps.get('buy_zone', 'N/A')}")
                lines.append(f"- **目标价位**: {ps.get('target_price', 'N/A')}")
                lines.append(f"- **止损价位**: {ps.get('stop_loss', 'N/A')}")
            
            if 'time_horizon' in rec:
                lines.append(f"- **投资期限**: {rec['time_horizon']}")
            lines.append("")
        
        if 'supporting_analysis' in report_data:
            lines.append("## 各维度分析")
            lines.append("")
            
            analysis_mapping = {
                'fundamental': '基本面分析',
                'technical': '技术面分析',
                'sentiment': '市场情绪',
                'industry': '行业研究',
                'macro': '宏观分析',
                'quantitative': '量化策略',
                'convertible_bond': '可转债分析'
            }
            
            for key, label in analysis_mapping.items():
                if key in report_data['supporting_analysis']:
                    lines.append(f"### {label}")
                    lines.append("")
                    data = report_data['supporting_analysis'][key]
                    if isinstance(data, dict):
                        for k, v in data.items():
                            lines.append(f"- **{k}**: {v}")
                    else:
                        lines.append(str(data))
                    lines.append("")
        
        if 'signal_conflict_note' in report_data:
            lines.append("## 信号冲突说明")
            lines.append("")
            lines.append(report_data['signal_conflict_note'])
            lines.append("")
        
        if 'risk_disclosure' in report_data:
            lines.append("## 风险披露")
            lines.append("")
            risk = report_data['risk_disclosure']
            lines.append(f"- **风险等级**: {risk.get('risk_level', 'N/A')}")
            lines.append(f"- **合规状态**: {risk.get('compliance_status', 'N/A')}")
            
            if 'key_risks' in risk:
                lines.append("- **关键风险**:")
                for r in risk['key_risks']:
                    lines.append(f"  - {r}")
            
            if 'risk_override' in risk:
                lines.append(f"- **风险否决原因**: {risk['risk_override']}")
            lines.append("")
        
        if 'data_sources' in report_data:
            lines.append("## 数据来源")
            lines.append("")
            for source in report_data['data_sources']:
                lines.append(f"- {source}")
            lines.append("")
        
        if 'disclaimer' in report_data:
            lines.append("---")
            lines.append("")
            lines.append("**免责声明**")
            lines.append("")
            lines.append(report_data['disclaimer'])
        
        return "\n".join(lines)
    
    async def _archive_old_files(self, symbol: str, keep_count: int = 5) -> int:
        """将旧版本的文件移动到archive目录"""
        import shutil
        from datetime import timedelta
        
        symbol_pattern = symbol.replace('.', '_')
        cutoff_time = datetime.now() - timedelta(days=self.archive_days)
        archived_count = 0
        
        if not self.reports_dir.exists():
            return 0
        
        for filepath in self.reports_dir.glob(f"{symbol_pattern}_*.md"):
            try:
                if filepath.stat().st_mtime < cutoff_time.timestamp():
                    archive_path = self.archive_dir / filepath.name
                    shutil.move(str(filepath), str(archive_path))
                    archived_count += 1
                    logger.info(f"Archived markdown: {filepath.name}")
            except Exception as e:
                logger.error(f"Failed to archive {filepath}: {e}")
        
        for filepath in self.json_dir.glob(f"{symbol_pattern}_*.json"):
            try:
                if filepath.stat().st_mtime < cutoff_time.timestamp():
                    archive_json_dir = self.archive_dir / "structured"
                    archive_json_dir.mkdir(exist_ok=True)
                    archive_path = archive_json_dir / filepath.name
                    shutil.move(str(filepath), str(archive_path))
                    archived_count += 1
                    logger.info(f"Archived json: {filepath.name}")
            except Exception as e:
                logger.error(f"Failed to archive {filepath}: {e}")
        
        return archived_count
    
    async def save_document(
        self,
        symbol: str,
        report_data: Dict[str, Any],
        title: Optional[str] = None,
        tags: Optional[List[str]] = None,
        save_formats: Optional[List[str]] = None,
        max_versions: Optional[int] = None
    ) -> Dict[str, Any]:
        """保存文档到数据库和文件系统"""
        from .database import DocumentDatabase
        
        if save_formats is None:
            save_formats = ['json', 'markdown']
        
        if max_versions is None:
            max_versions = self.max_versions_per_symbol
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        latest = await db.get_latest_by_symbol(symbol)
        new_version = (latest['version'] + 1) if latest else 1
        
        doc_title = title or f"{symbol} 分析报告"
        
        content_json = json.dumps(report_data, ensure_ascii=False, default=str)
        content_markdown = self.generate_markdown_report(symbol, report_data, doc_title)
        
        metadata = DocumentMetadata(
            data_version=report_data.get('report_meta', {}).get('data_version'),
            audience=report_data.get('report_meta', {}).get('audience', 'retail'),
            analysis_agents=report_data.get('data_sources', []),
            confidence=report_data.get('investment_recommendation', {}).get('confidence'),
            risk_level=report_data.get('risk_disclosure', {}).get('risk_level')
        )
        
        tags_json = json.dumps(tags or [], ensure_ascii=False)
        
        doc_id = str(uuid.uuid4())
        
        document = {
            'id': doc_id,
            'symbol': symbol,
            'title': doc_title,
            'content_json': content_json,
            'content_markdown': content_markdown,
            'version': new_version,
            'metadata': metadata.to_json(),
            'tags': tags_json,
            'status': 'active',
            'change_summary': f'Version {new_version} created'
        }
        
        await db.insert_document(document)
        
        saved_files = []
        
        if 'markdown' in save_formats:
            md_path = self.reports_dir / self._generate_filename(symbol, 'md', new_version)
            md_path.write_text(content_markdown, encoding='utf-8')
            saved_files.append(str(md_path))
        
        if 'json' in save_formats:
            json_path = self.json_dir / self._generate_filename(symbol, 'json', new_version)
            json_path.write_text(content_json, encoding='utf-8')
            saved_files.append(str(json_path))
        
        await db.cleanup_old_versions(symbol, max_versions)
        
        await self._archive_old_files(symbol)
        
        await db.archive_old_documents(self.archive_days)
        
        return {
            'document_id': doc_id,
            'version': new_version,
            'symbol': symbol,
            'title': doc_title,
            'saved_files': saved_files,
            'saved_at': datetime.now().isoformat()
        }
    
    async def get_latest_report(self, symbol: str) -> Optional[Document]:
        """获取指定股票的最新报告"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        doc_dict = await db.get_latest_by_symbol(symbol)
        if doc_dict:
            return Document(**doc_dict)
        return None
    
    async def get_report_history(self, symbol: str, limit: int = 5) -> List[Document]:
        """获取报告历史"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.get_versions_by_symbol(symbol, limit)
        return [Document(**d) for d in docs]
    
    async def search_reports(
        self,
        query: Optional[str] = None,
        symbol: Optional[str] = None,
        tags: Optional[List[str]] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        limit: int = 20
    ) -> List[Document]:
        """搜索报告"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        docs = await db.search_documents(
            symbol=symbol,
            query=query,
            tags=tags,
            date_from=date_from,
            date_to=date_to,
            limit=limit
        )
        return [Document(**d) for d in docs]
    
    async def export_report(
        self,
        symbol: str,
        version: Optional[int] = None,
        output_format: str = "markdown",
        output_path: Optional[str] = None
    ) -> Optional[str]:
        """导出报告到指定路径"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        if version:
            docs = await db.get_versions_by_symbol(symbol, limit=100)
            target_doc = None
            for d in docs:
                if d['version'] == version:
                    target_doc = d
                    break
        else:
            target_doc = await db.get_latest_by_symbol(symbol)
        
        if not target_doc:
            return None
        
        doc = Document(**target_doc)
        
        if output_format == "json":
            content = doc.content_json
        else:
            content = doc.content_markdown
        
        if output_path:
            output_file = Path(output_path)
        else:
            output_file = self.reports_dir / self._generate_filename(
                symbol, output_format, doc.version
            )
        
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(content or '', encoding='utf-8')
        
        return str(output_file)
    
    async def delete_report(self, doc_id: str) -> bool:
        """删除报告"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        return await db.delete_document(doc_id)
    
    async def get_report_count(self, symbol: Optional[str] = None) -> int:
        """获取报告数量"""
        from .database import DocumentDatabase
        
        db = DocumentDatabase.get_instance()
        await db.initialize()
        
        return await db.get_document_count(symbol)
