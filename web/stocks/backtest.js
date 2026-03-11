// backtest.js - 量化回测页面脚本

console.log('backtest.js loaded');

document.addEventListener('DOMContentLoaded', function() {
    console.log('DOM ready, initializing...');
    initWeightSliders();
    initStrategyType();
    initAdvancedOptions();
    initRunButton();
    initWatchlistButton();
    initRetryButton();
    console.log('All initializers called');
});

// 权重滑块
function initWeightSliders() {
    const sliders = ['value', 'momentum', 'quality', 'growth', 'sentiment'];
    
    sliders.forEach(type => {
        const slider = document.getElementById(`weight-${type}`);
        const valueDisplay = slider.parentElement.querySelector('.weight-value');
        
        if (slider && valueDisplay) {
            slider.addEventListener('input', function() {
                valueDisplay.textContent = this.value + '%';
                updateTotalWeight();
            });
        }
    });
}

// 策略配置数据
const STRATEGY_INFO = {
    multi_factor: {
        name: '多因子策略',
        desc: '综合多个因子进行选股，分散风险，捕捉多重收益来源',
        scenario: '各种市场环境，适合追求稳健收益的投资者',
        weights: { value: 20, momentum: 20, quality: 20, growth: 20, sentiment: 20 }
    },
    momentum: {
        name: '动量策略',
        desc: '基于价格动量因子，强者恒强，追涨杀跌',
        scenario: '趋势明显的牛市或熊市，高波动市场',
        weights: { value: 0, momentum: 80, quality: 10, growth: 10, sentiment: 0 }
    },
    value: {
        name: '价值策略',
        desc: '基于估值因子寻找低估股票，买入被市场低估的优质资产',
        scenario: '熊市或震荡市，适合价值投资者',
        weights: { value: 80, momentum: 0, quality: 10, growth: 0, sentiment: 10 }
    },
    quality: {
        name: '质量策略',
        desc: '基于公司质量因子选股，投资财务稳健、盈利能力强的优质公司',
        scenario: '长期投资，经济下行期',
        weights: { value: 10, momentum: 0, quality: 60, growth: 10, sentiment: 20 }
    },
    growth: {
        name: '成长策略',
        desc: '基于成长因子选股，投资高增长公司',
        scenario: '经济扩张期，新兴行业',
        weights: { value: 0, momentum: 10, quality: 10, growth: 70, sentiment: 10 }
    }
};

// 更新总权重显示
function updateTotalWeight() {
    const sliders = ['value', 'momentum', 'quality', 'growth', 'sentiment'];
    let total = 0;
    
    sliders.forEach(type => {
        const slider = document.getElementById(`weight-${type}`);
        if (slider) {
            total += parseInt(slider.value);
        }
    });
    
    const totalDisplay = document.getElementById('weight-total');
    const weightError = document.getElementById('weight-error');
    const currentWeightSpan = document.getElementById('current-weight');
    const runBtn = document.getElementById('run-backtest-btn');
    const strategyType = document.getElementById('strategy-type').value;
    const isMultiFactor = strategyType === 'multi_factor';
    
    if (totalDisplay) {
        totalDisplay.textContent = total + '%';
        
        if (isMultiFactor) {
            // 多因子策略：权重必须为100%
            if (total === 100) {
                totalDisplay.className = 'weight-total ok';
                if (weightError) weightError.style.display = 'none';
                if (runBtn) runBtn.disabled = false;
            } else {
                totalDisplay.className = 'weight-total error';
                if (weightError) {
                    if (currentWeightSpan) currentWeightSpan.textContent = total;
                    weightError.style.display = 'block';
                }
                if (runBtn) runBtn.disabled = true;
            }
        } else {
            // 其他策略：显示权重分配但不强制要求100%
            totalDisplay.className = 'weight-total';
            if (weightError) weightError.style.display = 'none';
            if (runBtn) runBtn.disabled = false;
        }
    }
}

