"""Planner Agent - 任务规划"""

from typing import Dict, Any
from langchain_core.messages import HumanMessage


class PlannerAgent:
    """
    Planner Agent - 任务规划师
    
    职责：
    1. 分析用户任务
    2. 决定执行模式（sequential/parallel/mixed）
    3. 制定执行计划
    """
    
    def __init__(self, agent_wrapper):
        self.agent = agent_wrapper
    
    async def plan(self, task: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """制定执行计划"""
        
        planning_prompt = f"""分析以下任务，决定执行模式：

任务：{task}

请返回 JSON 格式的执行计划：
{{
    "execution_mode": "sequential" | "parallel" | "mixed",
    "reason": "选择该模式的理由",
    "steps": ["步骤1", "步骤2", ...],
    "agents_needed": ["coder", "tester", "reviewer", ...]
}}

注意：
- 如果任务各部分完全独立，选择 PARALLEL
- 如果任务有严格依赖关系，选择 SEQUENTIAL
- 如果部分独立部分依赖，选择 MIXED"""

        result = await self.agent.invoke(planning_prompt)
        
        if result.get("success"):
            return self._parse_plan(result["content"])
        else:
            # 失败时默认串行
            return {
                "execution_mode": "sequential",
                "reason": "默认串行执行",
                "steps": ["分析需求", "编写代码", "测试", "审查"],
                "agents_needed": ["coder", "tester", "reviewer"]
            }
    
    def _parse_plan(self, content: str) -> Dict[str, Any]:
        """解析执行计划"""
        import json
        import re
        
        # 尝试提取 JSON
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass
        
        # 默认解析
        content_lower = content.lower()
        
        if "parallel" in content_lower and "mixed" not in content_lower:
            mode = "parallel"
        elif "mixed" in content_lower:
            mode = "mixed"
        else:
            mode = "sequential"
        
        return {
            "execution_mode": mode,
            "reason": "基于任务分析",
            "steps": ["执行任务"],
            "agents_needed": ["coder"]
        }


async def create_planner_agent(agent_pool) -> PlannerAgent:
    """创建 Planner Agent"""
    agent = agent_pool.get("planner")
    if not agent:
        raise ValueError("Planner agent not found in pool")
    return PlannerAgent(agent)
