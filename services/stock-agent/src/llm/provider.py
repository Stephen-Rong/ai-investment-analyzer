"""LLM 提供者 - 管理多个国内大模型"""

import os
import yaml
from typing import Dict, Optional, Any
from pathlib import Path

from langchain_core.language_models import BaseChatModel

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


class LLMProvider:
    """LLM 提供者 - 管理多个国内大模型"""
    
    def __init__(self, config_path: str = "config/llm.yaml"):
        self.config_path = Path(config_path)
        self.config: Dict = {}
        self._models: Dict[str, BaseChatModel] = {}
        self._routing: Dict = {}
        self._load_config()
    
    def _load_config(self):
        """加载配置"""
        if not self.config_path.exists():
            return
        
        with open(self.config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f) or {}
        
        self._routing = self.config.get("routing", {})
        self._init_models()
    
    def _init_models(self):
        """初始化模型实例"""
        providers = self.config.get("providers", {})
        
        # Moonshot / Kimi
        if "moonshot" in providers:
            api_key = os.getenv("MOONSHOT_API_KEY") or providers["moonshot"].get("api_key", "").replace("${MOONSHOT_API_KEY}", "")
            if api_key and not api_key.startswith("${"):
                try:
                    from langchain_community.llms import Moonshot
                    self._models["kimi"] = Moonshot(
                        model="kimi-k2.5",
                        moonshot_api_key=api_key
                    )
                except:
                    pass
        
        # GLM
        if "zhipu" in providers:
            api_key = os.getenv("ZHIPUAI_API_KEY") or providers["zhipu"].get("api_key", "").replace("${ZHIPUAI_API_KEY}", "")
            if api_key and not api_key.startswith("${"):
                try:
                    from langchain_community.chat_models import ChatZhipuAI
                    self._models["glm"] = ChatZhipuAI(
                        model="glm-4.7-flash",
                        api_key=api_key
                    )
                    self._models["glm-plus"] = ChatZhipuAI(
                        model="glm-4-plus",
                        api_key=api_key
                    )
                    self._models["glm-fast"] = ChatZhipuAI(
                        model="glm-4-flash",
                        api_key=api_key
                    )
                except:
                    pass
        
        # Qwen
        if "qwen" in providers:
            api_key = os.getenv("DASHSCOPE_API_KEY") or providers["qwen"].get("api_key", "").replace("${DASHSCOPE_API_KEY}", "")
            if api_key and not api_key.startswith("${"):
                try:
                    from langchain_community.chat_models.tongyi import ChatTongyi
                    self._models["qwen"] = ChatTongyi(
                        model="qwen-max",
                        api_key=api_key
                    )
                    self._models["qwen-fast"] = ChatTongyi(
                        model="qwen-turbo",
                        api_key=api_key
                    )
                except:
                    pass
        
        # DeepSeek
        if "deepseek" in providers:
            api_key = os.getenv("DEEPSEEK_API_KEY") or providers["deepseek"].get("api_key", "").replace("${DEEPSEEK_API_KEY}", "")
            base_url = providers["deepseek"].get("base_url", "https://api.deepseek.com")
            if api_key and not api_key.startswith("${"):
                try:
                    # 优先使用 langchain_openai 的 ChatOpenAI（支持工具调用）
                    try:
                        from langchain_openai import ChatOpenAI
                    except ImportError:
                        from langchain_community.chat_models import ChatOpenAI
                    self._models["deepseek"] = ChatOpenAI(
                        model="deepseek-chat",
                        api_key=api_key,
                        base_url=base_url
                    )
                    self._models["deepseek-coder"] = ChatOpenAI(
                        model="deepseek-coder",
                        api_key=api_key,
                        base_url=base_url
                    )
                    print(f"✅ DeepSeek模型初始化成功: deepseek-chat, deepseek-coder (使用 {ChatOpenAI.__module__})")
                except Exception as e:
                    print(f"DeepSeek初始化失败: {e}")
                    import traceback
                    traceback.print_exc()
                    pass
        
        # MiniMax (通过 OpenAI 兼容接口)
        if "minimax" in providers:
            api_key = os.getenv("MINIMAX_API_KEY") or providers["minimax"].get("api_key", "").replace("${MINIMAX_API_KEY}", "")
            group_id = os.getenv("MINIMAX_GROUP_ID") or providers["minimax"].get("group_id", "").replace("${MINIMAX_GROUP_ID}", "")
            if api_key and not api_key.startswith("${"):
                try:
                    from langchain_openai import ChatOpenAI
                    self._models["minimax"] = ChatOpenAI(
                        model="MiniMax-M2.5-highspeed",
                        api_key=api_key,
                        base_url="https://api.minimaxi.com/v1"
                    )
                    self._models["MiniMax-M2.5-highspeed"] = self._models["minimax"]
                    print(f"✅ MiniMax模型初始化成功: MiniMax-M2.5-highspeed")
                except Exception as e:
                    print(f"MiniMax初始化失败: {e}")
                    import traceback
                    traceback.print_exc()
                    pass
    
    def get_model(self, name: str) -> Optional[BaseChatModel]:
        """获取指定模型"""
        return self._models.get(name)
    
    def get_model_by_config(self, provider: str, model: str, temperature: float = None) -> Optional[BaseChatModel]:
        """根据 provider + model 获取模型"""
        # 如果有 temperature，使用带 temperature 的 key
        if temperature is not None:
            key = f"{provider}:{model}:{temperature}"
        else:
            key = f"{provider}:{model}"
        if key in self._models:
            return self._models[key]
        
        # 尝试根据 provider 创建
        api_key = self._get_api_key(provider)
        if not api_key:
            return None
        
        try:
            if provider == "zhipu":
                from langchain_community.chat_models import ChatZhipuAI
                instance = ChatZhipuAI(model=model, api_key=api_key)
                self._models[key] = instance
                return instance
            elif provider == "qwen":
                from langchain_community.chat_models.tongyi import ChatTongyi
                instance = ChatTongyi(model=model, api_key=api_key)
                self._models[key] = instance
                return instance
            elif provider == "moonshot":
                from langchain_community.llms import Moonshot
                instance = Moonshot(model=model, moonshot_api_key=api_key)
                self._models[key] = instance
                return instance
            elif provider == "deepseek":
                try:
                    from langchain_openai import ChatOpenAI
                except ImportError:
                    from langchain_community.chat_models import ChatOpenAI
                base_url = self.config.get("providers", {}).get("deepseek", {}).get("base_url", "https://api.deepseek.com")
                instance = ChatOpenAI(model=model, api_key=api_key, base_url=base_url, temperature=temperature)
                self._models[key] = instance
                return instance
            elif provider == "minimax":
                try:
                    from langchain_openai import ChatOpenAI
                except ImportError:
                    from langchain_community.chat_models import ChatOpenAI
                base_url = "https://api.minimaxi.com/v1"
                # MiniMax requires group_id in headers
                group_id = os.getenv("MINIMAX_GROUP_ID") or self.config.get("providers", {}).get("minimax", {}).get("group_id", "").replace("${MINIMAX_GROUP_ID}", "")
                if group_id:
                    import httpx
                    http_client = httpx.Client(headers={"X-GROUP-ID": group_id})
                    instance = ChatOpenAI(model=model, api_key=api_key, base_url=base_url, temperature=temperature, http_client=http_client)
                else:
                    instance = ChatOpenAI(model=model, api_key=api_key, base_url=base_url, temperature=temperature)
                self._models[key] = instance
                return instance
        except Exception as e:
            print(f"Failed to create model {provider}/{model}: {e}")
            return None
    
    def _get_api_key(self, provider: str) -> Optional[str]:
        """获取 provider 的 API key"""
        providers = self.config.get("providers", {})
        if provider not in providers:
            return None
        
        cfg = providers[provider]
        # 尝试从环境变量获取（支持 ${VAR} 格式）
        api_key = cfg.get("api_key", "")
        if api_key and not api_key.startswith("${"):
            return api_key
        # 提取环境变量名
        if api_key.startswith("${") and api_key.endswith("}"):
            env_var = api_key[2:-1]
            return os.getenv(env_var)
        # 旧字段支持
        api_key_env = cfg.get("api_key_env", "")
        if api_key_env:
            return os.getenv(api_key_env)
        return None
    
    def get_for_task(self, task_type: str) -> BaseChatModel:
        """根据任务类型自动选择模型（支持多级 Fallback）"""
        route = self._routing.get(task_type, {})
        
        fallbacks = route.get("fallbacks", [])
        primary = route.get("primary")
        single_fallback = route.get("fallback")
        
        if primary and primary in self._models:
            return self._models[primary]
        
        for fallback in fallbacks:
            if fallback in self._models:
                return self._models[fallback]
        
        if single_fallback and single_fallback in self._models:
            return self._models[single_fallback]
        
        if self._models:
            return list(self._models.values())[0]
        
        raise ValueError("没有可用的 LLM 模型")
    
    def invoke_with_fallback(
        self,
        model_key: str,
        prompt: str,
        fallbacks: list = None,
        max_retries: int = 2
    ) -> dict:
        """带 Fallback 的调用"""
        from langchain_core.messages import HumanMessage
        
        tried = []
        errors = []
        
        models_to_try = [model_key] + (fallbacks or [])
        
        for model_name in models_to_try:
            if model_name not in self._models:
                continue
            
            model = self._models[model_name]
            tried.append(model_name)
            
            for attempt in range(max_retries):
                try:
                    result = model.invoke([HumanMessage(content=prompt)])
                    return {
                        "success": True,
                        "result": result,
                        "model_used": model_name,
                        "attempts": attempt + 1
                    }
                except Exception as e:
                    errors.append(f"{model_name} (attempt {attempt+1}): {str(e)}")
                    continue
        
        return {
            "success": False,
            "error": "所有模型均失败",
            "tried_models": tried,
            "errors": errors
        }
    
    def list_models(self) -> list:
        """列出所有可用模型"""
        return list(self._models.keys())
    
    def reload(self):
        """重新加载配置"""
        self._load_config()