// 更新策略说明
function updateStrategyDescription(strategyType) {
    const info = STRATEGY_INFO[strategyType];
    const descDiv = document.getElementById('strategy-description');
    
    if (info && descDiv) {
        descDiv.innerHTML = `
            <div class="strategy-name">${info.name}</div>
            <div class="strategy-desc">${info.desc}</div>
            <div class="strategy-scenario"><strong>适用场景：</strong>${info.scenario}</div>
        `;
        
        // 如果是多因子策略，设置默认权重
        if (strategyType === 'multi_factor') {
            const sliders = ['value', 'momentum', 'quality', 'growth', 'sentiment'];
            sliders.forEach(type => {
                const slider = document.getElementById(`weight-${type}`);
                if (slider) {
                    slider.value = info.weights[type];
                    const valueDisplay = slider.parentElement.querySelector('.weight-value');
                    if (valueDisplay) {
                        valueDisplay.textContent = info.weights[type] + '%';
                    }
                }
            });
            updateTotalWeight();
        }
    }
}

// 策略类型选择
function initStrategyType() {
    const strategySelect = document.getElementById('strategy-type');
    
    if (strategySelect) {
        // 初始化显示
        updateStrategyDescription(strategySelect.value);
        updateTotalWeight();
        
        strategySelect.addEventListener('change', function() {
            updateStrategyDescription(this.value);
            updateTotalWeight();
        });
    }
}

// 高级选项
function initAdvancedOptions() {
    const collapsible = document.querySelector('.collapsible');
    const advancedContent = document.querySelector('.advanced-content');
    
    if (collapsible && advancedContent) {
        collapsible.addEventListener('click', function() {
            const isHidden = advancedContent.style.display === 'none';
            advancedContent.style.display = isHidden ? 'block' : 'none';
            collapsible.textContent = isHidden ? '高级选项 ▲' : '高级选项 ▼';
        });
    }
}

// 运行回测按钮
function initRunButton() {
    const runBtn = document.getElementById('run-backtest-btn');
    
    if (runBtn) {
        runBtn.addEventListener('click', runBacktest);
    }
}

// 从自选股添加
function initWatchlistButton() {
    const addBtn = document.getElementById('add-from-watchlist');
    
    if (addBtn) {
        addBtn.addEventListener('click', addFromWatchlist);
    }
}

// 重试按钮
function initRetryButton() {
    const retryBtn = document.getElementById('retry-btn');
    
    if (retryBtn) {
        retryBtn.addEventListener('click', runBacktest);
    }
}

// 从自选股添加股票
async function addFromWatchlist() {
    try {
        const response = await fetch(SERVICE_CONFIG.STOCKS + '/api/stock-agents/watchlist');
        const data = await response.json();
        
        if (data.watchlist && data.watchlist.length > 0) {
            const symbolTextarea = document.getElementById('symbol-list');
            const existingSymbols = symbolTextarea.value.split('\n').map(s => s.trim()).filter(s => s);
            
            data.watchlist.forEach(stock => {
                const symbol = stock.symbol;
                if (!existingSymbols.includes(symbol)) {
                    existingSymbols.push(symbol);
                }
            });
            
            symbolTextarea.value = existingSymbols.join('\n');
            showToast('已添加 ' + data.watchlist.length + ' 只自选股');
        } else {
            showToast('自选股为空', 'warning');
        }
    } catch (error) {
        console.error('获取自选股失败:', error);
        showToast('获取自选股失败', 'error');
    }
}

