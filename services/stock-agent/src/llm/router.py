"""LLM 路由器 - 根据任务类型选择模型"""

from typing import Dict, List, Optional
from enum import Enum


class TaskType(Enum):
    CODE_GENERATION = "code_generation"
    CODE_REVIEW = "code_review"
    REQUIREMENT_ANALYSIS = "requirement_analysis"
    SIMPLE_TASKS = "simple_tasks"
    AGENT_COMMUNICATION = "agent_communication"


class Router:
    """LLM 路由器 - 根据任务特征选择最合适的模型"""
    
    def __init__(self, provider):
        self.provider = provider
        self._task_keywords: Dict[str, List[str]] = {
            "code_generation": ["写代码", "实现", "编写", "开发", "编程"],
            "code_review": ["审查", "检查", "review", "评审", "优化"],
            "requirement_analysis": ["分析", "需求", "设计", "规划", "拆解"],
            "simple_tasks": ["简单", "快速", "格式化", "转换"],
        }
    
    def classify_task(self, content: str) -> str:
        """分类任务类型"""
        content_lower = content.lower()
        
        scores: Dict[str, int] = {task_type: 0 for task_type in self._task_keywords}
        
        for task_type, keywords in self._task_keywords.items():
            for keyword in keywords:
                if keyword in content_lower:
                    scores[task_type] += 1
        
        max_score = max(scores.values())
        if max_score == 0:
            return "simple_tasks"
        
        for task_type, score in scores.items():
            if score == max_score:
                return task_type
        
        return "simple_tasks"
    
    def get_model_for_content(self, content: str):
        """根据内容获取最合适的模型"""
        task_type = self.classify_task(content)
        return self.provider.get_for_task(task_type)
