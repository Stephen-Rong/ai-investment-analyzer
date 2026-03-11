"""LangGraph 工作流 - 核心框架"""

import os
import time
import asyncio
import logging
from typing import Dict, Any, Optional, List
from langgraph.graph import StateGraph, END, START

logger = logging.getLogger(__name__)

_agent_progress_store: Dict[str, Dict[str, Any]] = {}

def update_agent_progress(session_id: str, agent_name: str, status: str = "running"):
    """更新 agent 进度（供外部轮询使用）"""
    if session_id not in _agent_progress_store:
        _agent_progress_store[session_id] = {
            "completed_agents": [],
            "current_agent": None,
            "stock_symbol": None
        }
    if status == "completed" and agent_name not in _agent_progress_store[session_id]["completed_agents"]:
        _agent_progress_store[session_id]["completed_agents"].append(agent_name)
    _agent_progress_store[session_id]["current_agent"] = agent_name if status == "running" else None

def get_agent_progress(session_id: str) -> Dict[str, Any]:
    """获取 agent 进度"""
    return _agent_progress_store.get(session_id, {"completed_agents": [], "current_agent": None, "stock_symbol": None})

from .state import DevAgentState, create_initial_state
from src.teams.base import TeamNotifier, TeamRegistry
from src.tools.analysis_result_cache import AnalysisResultCache


