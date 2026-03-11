"""
Markdown文档保存器 - 专门处理Markdown格式的报告保存
"""

import logging
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class MarkdownSaver:
    """Markdown文档保存器"""
    
    def __init__(self, base_dir: Optional[str] = None):
        if base_dir is None:
            from ..base import DocumentManager
            self.base_dir = Path(DocumentManager().reports_dir)
        else:
            self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
    
    def _generate_filename(self, symbol: str, version: int = None) -> str:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        if version:
            return f"{symbol.replace('.', '_')}_{timestamp}_v{version}.md"
        return f"{symbol.replace('.', '_')}_{timestamp}.md"
    
    def generate_professional_report(
        self,
        symbol: str,
        report_data: Dict[str, Any],
        title: Optional[str] = None
    ) -> str:
        """生成专业格式的Markdown报告"""
        lines = []
        
        title_text = title or f"{symbol} 投资分析报告"
        lines.append(f"# {title_text}")
        lines.append("")
        lines.append(f"*生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*")
        lines.append("")
        
        if 'executive_summary' in report_data:
            lines.append("## 执行摘要")
            lines.append("")
            lines.append(f"> {report_data['executive_summary']}")
            lines.append("")
        
        if 'investment_recommendation' in report_data:
            lines.append("## 投资建议")
            lines.append("")
            rec = report_data['investment_recommendation']
            
            action = rec.get('action', 'N/A')
            action_emoji = {
                'BUY': '🟢', 'SELL': '🔴', 'HOLD': '🟡', 'WATCH': '👀'
            }.get(action, '⚪')
            
            lines.append(f"**操作建议**: {action_emoji} **{action}**")
            
            if 'confidence' in rec:
                lines.append(f"**置信度**: {rec['confidence']}%")
            if 'position_suggestion' in rec:
                lines.append(f"**建议仓位**: {rec['position_suggestion']}")
            if 'time_horizon' in rec:
                lines.append(f"**投资期限**: {rec['time_horizon']}")
            lines.append("")
            
            if 'price_strategy' in rec:
                lines.append("### 价格策略")
                lines.append("")
                ps = rec['price_strategy']
                if 'buy_zone' in ps:
                    lines.append(f"- 买入区间: `{ps['buy_zone']}`")
                if 'target_price' in ps:
                    lines.append(f"- 目标价位: `{ps['target_price']}`")
                if 'stop_loss' in ps:
                    lines.append(f"- 止损价位: `{ps['stop_loss']}`")
                lines.append("")
        
        if 'supporting_analysis' in report_data:
            lines.append("## 各维度分析")
            lines.append("")
            
            analysis_mapping = {
                'fundamental': ('📈', '基本面分析'),
                'technical': ('📊', '技术面分析'),
                'sentiment': ('💭', '市场情绪'),
                'industry': ('🏢', '行业研究'),
                'macro': ('🌍', '宏观分析'),
                'quantitative': ('🔢', '量化策略'),
                'convertible_bond': ('📝', '可转债分析')
            }
            
            for key, (emoji, label) in analysis_mapping.items():
                if key in report_data['supporting_analysis']:
                    lines.append(f"### {emoji} {label}")
                    lines.append("")
                    data = report_data['supporting_analysis'][key]
                    if isinstance(data, dict):
                        for k, v in data.items():
                            lines.append(f"- **{k}**: {v}")
                    else:
                        lines.append(str(data))
                    lines.append("")
        
        if 'risk_disclosure' in report_data:
            lines.append("## ⚠️ 风险披露")
            lines.append("")
            risk = report_data['risk_disclosure']
            risk_level = risk.get('risk_level', 'N/A')
            risk_emoji = {'Low': '🟢', 'Medium': '🟡', 'High': '🔴', 'Critical': '🚫'}.get(risk_level, '⚪')
            lines.append(f"- **风险等级**: {risk_emoji} {risk_level}")
            
            if 'key_risks' in risk:
                lines.append("- **关键风险**:")
                for r in risk['key_risks']:
                    lines.append(f"  - {r}")
            
            if 'compliance_status' in risk:
                lines.append(f"- **合规状态**: {risk['compliance_status']}")
            lines.append("")
        
        if 'data_sources' in report_data:
            lines.append("## 📚 数据来源")
            lines.append("")
            for source in report_data['data_sources']:
                lines.append(f"- {source}")
            lines.append("")
        
        if 'disclaimer' in report_data:
            lines.append("---")
            lines.append("")
            lines.append("> **免责声明**")
            lines.append("> ")
            lines.append(f"> {report_data['disclaimer']}")
        
        return "\n".join(lines)
    
    def save(
        self,
        symbol: str,
        content: str,
        version: Optional[int] = None,
        subdir: Optional[str] = None
    ) -> str:
        """保存Markdown文件"""
        if subdir:
            output_dir = self.base_dir / subdir
        else:
            output_dir = self.base_dir
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        filename = self._generate_filename(symbol, version)
        filepath = output_dir / filename
        
        filepath.write_text(content, encoding='utf-8')
        
        logger.info(f"Markdown report saved: {filepath}")
        return str(filepath)
    
    def load(self, filepath: str) -> Optional[str]:
        """加载Markdown文件"""
        path = Path(filepath)
        if path.exists():
            return path.read_text(encoding='utf-8')
        return None
