"""
报告生成工具 - 用于生成和格式化投资分析报告
"""

from typing import Dict, Any, List, Optional
from langchain_core.tools import tool
import json
import logging
import asyncio

logger = logging.getLogger(__name__)

try:
    import nest_asyncio
    nest_asyncio.apply()
except (ImportError, ValueError):
    pass


@tool
def generate_report(
    analysis_summary: str,
    risk_assessment: str,
    investment_recommendation: str,
    format: str = "structured"
) -> str:
    """
    生成专业的投资分析报告
    
    Args:
        analysis_summary: 分析总结（包含基本面、技术面、行业、宏观等）
        risk_assessment: 风险评估结果
        investment_recommendation: 投资建议
        format: 报告格式 ("structured", "executive", "detailed")
    
    Returns:
        结构化的投资分析报告
    """
    try:
        # 根据不同格式生成报告
        if format == "executive":
            report = f"""# 投资分析报告（执行摘要）

## 核心分析
{analysis_summary}

## 风险评估
{risk_assessment}

## 投资建议
{investment_recommendation}

---
*本报告由AI生成，仅供参考，不构成投资建议。*"""
        
        elif format == "detailed":
            report = f"""# 详细投资分析报告

## 1. 综合分析与总结
{analysis_summary}

## 2. 风险评估与合规审查
{risk_assessment}

## 3. 投资策略与建议
{investment_recommendation}

## 4. 报告说明
- 数据来源：公开市场数据与AI分析
- 分析时间：当前时点
- 风险等级：详见风险评估部分
- 免责声明：AI分析仅供参考，不构成投资建议。投资者应独立判断并承担风险。

---
*报告生成时间：{__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S')}*"""
        
        else:  # structured (默认)
            report = f"""# 投资分析报告

## 📊 分析总结
{analysis_summary}

## ⚠️ 风险提示
{risk_assessment}

## 💡 投资建议
{investment_recommendation}

## 📋 报告信息
- **报告类型**：结构化分析报告
- **生成方式**：AI智能分析
- **免责声明**：本报告基于公开信息和AI分析生成，仅供参考，不构成任何投资建议。投资者应结合自身情况独立决策。

---
*AI投资分析团队生成*"""
        
        logger.info(f"生成 {format} 格式报告，长度: {len(report)} 字符")
        return report
        
    except Exception as e:
        logger.error(f"报告生成失败: {e}")
        return f"报告生成失败: {str(e)}"


@tool
def format_markdown(content: str, style: str = "standard") -> str:
    """
    将内容格式化为美观的Markdown
    
    Args:
        content: 原始内容
        style: 样式 ("standard", "professional", "simple")
    
    Returns:
        格式化后的Markdown内容
    """
    try:
        # 简单的Markdown格式化
        if style == "professional":
            formatted = f"""# 专业分析报告

{content}

---
*格式：专业Markdown | 生成时间：{__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}*"""
        
        elif style == "simple":
            formatted = f"""## 分析报告

{content}

---"""
        
        else:  # standard
            # 尝试识别并格式化常见部分
            lines = content.split('\n')
            formatted_lines = []
            
            for line in lines:
                line_lower = line.lower()
                if any(keyword in line_lower for keyword in ['总结', 'summary', '结论']):
                    formatted_lines.append(f"## 📋 {line}")
                elif any(keyword in line_lower for keyword in ['风险', 'risk', '警告']):
                    formatted_lines.append(f"## ⚠️ {line}")
                elif any(keyword in line_lower for keyword in ['建议', 'recommendation', '策略']):
                    formatted_lines.append(f"## 💡 {line}")
                elif any(keyword in line_lower for keyword in ['基本面', 'fundamental']):
                    formatted_lines.append(f"### 📈 {line}")
                elif any(keyword in line_lower for keyword in ['技术面', 'technical']):
                    formatted_lines.append(f"### 📊 {line}")
                elif any(keyword in line_lower for keyword in ['行业', 'industry']):
                    formatted_lines.append(f"### 🏢 {line}")
                elif any(keyword in line_lower for keyword in ['宏观', 'macro']):
                    formatted_lines.append(f"### 🌍 {line}")
                elif line.strip().startswith('- ') or line.strip().startswith('* '):
                    formatted_lines.append(f"  {line}")
                elif line.strip().endswith(':'):
                    formatted_lines.append(f"**{line}**")
                else:
                    formatted_lines.append(line)
            
            formatted = '\n'.join(formatted_lines)
            formatted += f"\n\n---\n*格式化时间：{__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}*"
        
        logger.info(f"Markdown格式化完成，样式: {style}")
        return formatted
        
    except Exception as e:
        logger.error(f"Markdown格式化失败: {e}")
        return content  # 返回原始内容作为回退


