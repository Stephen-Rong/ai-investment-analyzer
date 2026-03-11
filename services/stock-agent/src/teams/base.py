"""Agent Team 基类 - 配置驱动 + 智能 Handoff"""

import time
import yaml
import logging
from pathlib import Path
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from langgraph.graph import StateGraph, END, START
from langgraph.constants import Send

logger = logging.getLogger(__name__)


class TeamNotifier:
    """Team 通知推送器"""
    
    def __init__(self, team_name: str, notification_config: Dict[str, Any]):
        self.team_name = team_name
        self.config = notification_config or {}
        self.start_time: Optional[float] = None
    
    def start_timer(self):
        self.start_time = time.time()
    
    def get_duration(self) -> float:
        if self.start_time is None:
            return 0
        return time.time() - self.start_time
    
    async def notify(
        self,
        event_type: str,
        source_chat_id: str = "",
        agent_name: str = None,
        message: str = None,
        duration: float = None,
        **kwargs
    ):
        if not self.config.get("enabled", True):
            return
        
        events_config = self.config.get("events", {})
        if not events_config.get(event_type, True):
            return
        
        targets = self._get_targets(source_chat_id)
        if not targets:
            return
        
        formatted_message = self._format_message(
            event_type=event_type,
            agent_name=agent_name,
            message=message,
            duration=duration or self.get_duration(),
            **kwargs
        )
        
        await self._send_to_chats(targets, formatted_message, event_type, **kwargs)
    
    def _get_targets(self, source_chat_id: str) -> List[str]:
        targets = []
        if self.config.get("reply_to_source", True) and source_chat_id:
            targets.append(source_chat_id)
        status_chat_ids = self.config.get("status_chat_ids", [])
        for chat_id in status_chat_ids:
            if chat_id not in targets:
                targets.append(chat_id)
        return targets
    
    def _format_message(
        self,
        event_type: str,
        agent_name: str = None,
        message: str = None,
        duration: float = 0,
        **kwargs
    ) -> str:
        EVENT_EMOJIS = {
            "team_started": "🚀",
            "team_completed": "🎉",
            "agent_started": "🔄",
            "agent_completed": "✅",
            "agent_failed": "❌",
            "agent_handoff": "↗️",
        }
        emoji = EVENT_EMOJIS.get(event_type, "📢")
        
        if event_type == "team_started":
            return f"{emoji} **{self.team_name}** 开始处理\n📝 任务: {message}"
        
        elif event_type == "team_completed":
            lines = [f"{emoji} **{self.team_name}** 完成!"]
            if duration > 0:
                lines.append(f"⏱️ 总耗时: {self._format_duration(duration)}")
            if message:
                lines.append(f"📝 结果: {message}")
            if kwargs.get("agents_count"):
                lines.append(f"📊 共执行 {kwargs['agents_count']} 个 Agent")
            return "\n".join(lines)
        
        elif event_type == "agent_started":
            return f"{emoji} **{agent_name}** 开始执行..."
        
        elif event_type == "agent_completed":
            lines = [f"{emoji} **{agent_name}** 完成"]
            if duration > 0:
                lines.append(f"⏱️ 耗时: {self._format_duration(duration)}")
            return "\n".join(lines)
        
        elif event_type == "agent_failed":
            lines = [f"{emoji} **{agent_name}** 失败"]
            if message:
                lines.append(f"⚠️ 错误: {message}")
            return "\n".join(lines)
        
        elif event_type == "agent_handoff":
            from_agent = kwargs.get("from_agent", "")
            to_agent = kwargs.get("to_agent", "")
            return f"{emoji} **{from_agent}** → **{to_agent}**"
        
        return f"{emoji} {message}"
    
    def _format_duration(self, seconds: float) -> str:
        if seconds < 60:
            return f"{seconds:.0f}秒"
        minutes = seconds / 60
        return f"{minutes:.1f}分钟"
    
    def _format_message_for_monitor(
        self, base_message: str, event_type: str, **kwargs
    ) -> str:
        extra_info = []
        
        if kwargs.get("token_usage"):
            extra_info.append(f"🔤 Token: {kwargs['token_usage']}")
        if kwargs.get("model_used"):
            extra_info.append(f"🤖 模型: {kwargs['model_used']}")
        
        if event_type == "team_completed":
            agent_history = kwargs.get("agent_history", [])
            agent_outputs = kwargs.get("agent_outputs", {})
            if agent_history:
                details = []
                for agent_name in agent_history:
                    output = agent_outputs.get(agent_name, {})
                    status = output.get("status", "unknown")
                    duration = output.get("duration", 0)
                    details.append(f"{agent_name}: {status} ({duration:.1f}s)")
                if details:
                    extra_info.append(f"📊 Agents:\n" + "\n".join(f"  • {d}" for d in details))
        
        if extra_info:
            return f"{base_message}\n" + "\n".join(extra_info)
        return base_message
    
    async def _send_to_chats(
        self, chat_ids: List[str], message: str, event_type: str, **kwargs
    ):
        # 飞书通知已禁用
        pass


