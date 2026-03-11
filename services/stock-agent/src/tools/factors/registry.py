"""
因子注册表 - 动态加载和管理因子

功能：
- 因子注册和发现
- 因子配置管理
- 因子权重预设
"""

import json
import logging
from typing import Dict, List, Any, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


FACTOR_CATEGORIES = {
    'value': {
        'name': '价值因子',
        'factors': {
            'pe': {'name': '市盈率', 'direction': 'lower', 'enabled': True},
            'pb': {'name': '市净率', 'direction': 'lower', 'enabled': True},
            'ps': {'name': '市销率', 'direction': 'lower', 'enabled': False},
            'dividend_yield': {'name': '股息率', 'direction': 'higher', 'enabled': True}
        }
    },
    'momentum': {
        'name': '动量因子',
        'factors': {
            'return_1m': {'name': '20日收益率', 'direction': 'higher', 'enabled': True},
            'return_3m': {'name': '60日收益率', 'direction': 'higher', 'enabled': True},
            'return_6m': {'name': '120日收益率', 'direction': 'higher', 'enabled': True},
            'return_12m': {'name': '252日收益率', 'direction': 'higher', 'enabled': False},
            'rsi_14': {'name': 'RSI指标', 'direction': 'neutral', 'enabled': True},
            'macd': {'name': 'MACD', 'direction': 'higher', 'enabled': True},
            'macd_hist': {'name': 'MACD柱状图', 'direction': 'higher', 'enabled': False}
        }
    },
    'quality': {
        'name': '质量因子',
        'factors': {
            'roe': {'name': '净资产收益率', 'direction': 'higher', 'enabled': True},
            'roa': {'name': '总资产收益率', 'direction': 'higher', 'enabled': True},
            'gross_margin': {'name': '毛利率', 'direction': 'higher', 'enabled': True},
            'net_margin': {'name': '净利率', 'direction': 'higher', 'enabled': False},
            'debt_ratio': {'name': '资产负债率', 'direction': 'lower', 'enabled': True},
            'operating_cf_ratio': {'name': '经营现金流/总资产', 'direction': 'higher', 'enabled': True}
        }
    },
    'growth': {
        'name': '成长因子',
        'factors': {
            'revenue_growth': {'name': '营收增长率', 'direction': 'higher', 'enabled': True},
            'profit_growth': {'name': '净利润增长率', 'direction': 'higher', 'enabled': True},
            'eps_growth': {'name': 'EPS增长率', 'direction': 'higher', 'enabled': False},
            'asset_growth': {'name': '资产增长率', 'direction': 'higher', 'enabled': False}
        }
    },
    'sentiment': {
        'name': '情绪因子',
        'factors': {
            'turnover_rate': {'name': '换手率', 'direction': 'neutral', 'enabled': True},
            'volume_ratio': {'name': '量比', 'direction': 'neutral', 'enabled': True},
            'northbound_change': {'name': '北向资金变化', 'direction': 'higher', 'enabled': True},
            'sentiment_score': {'name': '情绪评分', 'direction': 'higher', 'enabled': True}
        }
    }
}


STRATEGY_PRESETS = {
    'momentum': {
        'name': '动量策略',
        'description': '基于价格动量因子，强者恒强，追涨杀跌',
        'weights': {
            'value': 0.0,
            'momentum': 1.0,
            'quality': 0.0,
            'growth': 0.0,
            'sentiment': 0.0
        },
        'risk_level': '高',
        'suitable_market': '趋势明显的牛市或熊市'
    },
    'value': {
        'name': '价值策略',
        'description': '基于估值因子寻找低估股票，买入被市场低估的优质资产',
        'weights': {
            'value': 1.0,
            'momentum': 0.0,
            'quality': 0.0,
            'growth': 0.0,
            'sentiment': 0.0
        },
        'risk_level': '中低',
        'suitable_market': '熊市或震荡市'
    },
    'quality': {
        'name': '质量策略',
        'description': '基于公司质量因子选股，投资财务稳健、盈利能力强的优质公司',
        'weights': {
            'value': 0.0,
            'momentum': 0.0,
            'quality': 1.0,
            'growth': 0.0,
            'sentiment': 0.0
        },
        'risk_level': '中',
        'suitable_market': '长期投资，经济下行期'
    },
    'growth': {
        'name': '成长策略',
        'description': '基于成长因子选股，投资高增长公司',
        'weights': {
            'value': 0.0,
            'momentum': 0.0,
            'quality': 0.0,
            'growth': 1.0,
            'sentiment': 0.0
        },
        'risk_level': '高',
        'suitable_market': '经济扩张期，新兴行业'
    },
    'multi_factor': {
        'name': '多因子策略',
        'description': '综合多个因子进行选股，分散风险，捕捉多重收益来源',
        'weights': {
            'value': 0.25,
            'momentum': 0.15,
            'quality': 0.25,
            'growth': 0.15,
            'sentiment': 0.15
        },
        'risk_level': '中',
        'suitable_market': '各种市场环境',
        'customizable': True
    }
}