@tool
def summarize_analysis(
    agent_outputs: Dict[str, Any],
    include_sections: List[str] = None
) -> str:
    """
    汇总各个Agent的分析输出，生成综合总结
    
    Args:
        agent_outputs: 各个Agent的输出字典
        include_sections: 包含的部分列表 (如: ["fundamental", "technical", "risk"])
    
    Returns:
        汇总后的分析总结
    """
    try:
        if not agent_outputs:
            return "暂无分析数据可供汇总"
        
        # 默认包含所有部分
        if include_sections is None:
            include_sections = ["fundamental", "technical", "industry", "macro", "sentiment", "risk", "quant"]
        
        summary_parts = []
        
        # 按Agent类型汇总
        agent_mapping = {
            "fundamental_analyst": "基本面分析",
            "technical_analyst": "技术面分析", 
            "industry_researcher": "行业研究",
            "macro_analyst": "宏观分析",
            "sentiment_analyst": "市场情绪分析",
            "risk_assessor": "风险评估",
            "quant_strategist": "量化策略",
            "convertible_bond_specialist": "可转债分析",
            "coordinator": "复杂任务协调",
            "data_collector": "数据收集"
        }
        
        for agent_name, output_info in agent_outputs.items():
            # Handle both string and dict formats
            if isinstance(output_info, str):
                output_content = output_info
                status = "completed"
            else:
                if output_info.get("status") != "completed":
                    continue
                output_content = output_info.get("output", "")
            if not output_content:
                continue
                
            # 获取中文名称
            chinese_name = agent_mapping.get(agent_name, agent_name)
            
            # 提取关键信息（简单实现）
            if output_content:
                # 取前200个字符作为摘要
                summary = output_content[:200].replace('\n', ' ').strip()
                if len(output_content) > 200:
                    summary += "..."
                
                summary_parts.append(f"**{chinese_name}**: {summary}")
        
        if not summary_parts:
            return "所有Agent分析结果为空或失败"
        
        # 生成综合总结
        summary = "## 📊 综合分析汇总\n\n"
        summary += "基于各专业Agent的分析，汇总如下：\n\n"
        
        for i, part in enumerate(summary_parts, 1):
            summary += f"{i}. {part}\n"
        
        summary += f"\n**总结**: 共汇总了 {len(summary_parts)} 个专业分析结果。"
        
        logger.info(f"汇总了 {len(summary_parts)} 个Agent的分析结果")
        return summary
        
    except Exception as e:
        logger.error(f"分析汇总失败: {e}")
        return f"分析汇总失败: {str(e)}"


@tool
def get_analysis_results_from_cache(symbol: str) -> str:
    """
    从分析结果缓存读取所有Agent的分析结果
    
    Args:
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
    
    Returns:
        所有Agent的分析结果汇总
    """
    import asyncio
    
    async def fetch():
        try:
            from src.tools.analysis_result_cache import AnalysisResultCache
            cache = AnalysisResultCache.get_instance()
            
            agents = [
                "fundamental_analyst", "technical_analyst", "sentiment_analyst",
                "industry_researcher", "macro_analyst", "quant_strategist",
                "risk_assessor", "data_collector", "coordinator"
            ]
            
            results = {}
            for agent in agents:
                result = await cache.get(agent, symbol)
                if result:
                    results[agent] = {
                        "status": "completed",
                        "output": result.result,
                        "timestamp": result.timestamp
                    }
            
            if not results:
                return "缓存中暂无分析结果"
            
            return str(results)
        except Exception as e:
            logger.error(f"读取分析缓存失败: {e}")
            return f"读取分析缓存失败: {str(e)}"
    
    return asyncio.run(fetch())