class GraphBuilder:
    """Graph 构建器 - 确定性Workflow"""
    
    def __init__(self, agent_pool=None, llm_provider=None, notifier: TeamNotifier = None):
        self.graph = None
        self.agent_pool = agent_pool
        self.llm_provider = llm_provider
        self._parallel_executor = None
        self._tracing_handler = None
        self.notifier = notifier
        self._load_notification_config()
        self._load_workflow_config()
    
    def _load_notification_config(self):
        """从配置加载通知设置"""
        if self.notifier is None:
            team_config = TeamRegistry.get_config("dev-agent-team") or {}
            notification_config = team_config.get("notification", {
                "enabled": False,
                "reply_to_source": False,
                # "status_chat_ids": []  # 可添加飞书群ID
            })
            self.notifier = TeamNotifier("dev-agent-team", notification_config)
    
    def _load_workflow_config(self):
        """从teams.yaml加载workflow配置"""
        self.workflow_config = {}
        self.analysis_modes = {}
        self.error_handling = {}
        self.default_mode = "quick"
        
        team_config = TeamRegistry.get_config("stock-agent-team") or {}
        self.workflow_config = team_config.get("hardcoded_workflow", {})
        self.analysis_modes = team_config.get("analysis_mode_matching", {})
        self.error_handling = team_config.get("error_handling", {})
        self.default_mode = team_config.get("default_mode", "quick")
    
    def _get_tracing_handler(self):
        """获取 Langfuse tracing handler"""
        if self._tracing_handler is None:
            try:
                from src.tracing.langfuse_handler import get_langfuse_handler
                self._tracing_handler = get_langfuse_handler()
            except Exception:
                pass
        return self._tracing_handler
    
    def _get_parallel_executor(self):
        """获取并行执行器"""
        if self._parallel_executor is None and self.agent_pool:
            from .parallel import ParallelExecutor
            self._parallel_executor = ParallelExecutor(self.agent_pool)
        return self._parallel_executor
    
    def build(self):
        """构建确定性Workflow - 从配置读取"""
        workflow = StateGraph(DevAgentState)
        
        workflow.add_node("coordinator", self.coordinator_node)
        workflow.add_node("execute_agent", self.execute_agent_node)
        workflow.add_node("parallel_group", self.parallel_group_node)
        workflow.add_node("aggregator", self.aggregator_node)
        workflow.add_node("finish", self.finish_node)
        
        workflow.add_edge(START, "coordinator")
        
        # coordinator自己决定下一步（在返回的状态中指定next_step）
        workflow.add_conditional_edges(
            "coordinator",
            self.route_by_coordinator,
            {
                "execute": "execute_agent",
                "parallel": "parallel_group",
                "end": "finish",
            }
        )
        
        workflow.add_edge("execute_agent", "coordinator")
        workflow.add_edge("parallel_group", "aggregator")
        workflow.add_edge("aggregator", "coordinator")
        workflow.add_edge("finish", END)
        
        self.graph = workflow.compile()
        return self.graph
    
    def route_by_coordinator(self, state: DevAgentState) -> str:
        """简单路由：根据state中的next_action决定"""
        next_action = state.get("next_action", "execute")
        analysis_mode = state.get("analysis_mode", "quick")
        
        print(f"[route_by_coordinator] next_action={next_action}, mode={analysis_mode}")
        
        if next_action == "parallel":
            return "parallel"
        elif next_action == "end":
            return "end"
        else:
            return "execute"
    
    def _needs_parallel(self, mode: str, history: List[str]) -> bool:
        """根据配置判断是否需要并行"""
        config = self.workflow_config.get(mode, {})
        phases = config.get("phases", [])
        
        completed_agents = set(history)
        
        
        # 找到第一个未完成的phase
        first_incomplete_phase = None
        for i, phase in enumerate(phases):
            phase_name = phase.get("name", "")
            agents = phase.get("agents", [])
            phase_agents = set(agents)
            
            # 跳过coordinator
            if "coordinator" in phase_agents:
                phase_agents = phase_agents - {"coordinator"}
            
            if phase_agents and not phase_agents.issubset(completed_agents):
                first_incomplete_phase = phase
                break
        
        # 如果没有未完成的phase，返回False
        if not first_incomplete_phase:
            return False
        
        # 检查第一个未完成的phase是否需要并行
        agents = first_incomplete_phase.get("agents", [])
        phase_name = first_incomplete_phase.get("name", "")
        
        
        if len(agents) > 1:
            return True
        else:
            return False
    
    def _get_current_phase(self, mode: str, history: List[str]) -> str:
        """获取当前阶段"""
        config = self.workflow_config.get(mode, {})
        phases = config.get("phases", [])
        
        completed_agents = set(history)
        
        for i, phase in enumerate(phases):
            agents = set(phase.get("agents", []))
            if agents and not agents.issubset(completed_agents):
                return phase.get("name", f"phase{i+1}")
        
        return "END"
    
    def _get_parallel_agents(self, mode: str, history: List[str]) -> List[str]:
        """获取需要并行执行的agents"""
        config = self.workflow_config.get(mode, {})
        phases = config.get("phases", [])
        
        completed = set(history)
        
        for phase in phases:
            agents = phase.get("agents", [])
            phase_agents = set(agents)
            
            # 找到第一个有多个agents且未全部完成的phase
            if len(agents) > 1 and not phase_agents.issubset(completed):
                # 返回所有未完成的agents
                return [a for a in agents if a not in completed]
        
        return []
    
    def _get_next_agent(self, history: List[str], mode: str) -> str:
        """获取下一个需要执行的agent"""
        config = self.workflow_config.get(mode, {})
        phases = config.get("phases", [])
        
        completed = set(history)
        
        for phase in phases:
            agents = phase.get("agents", [])
            phase_agents = set(agents)
            
            # 跳过coordinator（已经执行过了）
            if "coordinator" in phase_agents:
                phase_agents = phase_agents - {"coordinator"}
            
            # 找到第一个有未完成agent的phase
            if phase_agents and not phase_agents.issubset(completed):
                for agent in agents:
                    if agent != "coordinator" and agent not in completed:
                        return agent
        
        return ""
    
    async def coordinator_node(self, state: DevAgentState) -> Dict[str, Any]:
        """协调节点 - 自己决定下一步"""
        import logging
        import time
        
        logger = logging.getLogger(__name__)
        start_time = time.time()
        
        messages = state.get("messages", [])
        session_id = state.get("session_id", "unknown")
        task = state.get("current_task", "")
        agent_history = list(state.get("agent_history", []))
        current_analysis_mode = state.get("analysis_mode", "quick")
        stock_symbol = state.get("stock_symbol")
        source_chat_id = state.get("chat_id", "")
        
        # 发送 coordinator 开始通知
        await self.notifier.notify(
            event_type="agent_started",
            source_chat_id=source_chat_id,
            agent_name="coordinator"
        )
        
        print(f"[coordinator_node] agent_history={agent_history}, current_mode={current_analysis_mode}, symbol={stock_symbol}")
        
        # 更新全局进度
        update_agent_progress(session_id, "coordinator", "running")
        
        # 首次运行：添加coordinator到history
        if not agent_history or "coordinator" not in agent_history:
            agent_history.append("coordinator")
        
        duration = time.time() - start_time
        
        # 根据配置判断是否需要并行
        if self._needs_parallel(current_analysis_mode, agent_history):
            # 获取需要并行执行的agents
            parallel_agents = self._get_parallel_agents(current_analysis_mode, agent_history)
            parallel_tasks = [
                {"task_id": agent.replace("_analyst", ""), "content": f"{task}", "assigned_agent": agent}
                for agent in parallel_agents
            ]
            print(f"[coordinator_node] 并行执行: {parallel_agents}, mode={current_analysis_mode}")
            
            # 发送完成通知
            await self.notifier.notify(
                event_type="agent_completed",
                source_chat_id=source_chat_id,
                agent_name="coordinator",
                status="completed",
                duration=duration
            )
            
            return {
                "active_agent": parallel_agents[0] if parallel_agents else "reporter",
                "analysis_mode": current_analysis_mode,
                "next_action": "parallel",
                "parallel_tasks": parallel_tasks,
                "agent_history": agent_history,
                "agent_outputs": {
                    "coordinator": {
                        "agent_name": "coordinator",
                        "status": "completed",
                        "output": "协调完成，决定并行执行",
                        "duration": duration,
                    }
                },
            }
        
        # 获取下一个agent
        next_agent = self._get_next_agent(agent_history, current_analysis_mode)
        
        if next_agent:
            print(f"[coordinator_node] 下一步: {next_agent}, mode={current_analysis_mode}")
            
            # 发送完成通知
            await self.notifier.notify(
                event_type="agent_completed",
                source_chat_id=source_chat_id,
                agent_name="coordinator",
                status="completed",
                duration=duration
            )
            
            return {
                "active_agent": next_agent,
                "analysis_mode": current_analysis_mode,
                "next_action": "execute",
                "agent_history": agent_history,
                "agent_outputs": {
                    "coordinator": {
                        "agent_name": "coordinator",
                        "status": "completed",
                        "output": f"协调完成，决定执行 {next_agent}",
                        "duration": duration,
                    }
                },
            }
        else:
            # 所有agent都执行完了，进入reporter
            print(f"[coordinator_node] 工作流完成，进入reporter")
            
            # 发送完成通知
            await self.notifier.notify(
                event_type="agent_completed",
                source_chat_id=source_chat_id,
                agent_name="coordinator",
                status="completed",
                duration=duration
            )
            
            return {
                "active_agent": "reporter",
                "analysis_mode": current_analysis_mode,
                "next_action": "end",
                "agent_history": agent_history,
                "agent_outputs": {
                    "coordinator": {
                        "agent_name": "coordinator",
                        "status": "completed",
                        "output": "协调完成，工作流结束",
                        "duration": duration,
                    }
                },
            }
    
    def _determine_analysis_mode(self, task: str) -> str:
        """根据任务关键词确定分析模式"""
        task_lower = task.lower()
        for mode, keywords in self.analysis_modes.items():
            for kw in keywords:
                if kw.lower() in task_lower:
                    return mode
        return self.default_mode
    
    def _get_next_from_config(self, history: List[str]) -> tuple:
        """从配置获取下一个agent"""
        mode = self._get_current_mode(history)
        config = self.workflow_config.get(mode, {})
        phases = config.get("phases", [])
        
        completed = set(history)
        
        for phase in phases:
            phase_name = phase.get("name", "")
            agents = phase.get("agents", [])
            next_phase = phase.get("next", "END")
            
            # 检查这个phase的所有agents是否都完成了
            phase_agents = set(agents)
            
            if not phase_agents.issubset(completed):
                # 这个phase还没完成，找一个未完成的agent
                for agent in agents:
                    if agent not in completed:
                        return agent, mode
            else:
                # 这个phase完成了，继续检查下一个phase
                continue
        
        return None, mode
    
    def _get_current_mode(self, history: List[str]) -> str:
        """获取当前分析模式"""
        if not history:
            return self.default_mode
        
        for mode in self.workflow_config.keys():
            config = self.workflow_config.get(mode, {})
            phases = config.get("phases", [])
            all_agents = []
            for phase in phases:
                all_agents.extend(phase.get("agents", []))
            
            if any(a in history for a in all_agents):
                return mode
        
        return self.default_mode
    
    async def _analyze_with_llm(self, task: str, available_agents: List[str] = None) -> Dict[str, Any]:
        """使用 LLM 分析任务，决定执行模式"""
        if available_agents is None:
            available_agents = ["developer", "tester", "reviewer"]
        
        if not self.llm_provider:
            return {"execution_mode": "sequential", "reason": "无 LLM"}
        
        llm = self.llm_provider.get_for_task("requirement_analysis")
        
        prompt = f"""分析以下任务，决定执行模式和初始 Agent：

任务：{task}

可用 Agents: {available_agents}

返回 JSON 格式：
{{
    "execution_mode": "sequential" | "parallel",
    "initial_agent": "agent_name",
    "reason": "选择理由",
    "steps": ["步骤1", "步骤2"]
}}

- parallel: 任务各部分完全独立，可同时执行
- sequential: 有依赖关系，需要按顺序"""

        from langchain_core.messages import HumanMessage
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        
        content = response.content
        
        content_lower = content.lower()
        
        if "parallel" in content_lower:
            mode = "parallel"
        else:
            mode = "sequential"
        
        # 解析 initial_agent
        initial_agent = "developer"
        for agent in available_agents:
            if agent in content_lower:
                initial_agent = agent
                break
        
        return {
            "execution_mode": mode,
            "initial_agent": initial_agent,
            "reason": "LLM 分析结果",
            "raw_response": content
        }
    
    async def handoff_node(self, state: DevAgentState) -> Dict[str, Any]:
        """路由节点 - 使用配置驱动的智能 Handoff"""
        import time
        import logging
        from src.teams.base import IntelligentHandoff, TeamRegistry
        
        logger = logging.getLogger(__name__)
        
        execution_mode = state.get("execution_mode", "sequential")
        task_context = state.get("task_context", {})
        agent_history = list(state.get("agent_history", []))
        current_agent = state.get("active_agent", "")
        session_id = state.get("session_id", "unknown")
        
        logger.info(f"[handoff_node] session_id={session_id}, execution_mode={execution_mode}, current_agent={current_agent}, agent_history={agent_history}")
        
        # 第一次执行时：execution_mode 已由 coordinator_node 设置，无需重复处理
        
        # mixed模式处理：如果还没有执行过agent，先执行data_collector；否则进入并行
        if execution_mode == "mixed":
            if not agent_history:
                # 第一次执行，继续串行流程（执行data_collector）
                logger.info(f"[handoff_node] mixed模式第一次执行，继续串行流程")
                pass
            else:
                # data_collector已执行，进入并行阶段
                logger.info(f"[handoff_node] mixed模式进入并行阶段，agent_history={agent_history}")
                # 确保有parallel_tasks
                parallel_tasks = state.get("parallel_tasks", [])
                if not parallel_tasks:
                    # 从task_context获取pending_agents
                    task_context = state.get("task_context", {})
                    pending_agents = task_context.get("pending_agents", [])
                    if pending_agents:
                        parallel_tasks = [
                            {"task_id": agent.replace("_analyst", ""), "content": agent, "assigned_agent": agent}
                            for agent in pending_agents
                        ]
                return {
                    "execution_mode": execution_mode,
                    "active_agent": state.get("active_agent", "developer"),
                    "agent_history": agent_history,
                    "handoff_log": state.get("handoff_log", []),
                    "parallel_tasks": parallel_tasks,
                }
        elif execution_mode == "parallel":
            logger.info(f"[handoff_node] parallel模式直接进入并行阶段")
            return {
                "execution_mode": execution_mode,
                "active_agent": state.get("active_agent", "developer"),
                "agent_history": agent_history,
                "handoff_log": state.get("handoff_log", []),
                "parallel_tasks": state.get("parallel_tasks", []),
            }
        
        current_agent = state.get("active_agent", "")
        agent_outputs = state.get("agent_outputs", {})
        
        # 获取当前 Agent 的输出
        current_output = ""
        if current_agent and current_agent in agent_outputs:
            current_output = agent_outputs[current_agent].get("output", "")
        
        # 获取 Team 配置（使用 stock-agent-team）
        team_config = TeamRegistry.get_config("stock-agent-team") or {}
        handoff_rules = team_config.get("handoff_rules", {})
        constraints = team_config.get("constraints", [])
        llm_weight = team_config.get("llm_weight", 0.3)
        
        # 获取可用 agents
        available_agents = team_config.get("agents", ["coordinator", "data_collector", "fundamental_analyst", "technical_analyst", "sentiment_analyst", "industry_researcher", "macro_analyst", "quant_strategist", "risk_assessor", "convertible_bond_specialist", "reporter"])
        
        # 创建智能 Handoff
        handoff_config = {
            "handoff_rules": handoff_rules,
            "constraints": constraints,
            "llm_weight": llm_weight,
        }
        intelligent_handoff = IntelligentHandoff(handoff_config, self.llm_provider)
        
        # 决定下一个 Agent
        # 如果是第一次执行且当前agent不为空，则执行当前agent（不切换）
        if not agent_history and current_agent:
            next_agent = current_agent
        else:
            next_agent = await intelligent_handoff.decide_next(
                current_agent=current_agent,
                task=state.get("current_task", ""),
                output=current_output,
                available_agents=available_agents,
                agent_history=agent_history
            )
        
        new_history = agent_history + [current_agent] if current_agent else agent_history
        
        handoff_log = state.get("handoff_log", [])
        handoff_log.append({
            "from_agent": current_agent,
            "to_agent": next_agent,
            "reason": "智能决策",
            "confidence": 0.8,
            "timestamp": time.time(),
        })
        
        # 发送 Handoff 通知
        source_chat_id = state.get("chat_id", "")
        if current_agent and next_agent and next_agent != "END":
            await self.notifier.notify(
                event_type="agent_handoff",
                source_chat_id=source_chat_id,
                from_agent=current_agent,
                to_agent=next_agent
            )
        
        return {
            "active_agent": next_agent,
            "agent_history": new_history,
            "handoff_log": handoff_log,
        }
    
    def route_by_mode(self, state: DevAgentState) -> str:
        """根据执行模式路由"""
        import logging
        logger = logging.getLogger(__name__)
        
        execution_mode = state.get("execution_mode", "sequential")
        active_agent = state.get("active_agent", "")
        agent_history = state.get("agent_history", [])
        session_id = state.get("session_id", "unknown")
        
        logger.info(f"[route_by_mode] session_id={session_id}, execution_mode={execution_mode}, active_agent={active_agent}, agent_history={agent_history}")
        
        if execution_mode == "mixed":
            # mixed模式：第一次执行data_collector，第二次及以后进入parallel
            if not agent_history or (len(agent_history) == 1 and agent_history[0] == "data_collector"):
                logger.info(f"[route_by_mode] mixed模式第一次执行，返回execute")
                return "execute"
            else:
                logger.info(f"[route_by_mode] mixed模式进入并行阶段，返回parallel")
                return "parallel"
        
        if execution_mode == "parallel":
            logger.info(f"[route_by_mode] 返回parallel")
            return "parallel"
        
        # 串行模式
        if active_agent == "END":
            logger.info(f"[route_by_mode] 返回end")
            return "end"
        
        logger.info(f"[route_by_mode] 返回execute")
        return "execute"
    
    async def execute_agent_node(self, state: DevAgentState) -> Dict[str, Any]:
        """执行 Agent 节点"""
        import time
        import logging
        from src.tools.context import analysis_mode
        
        start_time = time.time()
        
        logger = logging.getLogger(__name__)
        
        # 设置当前分析模式到上下文
        current_mode = state.get("analysis_mode", "quick")
        analysis_mode.set(current_mode)
        
        active_agent = state.get("active_agent", "")
        session_id = state.get("session_id", "unknown")
        agent_history = list(state.get("agent_history", []))
        
        logger.info(f"[execute_agent_node] session_id={session_id}, active_agent={active_agent}, agent_history={agent_history}")
        
        if not active_agent or active_agent == "END":
            logger.info(f"[execute_agent_node] 无有效agent或agent为END，返回state")
            return state
        
        session_id = state.get("session_id", "default")
        chat_id = state.get("chat_id", "")
        task = state.get("current_task", "")
        source_chat_id = state.get("chat_id", "")
        
        # 发送开始通知
        await self.notifier.notify(
            event_type="agent_started",
            source_chat_id=source_chat_id,
            agent_name=active_agent
        )
        
        # 真正调用 Agent 执行
        agent_outputs = state.get("agent_outputs", {})
        
        if not self.agent_pool:
            agent_outputs[active_agent] = {
                "agent_name": active_agent,
                "status": "failed",
                "output": "",
                "error": "No agent pool configured",
            }
        else:
            agent = self.agent_pool.get(active_agent)
            if not agent:
                agent_outputs[active_agent] = {
                    "agent_name": active_agent,
                    "status": "failed",
                    "output": "",
                    "error": f"Agent {active_agent} not found",
                }
            else:
                logger.info(f"[Workflow] Executing agent: {active_agent}")
                try:
                    result = await agent.invoke(task)
                    duration = time.time() - start_time
                    
                    if result.get("success"):
                        agent_outputs[active_agent] = {
                            "agent_name": active_agent,
                            "status": "completed",
                            "output": result.get("content", ""),
                            "error": None,
                            "duration": duration,
                        }
                    else:
                        agent_outputs[active_agent] = {
                            "agent_name": active_agent,
                            "status": "failed",
                            "output": "",
                            "error": result.get("error", "Unknown error"),
                            "duration": duration,
                        }
                except Exception as e:
                    agent_outputs[active_agent] = {
                        "agent_name": active_agent,
                        "status": "failed",
                        "output": "",
                        "error": str(e),
                        "duration": time.time() - start_time,
                    }
        
        # Write to analysis_result_cache
        symbol = state.get("stock_symbol", "")
        if symbol and active_agent and active_agent in agent_outputs:
            result_data = agent_outputs[active_agent]
            try:
                cache = AnalysisResultCache.get_instance()
                await cache.set(
                    agent=active_agent,
                    symbol=symbol,
                    result=result_data.get("output", ""),
                    dependencies=[]
                )
                logger.info(f"[Cache] Wrote {active_agent} result for {symbol}")
            except Exception as cache_err:
                logger.error(f"[Cache] Failed to write {active_agent} result for {symbol}: {cache_err}")
        else:
            if not symbol:
                logger.warning(f"[Cache] No stock_symbol in state, skipping cache write for {active_agent}")
        
        messages = state.get("messages", [])
        status = agent_outputs[active_agent].get("status", "unknown")
        messages.append({
            "type": "ai", 
            "content": f"[{active_agent}] {status}"
        })
        
        # 使用 TeamNotifier 发送通知
        source_chat_id = state.get("chat_id", "")
        
        if status == "completed":
            await self.notifier.notify(
                event_type="agent_completed",
                source_chat_id=source_chat_id,
                agent_name=active_agent,
                duration=agent_outputs[active_agent].get("duration", 0)
            )
        else:
            await self.notifier.notify(
                event_type="agent_failed",
                source_chat_id=source_chat_id,
                agent_name=active_agent,
                message=agent_outputs[active_agent].get("error", "Unknown error")
            )
        
        # 更新agent_history
        agent_history = list(state.get("agent_history", []))
        agent_history.append(active_agent)
        
        # 更新全局进度
        if status == "completed":
            update_agent_progress(session_id, active_agent, "completed")
        else:
            update_agent_progress(session_id, active_agent, "failed")
        
        return {
            "agent_outputs": agent_outputs,
            "messages": messages,
            "agent_history": agent_history,
        }
    
    async def parallel_group_node(self, state: DevAgentState) -> Dict[str, Any]:
        """并行执行节点 - 使用 ParallelExecutor"""
        import time
        start_time = time.time()
        
        parallel_tasks = state.get("parallel_tasks", [])
        source_chat_id = state.get("chat_id", "")
        
        # 发送每个并行任务的开始通知
        for task in parallel_tasks:
            agent = task.get("assigned_agent", "unknown")
            await self.notifier.notify(
                event_type="agent_started",
                source_chat_id=source_chat_id,
                agent_name=agent
            )
        
        if not parallel_tasks:
            return {"parallel_results": {}, "agent_outputs": {}}
        
        executor = self._get_parallel_executor()
        if not executor:
            return {"parallel_results": {task.get("task_id", i): {"status": "no_executor"} for i, task in enumerate(parallel_tasks)}, "agent_outputs": {}}
        
        agent_name = state.get("active_agent", "developer")
        
        results = await executor.parallel_dispatch(parallel_tasks, agent_name)
        
        duration = time.time() - start_time
        
        parallel_results = {}
        agent_outputs = {}
        
        for r in results:
            task_id = r.get("task_id", "unknown")
            agent_name = r.get("agent", "unknown")
            status = r.get("status", "unknown")
            result = r.get("result", {})
            agent_output = result.get("agent_output", {}) if isinstance(result, dict) else {}
            output_content = agent_output.get("content", "") if isinstance(agent_output, dict) else ""
            
            parallel_results[task_id] = {
                "status": status,
                "result": result,
            }
            
            # 构建 agent_outputs 格式
            agent_outputs[agent_name] = {
                "agent_name": agent_name,
                "status": "completed" if status == "success" else "failed",
                "output": output_content,
                "error": r.get("error"),
                "duration": duration,  # 使用并行执行的总时间
            }
            
            # 更新并行 agent 进度
            session_id = state.get("session_id", "unknown")
            if status == "success":
                update_agent_progress(session_id, agent_name, "completed")
            else:
                update_agent_progress(session_id, agent_name, "failed")
        
        
        # Fix 1: 写入 cache
        symbol = state.get("stock_symbol", "")
        if symbol and agent_outputs:
            try:
                from src.tools.analysis_result_cache import AnalysisResultCache
                cache = AnalysisResultCache.get_instance()
                for agent_name, result_data in agent_outputs.items():
                    await cache.set(
                        agent=agent_name,
                        symbol=symbol,
                        result=result_data.get("output", ""),
                        dependencies=[]
                    )
            except Exception as cache_err:
        
        # 发送每个并行任务的完成通知
        for r in results:
            agent = r.get("agent", "unknown")
            status = r.get("status", "unknown")
            await self.notifier.notify(
                event_type="agent_completed",
                source_chat_id=source_chat_id,
                agent_name=agent,
                status=status,
                duration=0
            )
        
        return {"parallel_results": parallel_results, "agent_outputs": agent_outputs}
    
    async def aggregator_node(self, state: DevAgentState) -> Dict[str, Any]:
        """聚合节点"""
        parallel_results = state.get("parallel_results", {})
        parallel_tasks = state.get("parallel_tasks", [])
        agent_history = list(state.get("agent_history", []))
        
        # 将所有并行执行的agent添加到history
        for task in parallel_tasks:
            agent = task.get("assigned_agent", "")
            if agent and agent not in agent_history:
                agent_history.append(agent)
        
        print(f"[aggregator_node] 并行任务完成: {[t.get('assigned_agent') for t in parallel_tasks]}, history={agent_history}")
        
        return {
            "final_response": f"聚合了 {len(parallel_results)} 个并行任务结果",
            "agent_history": agent_history,
        }
    
    async def human_approval_node(self, state: DevAgentState) -> Dict[str, Any]:
        """人工确认节点"""
        return {"requires_human_review": False}
    
    async def finish_node(self, state: DevAgentState) -> Dict[str, Any]:
        """完成节点 - 不再自动保存报告（由 reporter agent 负责保存）"""
        # reporter agent 已经在生成报告时调用了 save_analysis_report
        # 这里不再重复保存，避免生成多份报告
        return {"final_response": "任务完成"}
    
    async def ainvoke(self, input_state: Dict[str, Any]) -> Dict[str, Any]:
        """带 Tracing 的异步调用"""
        handler = self._get_tracing_handler()
        
        config = {}
        if handler:
            config = {"callbacks": [handler]}
        
        if self.graph is None:
            self.build()
        
        return await self.graph.ainvoke(input_state, config)
    
    def invoke(self, input_state: Dict[str, Any]) -> Dict[str, Any]:
        """带 Tracing 的同步调用"""
        handler = self._get_tracing_handler()
        
        config = {}
        if handler:
            config = {"callbacks": [handler]}
        
        if self.graph is None:
            self.build()
        
        return self.graph.invoke(input_state, config)
    
    def should_continue(self, state: DevAgentState) -> str:
        """判断是否继续"""
        execution_mode = state.get("execution_mode", "sequential")
        
        # 并行模式：聚合完成后直接结束
        if execution_mode == "parallel":
            return "end"
        
        agent_history = state.get("agent_history", [])
        
        if "END" in agent_history or len(agent_history) >= 5:
            return "end"
        
        return "continue"


def create_workflow(agent_pool=None, llm_provider=None):
    """创建工作流"""
    builder = GraphBuilder(agent_pool, llm_provider)
    return builder.build()