class FactorRegistry:
    """因子注册表类"""
    
    def __init__(self):
        self.categories = FACTOR_CATEGORIES
        self.strategies = STRATEGY_PRESETS
    
    def get_categories(self) -> Dict[str, Any]:
        """获取所有因子分类"""
        return self.categories
    
    def get_category_factors(self, category: str) -> Dict[str, Dict]:
        """获取指定分类的因子"""
        return self.categories.get(category, {}).get('factors', {})
    
    def get_enabled_factors(self, category: str) -> List[str]:
        """获取指定分类中启用的因子"""
        factors = self.get_category_factors(category)
        return [k for k, v in factors.items() if v.get('enabled', False)]
    
    def get_all_enabled_factors(self) -> Dict[str, List[str]]:
        """获取所有启用的因子"""
        return {cat: self.get_enabled_factors(cat) for cat in self.categories}
    
    def get_strategy_preset(self, strategy_type: str) -> Optional[Dict]:
        """获取策略预设"""
        return self.strategies.get(strategy_type)
    
    def get_strategy_weights(self, strategy_type: str) -> Dict[str, float]:
        """获取策略权重"""
        preset = self.get_strategy_preset(strategy_type)
        if preset:
            return preset.get('weights', {})
        return {}
    
    def validate_weights(self, weights: Dict[str, float]) -> bool:
        """验证权重配置"""
        if not weights:
            return False
        
        required_cats = set(self.categories.keys())
        provided_cats = set(weights.keys())
        
        if provided_cats != required_cats:
            logger.warning(f"权重配置缺少分类: {required_cats - provided_cats}")
            return False
        
        total = sum(weights.values())
        if abs(total - 1.0) > 0.01:
            logger.warning(f"权重总和不为1: {total}")
            return False
        
        return True
    
    def get_factor_direction(self, category: str, factor: str) -> str:
        """获取因子方向（higher/lower/neutral）"""
        factors = self.get_category_factors(category)
        return factors.get(factor, {}).get('direction', 'neutral')
    
    def rank_factors(self, factors: Dict[str, float], category: str, top_n: int = 10) -> List[tuple]:
        """
        对因子进行排名
        
        Args:
            factors: 因子值字典
            category: 因子分类
            top_n: 返回前N个
        
        Returns:
            排名后的因子列表 [(factor, value, direction), ...]
        """
        ranked = []
        
        for factor, value in factors.items():
            direction = self.get_factor_direction(category, factor)
            ranked.append((factor, value, direction))
        
        ranked.sort(key=lambda x: x[1], reverse=True)
        
        return ranked[:top_n]
    
    def get_strategy_info(self) -> List[Dict]:
        """获取所有策略信息"""
        return [
            {
                'type': k,
                'name': v['name'],
                'description': v['description'],
                'weights': v['weights'],
                'risk_level': v.get('risk_level', '未知'),
                'suitable_market': v.get('suitable_market', '未知'),
                'customizable': v.get('customizable', False)
            }
            for k, v in self.strategies.items()
        ]


registry = FactorRegistry()


def get_registry() -> FactorRegistry:
    """获取因子注册表实例"""
    return registry


def get_factor_config() -> Dict[str, Any]:
    """获取因子配置（兼容旧接口）"""
    return {
        'categories': FACTOR_CATEGORIES,
        'strategies': STRATEGY_PRESETS
    }


def get_available_strategies() -> List[str]:
    """获取可用的策略类型"""
    return list(STRATEGY_PRESETS.keys())


def get_strategy_description(strategy_type: str) -> str:
    """获取策略描述"""
    strategy = STRATEGY_PRESETS.get(strategy_type)
    if strategy:
        return f"{strategy['name']}: {strategy['description']}"
    return "未知策略"
