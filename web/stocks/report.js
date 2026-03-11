const AGENT_ORDER = [
    'reporter',
    'fundamental_analyst',
    'technical_analyst',
    'risk_assessor',
    'quant_strategist',
    'sentiment_analyst',
    'industry_researcher',
    'macro_analyst',
    'data_collector'
];

document.addEventListener('DOMContentLoaded', function() {
    const symbol = getUrlParam('symbol');
    if (!symbol) {
        showError('error-container', '缺少股票代码参数');
        document.getElementById('loading').style.display = 'none';
        return;
    }
    
    loadReport(symbol);
});

async function loadReport(symbol) {
    // 首先尝试从 sessionStorage 读取
    const stored = sessionStorage.getItem(`report_${symbol}`);
    if (stored) {
        try {
            const data = JSON.parse(stored);
            console.log('从sessionStorage加载:', data);
            renderReport(data);
            return;
        } catch (e) {
            console.error('解析sessionStorage数据失败:', e);
        }
    }
    
    // 如果sessionStorage没有，从API读取
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.ANALYSIS(symbol)}`);
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        renderReport(data);
        
    } catch (error) {
        console.error('Load report error:', error);
        showError('error-container', `加载报告失败: ${error.message}<br>请先完成股票分析`);
        document.getElementById('loading').style.display = 'none';
    }
}

function renderReport(data) {
    document.getElementById('loading').style.display = 'none';
    document.getElementById('report-container').style.display = 'block';
    
    const symbol = data.symbol || '未知';
    document.getElementById('report-title').textContent = `${symbol} 投资分析报告`;
    document.getElementById('report-subtitle').textContent = `生成时间: ${new Date().toLocaleString()}`;
    
    const agents = data.agents || {};
    const tabsContainer = document.getElementById('tabs');
    const contentsContainer = document.getElementById('tab-contents');
    
    tabsContainer.innerHTML = '';
    contentsContainer.innerHTML = '';
    
    let isFirst = true;
    
    AGENT_ORDER.forEach(agentKey => {
        const agentData = agents[agentKey];
        const output = agentData ? (agentData.output || agentData.result || agentData) : null;
        
        if (output) {
            const agentName = AGENT_NAMES[agentKey] || agentKey;
            
            const tabBtn = document.createElement('button');
            tabBtn.className = `tab-btn ${isFirst ? 'active' : ''}`;
            tabBtn.textContent = agentName;
            tabBtn.onclick = () => switchTab(agentKey);
            tabsContainer.appendChild(tabBtn);
            
            const content = document.createElement('div');
            content.id = `tab-${agentKey}`;
            content.className = `tab-content ${isFirst ? 'active' : ''}`;
            content.innerHTML = `
                <div class="report-section">
                    <div class="report-content">${formatMarkdown(output)}</div>
                </div>
            `;
            contentsContainer.appendChild(content);
            
            isFirst = false;
        }
    });
    
    if (isFirst) {
        showError('error-container', '没有可显示的分析内容');
    }
}

function switchTab(agentKey) {
    document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.classList.remove('active'));
    
    event.target.classList.add('active');
    document.getElementById(`tab-${agentKey}`).classList.add('active');
}