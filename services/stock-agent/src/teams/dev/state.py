"""状态定义 - 支持并行的 Graph State"""

from typing import TypedDict, List, Optional, Dict, Annotated, Any
from operator import add
from datetime import datetime
from langgraph.graph.message import add_messages


def merge_agent_outputs(
    left: Dict[str, "AgentOutput"],
    right: Dict[str, "AgentOutput"]
) -> Dict[str, "AgentOutput"]:
    """合并并行 Agent 输出 - 用于 Annotated 合并"""
    merged = left.copy()
    merged.update(right)
    return merged


class ParallelTask(TypedDict):
    """并行任务描述"""
    task_id: str
    assigned_agent: str
    input: dict
    status: str


class AgentOutput(TypedDict):
    """单个 Agent 的输出"""
    agent_name: str
    status: str
    output: Optional[str]
    error: Optional[str]
    handoff_decision: dict


class HandoffLog(TypedDict):
    """Agent 交接记录"""
    from_agent: str
    to_agent: str
    reason: str
    confidence: float
    timestamp: str


class DevAgentState(TypedDict):
    """开发 Agent Teams 的共享状态（已扩展股票分析字段）"""
    
    # 基础字段 - 使用 add_messages 合并消息
    messages: Annotated[list, add_messages]
    current_task: str
    task_context: Dict
    
    # 执行模式
    execution_mode: str  # "sequential", "parallel", "mixed"
    
    # 串行模式
    active_agent: str
    agent_history: List[str]  # 直接替换，不累积
    
    # 并行模式
    parallel_tasks: List[ParallelTask]  # 直接替换
    parallel_results: Dict[str, dict]
    
    # Agent 输出 - 使用自定义合并器
    agent_outputs: Annotated[Dict[str, AgentOutput], merge_agent_outputs]
    
    # Handoff 日志 - 直接替换（不累积）
    handoff_log: List[HandoffLog]
    
    # 最终结果
    aggregated_results: Optional[List[dict]]
    final_response: Optional[str]
    requires_human_review: bool
    
    # 元数据
    session_id: str
    user_id: str
    chat_id: str
    created_at: str
    updated_at: str
    
    # 股票分析专用字段
    stock_symbol: Optional[str]           # 股票代码 (如: 600519.SH, 00700.HK)
    analysis_mode: str                   # 分析模式: "quick", "simple", "detailed", "deep"
    analysis_type: str                   # 分析类型: "quick" (快速) 或 "deep" (深度)
    next_action: str                     # 下一步动作: "execute", "parallel", "end"
    data_cache: Dict[str, Any]           # 数据缓存 (股票数据、指标等)
    risk_profile: str                    # 风险偏好: "conservative", "moderate", "aggressive"
    market_type: str                     # 市场类型: "A股", "港股通", "convertible_bond"
    convertible_bond_analysis: Optional[Dict[str, Any]]  # 可转债分析结果
    stock_data_fetched: bool             # 股票数据是否已获取
    analysis_start_time: Optional[str]   # 分析开始时间
    analysis_duration: Optional[float]   # 分析持续时间(秒)
    source: str                          # 来源: "web", "api" 等


def create_initial_state(
    message: str,
    session_id: str = "default",
    user_id: str = "",
    chat_id: str = "",
    source: str = "api"
) -> DevAgentState:
    """创建初始状态"""
    now = datetime.now().isoformat()
    
    # 从消息中提取股票代码
    stock_symbol = _extract_stock_symbol(message)
    
    return {
        "messages": [{"type": "human", "content": message}],
        "current_task": message,
        "task_context": {},
        "execution_mode": "sequential",
        "active_agent": "",
        "agent_history": [],
        "parallel_tasks": [],
        "parallel_results": {},
        "agent_outputs": {},
        "handoff_log": [],
        "aggregated_results": [],
        "final_response": None,
        "requires_human_review": False,
        "session_id": session_id,
        "user_id": user_id,
        "chat_id": chat_id,
        "created_at": now,
        "updated_at": now,
        # 股票分析字段默认值
        "stock_symbol": stock_symbol,
        "analysis_mode": "quick",  # 默认快速分析
        "analysis_type": "quick",  # 默认快速分析
        "next_action": "execute",  # 默认执行下一步
        "data_cache": {},
        "risk_profile": "moderate",
        "market_type": "A股",
        "convertible_bond_analysis": None,
        "stock_data_fetched": False,
        "analysis_start_time": now,
        "analysis_duration": None,
        "source": source,
    }


