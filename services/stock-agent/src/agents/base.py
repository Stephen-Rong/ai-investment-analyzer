"""Agent 模块 - 复用 LangGraph 预构建 Agent"""

import yaml
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool


class AgentConfig(BaseModel):
    """Agent 配置"""
    name: str
    role: str
    goal: str
    backstory: str
    tools: List[str] = []
    llm: Dict[str, Any] = {}  # {"provider": "zhipu", "model": "glm-4.7-flash"}
    llm_fallback: Optional[str] = None  # 备用模型，如 "glm-fast"
    llm_config: Dict[str, Any] = {}  # 兼容旧配置
    max_idle_time: int = 3600
    is_core: bool = False
    constraints: List[str] = []  # 约束条件
    analysis_ttl: Dict[str, Any] = {}  # 分析结果TTL
    performance: Dict[str, Any] = {}  # 性能配置
    dependencies: Dict[str, int] = {}  # 数据依赖缓存时间(分钟)
    error_handling: Dict[str, Any] = {}  # 错误处理配置
    output_format: Optional[str] = None  # 输出格式模板


class AgentWrapper:
    """
    Agent 包装器 - 基于 LangGraph create_react_agent
    
    复用 LangGraph 预构建组件：
    - create_react_agent: ReAct 风格的 agent
    - ToolNode: 工具执行节点
    """
    
    def __init__(
        self,
        config: AgentConfig,
        llm: BaseChatModel,
        tools: List[BaseTool],
        llm_provider = None
    ):
        self.config = config
        self.llm = llm
        self.tools = tools
        self.llm_provider = llm_provider  # 用于 fallback
        self._agent = None
        self.state = "idle"
        self.memory: List[Dict] = []
    
    def _create_agent(self):
        """使用 LangGraph create_react_agent 创建 agent"""
        try:
            from langgraph.prebuilt import create_react_agent
            
            # 构建 tools 说明
            tools_description = "\n".join([f"  - {tool.name}: {tool.description}" for tool in self.tools])
            
            # 构建 constraints 说明
            constraints_text = ""
            if self.config.constraints:
                constraints_text = "\n约束条件（必须遵守）:\n" + "\n".join([f"  - {c}" for c in self.config.constraints])
            
            system_prompt = f"""你是一位{self.config.role}。

目标: {self.config.goal}

背景: {self.config.backstory}

可用工具（必须使用）:
{tools_description}
{constraints_text}

重要提示：
1. 你必须使用上述工具来完成分析任务
2. 不要只做摘要，必须调用工具获取详细数据
3. 按工作流程顺序执行，不要跳过任何步骤
4. 如果工具调用失败，必须重试或报告错误

请根据这些角色设定来处理任务。"""
            
            # 调试：打印工具信息
            for i, tool in enumerate(self.tools):
                print(f"  Tool {i}: {tool.name}")
            
            self._agent = create_react_agent(
                self.llm,
                self.tools,
                prompt=system_prompt
            )
        except ImportError:
            raise ImportError("请安装 langgraph: pip install langgraph")
        except Exception as e:
            print(f"[ERROR _create_agent] {self.config.name} failed to create agent: {e}")
            raise
    
    async def invoke(self, message: str) -> Dict[str, Any]:
        """调用 Agent（支持 Fallback）"""
        
        if self._agent is None:
            self._create_agent()
        
        self.state = "working"
        
        try:
            from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
            
            result = await self._agent.ainvoke(
                {"messages": [HumanMessage(content=message)]},
                config={"recursion_limit": 100}
            )
            
            # 调试：打印所有消息
            messages = result.get("messages", [])
            for i, msg in enumerate(messages):
                msg_type = type(msg).__name__
                content_preview = msg.content[:100] if hasattr(msg, 'content') and msg.content else "(no content)"
                print(f"  Message {i} ({msg_type}): {content_preview}...")
            
            last_message = messages[-1] if messages else None
            
            # 构建完整的内容（包括所有AI消息）
            full_content = ""
            for msg in messages:
                if hasattr(msg, 'content') and msg.content:
                    if hasattr(msg, 'type') and msg.type == 'ai':
                        full_content += msg.content + "\n\n"
            
            # 如果没有累积到内容，使用最后一条消息
            if not full_content and last_message:
                full_content = last_message.content if hasattr(last_message, 'content') else ""
            
            return {
                "success": True,
                "content": full_content.strip(),
                "raw_result": result
            }
        except Exception as e:
            # Fallback: 尝试备用模型
            if self.config.llm_fallback and self.llm_provider:
                fallback_result = await self._try_fallback(message, str(e))
                if fallback_result:
                    return fallback_result
            
            return {
                "success": False,
                "content": f"执行失败: {str(e)}",
                "error": str(e)
            }
        finally:
            self.state = "idle"
    
    async def _try_fallback(self, message: str, original_error: str) -> Optional[Dict[str, Any]]:
        """尝试备用模型"""
        if not hasattr(self, '_llm_provider') or not self.config.llm_fallback:
            return None
        
        try:
            fallback_model = self.llm_provider.get_model(self.config.llm_fallback)
            if not fallback_model:
                return None
            
            from langchain_core.messages import HumanMessage
            from langgraph.prebuilt import create_react_agent
            
            # 创建新的 agent 用备用模型
            system_prompt = f"""你是一位{self.config.role}。
目标: {self.config.goal}
背景: {self.config.backstory}"""
            
            fallback_agent = create_react_agent(
                fallback_model,
                self.tools,
                prompt=system_prompt
            )
            
            result = await fallback_agent.ainvoke(
                {"messages": [HumanMessage(content=message)]},
                config={"recursion_limit": 100}
            )
            
            last_message = result["messages"][-1] if result.get("messages") else None
            
            return {
                "success": True,
                "content": last_message.content if last_message else "",
                "raw_result": result,
                "fallback_used": True,
                "original_error": original_error
            }
        except Exception as fallback_error:
            return {
                "success": False,
                "content": f"主模型失败: {original_error} | Fallback 也失败: {str(fallback_error)}",
                "error": str(fallback_error)
            }