@tool
def get_agent_analysis_result(agent_name: str, symbol: str) -> str:
    """
    从缓存读取指定Agent的分析结果
    
    Args:
        agent_name: Agent名称 (例如: risk_assessor, fundamental_analyst)
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
    
    Returns:
        指定Agent的分析结果
    """
    import asyncio
    
    async def fetch():
        try:
            from src.tools.analysis_result_cache import AnalysisResultCache
            cache = AnalysisResultCache.get_instance()
            
            result = await cache.get(agent_name, symbol)
            if result:
                return str(result.result)
            return f"缓存中暂无 {agent_name} 对 {symbol} 的分析结果"
        except Exception as e:
            logger.error(f"读取分析缓存失败: {e}")
            return f"读取分析缓存失败: {str(e)}"
    
    return asyncio.run(fetch())


@tool
def save_analysis_report(symbol: str, title: str = None) -> str:
    """
    将分析报告保存到本地文件
    
    Args:
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
        title: 报告标题 (可选，默认使用股票代码)
    
    Returns:
        保存结果信息
    """
    import asyncio
    import os
    from datetime import datetime
    
    # 标准化 symbol 格式
    original_symbol = symbol
    if symbol and '.' not in symbol:
        # 尝试添加市场后缀
        if symbol.startswith('h') or symbol.startswith('H'):
            # h00700 格式的港股通股票
            code = symbol[1:] if symbol[0].lower() == 'h' else symbol
            symbol = f"{code}.HK"
        elif symbol.startswith('6'):
            symbol = f"{symbol}.SH"
        elif symbol.startswith(('00', '30')):
            symbol = f"{symbol}.SZ"
    
    async def save():
        try:
            from src.tools.analysis_result_cache import AnalysisResultCache
            cache = AnalysisResultCache.get_instance()
            
            # 尝试多种 symbol 格式
            symbol_variants = [symbol]
            if '.' in symbol:
                # 如果有后缀，尝试无后缀版本
                symbol_variants.append(symbol.split('.')[0])
                # 也尝试添加 h 前缀格式
                prefix = symbol.split('.')[0]
                symbol_variants.append(f"h{prefix}")
            else:
                # 如果无后缀，尝试有后缀版本
                if symbol.startswith('6'):
                    symbol_variants.append(f"{symbol}.SH")
                elif symbol.startswith(('00', '30')):
                    symbol_variants.append(f"{symbol}.SZ")
                elif len(symbol) == 5:
                    symbol_variants.append(f"{symbol}.HK")
            
            agents = [
                "coordinator", "data_collector", "fundamental_analyst", 
                "technical_analyst", "sentiment_analyst", "industry_researcher", 
                "macro_analyst", "quant_strategist", "risk_assessor", "reporter"
            ]
            
            report_title = title or f"阳光电源分析报告" if "300274" in original_symbol else f"{original_symbol}分析报告"
            
            # 构建报告内容
            report_lines = [
                f"# {report_title}",
                f"",
                f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"**股票代码**: {symbol}",
                f"",
                "---",
                ""
            ]
            
            # 尝试多种 symbol 格式
            symbol_variants = [symbol]
            if '.' in symbol:
                # 如果有后缀，尝试无后缀版本
                symbol_variants.append(symbol.split('.')[0])
            else:
                # 如果无后缀，尝试有后缀版本
                if symbol.startswith('6'):
                    symbol_variants.append(f"{symbol}.SH")
                elif symbol.startswith(('00', '30')):
                    symbol_variants.append(f"{symbol}.SZ")
            
            # 调试：打印缓存键
            
            found_any = False
            for agent in agents:
                result = None
                for sym in symbol_variants:
                    result = await cache.get(agent, sym)
                    if result:
                        break
                
                # 跳过包含错误结果的缓存（如 Connection error、执行失败等）
                if result and result.result:
                    result_str = str(result.result)
                    if "执行失败" in result_str or "Connection error" in result_str or "错误" in result_str:
                        continue
                    
                    found_any = True
                    # Agent名称到中文的映射
                    agent_chinese_mapping = {
                        "fundamental_analyst": "基本面分析",
                        "technical_analyst": "技术面分析",
                        "industry_researcher": "行业研究",
                        "macro_analyst": "宏观分析",
                        "sentiment_analyst": "市场情绪分析",
                        "risk_assessor": "风险评估",
                        "quant_strategist": "量化策略",
                        "convertible_bond_specialist": "可转债分析",
                        "coordinator": "复杂任务协调",
                        "data_collector": "数据收集"
                    }
                    chinese_name = agent_chinese_mapping.get(agent, agent)
                    report_lines.append(f"## {chinese_name} 分析结果")
                    report_lines.append("")
                    report_lines.append(str(result.result)[:5000])  # 限制长度
                    report_lines.append("")
                    report_lines.append("---")
                    report_lines.append("")
            
            if not found_any:
                report_lines.append("*注：未能从缓存中获取分析结果*")
                report_lines.append("")
            
            report_content = "\n".join(report_lines)
            
            
            # 保存到文件
            output_dir = os.environ.get("REPORT_OUTPUT_DIR", "./data/reports")
            os.makedirs(output_dir, exist_ok=True)
            
            filename = f"{symbol.replace('.', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
            filepath = os.path.join(output_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(report_content)
            
            return f"报告已保存至: {filepath}"
        except Exception as e:
            logger.error(f"保存报告失败: {e}")
            return f"保存报告失败: {str(e)}"
    
    return asyncio.run(save())


@tool
def save_structured_report(
    symbol: str,
    report_json: str,
    title: str = None,
    tags: str = None
) -> str:
    """
    保存结构化报告到数据库和文件系统（JSON格式存储到数据库，Markdown保存到本地）
    
    Args:
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
        report_json: 报告的JSON字符串内容
        title: 报告标题 (可选)
        tags: 标签，逗号分隔 (例如: "新能源,光伏,成长股")
    
    Returns:
        保存结果信息
    """
    import asyncio
    import json
    
    async def save():
        try:
            from src.tools.document_manager import DocumentManager
            
            dm = DocumentManager()
            
            try:
                report_data = json.loads(report_json)
            except json.JSONDecodeError:
                return "错误: report_json 不是有效的JSON格式"
            
            # 验证报告数据是否包含必要字段
            required_fields = ['report_meta', 'executive_summary', 'investment_recommendation']
            missing_fields = [f for f in required_fields if f not in report_data]
            
            if missing_fields:
                logger.warning(f"报告数据缺少必要字段: {missing_fields}, symbol={symbol}")
                return f"错误: report_json 内容不完整，缺少必要字段: {', '.join(missing_fields)}"
            
            # 检查数据是否为空
            if not report_data.get('report_meta') or not report_data.get('executive_summary'):
                logger.warning(f"报告数据为空或无效, symbol={symbol}")
                return "错误: report_json 内容为空，无法生成有效报告"
            
            tag_list = []
            if tags:
                tag_list = [t.strip() for t in tags.split(',')]
            
            result = await dm.save_document(
                symbol=symbol,
                report_data=report_data,
                title=title,
                tags=tag_list,
                save_formats=['json', 'markdown']
            )
            
            return f"报告保存成功!\n" \
                   f"- 文档ID: {result['document_id']}\n" \
                   f"- 版本: {result['version']}\n" \
                   f"- 保存的文件: {', '.join(result['saved_files'])}\n" \
                   f"- 保存时间: {result['saved_at']}"
        except Exception as e:
            logger.error(f"保存结构化报告失败: {e}")
            return f"保存结构化报告失败: {str(e)}"
    
    return asyncio.run(save())


@tool
def get_report_history(
    symbol: str,
    limit: str = "5"
) -> str:
    """
    获取指定股票的报告历史
    
    Args:
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
        limit: 返回数量限制 (默认: 5)
    
    Returns:
        报告历史列表
    """
    import asyncio
    
    async def fetch():
        try:
            from src.tools.document_manager import DocumentManager
            
            dm = DocumentManager()
            limit_int = int(limit) if limit else 5
            
            docs = await dm.get_report_history(symbol, limit_int)
            
            if not docs:
                return f"暂无 {symbol} 的报告历史"
            
            result_lines = [f"## {symbol} 报告历史 (共 {len(docs)} 条)"]
            result_lines.append("")
            
            for doc in docs:
                result_lines.append(f"### 版本 {doc.version}")
                result_lines.append(f"- 标题: {doc.title}")
                result_lines.append(f"- 创建时间: {doc.created_at}")
                result_lines.append(f"- 文档ID: {doc.id}")
                
                meta = doc.metadata_obj
                if meta.risk_level:
                    result_lines.append(f"- 风险等级: {meta.risk_level}")
                if meta.confidence:
                    result_lines.append(f"- 置信度: {meta.confidence}")
                result_lines.append("")
            
            return "\n".join(result_lines)
        except Exception as e:
            logger.error(f"获取报告历史失败: {e}")
            return f"获取报告历史失败: {str(e)}"
    
    return asyncio.run(fetch())


@tool
def search_reports(
    query: str = None,
    symbol: str = None,
    tags: str = None,
    limit: str = "20"
) -> str:
    """
    搜索报告
    
    Args:
        query: 搜索关键词
        symbol: 股票代码筛选
        tags: 标签筛选，逗号分隔
        limit: 返回数量限制 (默认: 20)
    
    Returns:
        搜索结果列表
    """
    import asyncio
    
    async def search():
        try:
            from src.tools.document_manager import DocumentManager
            
            dm = DocumentManager()
            limit_int = int(limit) if limit else 20
            
            tag_list = None
            if tags:
                tag_list = [t.strip() for t in tags.split(',')]
            
            docs = await dm.search_reports(
                query=query,
                symbol=symbol,
                tags=tag_list,
                limit=limit_int
            )
            
            if not docs:
                return "未找到匹配的报告"
            
            result_lines = [f"## 搜索结果 (共 {len(docs)} 条)"]
            result_lines.append("")
            
            for doc in docs:
                result_lines.append(f"### {doc.title}")
                result_lines.append(f"- 股票代码: {doc.symbol}")
                result_lines.append(f"- 版本: {doc.version}")
                result_lines.append(f"- 创建时间: {doc.created_at}")
                result_lines.append(f"- 文档ID: {doc.id}")
                result_lines.append("")
            
            return "\n".join(result_lines)
        except Exception as e:
            logger.error(f"搜索报告失败: {e}")
            return f"搜索报告失败: {str(e)}"
    
    return asyncio.run(search())


@tool
def export_report(
    symbol: str,
    version: str = None,
    format: str = "markdown",
    output_path: str = None
) -> str:
    """
    导出报告到指定路径
    
    Args:
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
        version: 版本号 (可选，默认导出最新版本)
        format: 导出格式 ("markdown" 或 "json")
        output_path: 自定义输出路径 (可选)
    
    Returns:
        导出结果信息
    """
    import asyncio
    
    async def export():
        try:
            from src.tools.document_manager import DocumentManager
            
            dm = DocumentManager()
            
            version_int = None
            if version:
                version_int = int(version)
            
            filepath = await dm.export_report(
                symbol=symbol,
                version=version_int,
                output_format=format,
                output_path=output_path
            )
            
            if filepath:
                return f"报告导出成功!\n- 文件路径: {filepath}\n- 格式: {format}"
            else:
                return f"未找到 {symbol} 的报告"
        except Exception as e:
            logger.error(f"导出报告失败: {e}")
            return f"导出报告失败: {str(e)}"
    
    return asyncio.run(export())


@tool
def get_latest_report(symbol: str) -> str:
    """
    获取指定股票的最新报告
    
    Args:
        symbol: 股票代码 (例如: 600519.SH, 300274.SZ)
    
    Returns:
        最新报告内容
    """
    import asyncio
    
    async def fetch():
        try:
            from src.tools.document_manager import DocumentManager
            
            dm = DocumentManager()
            doc = await dm.get_latest_report(symbol)
            
            if not doc:
                return f"暂无 {symbol} 的报告"
            
            return doc.content_markdown or doc.content_json or "报告内容为空"
        except Exception as e:
            logger.error(f"获取最新报告失败: {e}")
            return f"获取最新报告失败: {str(e)}"
    
    return asyncio.run(fetch())


# 工具导出列表
__all__ = [
    "generate_report", 
    "format_markdown", 
    "summarize_analysis", 
    "get_analysis_results_from_cache", 
    "get_agent_analysis_result",
    "save_analysis_report",
    "save_structured_report",
    "get_report_history",
    "search_reports",
    "export_report",
    "get_latest_report"
]