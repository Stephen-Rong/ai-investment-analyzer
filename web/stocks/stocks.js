let currentSymbol = null;
let currentSessionId = null;
let pollInterval = null;

function startAnalysis() {
    const input = document.getElementById('stock-input');
    const btn = document.getElementById('analyze-btn');
    const inputValue = input.value.trim();
    
    if (!inputValue) {
        alert('请输入股票代码或名称');
        return;
    }
    
    // 获取选择的分析模式
    const modeRadio = document.querySelector('input[name="analysis-mode"]:checked');
    const mode = modeRadio ? modeRadio.value : 'quick';
    const modeLabels = {
        'quick': '快速分析',
        'simple': '简单分析',
        'detailed': '详细分析',
        'deep': '深入分析'
    };
    const modeTimes = {
        'quick': '约4分钟',
        'simple': '约6分钟',
        'detailed': '约8分钟',
        'deep': '约10分钟'
    };
    
    // 禁用输入和按钮
    input.disabled = true;
    btn.disabled = true;
    btn.textContent = '分析中...';
    
    document.getElementById('progress-section').style.display = 'block';
    document.getElementById('result-section').style.display = 'none';
    document.getElementById('progress-text').textContent = `正在启动${modeLabels[mode]}... (${modeTimes[mode]})`;
    document.getElementById('progress-fill').style.width = '5%';
    document.getElementById('agent-progress').innerHTML = '';
    
    // 构建消息
    const message = `${modeLabels[mode]}模式分析${inputValue}`;
    
    // 启动分析任务
    fetch(`${API_CONFIG.STOCKS.CHAT_START}`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            message: message,
            mode: mode
        })
    })
    .then(response => response.json())
    .then(data => {
        console.log('分析任务启动:', data);
        currentSessionId = data.session_id;
        
        document.getElementById('progress-text').textContent = `${modeLabels[mode]}进行中... (每10秒更新)`;
        
        // 开始轮询
        startPolling();
    })
    .catch(error => {
        console.error('启动分析失败:', error);
        document.getElementById('progress-text').textContent = `启动失败: ${error.message}`;
        input.disabled = false;
        btn.disabled = false;
        btn.textContent = '开始分析';
    });
}

function startPolling() {
    if (pollInterval) {
        clearInterval(pollInterval);
    }
    
    // 每10秒轮询一次
    pollInterval = setInterval(() => {
        if (!currentSessionId) return;
        
        fetch(`${API_CONFIG.STOCKS.CHAT_STATUS(currentSessionId)}`)
            .then(response => response.json())
            .then(data => {
                console.log('轮询状态:', data);
                handlePollStatus(data);
            })
            .catch(error => {
                console.error('轮询失败:', error);
            });
    }, 10000); // 10秒
    
    // 立即查询一次
    fetch(`${API_CONFIG.STOCKS.CHAT_STATUS(currentSessionId)}`)
        .then(response => response.json())
        .then(data => handlePollStatus(data))
        .catch(error => console.error('初始查询失败:', error));
}

function handlePollStatus(data) {
    if (data.status === 'not_found') {
        document.getElementById('progress-text').textContent = '未找到分析任务';
        return;
    }
    
    if (data.status === 'error') {
        stopPolling();
        document.getElementById('progress-text').textContent = `分析出错: ${data.error || '未知错误'}`;
        document.getElementById('stock-input').disabled = false;
        document.getElementById('analyze-btn').disabled = false;
        document.getElementById('analyze-btn').textContent = '开始分析';
        return;
    }
    
    if (data.status === 'running') {
        // 更新进度
        const progress = data.progress || 0;
        const completed = data.completed_agents || 0;
        const total = data.total_agents || 4;
        
        document.getElementById('progress-fill').style.width = `${progress}%`;
        document.getElementById('progress-text').textContent = 
            `分析进行中... (${completed}/${total}个Agent已完成)`;
        
        // 显示已完成的Agent
        if (data.completed_agents && Array.isArray(data.completed_agents)) {
            data.completed_agents.forEach(agent => {
                addAgentProgress(agent, AGENT_NAMES[agent] || agent);
            });
        }
    }
    
    if (data.status === 'completed') {
        stopPolling();
        
        currentSymbol = data.stock_symbol;
        
        // 保存结果到 sessionStorage
        if (data.agent_outputs) {
            const reportData = {
                symbol: data.stock_symbol,
                agents: data.agent_outputs,
                timestamp: Date.now()
            };
            sessionStorage.setItem(`report_${data.stock_symbol}`, JSON.stringify(reportData));
        }
        
        showResult({
            stock_symbol: data.stock_symbol,
            agent_outputs: data.agent_outputs
        });
    }
}

function stopPolling() {
    if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
    }
}

function addAgentProgress(agent, name) {
    const container = document.getElementById('agent-progress');
    const existing = document.getElementById(`agent-${agent}`);
    
    if (!existing) {
        const div = document.createElement('div');
        div.id = `agent-${agent}`;
        div.style.padding = '5px 10px';
        div.style.margin = '5px 0';
        div.style.background = 'rgba(74, 222, 128, 0.2)';
        div.style.borderRadius = '5px';
        div.innerHTML = `<span>✓ ${name}</span>`;
        container.appendChild(div);
    }
}

function showResult(data) {
    const input = document.getElementById('stock-input');
    const btn = document.getElementById('analyze-btn');
    
    document.getElementById('progress-section').style.display = 'none';
    document.getElementById('result-section').style.display = 'block';
    
    const symbol = data.stock_symbol || '未知';
    const summary = `分析完成！股票代码: ${symbol}`;
    
    document.getElementById('result-summary').innerHTML = `
        <strong>${summary}</strong><br>
        <small>共完成 ${Object.keys(data.agent_outputs || {}).length} 个分析模块</small>
    `;
    
    // 重新启用输入
    input.disabled = false;
    btn.disabled = false;
    btn.textContent = '开始分析';
}

function viewReport() {
    if (currentSymbol) {
        window.open(`report.html?symbol=${currentSymbol}`, '_blank');
    } else {
        alert('没有可查看的报告');
    }
}

function resetAnalysis() {
    stopPolling();
    
    document.getElementById('result-section').style.display = 'none';
    document.getElementById('progress-section').style.display = 'none';
    document.getElementById('agent-progress').innerHTML = '';
    document.getElementById('stock-input').value = '';
    document.getElementById('stock-input').disabled = false;
    document.getElementById('analyze-btn').disabled = false;
    document.getElementById('analyze-btn').textContent = '开始分析';
    currentSymbol = null;
    currentSessionId = null;
}