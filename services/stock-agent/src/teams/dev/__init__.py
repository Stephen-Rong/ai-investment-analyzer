"""Dev Team - 程序开发团队"""

from typing import Dict, Any
from ..base import BaseTeam
from .state import DevAgentState, create_initial_state
from .workflow import GraphBuilder


class DevTeam(BaseTeam):
    """Dev Team - 程序开发团队"""
    state_class = DevAgentState
    
    def __init__(self, team_name: str, team_config: dict, agent_pool=None, llm_provider=None, notification_config: dict = None):
        super().__init__(team_name, team_config, agent_pool, llm_provider, notification_config)
        # 使用自定义的GraphBuilder而不是DynamicWorkflowBuilder
        self.workflow_builder = GraphBuilder(agent_pool, llm_provider, self.notifier)
    
    def _determine_analysis_mode(self, task: str) -> str:
        """根据任务关键词确定分析模式"""
        team_config = self.team_config or {}
        analysis_modes = team_config.get("analysis_mode_matching", {})
        default_mode = team_config.get("default_mode", "quick")
        
        task_lower = task.lower()
        for mode, keywords in analysis_modes.items():
            for kw in keywords:
                if kw.lower() in task_lower:
                    return mode
        return default_mode
    
    def get_initial_state(self, message: str, **kwargs) -> Dict[str, Any]:
        # 在graph外部确定分析模式，这样routing可以访问
        analysis_mode = self._determine_analysis_mode(message)
        stock_symbol = self._extract_stock_symbol(message)
        
        
        state = create_initial_state(
            message=message,
            session_id=kwargs.get("session_id", "default"),
            user_id=kwargs.get("user_id", ""),
            chat_id=kwargs.get("chat_id", ""),
            source=kwargs.get("source", "api")
        )
        # 覆盖从message提取的mode和symbol，使用我们重新确定的
        state["analysis_mode"] = analysis_mode
        state["stock_symbol"] = stock_symbol
        state["next_action"] = "execute"  # 初始动作
        return state
    
    def _extract_stock_symbol(self, message: str) -> str:
        """从消息中提取股票代码"""
        import re
        
        # 先检查 h/H 前缀格式 (港股通)
        h_match = re.search(r'[Hh]([0-9]{5})', message)
        if h_match:
            code = h_match.group(1)
            return f"{code}.HK"
        
        patterns = [
            r'([0-9]{6}\.[A-Z]{2})',   # 601398.SH, 00700.HK
            r'([0-9]{5}\.[A-Z]{2})',   # 12345.SH
            r'（(\d{6})）',             # （601398）
            r'\((\d{6})\)',             # (601398)
            r'([0-9]{6})',              # 601398 纯数字
            r'股票([0-9]{6})',          # 股票601398
            r'代码([0-9]{6})',          # 代码601398
        ]
        
        for pattern in patterns:
            match = re.search(pattern, message)
            if match:
                code = match.group(1)
                # 纯数字代码，根据首位判断市场
                if code.startswith('6'):
                    return f"{code}.SH"
                elif code.startswith(('00', '30')):
                    return f"{code}.SZ"
                elif code.startswith(('5', '9')):
                    return f"{code}.SH"
                elif len(code) == 5 and code.isdigit():
                    # 5位数字如 00700 可能是港股
                    return f"{code}.HK"
                return f"{code}.SH"
        
        
        try:
            import akshare as ak
            
            # 使用轻量接口 stock_info_a_code_name
            df = ak.stock_info_a_code_name()
            
            if df is None or df.empty:
                raise Exception("akshare 返回空数据")
            
            name_pattern = r'([\u4e00-\u9fa5]{2,8})(?:股份|集团|国际|矿业|能源|银行|保险|证券|科技|实业|控股|有限|公司)?'
            match = re.search(name_pattern, message)
            
            if not match:
                return None
            
            company_name = match.group(1)
            
            if not company_name or len(company_name) < 2:
                return None
            
            common_suffixes = ['股份', '集团', '国际', '矿业', '能源', '银行', '保险', '证券', 
                              '科技', '实业', '控股', '有限', '公司', '发展', '投资', '资本']
            
            for suffix in common_suffixes:
                if company_name.endswith(suffix):
                    company_name = company_name[:-len(suffix)]
                    break
            
            
            if len(company_name) < 2:
                return None
            
            # 先转换为字典列表，避免迭代问题
            stock_list = df.to_dict('records')
            
            # 搜索匹配
            for item in stock_list:
                stock_code = str(item.get('code', ''))
                stock_name = str(item.get('name', ''))
                
                if company_name in stock_name:
                    if stock_code.startswith('6'):
                        return f"{stock_code}.SH"
                    elif stock_code.startswith(('00', '30')):
                        return f"{stock_code}.SZ"
                    return f"{stock_code}.SH"
            
            
            if not company_name or len(company_name) < 2:
                return None
            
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
                    if stock_code.startswith('6'):
                        return f"{stock_code}.SH"
                    elif stock_code.startswith(('00', '30')):
                        return f"{stock_code}.SZ"
                        return f"{stock_code}.SH"
            
        except Exception as e:
        
        # 备用: baostock
        try:
            import baostock as bs
            
            lg = bs.login()
            if lg.error_code != '0':
                return None
            
            name_pattern = r'([\u4e00-\u9fa5]{2,8})(?:股份|集团|国际|矿业|能源|银行|保险|证券|科技|实业|控股|有限|公司)?'
            match = re.search(name_pattern, message)
            
            if not match:
                bs.logout()
                return None
            
            company_name = match.group(1)
            if not company_name or len(company_name) < 2:
                bs.logout()
                return None
            
            common_suffixes = ['股份', '集团', '国际', '矿业', '能源', '银行', '保险', '证券', 
                              '科技', '实业', '控股', '有限', '公司', '发展', '投资', '资本']
            
            for suffix in common_suffixes:
                if company_name.endswith(suffix):
                    company_name = company_name[:-len(suffix)]
                    break
            
            if len(company_name) < 2:
                bs.logout()
                return None
            
            rs = bs.query_stock_basic()
            if rs.error_code != '0':
                bs.logout()
                return None
            
            while rs.next():
                row = rs.get_row_data()
                stock_code = row[0]
                stock_name = row[1]
                pure_code = stock_code.split('.')[-1] if '.' in stock_code else stock_code
                
                if company_name in stock_name:
                    bs.logout()
                    if pure_code.startswith('6'):
                        return f"{pure_code}.SH"
                    elif pure_code.startswith(('00', '30')):
                        return f"{pure_code}.SZ"
                    return f"{pure_code}.SH"
            
            bs.logout()
        except Exception as e:
        
        return None
