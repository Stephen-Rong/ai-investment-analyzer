"""
回测结果分析模块 - 使用LLM分析回测结果

功能：
- 分析回测绩效指标
- 提供策略改进建议
- 生成分析报告
"""

import json
import logging
from typing import Dict, Any, Optional
from langchain_core.tools import tool

logger = logging.getLogger(__name__)


ANALYSIS_PROMPT = """你是一位专业的量化投资分析师。请分析以下回测结果并提供专业建议：

## 回测结果摘要
{summary}

## 绩效指标
- 总收益率: {total_return:.2%}
- 年化收益率: {annual_return:.2%}
- 最大回撤: {max_drawdown:.2%}
- 夏普比率: {sharpe_ratio:.2f}
- 索提诺比率: {sortino_ratio:.2f}
- 卡玛比率: {calmar_ratio:.2f}
- 胜率: {win_rate:.2%}
- 盈亏比: {profit_loss_ratio:.2f}

## 交易统计
- 总交易次数: {total_trades}
- 持仓股票数: {positions_count}

请提供以下分析：
1. 策略整体表现评估
2. 风险分析
3. 策略优缺点
4. 改进建议
5. 适合的市场环境

请用中文回复。
"""


def analyze_backtest_result(backtest_result: Dict[str, Any]) -> Dict[str, Any]:
    """
    分析回测结果（本地规则版本）
    
    当LLM不可用时使用
    """
    returns = backtest_result.get('returns', {})
    risk = backtest_result.get('risk', {})
    risk_adjusted = backtest_result.get('risk_adjusted', {})
    trading = backtest_result.get('trading', {})
    
    total_return = returns.get('total_return', 0)
    annual_return = returns.get('annualized_return', 0)
    max_drawdown = abs(risk.get('max_drawdown', 0))
    sharpe = risk_adjusted.get('sharpe_ratio', 0)
    sortino = risk_adjusted.get('sortino_ratio', 0)
    calmar = risk_adjusted.get('calmar_ratio', 0)
    win_rate = trading.get('win_rate', 0)
    profit_loss = trading.get('profit_loss_ratio', 0)
    total_trades = trading.get('total_trades', 0)
    
    analysis = {
        "overall_score": 0,
        "performance_evaluation": "",
        "risk_analysis": "",
        "strengths": [],
        "weaknesses": [],
        "suggestions": [],
        "suitable_market": ""
    }
    
    score = 0
    
    if annual_return > 0.15:
        score += 25
        analysis["performance_evaluation"] = "策略表现优秀，年化收益率超过15%。"
    elif annual_return > 0.08:
        score += 15
        analysis["performance_evaluation"] = "策略表现良好，年化收益率超过8%。"
    elif annual_return > 0:
        score += 5
        analysis["performance_evaluation"] = "策略表现一般，勉强实现正收益。"
    else:
        analysis["performance_evaluation"] = "策略表现不佳，年化收益为负。"
    
    if max_drawdown < 0.15:
        score += 20
        analysis["risk_analysis"] = f"最大回撤控制良好，为{max_drawdown:.1%}。"
    elif max_drawdown < 0.25:
        score += 10
        analysis["risk_analysis"] = f"最大回撤适中，为{max_drawdown:.1%}。"
    else:
        analysis["risk_analysis"] = f"最大回撤较大，为{max_drawdown:.1%}，需要注意风险。"
    
    if sharpe > 1.5:
        score += 20
        analysis["strengths"].append("夏普比率优秀，风险调整收益好")
    elif sharpe > 1.0:
        score += 10
        analysis["strengths"].append("夏普比率良好")
    
    if sortino > 2.0:
        score += 15
        analysis["strengths"].append("索提诺比率优秀，下行风险控制好")
    
    if calmar > 2.0:
        score += 10
        analysis["strengths"].append("卡玛比率优秀，收益回撤比好")
    
    if win_rate > 0.5:
        analysis["strengths"].append(f"胜率较高，达到{win_rate:.1%}")
    else:
        analysis["weaknesses"].append(f"胜率偏低，仅{win_rate:.1%}")
    
    if profit_loss > 1.5:
        analysis["strengths"].append(f"盈亏比优秀，达到{profit_loss:.2f}")
    
    if max_drawdown > 0.2:
        analysis["weaknesses"].append("最大回撤较大，建议降低仓位或增加止损")
    
    if total_trades < 10:
        analysis["weaknesses"].append("交易次数过少，策略可能过于保守")
    
    if annual_return > 0 and max_drawdown < 0.2:
        analysis["suggestions"].append("可以考虑适当增加仓位以提高收益")
    
    if annual_return < 0 and max_drawdown < 0.15:
        analysis["suggestions"].append("策略整体风控较好但收益为负，建议调整因子权重")
    
    if sharpe < 0.5:
        analysis["suggestions"].append("夏普比率偏低，建议优化选股因子或调整仓位")
    
    if calmar > 0 and calmar < 1:
        analysis["suggestions"].append("卡玛比率偏低，建议关注下行风险")
    
    if annual_return > 0.15 and max_drawdown < 0.15:
        analysis["suitable_market"] = "适合各种市场环境"
    elif annual_return > 0:
        analysis["suitable_market"] = "适合震荡或趋势明确的市场"
    else:
        analysis["suitable_market"] = "当前策略不适合当前市场，建议暂时观望"
    
    analysis["overall_score"] = min(100, score)
    
    return analysis


