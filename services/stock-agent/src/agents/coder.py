"""Coder Agent - 代码实现"""

import json
import re
from typing import Dict, Any, Optional


class CoderAgent:
    """
    Coder Agent - 全栈开发者
    
    职责：
    1. 理解需求并编写代码
    2. 实现功能逻辑
    3. 决定任务完成后的下一步（handoff 决策）
    """
    
    def __init__(self, agent_wrapper):
        self.agent = agent_wrapper
    
    async def code(self, task: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """执行编码任务"""
        
        context_str = ""
        if context:
            context_str = f"\n\n上下文信息:\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        
        coding_prompt = f"""请完成以下编码任务：

任务描述：{task}
{context_str}

请编写高质量的代码，确保：
1. 代码清晰可读
2. 遵循最佳实践
3. 包含必要的错误处理
4. 如需要，创建测试文件

完成后请总结你完成的工作。"""

        result = await self.agent.invoke(coding_prompt)
        
        if result.get("success"):
            return {
                "success": True,
                "content": result["content"],
                "raw_result": result.get("raw_result")
            }
        else:
            return {
                "success": False,
                "content": result.get("content", "编码失败"),
                "error": result.get("error")
            }
    
    async def decide_handoff(
        self, 
        current_task: str, 
        output: str,
        available_agents: list = None
    ) -> Dict[str, Any]:
        """决定任务完成后的下一步（handoff 决策）"""
        
        if available_agents is None:
            available_agents = ["tester", "reviewer", "deployer", "doc_writer"]
        
        agents_list = ", ".join(available_agents)
        
        handoff_prompt = f"""你刚完成了编码任务。现在需要决定下一步：

当前任务: {current_task}
你完成的工作: {output}

可用的下一个 Agent：
- {agents_list}
- END: 如果任务已完全完成

请用 JSON 返回你的决策：
{{
    "next_agent": "agent_name 或 END",
    "reason": "为什么选择这个 agent 或任务完成",
    "confidence": 0.0-1.0
}}

注意：
- 如果代码简单明确，无需进一步处理，选择 END
- 如果需要测试验证，选择 tester
- 如果需要代码审查，选择 reviewer
- 如果需要部署，选择 deployer
- 如果需要补充文档，选择 doc_writer"""

        result = await self.agent.invoke(handoff_prompt)
        
        if result.get("success"):
            return self._parse_handoff_decision(result["content"])
        else:
            # 失败时默认结束
            return {
                "next_agent": "END",
                "reason": "默认结束",
                "confidence": 0.5
            }
    
    def _parse_handoff_decision(self, content: str) -> Dict[str, Any]:
        """解析 handoff 决策"""
        
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            try:
                decision = json.loads(json_match.group())
                return {
                    "next_agent": decision.get("next_agent", "END"),
                    "reason": decision.get("reason", ""),
                    "confidence": decision.get("confidence", 0.5)
                }
            except json.JSONDecodeError:
                pass
        
        content_lower = content.lower()
        
        if "end" in content_lower and "next" not in content_lower:
            next_agent = "END"
        elif "tester" in content_lower:
            next_agent = "tester"
        elif "reviewer" in content_lower:
            next_agent = "reviewer"
        elif "deployer" in content_lower:
            next_agent = "deployer"
        elif "doc_writer" in content_lower or "document" in content_lower:
            next_agent = "doc_writer"
        else:
            next_agent = "END"
        
        return {
            "next_agent": next_agent,
            "reason": "基于输出分析",
            "confidence": 0.5
        }


async def create_coder_agent(agent_pool) -> CoderAgent:
    """创建 Coder Agent"""
    agent = agent_pool.get("developer")
    if not agent:
        raise ValueError("Coder (developer) agent not found in pool")
    return CoderAgent(agent)
