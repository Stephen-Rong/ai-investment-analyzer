"""上下文变量模块 - 用于在请求中传递分析模式"""
from contextvars import ContextVar
from typing import Dict

analysis_mode: ContextVar[str] = ContextVar('analysis_mode', default='quick')

_ttl_config: Dict[str, int] = {"default": 720}

def load_ttl_config(config: Dict[str, int]):
    """服务启动时调用，加载 TTL 配置"""
    global _ttl_config
    _ttl_config = config

def get_realtime_ttl() -> int:
    """获取当前分析模式对应的 TTL"""
    mode = analysis_mode.get()
    return _ttl_config.get(mode, _ttl_config.get("default", 720))
