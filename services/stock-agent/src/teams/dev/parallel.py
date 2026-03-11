"""并行执行模块 - Map-Reduce 模式"""

from typing import Dict, Any, List, Callable
from langgraph.graph import StateGraph, END, START
from langgraph.constants import Send

from .state import DevAgentState


class ParallelExecutor:
    """
    并行执行器 - 使用 LangGraph Send API 实现 Map-Reduce
    
    支持：
    1. Map 阶段：多个 Agent 并行执行不同任务
    2. Reduce 阶段：聚合所有并行结果
    """
    
    def __init__(self, agent_pool=None):
        self.agent_pool = agent_pool
    
    async def parallel_dispatch(
        self,
        tasks: List[Dict[str, Any]],
        agent_name: str
    ) -> List[Dict[str, Any]]:
        """
        并行分发任务
        
        Args:
            tasks: 任务列表，每个任务包含 task_id, content, context
            agent_name: 执行任务的 Agent 名称
            
        Returns:
            并行执行结果列表
        """
        if not self.agent_pool:
            return [{"error": "No agent pool"}]
        
        import asyncio
        
        # 创建并行任务
        async def execute_task(task: Dict[str, Any]) -> Dict[str, Any]:
            task_id = task.get("task_id", "unknown")
            content = task.get("content", "")
            context = task.get("context", {})
            assigned_agent = task.get("assigned_agent", agent_name)
            
            
            try:
                # 使用 handoff 执行 - 使用 assigned_agent
                from src.teams.dev.handoff import AgentHandoff
                handoff = AgentHandoff(self.agent_pool)
                result = await handoff.execute_agent(assigned_agent, content, context)
                
                # 检查执行结果
                if result.get("success") is False:
                    error_msg = result.get("error", "Unknown error")
                    return {
                        "task_id": task_id,
                        "agent": assigned_agent,
                        "status": "error",
                        "error": error_msg,
                        "result": result
                    }
                
                return {
                    "task_id": task_id,
                    "agent": assigned_agent,
                    "status": "success",
                    "result": result
                }
            except Exception as e:
                return {
                    "task_id": task_id,
                    "agent": assigned_agent,
                    "status": "error",
                    "error": str(e)
                }
        
        # 并行执行所有任务
        results = await asyncio.gather(*[execute_task(t) for t in tasks])
        return results
    
    def create_parallel_graph(
        self,
        agent_name: str,
        task_nodes: List[str]
    ) -> StateGraph:
        """
        创建并行执行的 LangGraph
        
        Args:
            agent_name: Agent 名称
            task_nodes: 并行节点列表
            
        Returns:
            编译后的 StateGraph
        """
        from .state import DevAgentState
        
        def should_parallel(state: DevAgentState) -> List[Send]:
            """使用 Send API 进行并行分发"""
            tasks = state.get("parallel_tasks", [])
            if not tasks:
                return []
            
            # 为每个任务创建 Send 对象
            return [
                Send(
                    f"parallel_task_{task.get('task_id', i)}",
                    {**state, "current_task": task.get("content", "")}
                )
                for i, task in enumerate(tasks)
            ]
        
        workflow = StateGraph(DevAgentState)
        
        # 添加任务节点
        for i, node_name in enumerate(task_nodes):
            workflow.add_node(node_name, self._create_task_node(agent_name))
        
        # 添加聚合节点
        workflow.add_node("aggregator", self.aggregator_node)
        
        # 添加条件边进行并行分发
        workflow.add_conditional_edges(
            START,
            should_parallel,
            task_nodes
        )
        
        # 所有任务完成后进入聚合节点
        for node in task_nodes:
            workflow.add_edge(node, "aggregator")
        
        workflow.add_edge("aggregator", END)
        
        return workflow.compile()
    
    async def _create_task_node(self, agent_name: str):
        """创建任务节点"""
        async def task_node(state: DevAgentState) -> Dict[str, Any]:
            task = state.get("current_task", "")
            
            from src.teams.dev.handoff import AgentHandoff
            handoff = AgentHandoff(self.agent_pool)
            result = await handoff.execute_agent(agent_name, task)
            
            return {
                "agent_outputs": {
                    agent_name: result.get("agent_output", {})
                }
            }
        
        return task_node
    
    async def aggregator_node(self, state: DevAgentState) -> Dict[str, Any]:
        """聚合节点 - 汇聚并行结果"""
        agent_outputs = state.get("agent_outputs", {})
        
        aggregated_results = []
        for agent_name, output in agent_outputs.items():
            aggregated_results.append({
                "agent": agent_name,
                "output": output,
            })
        
        return {
            "aggregated_results": aggregated_results,
            "final_response": self._generate_summary(aggregated_results),
        }
    
    def _generate_summary(self, results: List[Dict]) -> str:
        """生成聚合摘要"""
        if not results:
            return "无并行结果"
        
        success_count = sum(1 for r in results if r.get("output", {}).get("success"))
        
        summary = f"并行任务完成：{len(results)} 个任务，{success_count} 个成功"
        
        # 添加每个结果的简要说明
        for r in results:
            agent = r.get("agent", "unknown")
            output = r.get("output", {})
            if output.get("success"):
                content = output.get("agent_output", {}).get("content", "")
                summary += f"\n- {agent}: {content[:100]}..."
            else:
                error = output.get("error", "unknown error")
                summary += f"\n- {agent}: 失败 - {error}"
        
        return summary


