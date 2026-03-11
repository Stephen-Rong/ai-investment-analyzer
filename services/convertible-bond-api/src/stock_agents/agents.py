"""
股票代理团队 - 9-Agent轻量级架构
基于YAML定义的9个核心专业Agent
"""
import re
import logging
import time
from typing import Dict, Any, Optional, List
from datetime import datetime

logger = logging.getLogger(__name__)


class StockAgentTeam:
    """股票分析团队 - 9-Agent实现"""
    
    def __init__(self):
        self.agents = {
            "coordinator": self.coordinator_agent,
            "data_collector": self.data_collector_agent,
            "fundamental_analyst": self.fundamental_analyst_agent,
            "technical_analyst": self.technical_analyst_agent,
            "sentiment_analyst": self.sentiment_analyst_agent,
            "industry_researcher": self.industry_research_agent,
            "convertible_bond_specialist": self.convertible_bond_specialist_agent,
            "quant_strategist": self.quant_strategist_agent,
            "risk_assessor": self.risk_assessor_agent
        }
        
        # 通知配置
        self.notification_config = {
            "enabled": False,
            "reply_to_source": True,
            "status_chat_ids": [],  # 可从环境变量配置
            "events": {
                "team_started": True,
                "team_completed": True,
                "agent_started": True,
                "agent_completed": True,
                "agent_failed": True,
                "agent_handoff": True
            }
        }
        
        # 导入通知器（如果可用）
        try:
            from src.stock_agents.notifier import TeamNotifier
            self.notifier = TeamNotifier("stock-agent-team", self.notification_config)
            self.notifier_available = True
        except ImportError:
            self.notifier = None
            self.notifier_available = False
            logger.warning("通知器不可用，将静默运行")
    
    async def process(self, message: str, **kwargs) -> Dict[str, Any]:
        """
        处理股票分析请求
        简化流程：coordinator → 专业agent → 汇总报告
        """
        logger.info(f"开始处理股票分析: '{message}'")
        
        # 通知初始化
        chat_id = kwargs.get("chat_id", "")
        if self.notifier_available:
            self.notifier.start_timer()
            await self.notifier.notify(
                "team_started", 
                source_chat_id=chat_id,
                message=message
            )
        
        # 检查空消息
        trimmed_message = message.strip()
        if not trimmed_message:
            logger.warning("收到空消息")
            if self.notifier_available:
                await self.notifier.notify(
                    "team_completed",
                    source_chat_id=chat_id,
                    message="空消息，请求被拒绝",
                    agents_count=0
                )
            return {
                "response": "请输入股票名称或代码进行分析，例如：分析贵州茅台或600519",
                "status": "error",
                "error": "empty_message"
            }
        
        try:
            # 1. 协调员解析意图
            if self.notifier_available:
                await self.notifier.notify("agent_started", source_chat_id=chat_id, agent_name="coordinator")
            
            intent_result = await self.coordinator_agent(message)
            
            if self.notifier_available:
                await self.notifier.notify("agent_completed", source_chat_id=chat_id, agent_name="coordinator")
            
            # 提取股票代码和分析类型
            symbol = intent_result.get("symbol", "")
            analysis_type = intent_result.get("analysis_type", "full")
            
            if not symbol:
                return {
                    "response": "无法识别股票代码，请明确指定股票名称或代码",
                    "status": "error",
                    "error": "symbol_not_found"
                }
            
            # 2. 数据收集
            if self.notifier_available:
                await self.notifier.notify("agent_started", source_chat_id=chat_id, agent_name="data_collector")
            
            data_result = await self.data_collector_agent(symbol)
            
            if self.notifier_available:
                await self.notifier.notify("agent_completed", source_chat_id=chat_id, agent_name="data_collector")
            
            if not data_result.get("success", False):
                return {
                    "response": f"无法获取 {symbol} 的数据",
                    "status": "error",
                    "error": "data_unavailable"
                }
            
            # 3. 根据分析类型调用专业Agent
            analysis_results = {}
            agents_used = []
            
            # 基础分析（总是执行）
            base_agents = ["fundamental_analyst", "technical_analyst", "risk_assessor"]
            
            for agent_name in base_agents:
                if self.notifier_available:
                    await self.notifier.notify("agent_started", source_chat_id=chat_id, agent_name=agent_name)
                
                agent_func = self.agents[agent_name]
                agent_result = await agent_func(symbol, data_result)
                analysis_results[agent_name] = agent_result
                agents_used.append(agent_name)
                
                if self.notifier_available:
                    await self.notifier.notify("agent_completed", source_chat_id=chat_id, agent_name=agent_name)
            
            # 高级分析（根据类型）
            if analysis_type == "full":
                advanced_agents = ["sentiment_analyst", "industry_researcher", "quant_strategist"]
                
                for agent_name in advanced_agents:
                    if self.notifier_available:
                        await self.notifier.notify("agent_started", source_chat_id=chat_id, agent_name=agent_name)
                    
                    agent_func = self.agents[agent_name]
                    agent_result = await agent_func(symbol, data_result)
                    analysis_results[agent_name] = agent_result
                    agents_used.append(agent_name)
                    
                    if self.notifier_available:
                        await self.notifier.notify("agent_completed", source_chat_id=chat_id, agent_name=agent_name)
            
            # 4. 可转债专家（如果相关）
            # 检查是否可转债相关查询
            if "转债" in message or "可转债" in message or "convertible" in message.lower():
                if self.notifier_available:
                    await self.notifier.notify("agent_started", source_chat_id=chat_id, agent_name="convertible_bond_specialist")
                
                cb_result = await self.convertible_bond_specialist_agent(symbol, data_result)
                analysis_results["convertible_bond_specialist"] = cb_result
                agents_used.append("convertible_bond_specialist")
                
                if self.notifier_available:
                    await self.notifier.notify("agent_completed", source_chat_id=chat_id, agent_name="convertible_bond_specialist")
            
            # 5. 生成最终报告
            final_report = await self._generate_final_report(
                symbol=symbol,
                message=message,
                intent=intent_result,
                data=data_result,
                analyses=analysis_results,
                agents_used=agents_used
            )
            
            logger.info(f"股票分析完成: {symbol}, 使用 {len(agents_used)} 个Agent")
            
            # 发送团队完成通知
            if self.notifier_available:
                await self.notifier.notify(
                    "team_completed",
                    source_chat_id=chat_id,
                    message=f"股票分析完成: {symbol}",
                    agents_count=len(agents_used)
                )
            
            return {
                "response": final_report,
                "analysis": analysis_results,
                "stock_symbol": symbol,
                "agents_used": agents_used,
                "status": "completed"
            }
            
        except Exception as e:
            logger.error(f"股票分析处理失败: {e}", exc_info=True)
            
            if self.notifier_available:
                await self.notifier.notify(
                    "team_completed",
                    source_chat_id=chat_id,
                    message=f"分析失败: {str(e)}",
                    agents_count=0
                )
            
            return {
                "response": f"股票分析处理失败: {str(e)}",
                "status": "error",
                "error": str(e)
            }
    
    async def analyze_stock(self, symbol: str, analysis_type: str = "full") -> Dict[str, Any]:
        """直接分析指定股票"""
        # 简化的直接分析流程
        from src.stock_agents.stock_data import get_stock_fetcher
        
        fetcher = get_stock_fetcher()
        data_result = {
            "symbol": symbol,
            "quote": fetcher.get_stock_quote(symbol),
            "history": fetcher.get_stock_history(symbol, "1y"),
            "fundamentals": fetcher.get_stock_fundamentals(symbol),
            "success": True
        }
        
        # 调用核心Agent
        analyses = {}
        
        # 基本面分析
        analyses["fundamental"] = await self.fundamental_analyst_agent(symbol, data_result)
        
        # 技术面分析
        analyses["technical"] = await self.technical_analyst_agent(symbol, data_result)
        
        # 风险评估
        analyses["risk"] = await self.risk_assessor_agent(symbol, data_result)
        
        if analysis_type == "full":
            # 情绪分析
            analyses["sentiment"] = await self.sentiment_analyst_agent(symbol, data_result)
            
            # 行业分析
            analyses["industry"] = await self.industry_research_agent(symbol, data_result)
            
            # 量化分析
            analyses["quant"] = await self.quant_strategist_agent(symbol, data_result)
        
        return {
            "symbol": symbol,
            "analysis_type": analysis_type,
            "timestamp": datetime.now().isoformat(),
            "analyses": analyses
        }
    
    async def coordinator_agent(self, message: str) -> Dict[str, Any]:
        """协调员Agent - 解析用户意图"""
        logger.info(f"协调员解析意图: '{message}'")
        
        # 提取股票代码
        symbol = self._extract_symbol(message)
        
        # 确定分析类型
        analysis_type = "quick"
        if "详细" in message or "深度" in message or "全面" in message:
            analysis_type = "full"
        elif "技术" in message:
            analysis_type = "technical"
        elif "基本面" in message or "财务" in message:
            analysis_type = "fundamental"
        elif "风险" in message:
            analysis_type = "risk"
        
        return {
            "symbol": symbol,
            "analysis_type": analysis_type,
            "user_intent": message,
            "confidence": 0.85
        }
    
    async def data_collector_agent(self, symbol: str) -> Dict[str, Any]:
        """数据收集员Agent - 收集股票相关数据"""
        logger.info(f"数据收集员收集数据: {symbol}")
        
        from src.stock_agents.stock_data import get_stock_fetcher
        
        fetcher = get_stock_fetcher()
        
        # 获取各类数据
        quote = fetcher.get_stock_quote(symbol)
        history = fetcher.get_stock_history(symbol, "1y")
        fundamentals = fetcher.get_stock_fundamentals(symbol)
        
        success = bool(quote)  # 至少需要行情数据
        
        return {
            "symbol": symbol,
            "quote": quote,
            "history": history,
            "fundamentals": fundamentals,
            "success": success,
            "timestamp": datetime.now().isoformat()
        }
    
    async def fundamental_analyst_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """基本面分析师Agent"""
        logger.info(f"基本面分析师分析: {symbol}")
        
        quote = data.get("quote", {})
        fundamentals = data.get("fundamentals", {})
        
        # 简化的基本面分析
        pe_ratio = quote.get("pe_ratio", 0)
        pb_ratio = quote.get("pb_ratio", 0)
        market_cap = quote.get("market_cap", 0)
        
        # 估值评估
        valuation = "合理"
        if pe_ratio > 0:
            if pe_ratio < 15:
                valuation = "低估"
            elif pe_ratio > 30:
                valuation = "高估"
        
        # 财务健康度
        financial_health = "良好"
        if pb_ratio > 0:
            if pb_ratio < 1:
                financial_health = "优秀（破净）"
            elif pb_ratio > 3:
                financial_health = "一般"
        
        return {
            "valuation": valuation,
            "financial_health": financial_health,
            "pe_ratio": pe_ratio,
            "pb_ratio": pb_ratio,
            "market_cap": market_cap,
            "analysis": f"当前PE={pe_ratio:.2f}, PB={pb_ratio:.2f}, 估值{valuation}",
            "confidence": 0.75,
            "recommendation": "持有" if valuation == "合理" else "关注"
        }
    
    async def technical_analyst_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """技术面分析师Agent"""
        logger.info(f"技术面分析师分析: {symbol}")
        
        quote = data.get("quote", {})
        history_df = data.get("history")
        
        if history_df is None or history_df.empty:
            return {
                "trend": "未知",
                "support": None,
                "resistance": None,
                "analysis": "历史数据不足，无法进行技术分析",
                "confidence": 0.3
            }
        
        # 简化的技术分析
        current_price = quote.get("price", 0)
        change_pct = quote.get("change_pct", 0)
        
        # 判断趋势
        if change_pct > 2:
            trend = "强势上涨"
        elif change_pct > 0:
            trend = "小幅上涨"
        elif change_pct < -2:
            trend = "大幅下跌"
        elif change_pct < 0:
            trend = "小幅下跌"
        else:
            trend = "横盘整理"
        
        return {
            "trend": trend,
            "current_price": current_price,
            "change_pct": change_pct,
            "analysis": f"当前价格{current_price:.2f}, 今日涨跌{change_pct:.2f}%, 趋势{trend}",
            "confidence": 0.7,
            "recommendation": "买入" if trend == "强势上涨" else "观望"
        }
    
    async def sentiment_analyst_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """情绪分析师Agent"""
        logger.info(f"情绪分析师分析: {symbol}")
        
        # 简化的情绪分析（实际需要接入新闻/社交媒体数据）
        quote = data.get("quote", {})
        change_pct = quote.get("change_pct", 0)
        volume = quote.get("volume", 0)
        
        # 基于价格变化和成交量的情绪判断
        if change_pct > 5 and volume > 1000000:
            sentiment = "极度乐观"
            score = 90
        elif change_pct > 2:
            sentiment = "乐观"
            score = 70
        elif change_pct < -5:
            sentiment = "极度悲观"
            score = 20
        elif change_pct < -2:
            sentiment = "悲观"
            score = 40
        else:
            sentiment = "中性"
            score = 50
        
        return {
            "sentiment": sentiment,
            "score": score,
            "factors": ["价格变动", "成交量"],
            "analysis": f"市场情绪{sentiment}({score}/100)",
            "confidence": 0.6,
            "recommendation": "关注" if sentiment == "极度乐观" else "正常"
        }
    
    async def industry_research_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """行业研究员Agent"""
        logger.info(f"行业研究员分析: {symbol}")
        
        # 简化的行业分析（实际需要行业数据库）
        quote = data.get("quote", {})
        name = quote.get("name", "")
        
        # 基于股票名称猜测行业
        industry_map = {
            "银行": ["银行", "农商", "工行", "建行", "农行", "中行"],
            "证券": ["证券", "券商", "中信", "华泰", "海通"],
            "保险": ["保险", "平安", "人寿", "太保"],
            "白酒": ["茅台", "五粮液", "泸州", "洋河", "酒", "酿"],
            "医药": ["药", "医疗", "生物", "健康", "医药"],
            "科技": ["科技", "软件", "信息", "电子", "半导体", "芯片"],
            "新能源": ["能源", "光伏", "风电", "电池", "锂电", "新能源"]
        }
        
        industry = "其他"
        for industry_name, keywords in industry_map.items():
            for keyword in keywords:
                if keyword in name:
                    industry = industry_name
                    break
        
        # 行业前景（简化）
        industry_outlook = {
            "银行": "稳定",
            "证券": "周期性",
            "保险": "稳定增长",
            "白酒": "消费升级",
            "医药": "长期增长",
            "科技": "高增长高波动",
            "新能源": "政策驱动",
            "其他": "一般"
        }
        
        outlook = industry_outlook.get(industry, "一般")
        
        return {
            "industry": industry,
            "outlook": outlook,
            "analysis": f"属于{industry}行业，前景{outlook}",
            "confidence": 0.65,
            "recommendation": "重点关注" if industry in ["新能源", "科技", "医药"] else "一般关注"
        }
    
    async def convertible_bond_specialist_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """可转债专家Agent - 整合现有可转债分析功能"""
        logger.info(f"可转债专家分析: {symbol}")
        
        # 检查是否是转债代码
        is_cb = symbol.endswith('.SH') or symbol.endswith('.SZ')
        
        if not is_cb:
            # 如果是股票，查找关联转债
            return {
                "is_convertible_bond": False,
                "analysis": f"{symbol}不是可转债代码",
                "related_bonds": [],
                "confidence": 0.9
            }
        
        # 集成现有可转债分析功能
        try:
            from src.data_fetcher import BondDataFetcher
            fetcher = BondDataFetcher()
            
            # 获取转债数据
            bond_list = fetcher.get_bond_list()
            
            # 查找特定转债
            bond_info = None
            if not bond_list.empty:
                bond_row = bond_list[bond_list['债券代码'] == symbol.replace('.', '')]
                if not bond_row.empty:
                    bond_info = bond_row.iloc[0].to_dict()
            
            if bond_info:
                return {
                    "is_convertible_bond": True,
                    "bond_info": bond_info,
                    "analysis": f"找到转债信息: {bond_info.get('债券简称', '未知')}",
                    "confidence": 0.85
                }
            else:
                return {
                    "is_convertible_bond": True,
                    "analysis": f"未找到转债{symbol}的详细信息",
                    "confidence": 0.5
                }
                
        except Exception as e:
            logger.error(f"可转债分析失败: {e}")
            return {
                "is_convertible_bond": False,
                "analysis": f"可转债分析失败: {str(e)}",
                "confidence": 0.3
            }
    
    async def quant_strategist_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """量化策略师Agent"""
        logger.info(f"量化策略师分析: {symbol}")
        
        quote = data.get("quote", {})
        history_df = data.get("history")
        
        if history_df is None or history_df.empty:
            return {
                "quant_signals": [],
                "analysis": "历史数据不足，无法进行量化分析",
                "confidence": 0.3
            }
        
        # 简化的量化信号
        current_price = quote.get("price", 0)
        
        # 计算简单指标
        signals = []
        
        # 价格位置（假设有历史数据）
        if '收盘' in history_df.columns:
            avg_price = history_df['收盘'].mean()
            if current_price < avg_price * 0.9:
                signals.append("价格低于历史均值10%")
            elif current_price > avg_price * 1.1:
                signals.append("价格高于历史均值10%")
        
        # 波动率（简化）
        if len(history_df) > 20 and '收盘' in history_df.columns:
            recent_prices = history_df['收盘'].tail(20)
            volatility = recent_prices.std() / recent_prices.mean()
            if volatility > 0.03:
                signals.append("近期波动率较高")
            elif volatility < 0.01:
                signals.append("近期波动率较低")
        
        return {
            "quant_signals": signals,
            "signal_count": len(signals),
            "analysis": f"检测到{len(signals)}个量化信号: {', '.join(signals) if signals else '无显著信号'}",
            "confidence": 0.7,
            "recommendation": "关注" if signals else "正常"
        }
    
    async def risk_assessor_agent(self, symbol: str, data: Dict) -> Dict[str, Any]:
        """风险评估师Agent"""
        logger.info(f"风险评估师分析: {symbol}")
        
        quote = data.get("quote", {})
        change_pct = quote.get("change_pct", 0)
        pe_ratio = quote.get("pe_ratio", 0)
        
        # 风险评估逻辑
        risk_score = 50  # 基础分
        
        # 价格波动风险
        if abs(change_pct) > 5:
            risk_score += 20
        elif abs(change_pct) > 2:
            risk_score += 10
        
        # 估值风险
        if pe_ratio > 50:
            risk_score += 20
        elif pe_ratio > 30:
            risk_score += 10
        elif pe_ratio < 0:  # 亏损
            risk_score += 15
        
        # 风险等级
        if risk_score >= 70:
            risk_level = "高风险"
        elif risk_score >= 50:
            risk_level = "中风险"
        else:
            risk_level = "低风险"
        
        return {
            "risk_score": min(risk_score, 100),
            "risk_level": risk_level,
            "factors": ["价格波动", "估值水平"],
            "analysis": f"风险评估: {risk_level}({risk_score}/100)",
            "confidence": 0.8,
            "recommendation": "谨慎" if risk_level == "高风险" else "正常"
        }
    
    def _extract_symbol(self, text: str) -> str:
        """从文本中提取股票代码"""
        logger.info(f"提取股票代码，输入文本: {text}")
        
        # A股代码模式 (6位数字)
        match = re.search(r'(\d{6})', text)
        if match:
            code = match.group(1)
            # 判断市场
            if code.startswith('60'):
                return f"{code}.SH"
            elif code.startswith('00') or code.startswith('30'):
                return f"{code}.SZ"
            elif code.startswith('68'):
                return f"{code}.SH"  # 科创板
            else:
                return code
        
        # 港股代码模式 (5位数字)
        match = re.search(r'(\d{5})', text)
        if match:
            return f"{match.group(1)}.HK"
        
        # 常见股票名称映射
        name_map = {
            "贵州茅台": "600519.SH",
            "茅台": "600519.SH",
            "腾讯": "00700.HK",
            "腾讯控股": "00700.HK",
            "阿里巴巴": "09988.HK",
            "阿里": "09988.HK",
            "美团": "03690.HK",
            "京东": "09618.HK",
            "小米": "01810.HK",
            "宁德时代": "300750.SZ",
            "宁德": "300750.SZ",
            "比亚迪": "002594.SZ",
            "平安": "601318.SH",
            "中国平安": "601318.SH",
            "招商银行": "600036.SH",
            "招行": "600036.SH",
            "万科": "000002.SZ",
            "格力": "000651.SZ",
            "格力电器": "000651.SZ",
            "美的": "000333.SZ",
            "美的集团": "000333.SZ",
            "五粮液": "000858.SZ"
        }
        
        for name, code in name_map.items():
            if name in text:
                logger.info(f"名称匹配: '{name}' -> {code}")
                return code
        
        # 默认返回一个常见股票
        logger.info("未匹配到股票代码，返回默认贵州茅台")
        return "600519.SH"
    
    async def _generate_final_report(self, symbol: str, message: str, intent: Dict, 
                                   data: Dict, analyses: Dict, agents_used: List[str]) -> str:
        """生成最终分析报告"""
        logger.info(f"生成最终报告: {symbol}")
        
        quote = data.get("quote", {})
        name = quote.get("name", symbol)
        price = quote.get("price", 0)
        change_pct = quote.get("change_pct", 0)
        
        # 获取各Agent的关键结论
        fundamental = analyses.get("fundamental_analyst", {})
        technical = analyses.get("technical_analyst", {})
        risk = analyses.get("risk_assessor", {})
        sentiment = analyses.get("sentiment_analyst", {})
        industry = analyses.get("industry_researcher", {})
        quant = analyses.get("quant_strategist", {})
        cb = analyses.get("convertible_bond_specialist", {})
        
        # 构建报告
        report = f"""
📊 股票分析报告：{name} ({symbol})
========================================

📈 行情概览
----------
- 当前价格：¥{price:.2f}
- 今日涨跌：{change_pct:+.2f}%
- 分析时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

🔍 分析师团队 ({len(agents_used)}位专家)
----------
{', '.join([a.replace('_', ' ').title() for a in agents_used])}

📋 综合分析
----------
"""
        
        # 基本面分析
        if fundamental:
            report += f"""
💼 基本面分析
- 估值水平：{fundamental.get('valuation', '未知')}
- 财务健康：{fundamental.get('financial_health', '未知')}
- PE比率：{fundamental.get('pe_ratio', 0):.2f}
- PB比率：{fundamental.get('pb_ratio', 0):.2f}
- 建议：{fundamental.get('recommendation', '未知')}
"""
        
        # 技术面分析
        if technical:
            report += f"""
📈 技术面分析
- 当前趋势：{technical.get('trend', '未知')}
- 技术信号：{technical.get('analysis', '无')}
- 建议：{technical.get('recommendation', '未知')}
"""
        
        # 风险评估
        if risk:
            report += f"""
⚠️ 风险评估
- 风险等级：{risk.get('risk_level', '未知')}
- 风险分数：{risk.get('risk_score', 0)}/100
- 建议：{risk.get('recommendation', '未知')}
"""
        
        # 情绪分析
        if sentiment:
            report += f"""
😊 市场情绪
- 情绪状态：{sentiment.get('sentiment', '未知')}
- 情绪分数：{sentiment.get('score', 0)}/100
"""
        
        # 行业分析
        if industry:
            report += f"""
🏢 行业分析
- 所属行业：{industry.get('industry', '未知')}
- 行业前景：{industry.get('outlook', '未知')}
"""
        
        # 量化分析
        if quant:
            report += f"""
🧮 量化分析
- 检测信号：{quant.get('signal_count', 0)}个
- 信号详情：{quant.get('analysis', '无显著信号')}
"""
        
        # 可转债分析
        if cb and cb.get('is_convertible_bond', False):
            report += f"""
💎 可转债分析
- 转债状态：是
- 分析结果：{cb.get('analysis', '无')}
"""
        
        report += """
----------------------------------------
📝 综合建议
----------
"""
        
        # 生成综合建议
        recommendations = []
        
        if fundamental.get('recommendation'):
            recommendations.append(f"基本面：{fundamental['recommendation']}")
        if technical.get('recommendation'):
            recommendations.append(f"技术面：{technical['recommendation']}")
        if risk.get('recommendation'):
            recommendations.append(f"风险：{risk['recommendation']}")
        
        if recommendations:
            report += "\n".join([f"- {r}" for r in recommendations])
        else:
            report += "- 暂无明确建议"
        
        report += """

⚠️ 风险提示
----------
本分析基于公开数据，仅供参考。
实际投资请咨询专业财务顾问，注意风险控制。

🔧 分析配置
----------
- 架构：9-Agent轻量级团队
- 数据源：efinance (A股/港股通)
- 分析深度：{analysis_type}
- 置信度：平均{confidence:.0f}%
""".format(
    analysis_type=intent.get('analysis_type', 'full'),
    confidence=sum([
        fundamental.get('confidence', 0),
        technical.get('confidence', 0),
        risk.get('confidence', 0)
    ]) / 3 * 100 if fundamental and technical and risk else 70
)
        
        return report.strip()