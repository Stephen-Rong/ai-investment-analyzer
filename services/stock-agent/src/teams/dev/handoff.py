"""Handoff 机制 - Agent 之间的路由"""

from typing import Dict, Any, Optional, List
from enum import Enum


class Command(str, Enum):
    """Handoff 命令"""
    CONTINUE = "continue"
    END = "end"
    WAIT = "wait"


class HandoffRouter:
    """
    Handoff 路由器 - 负责 Agent 之间的路由
    
    职责：
    1. 根据 Agent 的决策确定下一个 Agent
    2. 维护 Agent 路由规则
    3. 提供默认路由逻辑
    """
    
    def __init__(self, agent_pool=None, config_path: str = "config/routing_rules.yaml"):
        self.agent_pool = agent_pool
        self.routing_rules: Dict[str, Any] = {}
        self._load_from_yaml(config_path)
    
    def _load_from_yaml(self, config_path: str):
        """从 YAML 文件加载路由规则"""
        import yaml
        from pathlib import Path
        
        path = Path(config_path)
        if path.exists():
            with open(path, 'r', encoding='utf-8') as f:
                self.routing_rules = yaml.safe_load(f) or {}
    
    def load_routing_rules(self, rules: Dict[str, Any]):
        """加载路由规则"""
        self.routing_rules = rules
    
    async def route(
        self, 
        current_agent: str, 
        decision: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        根据 Agent 的决策进行路由
        
        Args:
            current_agent: 当前执行的 Agent
            decision: Agent 的 handoff 决策
            
        Returns:
            路由结果，包含 next_agent, command, reason
        """
        next_agent = decision.get("next_agent", "END")
        reason = decision.get("reason", "")
        confidence = decision.get("confidence", 0.5)
        
        # 如果是 END 命令
        if next_agent.upper() == "END":
            return {
                "next_agent": None,
                "command": Command.END,
                "reason": reason or "任务完成",
                "confidence": confidence,
            }
        
        # 验证下一个 Agent 是否存在
        if self.agent_pool and not self.agent_pool.get(next_agent):
            return {
                "next_agent": None,
                "command": Command.END,
                "reason": f"Agent {next_agent} 不存在",
                "confidence": 0.0,
            }
        
        return {
            "next_agent": next_agent,
            "command": Command.CONTINUE,
            "reason": reason,
            "confidence": confidence,
        }
    
    def get_default_route(self, agent_history: List[str]) -> Dict[str, Any]:
        """
        获取默认路由（当 Agent 没有返回决策时）
        
        默认流程: planner -> coder -> tester -> reviewer -> END
        """
        if not agent_history:
            return {
                "next_agent": "coder",
                "command": Command.CONTINUE,
                "reason": "默认流程",
                "confidence": 1.0,
            }
        
        last_agent = agent_history[-1]
        
        # 定义默认流程
        flow = {
            "planner": "coder",
            "coder": "tester",
            "tester": "reviewer",
            "reviewer": None,
            "developer": "tester",  # developer 是 coder 的别名
        }
        
        next_agent = flow.get(last_agent)
        
        if next_agent is None:
            return {
                "next_agent": None,
                "command": Command.END,
                "reason": "默认流程结束",
                "confidence": 1.0,
            }
        
        return {
            "next_agent": next_agent,
            "command": Command.CONTINUE,
            "reason": "默认流程推进",
            "confidence": 1.0,
        }


class AgentHandoff:
    """
    Agent Handoff 包装器 - 为每个 Agent 提供 handoff 能力
    """
    
    AGENT_METHODS = {
        "planner": "plan",
        "pm": "analyze_requirement",
        "architect": "design_architecture",
        "coder": "code",
        "developer": "code",  # alias
        "tester": "test",
        "reviewer": "review",
    }
    
    def __init__(self, agent_pool, router: HandoffRouter = None):
        self.agent_pool = agent_pool
        self.router = router or HandoffRouter(agent_pool)
    
    async def execute_agent(
        self, 
        agent_name: str, 
        task: str,
        context: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """执行 Agent 并处理 handoff"""
        
        agent = self.agent_pool.get(agent_name)
        if not agent:
            return {
                "success": False,
                "error": f"Agent {agent_name} not found",
            }
        
        method_name = self.AGENT_METHODS.get(agent_name, "invoke")
        
        # 获取 Agent 实例
        agent_instance = self._get_agent_instance(agent_name, agent)
        
        if not agent_instance:
            return {
                "success": False,
                "error": f"Cannot get agent instance for {agent_name}",
            }
        
        # 调用 Agent 方法
        method = getattr(agent_instance, method_name, None)
        if not method:
            method = agent_instance.invoke
        
        try:
            if context:
                result = await method(task, context)
            else:
                result = await method(task)
        except Exception as e:
            error_msg = str(e)
            return {
                "success": False,
                "error": error_msg,
            }
        
        # 检查 Agent 返回的 success 状态
        if isinstance(result, dict):
            if result.get("success") is False:
                error_msg = result.get("error", result.get("content", "Unknown error"))
                return {
                    "success": False,
                    "error": error_msg,
                    "content": result.get("content", ""),
                }
        
        # 检查 Agent 返回的结果中的 success 字段
        agent_success = True
        if isinstance(result, dict):
            if result.get("success") is False:
                agent_success = False
        
        # 获取 handoff 决策
        handoff_decision = await self._get_handoff_decision(
            agent_instance, 
            task, 
            result
        )
        
        # 路由决策
        routing = await self.router.route(agent_name, handoff_decision)
        
        return {
            "success": agent_success,
            "agent_output": result,
            "handoff_decision": handoff_decision,
            "routing": routing,
        }
    
    def _get_agent_instance(self, agent_name: str, agent_wrapper):
        """获取 Agent 实例"""
        
        # 动态创建的 Agent，直接返回 agent_wrapper
        return agent_wrapper
    
    async def _get_handoff_decision(
        self, 
        agent_instance, 
        task: str, 
        output: Dict[str, Any]
    ) -> Dict[str, Any]:
        """获取 Agent 的 handoff 决策"""
        
        # 尝试调用 decide_handoff 方法
        decide_method = getattr(agent_instance, "decide_handoff", None)
        
        if decide_method:
            try:
                return await decide_method(
                    task, 
                    output.get("content", str(output))
                )
            except Exception as e:
                print(f"Handoff decision error: {e}")
        
        # 默认决策
        return {
            "next_agent": "END",
            "reason": "默认结束",
            "confidence": 0.5,
        }


async def create_handoff_handler(agent_pool) -> AgentHandoff:
    """创建 Handoff 处理器"""
    router = HandoffRouter(agent_pool)
    return AgentHandoff(agent_pool, router)