class AgentPool:
    """Agent 池 - 管理多个 Agent"""
    
    def __init__(self, llm_provider, tool_registry):
        self.llm_provider = llm_provider
        self.tool_registry = tool_registry
        self.agents: Dict[str, AgentWrapper] = {}
        self._core_agents: List[str] = []
    
    async def initialize_core_agents(self):
        """初始化核心 Agent - 从 config/agents/core 加载所有 yaml"""
        from pathlib import Path
        
        config_path = Path("config/agents/core")
        
        if not config_path.exists():
            return
        
        for yaml_file in config_path.glob("*.yaml"):
            name = yaml_file.stem
            try:
                with open(yaml_file, 'r', encoding='utf-8') as f:
                    config_dict = yaml.safe_load(f)
                
                if config_dict:
                    config = AgentConfig(**config_dict)
                    await self.create_agent(config, is_core=True)
            except Exception as e:
                print(f"Failed to load agent {name}: {e}")
    
    async def initialize_from_team_config(self, agent_names: List[str]):
        """从 Team 配置初始化指定的 agents"""
        from pathlib import Path
        
        config_path = Path("config/agents/core")
        
        for name in agent_names:
            if name in self.agents:
                continue
            
            yaml_path = config_path / f"{name}.yaml"
            if yaml_path.exists():
                try:
                    with open(yaml_path, 'r', encoding='utf-8') as f:
                        config_dict = yaml.safe_load(f)
                    
                    if config_dict:
                        config = AgentConfig(**config_dict)
                        await self.create_agent(config, is_core=False)
                except Exception as e:
                    print(f"Failed to load agent {name}: {e}")
    
    async def create_agent(self, config: AgentConfig, is_core: bool = False) -> AgentWrapper:
        """创建 Agent"""
        llm = self._get_llm_for_agent(config)
        tools = self.tool_registry.get_tools(config.tools)
        
        agent = AgentWrapper(config, llm, tools, llm_provider=self.llm_provider)
        self.agents[config.name] = agent
        
        if is_core:
            self._core_agents.append(config.name)
        
        return agent
    
    def _get_llm_for_agent(self, config: AgentConfig) -> BaseChatModel:
        """根据 Agent 配置获取 LLM - 支持 provider:model 格式"""
        # 优先使用新的 llm 配置 {"provider": "zhipu", "model": "glm-4.7-flash"}
        if config.llm:
            provider = config.llm.get("provider")
            model = config.llm.get("model")
            fallback = config.llm.get("fallback")
            temperature = config.llm.get("temperature")
            
            # 设置 fallback
            if fallback and not config.llm_fallback:
                config.llm_fallback = fallback
            
            if provider and model:
                result = self.llm_provider.get_model_by_config(provider, model, temperature)
                if result:
                    return result
        
        # 兼容旧的 llm_config
        model_name = config.llm_config.get("model", "glm-fast")
        return self.llm_provider.get_model(model_name) or self.llm_provider.get_for_task("simple_tasks")
    
    def get(self, name: str) -> Optional[AgentWrapper]:
        """获取 Agent"""
        return self.agents.get(name)
    
    def remove(self, name: str) -> bool:
        """移除 Agent"""
        if name in self._core_agents:
            return False
        if name in self.agents:
            del self.agents[name]
            return True
        return False
    
    def list_all(self) -> List[Dict[str, Any]]:
        """列出所有 Agent"""
        return [
            {
                "name": a.config.name,
                "role": a.config.role,
                "state": a.state,
                "is_core": a.config.is_core
            }
            for a in self.agents.values()
        ]
    
    def count(self) -> int:
        return len(self.agents)
    
    def core_count(self) -> int:
        return len(self._core_agents)