def _extract_stock_symbol(message: str) -> Optional[str]:
    """从消息中提取股票代码"""
    import re
    
    # 匹配格式: 300274.SZ, 600519.SH, 00700.HK, 阳光电源, 茅台, etc.
    # 股票代码格式: 数字(4-6位).SZ/.SH/.HK
    patterns = [
        r'([0-9]{6}\.[A-Z]{2})',  # 600519.SH, 300274.SZ
        r'([0-9]{5}\.[A-Z]{2})',  # 00700.HK
        r'（(\d{6})）',  # （300274）
        r'\((\d{6})\)',  # (300274)
    ]
    
    for pattern in patterns:
        match = re.search(pattern, message)
        if match:
            return match.group(1)
    
    # 常见股票名称到代码的映射（避免错误匹配）- 暂时保留，后续优化
    stock_name_map = {
        "山金国际": "000975.SZ",
        "山东黄金": "600547.SH",
        "贵州茅台": "600519.SH",
        "腾讯控股": "00700.HK",
        "阿里巴巴": "09988.HK",
        "宁德时代": "300750.SZ",
        "比亚迪": "002594.SZ",
        "中国平安": "601318.SH",
        "招商银行": "600036.SH",
        "五粮液": "000858.SZ",
        "中信证券": "600030.SH",
        "东方财富": "300059.SZ",
        "隆基绿能": "601012.SH",
        "药明康德": "603259.SZ",
        "迈瑞医疗": "300760.SZ",
        "美的集团": "000333.SZ",
        "格力电器": "000651.SZ",
        "万科": "000002.SZ",
        "保利发展": "600048.SH",
        "海康威视": "002415.SZ",
        "伊利股份": "600887.SH",
        "中国中免": "601888.SH",
        "顺丰控股": "002352.SZ",
        "京东方": "000725.SZ",
        "TCL科技": "000100.SZ",
    }
    
    # 检查消息中是否包含映射表中的股票名称
    for name, code in stock_name_map.items():
        if name in message:
            return code
    
    # 尝试通过 akshare 搜索股票 - 使用轻量接口
    try:
        import akshare as ak
        
        # 使用轻量接口 stock_info_a_code_name (只返回代码+名称)
        df = ak.stock_info_a_code_name()
        if df is None or df.empty:
            # akshare失败，尝试baostock
            raise Exception("akshare 返回空数据")
        
        # 匹配股票名称
        name_pattern = r'([\u4e00-\u9fa5]{2,8})(?:股份|集团|国际|矿业|能源|银行|保险|证券|科技|实业|控股|有限|公司)?'
        match = re.search(name_pattern, message)
        
        if not match:
            return None
            
        company_name = match.group(1)
        if not company_name or len(company_name) < 2:
            return None
        
        # 清理后缀
        common_suffixes = ['股份', '集团', '国际', '矿业', '能源', '银行', '保险', '证券', 
                          '科技', '实业', '控股', '有限', '公司', '发展', '投资', '资本']
        
        for suffix in common_suffixes:
            if company_name.endswith(suffix):
                company_name = company_name[:-len(suffix)]
                break
        
        if len(company_name) < 2:
            return None
        
        # 在akshare股票列表中搜索
        for _, row in df.iterrows():
            stock_code = str(row.get('code', ''))
            stock_name = str(row.get('name', ''))
            
            if company_name in stock_name:
                # 根据代码判断市场
                if stock_code.startswith('6'):
                    return f"{stock_code}.SH"
                elif stock_code.startswith(('00', '30')):
                    return f"{stock_code}.SZ"
                elif stock_code.startswith('8') or stock_code.startswith('4'):
                    return f"{stock_code}.BJ"
                return f"{stock_code}.SH"
    
    except Exception as e:
        import logging
        logging.debug(f"akshare 股票代码提取失败，尝试 baostock: {e}")
        
        # 备用: baostock
        try:
            import baostock as bs
            
            lg = bs.login()
            if lg.error_code != '0':
                logging.debug(f"baostock 登录失败: {lg.error_msg}")
                return None
            
            # 匹配股票名称
            name_pattern = r'([\u4e00-\u9fa5]{2,8})(?:股份|集团|国际|矿业|能源|银行|保险|证券|科技|实业|控股|有限|公司)?'
            match = re.search(name_pattern, message)
            
            if not match:
                bs.logout()
                return None
            
            company_name = match.group(1)
            if not company_name or len(company_name) < 2:
                bs.logout()
                return None
            
            # 清理后缀
            common_suffixes = ['股份', '集团', '国际', '矿业', '能源', '银行', '保险', '证券', 
                              '科技', '实业', '控股', '有限', '公司', '发展', '投资', '资本']
            
            for suffix in common_suffixes:
                if company_name.endswith(suffix):
                    company_name = company_name[:-len(suffix)]
                    break
            
            if len(company_name) < 2:
                bs.logout()
                return None
            
            # 查询股票列表
            rs = bs.query_stock_basic()
            if rs.error_code != '0':
                logging.debug(f"baostock 查询失败: {rs.error_msg}")
                bs.logout()
                return None
            
            while rs.next():
                row = rs.get_row_data()
                stock_code = row[0]  # code like sh.600000
                stock_name = row[1]  # name
                
                # 提取纯代码
                pure_code = stock_code.split('.')[-1] if '.' in stock_code else stock_code
                
                if company_name in stock_name:
                    bs.logout()
                    if pure_code.startswith('6'):
                        return f"{pure_code}.SH"
                    elif pure_code.startswith(('00', '30')):
                        return f"{pure_code}.SZ"
                    return f"{pure_code}.SH"
            
            bs.logout()
        
        except Exception as e2:
            logging.debug(f"baostock 股票代码提取也失败: {e2}")
        return None


def merge_parallel_results(
    left: Dict[str, dict],
    right: Dict[str, dict]
) -> Dict[str, dict]:
    """合并并行任务结果"""
    merged = left.copy()
    merged.update(right)
    return merged
