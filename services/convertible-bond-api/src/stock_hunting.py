"""
纯正股抢权博弈策略模块
基于批文/同意注册日推算发行公告日(T)，在T-15至T-2期间进行埋伏
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Any
from enum import Enum
import pandas as pd
import numpy as np
from .config import get_config


class PriorityLevel(Enum):
    """优先级等级"""
    P0_CORE = "P0_core"
    P1_SECONDARY = "P1_secondary"
    P2_WATCH = "P2_watch"
    P3_CAUTIOUS = "P3_cautious"
    EXCLUDED = "excluded"


class ConfidenceLevel(Enum):
    """置信度等级"""
    HIGH = "high"      # 80-100%
    MEDIUM = "medium"  # 50-79%
    LOW = "low"        # <50%


@dataclass
class PositionPhase:
    """建仓阶段"""
    day: int                    # T日后的天数 (负值表示T日前)
    ratio: float                # 建仓比例
    estimated_date: Optional[str] = None  # 估算的建仓日期


@dataclass
class ScoringResult:
    """评分结果"""
    rights_score: float         # 百元含权得分 (0-100)
    technical_score: float      # 技术指标得分 (0-100)
    liquidity_score: float      # 流动性得分 (0-100)
    timing_score: float         # 时间窗口得分 (0-100)
    overall_score: float        # 综合得分 (0-100)


@dataclass
class StockHuntingOpportunity:
    """纯正股抢权博弈机会"""
    # 基本信息
    bond_symbol: str
    bond_name: str
    stock_symbol: str
    stock_name: str
    
    # 分类信息
    priority_level: PriorityLevel
    priority_name: str          # 中文名称 (核心/次优/观察/谨慎/禁入)
    
    # 筛选指标
    market_cap: float           # 流通市值 (亿元)
    rights_per_100yuan: float   # 百元含权 (元)
    stock_price: float          # 正股现价
    debt_ratio: float           # 资产负债率 (%)
    
    # 时间信息
    approval_date: Optional[str]                    # 批文/同意注册日
    estimated_announcement_date: Optional[str]      # 估算的发行公告日(T)
    confidence_level: ConfidenceLevel               # 置信度
    days_since_approval: Optional[int] = None       # 距批文日已过天数
    
    # 建仓计划
    position_phases: List[PositionPhase] = field(default_factory=list)
    max_position_ratio: float = 0.0                 # 最大仓位比例
    
    # 风险控制
    take_profit_threshold: float = 0.0              # 止盈阈值 (%)
    stop_loss_threshold: float = 0.0                # 止损阈值 (%)
    entry_window: str = ""                          # 建议参与时段
    forced_exit_date: Optional[str] = None          # 强制离场日 (T-2)
    
    # 评分
    scoring: Optional[ScoringResult] = None
    
    # 其他信息
    reason: str = ""             # 入选理由
    risk_warning: str = ""       # 风险提示
    filter_criteria: str = ""    # 筛选标准


@dataclass
class HuntingAnalysisResult:
    """分析结果汇总"""
    P0_opportunities: List[StockHuntingOpportunity]
    P1_opportunities: List[StockHuntingOpportunity]
    P2_opportunities: List[StockHuntingOpportunity]
    P3_opportunities: List[StockHuntingOpportunity]
    excluded_bonds: List[Dict[str, Any]]
    
    # 组合信息
    total_portfolio_exposure: float                 # 建议总仓位 (%)
    P0_exposure: float
    P1_exposure: float
    P2_exposure: float
    P3_exposure: float
    
    # 统计信息
    run_time: str
    newly_announced_bonds: List[Dict[str, Any]]     # 新发布发行公告的债券
    has_market_cap_data: bool = True                # 是否成功获取市值数据


class StockHuntingStrategy:
    """纯正股抢权博弈策略"""
    
    def __init__(self, config_path: str = None):
        self.config = get_config(config_path)
        self.hunting_config = self.config.get('stock_hunting', {})
        self.priority_config = self.hunting_config.get('priority_levels', {})
        self.estimation_config = self.hunting_config.get('estimation', {})
        self.scoring_config = self.hunting_config.get('scoring', {})
        
    def estimate_announcement_date(
        self, 
        approval_date: str,
        apply_date: str = None,
        status: str = None
    ) -> Tuple[str, ConfidenceLevel, int]:
        """
        基于批文/同意注册日或申购日期估算发行公告日(T)
        
        实际流程：上市委通过 → 同意注册 → 发行公告(T-2)
        
        统计规律（同意注册→发行公告）：
        - 平均值：~47日
        - 中位数：~49日
        - 70%分位数：~60日
        - 误差范围：±10-15天
        
        逻辑：
        1. 如果有apply_date（申购日期），T = apply_date - 3天
        2. 如果是"同意注册"状态：T = 同意注册日 + 47天（平均值）
        3. 如果是"上市委通过"状态：仅做宽区间跟踪（45-90天），不作为埋伏依据
        
        Returns:
            (estimated_date, confidence_level, days_since_approval)
        """
        today = datetime.now()
        
        # 优先使用实际的申购日期
        if apply_date and apply_date != '' and apply_date != 'None':
            try:
                apply_dt = pd.to_datetime(apply_date)
                # T日 = 申购日 - 3天
                t_date = apply_dt - timedelta(days=3)
                estimated_date = t_date.strftime('%Y-%m-%d')
                
                # 如果T日在未来，置信度高
                if t_date > today:
                    confidence = ConfidenceLevel.HIGH
                else:
                    # T日已过，检查是否在最近
                    days_diff = (today - t_date).days
                    if days_diff <= 5:
                        confidence = ConfidenceLevel.MEDIUM
                    else:
                        confidence = ConfidenceLevel.LOW
                
                # days_since 设为负数表示T日前的天数
                return estimated_date, confidence, -3
                
            except:
                pass
        
        # 如果没有apply_date，使用状态日期估算
        if not approval_date:
            return None, ConfidenceLevel.LOW, None
            
        try:
            approval_dt = pd.to_datetime(approval_date)
            days_since = (today - approval_dt).days
            
            # 根据状态估算
            if status in ['上市委通过']:
                # 上市委通过后，仅做宽区间跟踪（45-90天）
                # 不作为主要埋伏依据，置信度设为LOW
                estimated_days = 67  # 中位数附近
                confidence = ConfidenceLevel.LOW
            elif status in ['同意注册']:
                # 同意注册→发行公告(T-2)耗时：
                # 2024熊市: 60-70天 | 2025Q4牛市: 15-20天 | 2026供给放量: 15-40+天
                # 考虑到2026年供给放量趋势，使用35天作为估算（略偏保守）
                estimated_days = 35
                confidence = ConfidenceLevel.MEDIUM
            elif status in ['待发']:
                # 待发状态，预计7天内公告
                estimated_days = 7
                confidence = ConfidenceLevel.HIGH
            else:
                # 默认35天
                estimated_days = 35
                confidence = ConfidenceLevel.MEDIUM
            
            # 计算估算的T日（从批准日期开始算）
            estimated_announcement = approval_dt + timedelta(days=estimated_days)
            estimated_date = estimated_announcement.strftime('%Y-%m-%d')
            
            return estimated_date, confidence, days_since
            
        except Exception as e:
            return None, ConfidenceLevel.LOW, None
    
    def classify_priority_level(
        self, 
        market_cap: float, 
        rights_per_100yuan: float
    ) -> Tuple[PriorityLevel, Dict[str, Any]]:
        """
        根据流通市值和百元含权分类优先级
        
        Returns:
            (priority_level, config_dict)
        """
        # 首先检查是否禁入 (百元含权<12)
        if rights_per_100yuan < 12:
            return PriorityLevel.EXCLUDED, self.priority_config.get('excluded', {})
        
        # 按优先级顺序检查
        levels = [
            (PriorityLevel.P0_CORE, 'P0_core'),
            (PriorityLevel.P1_SECONDARY, 'P1_secondary'),
            (PriorityLevel.P2_WATCH, 'P2_watch'),
            (PriorityLevel.P3_CAUTIOUS, 'P3_cautious'),
        ]
        
        # 如果市值数据不可用(为0)，暂时归入观察池
        if market_cap <= 0:
            # 仍然根据百元含权判断是否禁入
            if rights_per_100yuan < 12:
                return PriorityLevel.EXCLUDED, self.priority_config.get('excluded', {})
            else:
                # 无市值数据时归入观察池
                return PriorityLevel.P2_WATCH, self.priority_config.get('P2_watch', {})
        
        for level_enum, level_key in levels:
            level_config = self.priority_config.get(level_key, {})
            cap_min = level_config.get('market_cap_min', 0)
            cap_max = level_config.get('market_cap_max', 999999)
            rights_min = level_config.get('min_rights_per_100yuan', 0)
            
            if cap_min <= market_cap <= cap_max and rights_per_100yuan >= rights_min:
                return level_enum, level_config
        
        # 默认禁入
        return PriorityLevel.EXCLUDED, self.priority_config.get('excluded', {})
    
    def calculate_position_phases(
        self, 
        estimated_announcement_date: str,
        priority_level: PriorityLevel,
        level_config: Dict[str, Any]
    ) -> List[PositionPhase]:
        """计算分批建仓计划"""
        if not estimated_announcement_date:
            return []
            
        try:
            t_date = pd.to_datetime(estimated_announcement_date)
            entry_window = level_config.get('entry_window', 'T-15_to_T-9')
            
            # 解析entry_window
            if entry_window == 'T-8_to_T-4':
                # P3大市值特殊处理
                phases_config = [
                    {'day': -8, 'ratio': 0.50},
                    {'day': -6, 'ratio': 0.30},
                    {'day': -4, 'ratio': 0.20},
                ]
            else:
                # 标准P0-P2处理
                phases_config = self.hunting_config.get('position_building', {}).get('phases', [])
            
            phases = []
            for phase_config in phases_config:
                day = phase_config.get('day', 0)
                ratio = phase_config.get('ratio', 0)
                phase_date = (t_date + timedelta(days=day)).strftime('%Y-%m-%d')
                phases.append(PositionPhase(
                    day=day,
                    ratio=ratio,
                    estimated_date=phase_date
                ))
            
            return phases
            
        except Exception as e:
            return []
    
    def calculate_scoring(
        self,
        opportunity: StockHuntingOpportunity
    ) -> ScoringResult:
        """计算四维评分"""
        # 百元含权得分 (权重30%)
        # 假设10-25元为合理区间，超过20元得分更高
        rights_normalized = min(100, (opportunity.rights_per_100yuan / 20) * 100)
        
        # 技术指标得分 (权重30%) - 简化处理，后续可扩展
        # 基于市值：小市值通常波动性更大
        if opportunity.market_cap <= 80:
            technical_score = 80
        elif opportunity.market_cap <= 150:
            technical_score = 70
        else:
            technical_score = 60
        
        # 流动性得分 (权重20%) - 基于市值
        # 中等市值流动性通常较好
        if 30 <= opportunity.market_cap <= 150:
            liquidity_score = 85
        else:
            liquidity_score = 70
        
        # 时间窗口得分 (权重20%) - 基于置信度
        if opportunity.confidence_level == ConfidenceLevel.HIGH:
            timing_score = 90
        elif opportunity.confidence_level == ConfidenceLevel.MEDIUM:
            timing_score = 70
        else:
            timing_score = 50
        
        # 计算加权总分
        weights = self.scoring_config
        w_rights = weights.get('rights_weight', 0.30)
        w_technical = weights.get('technical_weight', 0.30)
        w_liquidity = weights.get('liquidity_weight', 0.20)
        w_timing = weights.get('timing_weight', 0.20)
        
        overall = (
            rights_normalized * w_rights +
            technical_score * w_technical +
            liquidity_score * w_liquidity +
            timing_score * w_timing
        )
        
        return ScoringResult(
            rights_score=round(rights_normalized, 1),
            technical_score=round(technical_score, 1),
            liquidity_score=round(liquidity_score, 1),
            timing_score=round(timing_score, 1),
            overall_score=round(overall, 1)
        )
    
    def screen_opportunities(
        self,
        approval_df: pd.DataFrame,
        stock_data: Dict[str, pd.DataFrame]
    ) -> HuntingAnalysisResult:
        """
        筛选抢权博弈机会
        
        Args:
            approval_df: 包含批文/同意注册信息的DataFrame
            stock_data: 正股数据字典 {stock_code: DataFrame}
        
        Returns:
            HuntingAnalysisResult
        """
        P0_list = []
        P1_list = []
        P2_list = []
        P3_list = []
        excluded_list = []
        
        # 检查是否成功获取市值数据
        has_market_cap_data = 'market_cap' in approval_df.columns and approval_df['market_cap'].notna().any()
        
        if approval_df.empty:
            return self._create_empty_result()
        
        for _, row in approval_df.iterrows():
            bond_symbol = row.get('债券代码', '') or ''
            bond_name = row.get('债券简称', '') or ''
            stock_symbol = row.get('正股代码', '') or ''
            stock_name = row.get('正股简称', '') or ''
            approval_date = row.get('approval_date') or row.get('同意注册日') or row.get('批文日')
            
            # 获取正股市值和股价 - 尝试多种列名
            # 注意: AKShare返回的market_cap单位是元，需要转换为亿元
            market_cap = row.get('market_cap', 0) or row.get('流通市值', 0) or 0
            if hasattr(market_cap, 'item'):
                market_cap = market_cap.item()
            market_cap = float(market_cap) if market_cap else 0
            # 转换为亿元 (原单位是元)
            if market_cap > 0:
                market_cap = market_cap / 1e8
            
            stock_price = row.get('正股价', 0)
            if hasattr(stock_price, 'item'):
                stock_price = stock_price.item()
            stock_price = float(stock_price) if stock_price else 0
            
            # 计算百元含权 - 优先使用已计算的字段
            rights_per_100yuan = row.get('rights_per_100yuan', 0)
            if rights_per_100yuan is None:
                rights_per_100yuan = 0
            if hasattr(rights_per_100yuan, 'item'):
                rights_per_100yuan = rights_per_100yuan.item()
            rights_per_100yuan = float(rights_per_100yuan)
            
            # 如果rights_per_100yuan为0，从allotment_per_share计算
            if rights_per_100yuan <= 0:
                allotment_per_share = row.get('allotment_per_share', 0)
                if allotment_per_share and stock_price > 0:
                    rights_per_100yuan = float(allotment_per_share) / stock_price * 100
            
            # 获取资产负债率
            debt_ratio = row.get('debt_ratio', 0) or 0
            
            # 分类优先级
            priority_level, level_config = self.classify_priority_level(
                market_cap, rights_per_100yuan
            )
            
            # 初始化默认置信度和天数（用于评分计算）
            confidence = ConfidenceLevel.MEDIUM
            days_since = 0
            
            # 提前计算评分，用于判断是否保留
            # 临时创建机会对象用于计算评分
            temp_opportunity = StockHuntingOpportunity(
                bond_symbol=bond_symbol,
                bond_name=bond_name,
                stock_symbol=stock_symbol,
                stock_name=stock_name,
                priority_level=priority_level,
                priority_name=level_config.get('name', '未知') if level_config else '未知',
                market_cap=market_cap,
                rights_per_100yuan=rights_per_100yuan,
                stock_price=stock_price,
                debt_ratio=debt_ratio,
                approval_date=approval_date,
                estimated_announcement_date=None,
                confidence_level=confidence,
                days_since_approval=days_since if days_since else 0,
                max_position_ratio=0,
                take_profit_threshold=0,
                stop_loss_threshold=0,
                entry_window='',
                forced_exit_date='',
                reason=''
            )
            temp_scoring = self.calculate_scoring(temp_opportunity)
            overall_score = temp_scoring.overall_score if temp_scoring else 0
            
            # 综合评分≥60，即使其他条件不满足也保留
            score_threshold = 60
            keep_for_high_score = overall_score >= score_threshold
            
            # 如果是禁入池，检查评分是否足够高
            if priority_level == PriorityLevel.EXCLUDED:
                if keep_for_high_score:
                    # 评分足够高，提升为P3观察池
                    priority_level = PriorityLevel.P3_CAUTIOUS
                    level_config = self.priority_config.get('P3_cautious', {})
                else:
                    excluded_list.append({
                        'bond_symbol': bond_symbol,
                        'bond_name': bond_name,
                        'stock_symbol': stock_symbol,
                        'stock_name': stock_name,
                        'market_cap': market_cap,
                        'rights_per_100yuan': rights_per_100yuan,
                        'reason': f"百元含权{rights_per_100yuan:.2f}元 < 12元，评分{overall_score:.1f}<{score_threshold}"
                    })
                    continue
            
            # 发行阶段检查
            status = row.get('status') or row.get('发行阶段') or ''
            apply_date = row.get('apply_date') or row.get('申购日期') or None
            
            # "上市委通过"状态仅做宽区间跟踪，但如果评分≥60可以保留
            if status == '上市委通过':
                if not keep_for_high_score:
                    excluded_list.append({
                        'bond_symbol': bond_symbol,
                        'bond_name': bond_name,
                        'stock_symbol': stock_symbol,
                        'stock_name': stock_name,
                        'market_cap': market_cap,
                        'rights_per_100yuan': rights_per_100yuan,
                        'reason': f"上市委通过阶段，仅做宽区间跟踪(45-90天)，评分{overall_score:.1f}<{score_threshold}"
                    })
                    continue
            
            # 估算发行公告日
            estimated_t_date, confidence, days_since = self.estimate_announcement_date(
                approval_date, apply_date, status
            )
            
            # 初始化强制离场日
            forced_exit_date = ''
            
            # T-2强制离场日检查
            if estimated_t_date:
                t_dt = pd.to_datetime(estimated_t_date)
                exit_dt = t_dt + timedelta(days=-2)
                forced_exit_date = exit_dt.strftime('%Y-%m-%d')
                
                # 如果已经过了强制离场日，检查是否保留
                today = datetime.now()
                days_past_t2 = (today - exit_dt).days
                
                # 综合评分≥60可以保留
                # 超过T-2 5天以上，直接排除
                # T-2前5天到T+5天内：如果百元含权>=15元，保留
                if days_past_t2 > 5:
                    if keep_for_high_score:
                        pass  # 评分够高，保留
                    else:
                        excluded_list.append({
                            'bond_symbol': bond_symbol,
                            'bond_name': bond_name,
                            'stock_symbol': stock_symbol,
                            'stock_name': stock_name,
                            'market_cap': market_cap,
                            'rights_per_100yuan': rights_per_100yuan,
                            'reason': f"已过T-2强制离场日 {forced_exit_date} {days_past_t2}天，评分{overall_score:.1f}<{score_threshold}"
                        })
                        continue
                elif days_past_t2 > 0 and rights_per_100yuan < 15:
                    if keep_for_high_score:
                        pass  # 评分够高，保留
                    else:
                        excluded_list.append({
                            'bond_symbol': bond_symbol,
                            'bond_name': bond_name,
                            'stock_symbol': stock_symbol,
                            'stock_name': stock_name,
                            'market_cap': market_cap,
                            'rights_per_100yuan': rights_per_100yuan,
                            'reason': f"已过T-2 {days_past_t2}天，百元含权不足，评分{overall_score:.1f}<{score_threshold}"
                        })
                        continue
            
            # 创建机会对象
            mc_min = level_config.get('market_cap_min', 0)
            mc_max = level_config.get('market_cap_max', 999999)
            min_rights = level_config.get('min_rights_per_100yuan', 0)
            criteria_text = f"市值{mc_min}-{mc_max}亿,百元含权>{min_rights}元"
            
            opportunity = StockHuntingOpportunity(
                bond_symbol=bond_symbol,
                bond_name=bond_name,
                stock_symbol=stock_symbol,
                stock_name=stock_name,
                priority_level=priority_level,
                priority_name=level_config.get('name', '未知'),
                market_cap=market_cap,
                rights_per_100yuan=rights_per_100yuan,
                stock_price=stock_price,
                debt_ratio=debt_ratio,
                approval_date=approval_date,
                estimated_announcement_date=estimated_t_date,
                confidence_level=confidence,
                days_since_approval=days_since,
                max_position_ratio=level_config.get('max_position_per_stock', 0),
                take_profit_threshold=level_config.get('take_profit_threshold', 0),
                stop_loss_threshold=level_config.get('stop_loss_threshold', 0),
                entry_window=level_config.get('entry_window', 'T-15_to_T-9'),
                forced_exit_date=forced_exit_date,
                reason=f"流通市值{market_cap:.1f}亿，百元含权{rights_per_100yuan:.2f}元",
                filter_criteria=criteria_text
            )
            
            # 计算建仓计划
            opportunity.position_phases = self.calculate_position_phases(
                estimated_t_date, priority_level, level_config
            )
            
            # 计算评分
            opportunity.scoring = self.calculate_scoring(opportunity)
            
            # 添加到对应列表
            if priority_level == PriorityLevel.P0_CORE:
                P0_list.append(opportunity)
            elif priority_level == PriorityLevel.P1_SECONDARY:
                P1_list.append(opportunity)
            elif priority_level == PriorityLevel.P2_WATCH:
                P2_list.append(opportunity)
            elif priority_level == PriorityLevel.P3_CAUTIOUS:
                P3_list.append(opportunity)
        
        # 按评分排序
        P0_list.sort(key=lambda x: x.scoring.overall_score if x.scoring else 0, reverse=True)
        P1_list.sort(key=lambda x: x.scoring.overall_score if x.scoring else 0, reverse=True)
        P2_list.sort(key=lambda x: x.scoring.overall_score if x.scoring else 0, reverse=True)
        P3_list.sort(key=lambda x: x.scoring.overall_score if x.scoring else 0, reverse=True)
        
        # 计算组合仓位暴露
        P0_exposure = sum([opp.max_position_ratio for opp in P0_list])
        P1_exposure = sum([opp.max_position_ratio for opp in P1_list])
        P2_exposure = sum([opp.max_position_ratio for opp in P2_list])
        P3_exposure = sum([opp.max_position_ratio for opp in P3_list])
        total_exposure = P0_exposure + P1_exposure + P2_exposure + P3_exposure
        
        # 限制总仓位不超过合理范围
        total_exposure = min(total_exposure, 0.50)  # 最高50%
        
        # 如果总仓位被限制，按比例调整各池仓位
        raw_total = P0_exposure + P1_exposure + P2_exposure + P3_exposure
        if raw_total > 0 and total_exposure < raw_total:
            scale = total_exposure / raw_total
            P0_exposure = P0_exposure * scale
            P1_exposure = P1_exposure * scale
            P2_exposure = P2_exposure * scale
            P3_exposure = P3_exposure * scale
        
        return HuntingAnalysisResult(
            P0_opportunities=P0_list,
            P1_opportunities=P1_list,
            P2_opportunities=P2_list,
            P3_opportunities=P3_list,
            excluded_bonds=excluded_list,
            total_portfolio_exposure=round(total_exposure * 100, 1),
            P0_exposure=round(P0_exposure * 100, 1),
            P1_exposure=round(P1_exposure * 100, 1),
            P2_exposure=round(P2_exposure * 100, 1),
            P3_exposure=round(P3_exposure * 100, 1),
            run_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            newly_announced_bonds=[],  # 待实现
            has_market_cap_data=has_market_cap_data
        )
    
    def _create_empty_result(self) -> HuntingAnalysisResult:
        """创建空结果"""
        return HuntingAnalysisResult(
            P0_opportunities=[],
            P1_opportunities=[],
            P2_opportunities=[],
            P3_opportunities=[],
            excluded_bonds=[],
            total_portfolio_exposure=0,
            P0_exposure=0,
            P1_exposure=0,
            P2_exposure=0,
            P3_exposure=0,
            run_time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            newly_announced_bonds=[],
            has_market_cap_data=False
        )
    
    def get_trading_plan(
        self, 
        opportunity: StockHuntingOpportunity
    ) -> Dict[str, Any]:
        """生成交易计划"""
        today = datetime.now().strftime('%Y-%m-%d')
        
        plan = {
            'today': today,
            'stock_symbol': opportunity.stock_symbol,
            'stock_name': opportunity.stock_name,
            'priority_level': opportunity.priority_name,
            'approval_date': opportunity.approval_date,
            'estimated_announcement_date': opportunity.estimated_announcement_date,
            'confidence_level': opportunity.confidence_level.value,
            'position_building_plan': [],
            'risk_control': {
                'take_profit_threshold': f"{opportunity.take_profit_threshold}%",
                'stop_loss_threshold': f"{opportunity.stop_loss_threshold}%",
                'forced_exit_date': opportunity.forced_exit_date,
                'forced_exit_time': '14:30'
            }
        }
        
        # 建仓计划
        for phase in opportunity.position_phases:
            plan['position_building_plan'].append({
                'date': phase.estimated_date,
                'timing': f"T{phase.day}",
                'ratio': f"{phase.ratio * 100:.0f}%"
            })
        
        return plan


def run_stock_hunting_analysis(
    approval_df: pd.DataFrame,
    stock_data: Dict[str, pd.DataFrame],
    config_path: str = None
) -> HuntingAnalysisResult:
    """运行纯正股抢权博弈分析"""
    strategy = StockHuntingStrategy(config_path)
    return strategy.screen_opportunities(approval_df, stock_data)