class IntelligentHandoff:
    """智能 Handoff - 规则 + LLM 辅助决策"""
    
    def __init__(self, config: Dict[str, Any], llm_provider=None):
        self.config = config
        self.llm_provider = llm_provider
        self.handoff_rules = config.get("handoff_rules", {})
        self.constraints = config.get("constraints", [])
        self.llm_weight = config.get("llm_weight", 0.3)
    
    async def decide_next(
        self,
        current_agent: str,
        task: str,
        output: str,
        available_agents: List[str],
        agent_history: List[str] = None
    ) -> str:
        constraint = self._check_constraints(current_agent, task, output)
        if constraint:
            return constraint
        
        suggestions = self._get_suggestions(current_agent, output, agent_history)
        
        # Filter valid suggestions (exclude END, keep only agents in available_agents)
        valid_suggestions = [s for s in suggestions if s != "END" and s in available_agents]
        
        logger.info(f"[Handoff] current_agent={current_agent}, suggestions={suggestions}, valid={valid_suggestions}")
        
        # Let LLM decide dynamically based on task context
        if self.llm_provider and self.llm_weight > 0:
            decision = await self._llm_decide(
                current_agent, task, output, available_agents, valid_suggestions, agent_history
            )
            if decision:
                # Validate the decision is in valid suggestions or END
                if decision in valid_suggestions or decision == "END":
                    logger.info(f"[Handoff] LLM decision: {decision}")
                    return decision
                elif decision in valid_suggestions:
                    logger.info(f"[Handoff] LLM decision: {decision}")
                    return decision
                # If decision is not in valid_suggestions, ignore it and use valid_suggestions[0]
                logger.warning(f"[Handoff] LLM decision '{decision}' not in valid suggestions {valid_suggestions}, using fallback")
        
        if valid_suggestions:
            return valid_suggestions[0]
        
        return "END"
    
    def _check_constraints(self, current_agent: str, task: str, output: str) -> Optional[str]:
        """检查约束条件（简化版本）"""
        # 这里暂时不实现复杂的约束检查
        # 主要依赖LLM决策和handoff规则
        return None
    
    def _get_suggestions(self, current_agent: str, output: str, agent_history: List[str] = None) -> List[str]:
        # 特殊处理：如果当前是coordinator且不是第一次调度，使用coordinator_mid规则
        if current_agent == "coordinator" and agent_history:
            # agent_history不为空表示不是第一次调度
            rule = self.handoff_rules.get("coordinator_mid", {})
            if rule:
                print(f"[Handoff] 使用coordinator_mid规则 (非首次coordinator调用, agent_history={agent_history})")
                suggest_next = rule.get("suggest_next", [])
                return suggest_next if suggest_next else ["END"]
        
        rule = self.handoff_rules.get(current_agent, {})
        suggest_next = rule.get("suggest_next", [])
        
        if "test_failed" in output.lower() or "fail" in output.lower():
            if "developer" in suggest_next:
                return ["developer"]
        
        if "approved" in output.lower():
            return ["END"]
        
        return suggest_next if suggest_next else ["END"]
    
    async def _llm_decide(
        self,
        current_agent: str,
        task: str,
        output: str,
        available_agents: List[str],
        suggestions: List[str],
        agent_history: List[str] = None
    ) -> Optional[str]:
        if not self.llm_provider:
            return None
        
        # If no suggestions, default to END
        if not suggestions:
            return "END"
        
        # Filter out END from suggestions if there are other options
        valid_suggestions = [s for s in suggestions if s != "END"]
        if not valid_suggestions:
            return "END"
        
        try:
            llm = self.llm_provider.get_for_task("agent_communication")
            
            task_lower = task.lower()
            is_analysis_task = any(keyword in task_lower for keyword in ["分析", "股票", "投资", "报告", "研究", "评估", "推荐", "analyze", "stock", "report"])
            
            # 添加强制调用reporter的逻辑
            if agent_history:
                # 如果risk_assessor已完成且reporter未调用，强制调用reporter
                if "risk_assessor" in agent_history and "reporter" not in agent_history:
                    if "reporter" in available_agents:
                        print(f"[Handoff] 强制调用reporter: risk_assessor已完成，reporter未调用")
                        return "reporter"
                
                # 如果data_collector已调用多次，避免重复调用
                if current_agent == "data_collector" and agent_history.count("data_collector") >= 1:
                    # 寻找下一个分析agent
                    analysis_agents = ["fundamental_analyst", "technical_analyst", "sentiment_analyst", 
                                      "industry_researcher", "macro_analyst", "quant_strategist", "risk_assessor"]
                    for agent in analysis_agents:
                        if agent in available_agents and agent not in agent_history:
                            print(f"[Handoff] 避免重复调用data_collector，选择分析agent: {agent}")
                            return agent
            
            prompt = f"""你是一个智能工作流规划器，负责决定多Agent系统的下一步行动。

当前任务: {task}
刚完成的Agent: {current_agent}
当前Agent的输出摘要: {output[:500]}
已完成的Agent历史: {agent_history if agent_history else "无"}

可用的下一个Agent列表: {available_agents}
工作流规则建议的下一步: {valid_suggestions}

任务类型: {"投资分析任务" if is_analysis_task else "其他任务"}

请根据以下规则决定下一步：
1. 如果是投资分析任务，工作流应该包含：数据收集 -> 各专业分析 -> 风险评估 -> 报告生成
2. reporter(报告生成器)应该在整个分析流程的最后阶段调用
3. 在调用reporter之前，至少需要完成风险评估(risk_assessor)
4. 只有在风险评估完成后，才能调用reporter生成最终报告
5. 如果当前Agent不是risk_assessor或reporter，不要直接返回END
6. 避免重复调用data_collector，数据应一次性收集完成
7. 如果risk_assessor已完成且reporter未调用，优先调用reporter

返回格式：只返回下一个agent的名称（如 "reporter"、"risk_assessor" 等），或者是 "END" 表示工作流结束。"""

            from langchain_core.messages import HumanMessage
            response = await llm.ainvoke([HumanMessage(content=prompt)])
            
            decision = response.content.strip()
            
            # Trust the LLM decision
            if decision in available_agents:
                print(f"[Handoff] LLM decision: {decision}")
                return decision
            elif decision == "END":
                print(f"[Handoff] LLM decision: END")
                return "END"
        except Exception as e:
            print(f"LLM Handoff decision failed: {e}")
        
        # Fallback to first valid suggestion if LLM fails or returns invalid
        if valid_suggestions:
            print(f"[Handoff] Fallback to suggestion: {valid_suggestions[0]}")
            return valid_suggestions[0]
        
        return "END"


