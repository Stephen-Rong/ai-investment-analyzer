"""Tester Agent - 测试验证"""

import json
import re
from typing import Dict, Any, Optional


class TesterAgent:
    """
    Tester Agent - 测试工程师
    
    职责：
    1. 理解代码功能并编写测试用例
    2. 运行测试验证代码正确性
    3. 决定测试是否通过（handoff 决策）
    """
    
    def __init__(self, agent_wrapper):
        self.agent = agent_wrapper
    
    async def test(self, task: str, code: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """执行测试任务"""
        
        context_str = ""
        if context:
            context_str = f"\n\n上下文信息:\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        
        testing_prompt = f"""请为以下代码编写并运行测试用例：

任务描述：{task}

代码：
```{code}
```

{context_str}

请：
1. 编写测试用例覆盖主要功能和边界条件
2. 运行测试并报告结果
3. 如果测试失败，指出问题所在"""

        result = await self.agent.invoke(testing_prompt)
        
        if result.get("success"):
            return {
                "success": True,
                "content": result["content"],
                "raw_result": result.get("raw_result")
            }
        else:
            return {
                "success": False,
                "content": result.get("content", "测试失败"),
                "error": result.get("error")
            }
    
    async def decide_handoff(
        self, 
        current_task: str, 
        output: str,
        available_agents: list = None
    ) -> Dict[str, Any]:
        """决定测试完成后的下一步（handoff 决策）"""
        
        if available_agents is None:
            available_agents = ["reviewer", "deployer", "coder", "END"]
        
        agents_list = ", ".join(available_agents)
        
        handoff_prompt = f"""你刚完成了测试任务。现在需要决定下一步：

当前任务: {current_task}
测试结果: {output}

可用的下一个 Agent：
- {agents_list}

请用 JSON 返回你的决策：
{{
    "next_agent": "agent_name 或 END",
    "reason": "为什么选择这个 agent 或任务完成",
    "confidence": 0.0-1.0
}}

注意：
- 如果测试通过且代码质量良好，选择 reviewer 或 END
- 如果测试失败需要修复，选择 coder（让开发者修复）
- 如果测试通过且需要部署，选择 deployer
- 如果测试通过且无需进一步处理，选择 END"""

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
        elif "reviewer" in content_lower:
            next_agent = "reviewer"
        elif "deployer" in content_lower:
            next_agent = "deployer"
        elif "coder" in content_lower or "developer" in content_lower:
            next_agent = "coder"
        else:
            next_agent = "END"
        
        return {
            "next_agent": next_agent,
            "reason": "基于测试结果分析",
            "confidence": 0.5
        }


async def create_tester_agent(agent_pool) -> TesterAgent:
    """创建 Tester Agent"""
    agent = agent_pool.get("tester")
    if not agent:
        raise ValueError("Tester agent not found in pool")
    return TesterAgent(agent)