class AgentFactory:
    """Agent 工厂 - 根据提示动态创建 Agent"""
    
    def __init__(self, llm_provider, tool_registry):
        self.llm_provider = llm_provider
        self.tool_registry = tool_registry
    
    async def create_from_prompt(self, prompt: str) -> Dict[str, Any]:
        """根据提示创建 Agent 配置"""
        from langchain_core.messages import HumanMessage
        
        system_prompt = """你是一个 Agent 配置生成器。
根据用户的需求描述，生成一个合适的 Agent 配置。
返回 JSON 格式，包含：name, role, goal, backstory, tools (数组)"""
        
        llm = self.llm_provider.get_for_task("simple_tasks")
        
        response = await llm.ainvoke([
            HumanMessage(content=f"{system_prompt}\n\n用户需求: {prompt}")
        ])
        
        import json
        try:
            config_dict = json.loads(response.content)
        except:
            config_dict = {
                "name": "assistant",
                "role": "助手",
                "goal": "帮助用户完成任务",
                "backstory": "你是一个有用的助手",
                "tools": []
            }
        
        config = AgentConfig(**config_dict)
        
        return {
            "config": config,
            "preview": f"将创建 {config.role} Agent: {config.goal}"
        }
    
    async def create_from_yaml(self, yaml_path: str) -> AgentWrapper:
        """从 YAML 文件创建 Agent"""
        import yaml
        from pathlib import Path
        
        path = Path(yaml_path)
        if not path.exists():
            raise FileNotFoundError(f"YAML 文件不存在: {yaml_path}")
        
        with open(path, 'r', encoding='utf-8') as f:
            config_dict = yaml.safe_load(f)
        
        config = AgentConfig(**config_dict)
        
        llm = self._get_llm_for_agent(config)
        tools = self.tool_registry.get_tools(config.tools)
        
        return AgentWrapper(config, llm, tools)
    
    def _get_llm_for_agent(self, config: AgentConfig) -> BaseChatModel:
        """根据 Agent 配置获取 LLM"""
        model_name = config.llm_config.get("model", "glm-fast")
        return self.llm_provider.get_model(model_name) or self.llm_provider.get_for_task("simple_tasks")
