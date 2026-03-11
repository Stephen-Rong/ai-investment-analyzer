"""Architect Agent - 系统架构师"""

import json
import re
from typing import Dict, Any, Optional


class ArchitectAgent:
    """
    Architect Agent - 系统架构师
    
    职责：
    1. 设计系统架构
    2. 技术选型
    3. 数据库设计
    4. API 设计
    5. 确保系统可扩展、高性能、安全
    """
    
    def __init__(self, agent_wrapper):
        self.agent = agent_wrapper
    
    async def design_architecture(self, task: str, requirements: Dict[str, Any] = None) -> Dict[str, Any]:
        """设计系统架构"""
        
        req_str = ""
        if requirements:
            req_str = f"\n需求详情:\n{json.dumps(requirements, ensure_ascii=False, indent=2)}"
        
        design_prompt = f"""请为以下任务设计系统架构：

任务描述：{task}
{req_str}

请返回 JSON 格式的架构设计：
{{
    "architecture_overview": "架构概览",
    "tech_stack": {{
        "frontend": "前端技术",
        "backend": "后端技术",
        "database": "数据库",
        "infrastructure": "基础设施"
    }},
    "module_design": [
        {{
            "module_name": "模块名称",
            "responsibility": "职责描述",
            "interfaces": ["接口1", "接口2"]
        }}
    ],
    "data_model": [
        {{
            "entity": "实体名",
            "fields": ["字段1", "字段2"],
            "relationships": ["关系描述"]
        }}
    ],
    "api_design": [
        {{
            "path": "/api/xxx",
            "method": "GET/POST",
            "description": "接口描述"
        }}
    ],
    "security_considerations": ["安全考虑1", "安全考虑2"],
    "scalability_notes": ["可扩展性说明1", "可扩展性说明2"]
}}"""

        result = await self.agent.invoke(design_prompt)
        
        if result.get("success"):
            return self._parse_design(result["content"])
        else:
            return {"architecture_overview": "待设计", "tech_stack": {}, "module_design": [], "data_model": [], "api_design": []}
    
    async def review_architecture(self, architecture: Dict[str, Any], context: Dict[str, Any] = None) -> Dict[str, Any]:
        """审查架构设计"""
        
        context_str = ""
        if context:
            context_str = f"\n上下文: {json.dumps(context, ensure_ascii=False, indent=2)}"
        
        review_prompt = f"""请审查以下架构设计：

架构设计：{json.dumps(architecture, ensure_ascii=False, indent=2)}
{context_str}

请从以下角度审查：
1. 可扩展性
2. 性能
3. 安全性
4. 可维护性
5. 技术选型合理性

请给出具体的改进建议。"""

        result = await self.agent.invoke(review_prompt)
        
        if result.get("success"):
            return {"success": True, "content": result["content"]}
        else:
            return {"success": False, "content": "架构审查失败"}
    
    async def design_database(self, task: str, modules: list) -> Dict[str, Any]:
        """设计数据库"""
        
        modules_str = ", ".join(modules)
        
        db_prompt = f"""请为以下任务设计数据库方案：

任务：{task}
模块：{modules_str}

请返回 JSON 格式的数据库设计：
{{
    "tables": [
        {{
            "name": "表名",
            "fields": [
                {{"name": "字段名", "type": "类型", "constraints": "约束"}}
            ],
            "indexes": ["索引1", "索引2"]
        }}
    ],
    "relationships": [
        {{
            "from": "表A",
            "to": "表B",
            "type": "one-to-one/one-to-many/many-to-many"
        }}
    ]
}}"""

        result = await self.agent.invoke(db_prompt)
        
        if result.get("success"):
            return self._parse_db_design(result["content"])
        else:
            return {"tables": [], "relationships": []}
    
    def _parse_design(self, content: str) -> Dict[str, Any]:
        """解析架构设计"""
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass
        return {"architecture_overview": content, "tech_stack": {}, "module_design": [], "data_model": [], "api_design": []}
    
    def _parse_db_design(self, content: str) -> Dict[str, Any]:
        """解析数据库设计"""
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass
        return {"tables": [], "relationships": []}


async def create_architect_agent(agent_pool) -> ArchitectAgent:
    """创建 Architect Agent"""
    agent = agent_pool.get("architect")
    if not agent:
        raise ValueError("Architect agent not found in pool")
    return ArchitectAgent(agent)
