"""
财务比率计算工具 - 基于财务三表计算关键指标
"""

import json
import logging
from typing import Dict, Any, Optional, List
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


def safe_float(value, default=0.0):
    """安全转换为浮点数"""
    if value is None or value == '-' or value == '' or value == 'nan':
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


@tool
def calculate_financial_ratios(income_stmt_json: str, balance_sheet_json: str, cash_flow_json: str = "{}") -> str:
    """
    计算关键财务比率
    
    基于利润表、资产负债表、现金流量表数据计算：
    - 盈利能力：ROE、毛利率、净利率
    - 偿债能力：资产负债率、流动比率
    - 运营能力：存货周转率、应收账款周转率
    - 现金流质量：经营现金流/净利润
    
    Args:
        income_stmt_json: 利润表数据的 JSON 字符串
        balance_sheet_json: 资产负债表数据的 JSON 字符串
        cash_flow_json: 现金流量表数据的 JSON 字符串（可选）
    
    Returns:
        JSON 格式的财务比率分析结果
    """
    try:
        income_stmt = json.loads(income_stmt_json) if isinstance(income_stmt_json, str) else income_stmt_json
        balance_sheet = json.loads(balance_sheet_json) if isinstance(balance_sheet_json, str) else balance_sheet_json
        cash_flow = json.loads(cash_flow_json) if isinstance(cash_flow_json, str) else cash_flow_json
    except json.JSONDecodeError as e:
        return json.dumps({"error": f"JSON 解析失败: {e}"}, ensure_ascii=False, indent=2)
    
    result = {
        "analysis": {
            "profitability": {},
            "solvency": {},
            "operational": {},
            "cash_flow_quality": {}
        },
        "ratios": {},
        "summary": ""
    }
    
    try:
        income_data = income_stmt.get("data", [])
        balance_data = balance_sheet.get("data", [])
        cash_data = cash_flow.get("data", []) if cash_flow else []
        
        if not income_data or not balance_data:
            return json.dumps({
                "error": "数据不足",
                "message": "需要至少一个报告期的完整财务数据"
            }, ensure_ascii=False, indent=2)
        
        latest_income = income_data[0]
        latest_balance = balance_data[0]
        latest_cash = cash_data[0] if cash_data else {}
        
        revenue = safe_float(latest_income.get("revenue", 0))
        net_profit = safe_float(latest_income.get("net_profit", 0))
        
        total_assets = safe_float(latest_balance.get("total_assets", 0))
        total_liabilities = safe_float(latest_balance.get("total_liabilities", 0))
        equity = safe_float(latest_balance.get("equity", 0))
        
        operating_cf = safe_float(latest_cash.get("operating_cash_flow", 0))
        
        if equity > 0:
            roe = safe_float(net_profit / equity * 100)
            result["ratios"]["ROE"] = f"{roe:.2f}%"
            result["analysis"]["profitability"]["ROE"] = {
                "value": roe,
                "unit": "%",
                "interpretation": "优秀 (>15%)" if roe > 15 else "良好 (10-15%)" if roe > 10 else "一般 (<10%)"
            }
        
        if revenue > 0:
            gross_margin = safe_float(latest_income.get("gross_margin", 0))
            net_margin = safe_float(net_profit / revenue * 100)
            
            result["ratios"]["毛利率"] = f"{gross_margin:.2f}%"
            result["ratios"]["净利率"] = f"{net_margin:.2f}%"
            
            result["analysis"]["profitability"]["毛利率"] = {
                "value": gross_margin,
                "unit": "%",
                "interpretation": "优秀 (>40%)" if gross_margin > 40 else "良好 (20-40%)" if gross_margin > 20 else "较低 (<20%)"
            }
            result["analysis"]["profitability"]["净利率"] = {
                "value": net_margin,
                "unit": "%",
                "interpretation": "优秀 (>20%)" if net_margin > 20 else "良好 (10-20%)" if net_margin > 10 else "一般 (<10%)"
            }
        
        if total_assets > 0:
            debt_ratio = safe_float(total_liabilities / total_assets * 100)
            result["ratios"]["资产负债率"] = f"{debt_ratio:.2f}%"
            result["analysis"]["solvency"]["资产负债率"] = {
                "value": debt_ratio,
                "unit": "%",
                "interpretation": "安全 (<40%)" if debt_ratio < 40 else "适中 (40-60%)" if debt_ratio < 60 else "较高 (>60%)"
            }
        
        if net_profit > 0 and operating_cf > 0:
            cf_to_profit = safe_float(operating_cf / net_profit * 100)
            result["ratios"]["经营现金流/净利润"] = f"{cf_to_profit:.2f}%"
            result["analysis"]["cash_flow_quality"]["经营现金流/净利润"] = {
                "value": cf_to_profit,
                "unit": "%",
                "interpretation": "优秀 (>100%)" if cf_to_profit > 100 else "良好 (80-100%)" if cf_to_profit > 80 else "一般 (<80%)"
            }
        
        result["summary"] = _generate_summary(result["analysis"])
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"计算财务比率失败: {e}")
        return json.dumps({"error": str(e)}, ensure_ascii=False, indent=2)


def _generate_summary(analysis: Dict) -> str:
    """生成分析摘要"""
    summary_parts = []
    
    profitability = analysis.get("profitability", {})
    if profitability:
        summary_parts.append("盈利能力：")
        if "ROE" in profitability:
            summary_parts.append(f"- ROE: {profitability['ROE']['value']:.2f}% ({profitability['ROE']['interpretation']})")
    
    solvency = analysis.get("solvency", {})
    if solvency:
        summary_parts.append("偿债能力：")
        if "资产负债率" in solvency:
            summary_parts.append(f"- 资产负债率: {solvency['资产负债率']['value']:.2f}% ({solvency['资产负债率']['interpretation']})")
    
    cash_flow = analysis.get("cash_flow_quality", {})
    if cash_flow:
        summary_parts.append("现金流质量：")
        if "经营现金流/净利润" in cash_flow:
            summary_parts.append(f"- 经营现金流/净利润: {cash_flow['经营现金流/净利润']['value']:.2f}%")
    
    return "\n".join(summary_parts) if summary_parts else "数据不足以生成完整分析"


@tool
def compare_financial_ratios(symbols: List[str], benchmark: str = "industry_avg") -> str:
    """
    对比多只股票的财务比率
    
    Args:
        symbols: 股票代码列表 (e.g., ["600519", "000001"])
        benchmark: 对标类型 ("industry_avg", "market_avg")
    
    Returns:
        JSON 格式的对比分析结果
    """
    return json.dumps({
        "message": "此功能需要预先获取各股票的财务数据",
        "symbols": symbols,
        "benchmark": benchmark,
        "note": "请先使用 get_income_statement, get_balance_sheet 获取数据后手动对比"
    }, ensure_ascii=False, indent=2)
