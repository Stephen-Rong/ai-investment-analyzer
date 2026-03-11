"""Reviewer Agent - 代码审查"""

import json
import re
from typing import Dict, Any, Optional


class ReviewerAgent:
    """
    Reviewer Agent - 代码审查员
    
    职责：
    1. 审查代码质量和设计
    2. 提出改进建议
    3. 决定是否需要修改（handoff 决策）
    """
    
    def __init__(self, agent_wrapper):
        self.agent = agent_wrapper
    
    async def review(self, task: str, code: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """执行代码审查"""
        
        context_str = ""
        if context:
            context_str = f"\n\n上下文信息:\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        
        review_prompt = f"""请审查以下代码：

任务描述：{task}

代码：
```{code}
```

{context_str}

请从以下角度进行审查：
1. 代码质量 - 可读性、可维护性
2. 设计模式 - 是否遵循最佳实践
3. 性能考虑 - 算法效率
4. 错误处理 - 异常情况处理
5. 安全性 - 潜在安全漏洞
6. 代码风格 - 命名规范、注释

请给出具体的改进建议。"""

        result = await self.agent.invoke(review_prompt)
        
        if result.get("success"):
            return {
                "success": True,
                "content": result["content"],
                "raw_result": result.get("raw_result")
            }
        else:
            return {
                "success": False,
                "content": result.get("content", "审查失败"),
                "error": result.get("error")
            }
    
    async def decide_handoff(
        self, 
        current_task: str, 
        output: str,
        available_agents: list = None
    ) -> Dict[str, Any]:
        """决定审查完成后的下一步（handoff 决策）"""
        
        if available_agents is None:
            available_agents = ["coder", "deployer", "END"]
        
        agents_list = ", ".join(available_agents)
        
        handoff_prompt = f"""你刚完成了代码审查任务。现在需要决定下一步：

当前任务: {current_task}
审查结果: {output}

可用的下一个 Agent：
- {agents_list}

请用 JSON 返回你的决策：
{{
    "next_agent": "agent_name 或 END",
    "reason": "为什么选择这个 agent 或任务完成",
    "confidence": 0.0-1.0
}}

注意：
- 如果代码需要重大修改，选择 coder（让开发者修复）
- 如果代码质量良好且可以部署，选择 deployer
- 如果代码质量良好且无需进一步处理，选择 END"""

        result = await self.agent.invoke(handoff_prompt)
        
        if result.get("success"):
            return self._parse_handoff_decision(result["content"])
        else:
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
        elif "deployer" in content_lower:
            next_agent = "deployer"
        elif "coder" in content_lower or "developer" in content_lower:
            next_agent = "coder"
        else:
            next_agent = "END"
        
        return {
            "next_agent": next_agent,
            "reason": "基于审查结果分析",
            "confidence": 0.5
        }


async def create_reviewer_agent(agent_pool) -> ReviewerAgent:
    """创建 Reviewer Agent"""
    agent = agent_pool.get("reviewer")
    if not agent:
        raise ValueError("Reviewer agent not found in pool")
    return ReviewerAgent(agent)
