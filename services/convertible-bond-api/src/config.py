"""
配置模块
"""
import os
import yaml
from pathlib import Path
from typing import Any, Dict, Optional


class Config:
    _instance: Optional['Config'] = None
    _config: Dict[str, Any] = {}

    def __new__(cls, config_path: str = None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_config(config_path)
        return cls._instance

    def _load_config(self, config_path: str = None):
        """加载配置文件"""
        if config_path is None:
            config_path = os.environ.get(
                'CONFIG_PATH',
                Path(__file__).parent.parent / 'config.yaml'
            )

        if isinstance(config_path, str):
            config_path = Path(config_path)

        if config_path.exists():
            with open(config_path, 'r', encoding='utf-8') as f:
                self._config = yaml.safe_load(f)
        else:
            raise FileNotFoundError(f"配置文件不存在: {config_path}")

    @classmethod
    def reload(cls, config_path: str = None):
        """重新加载配置"""
        if cls._instance is not None:
            cls._instance._load_config(config_path)

    def get(self, key: str, default: Any = None) -> Any:
        """获取配置值，支持点号分隔的键"""
        keys = key.split('.')
        value = self._config
        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
            else:
                return default
        return value if value is not None else default

    @property
    def data_dir(self) -> Path:
        """数据目录"""
        return Path(self.get('data.raw_dir', 'data/raw'))

    @property
    def dual_low(self) -> Dict:
        """双低策略配置"""
        return self.get('dual_low', {})

    @property
    def allotment(self) -> Dict:
        """配售策略配置"""
        return self.get('allotment', {})

    @property
    def backtest(self) -> Dict:
        """回测配置"""
        return self.get('backtest', {})


def get_config(config_path: str = None) -> Config:
    """获取配置单例"""
    return Config(config_path)