async def analyze_with_llm(backtest_result: Dict[str, Any], prompt_override: str = None) -> str:
    """
    使用LLM分析回测结果
    
    Args:
        backtest_result: 回测结果字典
        prompt_override: 可选的prompt覆盖
    
    Returns:
        LLM分析文本
    """
    try:
        returns = backtest_result.get('returns', {})
        risk = backtest_result.get('risk', {})
        risk_adjusted = backtest_result.get('risk_adjusted', {})
        trading = backtest_result.get('trading', {})
        
        summary_data = {
            'total_return': returns.get('total_return', 0),
            'annual_return': returns.get('annualized_return', 0),
            'max_drawdown': abs(risk.get('max_drawdown', 0)),
            'sharpe_ratio': risk_adjusted.get('sharpe_ratio', 0),
            'sortino_ratio': risk_adjusted.get('sortino_ratio', 0),
            'calmar_ratio': risk_adjusted.get('calmar_ratio', 0),
            'win_rate': trading.get('win_rate', 0),
            'profit_loss_ratio': trading.get('profit_loss_ratio', 0),
            'total_trades': trading.get('total_trades', 0),
            'positions_count': len(backtest_result.get('positions', {}))
        }
        
        if prompt_override:
            prompt = prompt_override.format(**summary_data)
        else:
            prompt = ANALYSIS_PROMPT.format(**summary_data)
        
        from langchain_openai import ChatOpenAI
        
        llm = ChatOpenAI(model="gpt-4o-mini", temperature=0.7)
        
        response = await llm.ainvoke(prompt)
        
        return response.content
        
    except Exception as e:
        logger.warning(f"LLM分析失败，使用本地分析: {e}")
        analysis = analyze_backtest_result(backtest_result)
        return format_local_analysis(analysis)


def format_local_analysis(analysis: Dict[str, Any]) -> str:
    """格式化本地分析结果"""
    score = analysis.get('overall_score', 0)
    
    report = f"""## 回测分析报告

### 整体评分: {score}/100

### 策略表现评估
{analysis.get('performance_evaluation', '')}

### 风险分析
{analysis.get('risk_analysis', '')}

### 策略优势
"""
    for strength in analysis.get('strengths', []):
        report += f"- {strength}\n"
    
    report += "\n### 策略不足\n"
    for weakness in analysis.get('weaknesses', []):
        report += f"- {weakness}\n"
    
    report += "\n### 改进建议\n"
    for suggestion in analysis.get('suggestions', []):
        report += f"- {suggestion}\n"
    
    report += f"\n### 适合市场环境\n{analysis.get('suitable_market', '')}\n"
    
    return report