class MapReduceExecutor:
    """
    Map-Reduce 执行器
    
    Map 阶段：并行执行多个子任务
    Reduce 阶段：聚合所有结果
    """
    
    def __init__(self, agent_pool=None):
        self.agent_pool = agent_pool
        self.parallel_executor = ParallelExecutor(agent_pool)
    
    async def execute_map_reduce(
        self,
        task: str,
        sub_tasks: List[Dict[str, Any]],
        map_agent: str,
        reduce_agent: str = None
    ) -> Dict[str, Any]:
        """
        执行 Map-Reduce
        
        Args:
            task: 总体任务
            sub_tasks: 子任务列表
            map_agent: Map 阶段使用的 Agent
            reduce_agent: Reduce 阶段使用的 Agent（可选）
            
        Returns:
            Map-Reduce 执行结果
        """
        # Map 阶段：并行执行子任务
        map_results = await self.parallel_executor.parallel_dispatch(
            sub_tasks,
            map_agent
        )
        
        # 检查是否有失败的任务
        failed_tasks = [r for r in map_results if r.get("status") == "error"]
        if failed_tasks:
            return {
                "success": False,
                "phase": "map",
                "error": f"{len(failed_tasks)} 个任务失败",
                "failed_tasks": failed_tasks,
            }
        
        # Reduce 阶段：聚合结果
        if reduce_agent and self.agent_pool:
            reduce_input = self._prepare_reduce_input(task, map_results)
            
            from src.teams.dev.handoff import AgentHandoff
            handoff = AgentHandoff(self.agent_pool)
            reduce_result = await handoff.execute_agent(
                reduce_agent,
                reduce_input["prompt"],
                reduce_input["context"]
            )
            
            return {
                "success": True,
                "phase": "complete",
                "map_results": map_results,
                "reduce_result": reduce_result,
            }
        
        # 无 Reduce 阶段，直接返回 Map 结果
        return {
            "success": True,
            "phase": "map_complete",
            "map_results": map_results,
        }
    
    def _prepare_reduce_input(
        self,
        task: str,
        map_results: List[Dict]
    ) -> Dict[str, Any]:
        """准备 Reduce 阶段的输入"""
        
        # 汇总所有子任务的结果
        summary_parts = []
        for r in map_results:
            task_id = r.get("task_id", "unknown")
            result = r.get("result", {})
            output = result.get("agent_output", {})
            content = output.get("content", "")
            summary_parts.append(f"任务 {task_id}: {content}")
        
        prompt = f"""请聚合以下任务的结果：

总体任务：{task}

子任务结果：
{chr(10).join(summary_parts)}

请给出一个统一的总结。"""
        
        return {
            "prompt": prompt,
            "context": {
                "task": task,
                "sub_task_results": map_results,
            }
        }


async def create_parallel_executor(agent_pool) -> ParallelExecutor:
    """创建并行执行器"""
    return ParallelExecutor(agent_pool)


async def create_map_reduce_executor(agent_pool) -> MapReduceExecutor:
    """创建 Map-Reduce 执行器"""
    return MapReduceExecutor(agent_pool)