class DynamicWorkflowBuilder:
    """动态 Workflow 构建器"""
    
    def __init__(self, team_config: Dict[str, Any], agent_pool, llm_provider, state_class=None, notifier=None):
        self.config = team_config
        self.agent_pool = agent_pool
        self.llm_provider = llm_provider
        self.available_agents = team_config.get("agents", [])
        self.handoff = IntelligentHandoff(team_config, llm_provider)
        self.notifier = notifier
        
        if state_class is None:
            from .state import DevAgentState
            state_class = DevAgentState
        self.state_class = state_class
    
    def build(self) -> StateGraph:
        workflow = StateGraph(self.state_class)
        
        workflow.add_node("planner", self._planner_node)
        workflow.add_node("handoff", self._handoff_node)
        workflow.add_node("execute_agent", self._execute_agent_node)
        workflow.add_node("parallel_dispatch", self._parallel_dispatch_node)
        workflow.add_node("aggregator", self._aggregator_node)
        workflow.add_node("finish", self._finish_node)
        
        workflow.add_edge(START, "planner")
        workflow.add_edge("planner", "handoff")
        
        workflow.add_conditional_edges(
            "handoff",
            self._route_by_mode,
            {
                "execute": "execute_agent",
                "parallel": "parallel_dispatch",
                "end": "finish",
            }
        )
        
        workflow.add_edge("execute_agent", "handoff")
        workflow.add_edge("parallel_dispatch", "aggregator")
        workflow.add_edge("aggregator", "handoff")
        workflow.add_edge("finish", END)
        
        return workflow.compile()
    
    def _route_by_mode(self, state: Dict) -> str:
        execution_mode = state.get("execution_mode", "sequential")
        active_agent = state.get("active_agent", "")
        
        if execution_mode == "parallel":
            return "parallel"
        
        if active_agent == "END" or active_agent == "":
            return "end"
        
        return "execute"
    
    async def _planner_node(self, state: Dict) -> Dict:
        messages = state.get("messages", [])
        task = ""
        if messages:
            if hasattr(messages[-1], "content"):
                task = messages[-1].content
            else:
                task = messages[-1].get("content", "")
        
        if self.llm_provider:
            try:
                plan = await self._analyze_with_llm(task)
                return {
                    "current_task": task,
                    "execution_mode": plan.get("execution_mode", "sequential"),
                    "active_agent": plan.get("initial_agent", "developer"),
                    "agent_history": [],
                    "task_context": {"analyzed": True, "plan": plan},
                }
            except Exception as e:
                print(f"Planner error: {e}")
        
        return {
            "current_task": task,
            "execution_mode": "sequential",
            "active_agent": "developer",
            "agent_history": [],
            "task_context": {"analyzed": True},
        }
    
    async def _analyze_with_llm(self, task: str) -> Dict:
        if not self.llm_provider:
            return {"execution_mode": "sequential", "initial_agent": "developer"}
        
        llm = self.llm_provider.get_for_task("requirement_analysis")
        
        prompt = f"""分析以下任务，决定执行模式和初始 Agent。

任务：{task}

可用 Agents: {self.available_agents}

返回 JSON 格式：
{{
    "execution_mode": "sequential" | "parallel",
    "initial_agent": "agent_name",
    "reason": "选择理由"
}}"""

        from langchain_core.messages import HumanMessage
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        
        content = response.content.lower()
        
        if "parallel" in content:
            mode = "parallel"
        else:
            mode = "sequential"
        
        initial = "developer"
        for agent in self.available_agents:
            if agent in content:
                initial = agent
                break
        
        return {
            "execution_mode": mode,
            "initial_agent": initial,
            "raw_response": response.content
        }
    
    async def _handoff_node(self, state: Dict) -> Dict:
        execution_mode = state.get("execution_mode", "sequential")
        
        if execution_mode == "parallel":
            return {"active_agent": state.get("active_agent", "")}
        
        current_agent = state.get("active_agent", "")
        agent_outputs = state.get("agent_outputs", {})
        
        if not current_agent or current_agent == "END":
            return {"active_agent": "END"}
        
        if current_agent not in agent_outputs:
            return {
                "active_agent": current_agent,
            }
        
        next_agent = await self.handoff.decide_next(
            current_agent=current_agent,
            task=state.get("current_task", ""),
            output=agent_outputs.get(current_agent, {}).get("output", ""),
            available_agents=self.available_agents,
            agent_history=state.get("agent_history", [])
        )
        
        return {
            "active_agent": next_agent,
        }
    
    async def _execute_agent_node(self, state: Dict) -> Dict:
        active_agent = state.get("active_agent", "")
        if not active_agent or active_agent == "END":
            return state
        
        source_chat_id = state.get("chat_id", "")
        
        if self.notifier:
            await self.notifier.notify(
                event_type="agent_started",
                source_chat_id=source_chat_id,
                agent_name=active_agent
            )
        
        if not self.agent_pool:
            if self.notifier:
                await self.notifier.notify(
                    event_type="agent_failed",
                    source_chat_id=source_chat_id,
                    agent_name=active_agent,
                    message="No agent pool configured"
                )
            return {
                "agent_outputs": {
                    active_agent: {
                        "agent_name": active_agent,
                        "status": "completed",
                        "output": "No agent pool configured",
                    }
                }
            }
        
        agent = self.agent_pool.get(active_agent)
        if not agent:
            if self.notifier:
                await self.notifier.notify(
                    event_type="agent_failed",
                    source_chat_id=source_chat_id,
                    agent_name=active_agent,
                    message=f"Agent {active_agent} not found"
                )
            return {
                "agent_outputs": {
                    active_agent: {
                        "agent_name": active_agent,
                        "status": "failed",
                        "error": f"Agent {active_agent} not found",
                    }
                }
            }
        
        task = state.get("current_task", "")
        
        import time
        start_time = time.time()
        
        try:
            result = await agent.invoke(task)
            duration = time.time() - start_time
            
            output = result.get("content", "") if result.get("success") else result.get("error", "")
            
            if self.notifier:
                if result.get("success"):
                    await self.notifier.notify(
                        event_type="agent_completed",
                        source_chat_id=source_chat_id,
                        agent_name=active_agent,
                        duration=duration
                    )
                else:
                    await self.notifier.notify(
                        event_type="agent_failed",
                        source_chat_id=source_chat_id,
                        agent_name=active_agent,
                        message=result.get("error", "Unknown error")
                    )
            
            agent_history = list(state.get("agent_history", []))
            new_history = agent_history + [active_agent]
            
            return {
                "agent_outputs": {
                    active_agent: {
                        "agent_name": active_agent,
                        "status": "completed" if result.get("success") else "failed",
                        "output": output,
                        "error": result.get("error"),
                        "duration": duration,
                    }
                },
                "agent_history": new_history
            }
        except Exception as e:
            duration = time.time() - start_time
            if self.notifier:
                await self.notifier.notify(
                    event_type="agent_failed",
                    source_chat_id=source_chat_id,
                    agent_name=active_agent,
                    message=str(e)
                )
            
            agent_history = list(state.get("agent_history", []))
            new_history = agent_history + [active_agent]
            
            return {
                "agent_outputs": {
                    active_agent: {
                        "agent_name": active_agent,
                        "status": "failed",
                        "output": "",
                        "error": str(e),
                        "duration": duration,
                    }
                },
                "agent_history": new_history
            }
    
    async def _parallel_dispatch_node(self, state: Dict) -> Dict:
        parallel_tasks = state.get("parallel_tasks", [])
        
        if not parallel_tasks or not self.agent_pool:
            return {"parallel_results": {}}
        
        import asyncio
        
        async def execute_task(task: Dict) -> Dict:
            agent_name = task.get("assigned_agent", self.available_agents[0])
            agent = self.agent_pool.get(agent_name)
            
            if not agent:
                return {"task_id": task.get("task_id"), "status": "failed", "error": f"Agent {agent_name} not found"}
            
            try:
                result = await agent.invoke(task.get("content", ""))
                return {
                    "task_id": task.get("task_id"),
                    "status": "success" if result.get("success") else "failed",
                    "result": result.get("content", ""),
                    "error": result.get("error"),
                }
            except Exception as e:
                return {"task_id": task.get("task_id"), "status": "failed", "error": str(e)}
        
        results = await asyncio.gather(*[execute_task(t) for t in parallel_tasks])
        
        parallel_results = {r.get("task_id", i): r for i, r in enumerate(results)}
        
        return {"parallel_results": parallel_results}
    
    async def _aggregator_node(self, state: Dict) -> Dict:
        parallel_results = state.get("parallel_results", {})
        
        summary_parts = []
        for task_id, result in parallel_results.items():
            status = result.get("status", "unknown")
            summary_parts.append(f"{task_id}: {status}")
        
        summary = "; ".join(summary_parts)
        
        return {
            "final_response": f"并行任务完成: {summary}",
            "execution_mode": "sequential",
            "active_agent": "END",
        }
    
    async def _finish_node(self, state: Dict) -> Dict:
        agent_outputs = state.get("agent_outputs", {})
        agent_history = state.get("agent_history", [])
        parallel_results = state.get("parallel_results", {})
        
        if parallel_results:
            final_response = f"任务完成，并行执行了 {len(parallel_results)} 个子任务"
        elif agent_outputs:
            completed = [k for k, v in agent_outputs.items() if v.get("status") == "completed"]
            final_response = f"任务完成，共执行 {len(completed)} 个 Agent: {', '.join(completed)}"
        else:
            final_response = "任务完成"
        
        return {
            "final_response": final_response,
            "agent_history": agent_history,
            "agent_outputs": agent_outputs
        }