// 运行回测
async function runBacktest() {
    const runBtn = document.getElementById('run-backtest-btn');
    
    // 检查按钮是否被禁用
    if (runBtn && runBtn.disabled) {
        const strategyType = document.getElementById('strategy-type').value;
        if (strategyType === 'multi_factor') {
            showToast('多因子策略权重必须等于100%', 'warning');
        }
        return;
    }
    
    const symbolListText = document.getElementById('symbol-list').value.trim();
    
    if (!symbolListText) {
        showToast('请输入股票代码', 'warning');
        return;
    }
    
    // 解析股票列表
    const symbols = symbolListText.split('\n')
        .map(s => s.trim())
        .filter(s => s);
    
    if (symbols.length === 0) {
        showToast('请输入有效的股票代码', 'warning');
        return;
    }
    
    // 验证多因子策略权重
    const strategyType = document.getElementById('strategy-type').value;
    if (strategyType === 'multi_factor') {
        const sliders = ['value', 'momentum', 'quality', 'growth', 'sentiment'];
        let total = 0;
        sliders.forEach(type => {
            const slider = document.getElementById(`weight-${type}`);
            if (slider) total += parseInt(slider.value);
        });
        if (total !== 100) {
            showToast('多因子策略权重必须等于100%', 'warning');
            return;
        }
    }
    
    // 获取配置
    const config = {
        top_n: parseInt(document.getElementById('config-top-n').value) || 10,
        position_ratio: parseInt(document.getElementById('config-position').value) / 100 || 0.3,
        rebalance_period: parseInt(document.getElementById('config-rebalance').value) || 20,
        cost_rate: parseInt(document.getElementById('config-cost').value) / 1000 || 0.001,
        initial_cash: parseInt(document.getElementById('config-capital').value) || 1000000
    };
    
    // 权重配置
    let factorWeights = null;
    if (strategyType === 'multi_factor') {
        factorWeights = {
            value: parseInt(document.getElementById('weight-value').value) / 100,
            momentum: parseInt(document.getElementById('weight-momentum').value) / 100,
            quality: parseInt(document.getElementById('weight-quality').value) / 100,
            growth: parseInt(document.getElementById('weight-growth').value) / 100,
            sentiment: parseInt(document.getElementById('weight-sentiment').value) / 100
        };
    }
    
    console.log('===== 回测请求参数 =====');
    console.log('strategy_type:', strategyType);
    console.log('factor_weights:', factorWeights);
    console.log('symbol_list:', symbols);
    
    // 显示进度条
    showProgress();
    
    // 禁用按钮
    runBtn.disabled = true;
    runBtn.textContent = '回测中...';
    
    // 发送请求
    try {
        const response = await fetch(SERVICE_CONFIG.STOCKS + '/api/stock-agents/backtest/run', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                symbol_list: symbols,
                strategy_type: strategyType,
                factor_weights: factorWeights,
                config: config,
                benchmark: document.getElementById('benchmark').value || '000300'
            })
        });
        
        if (!response.ok) {
            throw new Error('请求失败: ' + response.status);
        }
        
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        
        while (true) {
            const { done, value } = await reader.read();
            if (done) {
                // 处理剩余buffer
                if (buffer.trim()) {
                    processLine(buffer);
                }
                break;
            }
            
            // 解码并追加到buffer
            buffer += decoder.decode(value, {stream: true});
            
            // 按行分割，处理每一行
            const lines = buffer.split('\n');
            // 保留最后一行（可能不完整）
            buffer = lines.pop();
            
            for (const line of lines) {
                processLine(line);
            }
        }
    } catch (error) {
        console.error('回测失败:', error);
        showError(error.message);
    } finally {
        runBtn.disabled = false;
        runBtn.textContent = '开始回测';
    }
}

// 处理单行SSE数据
function processLine(line) {
    line = line.trim();
    if (!line) return;
    
    // 处理 data: 前缀
    if (line.startsWith('data: ')) {
        const dataStr = line.slice(6);
        try {
            const event = JSON.parse(dataStr);
            handleSSEEvent(event);
        } catch (e) {
            console.error('解析SSE事件失败:', e, 'raw:', dataStr);
        }
    } else if (line.startsWith('data:')) {
        // 处理 data:xxx (没有空格的情况)
        const dataStr = line.slice(5);
        try {
            const event = JSON.parse(dataStr);
            handleSSEEvent(event);
        } catch (e) {
            console.error('解析SSE事件失败:', e, 'raw:', dataStr);
        }
    }
}

// 处理SSE事件
function handleSSEEvent(event) {
    console.log('SSE事件:', event);
    
    if (event.event === 'error') {
        showError(event.message || '发生错误');
        return;
    }
    
    if (event.event === 'progress') {
        updateProgress(event.data, event.progress, event.message);
    }
    
    if (event.event === 'complete') {
        showResult(event.result);
    }
}

// 显示进度条
function showProgress() {
    document.getElementById('initial-state').style.display = 'none';
    document.getElementById('error-state').style.display = 'none';
    document.getElementById('result-section').style.display = 'none';
    document.getElementById('progress-section').style.display = 'block';
}

