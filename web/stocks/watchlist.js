document.addEventListener('DOMContentLoaded', function() {
    loadWatchlist();
    loadKeywords();
});

async function loadWatchlist() {
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}`);
        const data = await response.json();
        
        renderWatchlist(data.watchlist || []);
        renderIndustries(data.industries || []);
        
    } catch (error) {
        console.error('Load watchlist error:', error);
        showError('watchlist-body', `加载失败: ${error.message}`);
    }
}

async function loadKeywords() {
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}/keywords`);
        const keywords = await response.json();
        renderKeywords(keywords);
    } catch (error) {
        console.error('Load keywords error:', error);
    }
}

function renderWatchlist(watchlist) {
    const tbody = document.getElementById('watchlist-body');
    
    if (watchlist.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" style="text-align: center; color: #a0a0a0;">暂无自选股</td></tr>';
        return;
    }
    
    tbody.innerHTML = watchlist.map(stock => `
        <tr>
            <td>${stock.symbol || '-'}</td>
            <td>${stock.name || '-'}</td>
            <td>${getMarketName(stock.market)}</td>
            <td>
                <button class="btn btn-secondary" style="padding: 6px 12px; font-size: 0.85rem;" 
                        onclick="removeStock('${stock.symbol}')">删除</button>
            </td>
        </tr>
    `).join('');
}

function renderIndustries(industries) {
    const container = document.getElementById('industries-container');
    
    if (industries.length === 0) {
        container.innerHTML = '<span style="color: #a0a0a0;">暂无关注行业</span>';
        return;
    }
    
    container.innerHTML = industries.map(industry => `
        <span style="background: rgba(102, 126, 234, 0.3); padding: 8px 16px; border-radius: 20px; display: inline-flex; align-items: center; gap: 8px;">
            ${industry}
            <button onclick="removeIndustry('${industry}')" style="background: none; border: none; color: #fff; cursor: pointer; font-size: 1.2rem;">&times;</button>
        </span>
    `).join('');
}

function renderKeywords(keywords) {
    const container = document.getElementById('keywords-container');
    const entries = Object.entries(keywords);
    
    if (entries.length === 0) {
        container.innerHTML = '<span style="color: #a0a0a0;">暂无行业关键字，请先添加关注行业</span>';
        return;
    }
    
    container.innerHTML = entries.map(([industry, words]) => `
        <div style="background: rgba(255,255,255,0.05); border-radius: 8px; padding: 15px; margin-bottom: 10px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
                <strong style="color: #fff;">${industry}</strong>
                <button class="btn btn-secondary" style="padding: 4px 10px; font-size: 0.8rem;" 
                        onclick="showEditKeywords('${industry}', ${JSON.stringify(words).replace(/"/g, '&quot;')})">
                    编辑关键字
                </button>
            </div>
            <div style="color: #a0a0a0; font-size: 0.85rem;">
                ${words && words.length > 0 ? words.join('、') : '<em>未设置关键字</em>'}
            </div>
        </div>
    `).join('');
}

function showEditKeywords(industry, words) {
    const wordsStr = words ? words.join(', ') : '';
    const newWords = prompt(`请输入 "${industry}" 的关键字（用逗号分隔）:`, wordsStr);
    
    if (newWords === null) return;
    
    const keywordsList = newWords.split(',').map(w => w.trim()).filter(w => w);
    
    updateKeywords(industry, keywordsList);
}

async function updateKeywords(industry, keywordsList) {
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}/keywords/${encodeURIComponent(industry)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ keywords: keywordsList })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showMessage(data.message, 'success');
            loadKeywords();
        } else {
            showMessage(data.detail || '更新失败', 'error');
        }
    } catch (error) {
        showMessage(`更新失败: ${error.message}`, 'error');
    }
}

function getMarketName(market) {
    const names = {
        'sh': '上交所',
        'sz': '深交所',
        'hk': '港股'
    };
    return names[market] || market;
}

async function addStock() {
    const symbol = document.getElementById('stock-symbol').value.trim();
    const name = document.getElementById('stock-name').value.trim();
    const market = document.getElementById('stock-market').value;
    
    if (!symbol || !name) {
        showMessage('请输入股票代码和名称', 'error');
        return;
    }
    
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}/stock`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbol, name, market })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showMessage(data.message, 'success');
            document.getElementById('stock-symbol').value = '';
            document.getElementById('stock-name').value = '';
            loadWatchlist();
            loadKeywords();
        } else {
            showMessage(data.detail || '添加失败', 'error');
        }
        
    } catch (error) {
        showMessage(`添加失败: ${error.message}`, 'error');
    }
}

async function removeStock(symbol) {
    if (!confirm(`确定要删除 ${symbol} 吗？`)) return;
    
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}/stock/${symbol}`, {
            method: 'DELETE'
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showMessage(data.message, 'success');
            loadWatchlist();
            loadKeywords();
        } else {
            showMessage(data.detail || '删除失败', 'error');
        }
        
    } catch (error) {
        showMessage(`删除失败: ${error.message}`, 'error');
    }
}

async function addIndustry() {
    const name = document.getElementById('industry-name').value.trim();
    
    if (!name) {
        showMessage('请输入行业名称', 'error');
        return;
    }
    
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}/industry`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name })
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showMessage(data.message, 'success');
            document.getElementById('industry-name').value = '';
            loadWatchlist();
            loadKeywords();
        } else {
            showMessage(data.detail || '添加失败', 'error');
        }
        
    } catch (error) {
        showMessage(`添加失败: ${error.message}`, 'error');
    }
}

async function removeIndustry(name) {
    if (!confirm(`确定要删除行业 "${name}" 吗？`)) return;
    
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.WATCHLIST}/industry/${encodeURIComponent(name)}`, {
            method: 'DELETE'
        });
        
        const data = await response.json();
        
        if (response.ok) {
            showMessage(data.message, 'success');
            loadWatchlist();
            loadKeywords();
        } else {
            showMessage(data.detail || '删除失败', 'error');
        }
        
    } catch (error) {
        showMessage(`删除失败: ${error.message}`, 'error');
    }
}

function showMessage(text, type) {
    const container = document.getElementById('message');
    container.innerHTML = `<div class="${type}">${text}</div>`;
    setTimeout(() => { container.innerHTML = ''; }, 3000);
}