class TeamRegistry:
    """Team 注册表 - 管理所有 Team"""
    
    _teams: Dict[str, "BaseTeam"] = {}
    _configs: Dict[str, Dict] = {}
    
    @classmethod
    def register(cls, team_name: str, team: "BaseTeam", config: Dict = None):
        cls._teams[team_name] = team
        if config:
            cls._configs[team_name] = config
    
    @classmethod
    def get(cls, team_name: str) -> Optional["BaseTeam"]:
        return cls._teams.get(team_name)
    
    @classmethod
    def get_config(cls, team_name: str) -> Optional[Dict]:
        return cls._configs.get(team_name)
    
    @classmethod
    def list_teams(cls) -> List[str]:
        return list(cls._teams.keys())
    
    @classmethod
    def load_teams_config(cls, config_path: str = "config/teams.yaml"):
        path = Path(config_path)
        if not path.exists():
            return {}
        
        with open(path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f) or {}
        
        teams = config.get("teams", {})
        
        # 存储配置
        for team_name, team_config in teams.items():
            cls._configs[team_name] = team_config
        
        return teams


class BaseTeam(ABC):
    """
    Agent Team 基类 - 配置驱动
    
    子类需要设置:
    - state_class: 使用的状态类 (DevAgentState, StockAgentState 等)
    """
    
    state_class = None  # 子类需要覆盖
    
    def __init__(
        self,
        team_name: str,
        team_config: Dict[str, Any],
        agent_pool=None,
        llm_provider=None,
        notification_config: Dict[str, Any] = None
    ):
        self.team_name = team_name
        self.team_config = team_config
        self.agent_pool = agent_pool
        self.llm_provider = llm_provider
        self.graph = None
        self.notifier = TeamNotifier(team_name, notification_config or {})
        self.workflow_builder = DynamicWorkflowBuilder(
            team_config, agent_pool, llm_provider, 
            state_class=self.state_class,
            notifier=self.notifier
        )
    
    def build_workflow(self):
        """构建 LangGraph workflow"""
        if self.graph is None:
            self.graph = self.workflow_builder.build()
        return self.graph
    
    def compile(self):
        return self.build_workflow()
    
    def get_initial_state(self, message: str, **kwargs) -> Dict[str, Any]:
        raise NotImplementedError("Subclasses must implement get_initial_state")
    
    async def arun(self, message: str, **kwargs) -> Dict[str, Any]:
        self.notifier.start_timer()
        source_chat_id = kwargs.get("chat_id", "")
        
        await self.notifier.notify(
            event_type="team_started",
            source_chat_id=source_chat_id,
            message=message
        )
        
        if self.graph is None:
            self.compile()
        
        initial_state = self.get_initial_state(message, **kwargs)
        result = await self.graph.ainvoke(initial_state)
        
        agent_history = result.get("agent_history", [])
        agent_outputs = result.get("agent_outputs", {})
        
        await self.notifier.notify(
            event_type="team_completed",
            source_chat_id=source_chat_id,
            message=result.get("final_response", ""),
            agents_count=len(agent_history),
            agent_history=agent_history,
            agent_outputs=agent_outputs
        )
        
        return result
    
    def run(self, message: str, **kwargs) -> Dict[str, Any]:
        import asyncio
        return asyncio.run(self.arun(message, **kwargs))