@tool
def analyze_backtest(
    backtest_result: str,
    use_llm: bool = True
) -> str:
    """
    分析回测结果
    
    输入：
    - backtest_result: 回测结果JSON字符串
    - use_llm: 是否使用LLM分析（默认True，如果LLM失败会回退到本地分析）
    
    返回：
    JSON格式的分析报告
    """
    try:
        result = json.loads(backtest_result) if isinstance(backtest_result, str) else backtest_result
        
        if use_llm:
            import asyncio
            analysis_text = asyncio.run(analyze_with_llm(result))
            return analysis_text
        else:
            analysis = analyze_backtest_result(result)
            return format_local_analysis(analysis)
        
    except Exception as e:
        logger.error(f"回测分析失败: {e}")
        return json.dumps({
            "error": f"分析失败: {str(e)}"
        }, ensure_ascii=False, indent=2)


def get_strategy_recommendation(
    market_condition: str = "unknown",
    risk_tolerance: str = "medium"
) -> Dict[str, Any]:
    """
    根据市场环境和风险偏好推荐策略
    
    Args:
        market_condition: 市场环境 (bull/bear/sideways/volatile)
        risk_tolerance: 风险偏好 (low/medium/high)
    
    Returns:
        推荐策略配置
    """
    recommendations = {
        ("bull", "high"): {
            "strategy": "momentum",
            "weights": {"value": 0.0, "momentum": 0.8, "quality": 0.1, "growth": 0.1, "sentiment": 0.0},
            "config": {"position_ratio": 0.5, "top_n": 15}
        },
        ("bull", "medium"): {
            "strategy": "multi_factor",
            "weights": {"value": 0.2, "momentum": 0.3, "quality": 0.2, "growth": 0.2, "sentiment": 0.1},
            "config": {"position_ratio": 0.4, "top_n": 10}
        },
        ("bull", "low"): {
            "strategy": "quality",
            "weights": {"value": 0.2, "momentum": 0.1, "quality": 0.5, "growth": 0.1, "sentiment": 0.1},
            "config": {"position_ratio": 0.3, "top_n": 8}
        },
        ("bear", "high"): {
            "strategy": "momentum",
            "weights": {"value": 0.0, "momentum": 0.6, "quality": 0.2, "growth": 0.0, "sentiment": 0.2},
            "config": {"position_ratio": 0.2, "top_n": 5}
        },
        ("bear", "medium"): {
            "strategy": "value",
            "weights": {"value": 0.6, "momentum": 0.1, "quality": 0.2, "growth": 0.0, "sentiment": 0.1},
            "config": {"position_ratio": 0.2, "top_n": 5}
        },
        ("bear", "low"): {
            "strategy": "value",
            "weights": {"value": 0.7, "momentum": 0.0, "quality": 0.2, "growth": 0.0, "sentiment": 0.1},
            "config": {"position_ratio": 0.15, "top_n": 3}
        },
        ("sideways", "high"): {
            "strategy": "momentum",
            "weights": {"value": 0.2, "momentum": 0.4, "quality": 0.2, "growth": 0.1, "sentiment": 0.1},
            "config": {"position_ratio": 0.3, "top_n": 10}
        },
        ("sideways", "medium"): {
            "strategy": "multi_factor",
            "weights": {"value": 0.25, "momentum": 0.25, "quality": 0.25, "growth": 0.15, "sentiment": 0.1},
            "config": {"position_ratio": 0.3, "top_n": 10}
        },
        ("sideways", "low"): {
            "strategy": "quality",
            "weights": {"value": 0.3, "momentum": 0.1, "quality": 0.4, "growth": 0.1, "sentiment": 0.1},
            "config": {"position_ratio": 0.2, "top_n": 8}
        },
        ("volatile", "high"): {
            "strategy": "momentum",
            "weights": {"value": 0.1, "momentum": 0.5, "quality": 0.1, "growth": 0.2, "sentiment": 0.1},
            "config": {"position_ratio": 0.2, "top_n": 5}
        },
        ("volatile", "medium"): {
            "strategy": "multi_factor",
            "weights": {"value": 0.3, "momentum": 0.2, "quality": 0.2, "growth": 0.15, "sentiment": 0.15},
            "config": {"position_ratio": 0.25, "top_n": 8}
        },
        ("volatile", "low"): {
            "strategy": "quality",
            "weights": {"value": 0.3, "momentum": 0.1, "quality": 0.4, "growth": 0.1, "sentiment": 0.1},
            "config": {"position_ratio": 0.15, "top_n": 5}
        }
    }
    
    key = (market_condition, risk_tolerance)
    return recommendations.get(key, recommendations.get(("sideways", "medium")))
