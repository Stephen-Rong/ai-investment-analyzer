// web/config.js - 统一API配置
const API_CONFIG = {
    STOCKS: {
        BASE: 'http://localhost:8081',
        CHAT: 'http://localhost:8081/api/stock-agents/chat',
        CHAT_START: 'http://localhost:8081/api/stock-agents/chat/start',
        CHAT_STATUS: (sessionId) => `http://localhost:8081/api/stock-agents/chat/status/${sessionId}`,
        ANALYSIS: (symbol) => `http://localhost:8081/api/stock-agents/analysis/${symbol}`,
        HEALTH: 'http://localhost:8081/health',
        WATCHLIST: 'http://localhost:8081/api/stock-agents/watchlist',
        NEWS: 'http://localhost:8081/api/stock-agents/news'
    },
    BONDS: {
        BASE: 'http://localhost:8082',
        HEALTH: 'http://localhost:8082/health',
        STRATEGY: (name) => `http://localhost:8082/api/strategies/${name}`
    }
};

const SERVICE_CONFIG = {
    STOCKS: 'http://localhost:8081',
    BONDS: 'http://localhost:8082'
};

const AGENT_NAMES = {
    'coordinator': '协调器',
    'data_collector': '数据收集',
    'fundamental_analyst': '基本面分析',
    'technical_analyst': '技术分析',
    'sentiment_analyst': '情绪分析',
    'industry_researcher': '行业研究',
    'macro_analyst': '宏观分析',
    'quant_strategist': '量化策略',
    'risk_assessor': '风险评估',
    'reporter': '综合报告'
};