// 更新进度
function updateProgress(step, progress, message) {
    const progressFill = document.getElementById('progress-fill');
    const progressText = document.getElementById('progress-text');
    const progressPercent = document.getElementById('progress-percent');
    
    if (progressFill) {
        progressFill.style.width = progress + '%';
    }
    
    if (progressText) {
        progressText.textContent = message || '处理中...';
    }
    
    if (progressPercent) {
        progressPercent.textContent = progress + '%';
    }
    
    // 更新步骤状态
    const steps = document.querySelectorAll('.progress-steps .step');
    const stepOrder = ['starting', 'fetching_data', 'calculating_factors', 'running_backtest', 'calculating_performance', 'analyzing'];
    const currentIndex = stepOrder.indexOf(step);
    
    steps.forEach((el, index) => {
        if (index < currentIndex) {
            el.classList.add('completed');
            el.classList.remove('active');
        } else if (index === currentIndex) {
            el.classList.add('active');
            el.classList.remove('completed');
        } else {
            el.classList.remove('active', 'completed');
        }
    });
}

// 显示结果
function showResult(result) {
    document.getElementById('progress-section').style.display = 'none';
    document.getElementById('initial-state').style.display = 'none';
    document.getElementById('error-state').style.display = 'none';
    document.getElementById('result-section').style.display = 'block';
    
    // 更新指标
    const perf = result.performance || {};
    const returns = perf.returns || {};
    const risk = perf.risk || {};
    const riskAdjusted = perf.risk_adjusted || {};
    
    updateMetric('metric-return', returns.total_return, '%', true);
    updateMetric('metric-annual', returns.annualized_return, '%', true);
    updateMetric('metric-drawdown', risk.max_drawdown, '%', true, true);
    updateMetric('metric-sharpe', riskAdjusted.sharpe_ratio, '', false);
    
    // 更新统计
    const backtest = result.backtest || {};
    document.getElementById('stat-capital').textContent = formatNumber(backtest.initial_capital);
    document.getElementById('stat-final').textContent = formatNumber(backtest.final_value);
    document.getElementById('stat-trades').textContent = backtest.total_trades || 0;
    document.getElementById('stat-stocks').textContent = result.data_fetched || 0;
    
    // 更新分析报告
    const analysisReport = document.getElementById('analysis-report');
    if (result.analysis) {
        analysisReport.textContent = result.analysis;
    } else {
        analysisReport.textContent = '暂无分析报告';
    }
    
    // 更新持仓
    const positionsList = document.getElementById('positions-list');
    const positions = result.positions || {};
    
    if (Object.keys(positions).length > 0) {
        let html = '';
        for (const [symbol, pos] of Object.entries(positions)) {
            html += `
                <div class="position-item">
                    <span class="position-symbol">${symbol}</span>
                    <span class="position-shares">${pos.shares || 0}股</span>
                </div>
            `;
        }
        positionsList.innerHTML = html;
    } else {
        positionsList.innerHTML = '<div class="empty-hint">暂无持仓</div>';
    }
    
    showToast('回测完成！');
}

// 显示错误
function showError(message) {
    document.getElementById('progress-section').style.display = 'none';
    document.getElementById('initial-state').style.display = 'none';
    document.getElementById('result-section').style.display = 'none';
    document.getElementById('error-state').style.display = 'flex';
    
    const errorMessage = document.getElementById('error-message');
    if (errorMessage) {
        errorMessage.textContent = message;
    }
}

// 更新指标显示
function updateMetric(elementId, value, suffix, isPercent, isNegative = false) {
    const element = document.getElementById(elementId);
    if (!element) return;
    
    if (value === undefined || value === null || isNaN(value)) {
        element.textContent = '--';
        element.className = 'metric-value';
        return;
    }
    
    let displayValue;
    if (isPercent) {
        displayValue = (value * 100).toFixed(2) + suffix;
    } else {
        displayValue = value.toFixed(2) + suffix;
    }
    
    element.textContent = displayValue;
    
    if (isNegative) {
        element.className = 'metric-value negative';
    } else if (value > 0) {
        element.className = 'metric-value positive';
    } else if (value < 0) {
        element.className = 'metric-value negative';
    } else {
        element.className = 'metric-value';
    }
}

// 格式化数字
function formatNumber(num) {
    if (num === undefined || num === null) return '--';
    return new Intl.NumberFormat('zh-CN').format(num);
}

// 显示提示
function showToast(message, type = 'info') {
    const container = document.querySelector('.toast-container');
    if (!container) return;
    
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    
    setTimeout(() => {
        toast.classList.add('hiding');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}
