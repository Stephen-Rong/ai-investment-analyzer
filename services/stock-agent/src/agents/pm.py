"""PM Agent - 项目经理"""

import json
import re
from typing import Dict, Any, Optional


class PMAgent:
    """
    PM Agent - 项目经理
    
    职责：
    1. 理解用户需求
    2. 制定项目计划
    3. 管理任务进度
    4. 协调各方资源
    """
    
    def __init__(self, agent_wrapper):
        self.agent = agent_wrapper
    
    async def analyze_requirement(self, task: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """分析需求"""
        
        context_str = ""
        if context:
            context_str = f"\n\n上下文信息:\n{json.dumps(context, ensure_ascii=False, indent=2)}"
        
        analysis_prompt = f"""请分析以下需求：

任务描述：{task}
{context_str}

请返回 JSON 格式的需求分析：
{{
    "requirement_summary": "需求概要",
    "key_points": ["关键点1", "关键点2"],
    "constraints": ["约束条件1", "约束条件2"],
    "risks": ["风险1", "风险2"],
    "suggested_approach": "建议的处理方式"
}}"""

        result = await self.agent.invoke(analysis_prompt)
        
        if result.get("success"):
            return self._parse_analysis(result["content"])
        else:
            return {
                "requirement_summary": task,
                "key_points": [],
                "constraints": [],
                "risks": [],
                "suggested_approach": "需要进一步分析"
            }
    
    async def create_plan(self, task: str, analysis: Dict[str, Any] = None) -> Dict[str, Any]:
        """创建项目计划"""
        
        analysis_str = ""
        if analysis:
            analysis_str = f"\n需求分析:\n{json.dumps(analysis, ensure_ascii=False, indent=2)}"
        
        plan_prompt = f"""请为以下任务制定详细的项目计划：

任务：{task}
{analysis_str}

请返回 JSON 格式的项目计划：
{{
    "phases": [
        {{
            "name": "阶段名称",
            "description": "阶段描述",
            "tasks": ["任务1", "任务2"],
            "estimated_duration": "预计时长"
        }}
    ],
    "resources_needed": ["资源1", "资源2"],
    "milestones": ["里程碑1", "里程碑2"],
    "dependencies": [["任务A", "任务B"], ...]
}}"""

        result = await self.agent.invoke(plan_prompt)
        
        if result.get("success"):
            return self._parse_plan(result["content"])
        else:
            return {
                "phases": [{"name": "执行", "tasks": [task], "estimated_duration": "待定"}],
                "resources_needed": [],
                "milestones": [],
                "dependencies": []
            }
    
    async def track_progress(self, task: str, progress: Dict[str, Any]) -> Dict[str, Any]:
        """跟踪项目进度"""
        
        progress_prompt = f"""请分析当前项目进度：

任务：{task}
当前进度：{json.dumps(progress, ensure_ascii=False, indent=2)}

请返回：
- 当前状态评估
- 是否有风险
- 需要采取的行动"""

        result = await self.agent.invoke(progress_prompt)
        
        if result.get("success"):
            return {"success": True, "content": result["content"]}
        else:
            return {"success": False, "content": "进度跟踪失败"}
    
    def _parse_analysis(self, content: str) -> Dict[str, Any]:
        """解析需求分析"""
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass
        return {"requirement_summary": content, "key_points": [], "constraints": [], "risks": [], "suggested_approach": ""}
    
    def _parse_plan(self, content: str) -> Dict[str, Any]:
        """解析项目计划"""
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass
        return {"phases": [{"name": "执行", "tasks": [], "estimated_duration": ""}], "resources_needed": [], "milestones": [], "dependencies": []}


async def create_pm_agent(agent_pool) -> PMAgent:
    """创建 PM Agent"""
    agent = agent_pool.get("pm")
    if not agent:
        raise ValueError("PM agent not found in pool")
    return PMAgent(agent)
