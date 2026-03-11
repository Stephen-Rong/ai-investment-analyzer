// web/app.js - 应用入口
// 配置已移至 config.js

async function checkServiceHealth(url) {
    try {
        const response = await fetch(url + '/health', { 
            method: 'GET',
            signal: AbortSignal.timeout(3000)
        });
        return response.ok;
    } catch (e) {
        return false;
    }
}

async function checkAllServices() {
    const stocksStatus = await checkServiceHealth(SERVICE_CONFIG.STOCKS);
    const bondsStatus = await checkServiceHealth(SERVICE_CONFIG.BONDS);
    
    const stocksEl = document.getElementById('stocks-status');
    const bondsEl = document.getElementById('bonds-status');
    
    if (stocksEl) {
        stocksEl.innerHTML = stocksStatus 
            ? '<span class="status-dot online"></span> 运行中 (8081)'
            : '<span class="status-dot offline"></span> 离线';
    }
    
    if (bondsEl) {
        bondsEl.innerHTML = bondsStatus 
            ? '<span class="status-dot online"></span> 运行中 (8082)'
            : '<span class="status-dot offline"></span> 离线';
    }
    
    return { stocks: stocksStatus, bonds: bondsStatus };
}

function formatMarkdown(text) {
    if (!text) return '';
    
    return text
        .replace(/^### (.*$)/gim, '<h3>$1</h3>')
        .replace(/^## (.*$)/gim, '<h2>$1</h2>')
        .replace(/^# (.*$)/gim, '<h1>$1</h1>')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\*(.*?)\*/g, '<em>$1</em>')
        .replace(/^- (.*$)/gim, '<li>$1</li>')
        .replace(/\n/g, '<br>');
}

function getUrlParam(param) {
    const urlParams = new URLSearchParams(window.location.search);
    return urlParams.get(param);
}

function showLoading(elementId, message = '加载中...') {
    const el = document.getElementById(elementId);
    if (el) {
        el.innerHTML = `<div class="loading">${message}</div>`;
    }
}

function showError(elementId, message, canRetry = false) {
    const el = document.getElementById(elementId);
    if (!el) return;
    
    let html = `<div class="error">${message}`;
    
    if (canRetry) {
        html += `<button class="btn" onclick="location.reload()" style="margin-top:10px;">🔄 重试</button>`;
    }
    
    html += `</div>`;
    el.innerHTML = html;
}

function isNetworkError(error) {
    return error.name === 'TypeError' && error.message === 'Failed to fetch';
}

const STORAGE_KEYS = {
    ANALYSIS_HISTORY: 'investment_analysis_history',
    BONDS_CACHE: 'investment_bonds_cache',
    USER_PREFERENCES: 'investment_preferences'
};

function saveToStorage(key, data, maxAge = 24 * 60 * 60 * 1000) {
    const item = {
        data: data,
        timestamp: Date.now(),
        maxAge: maxAge
    };
    localStorage.setItem(key, JSON.stringify(item));
}

function getFromStorage(key) {
    const item = localStorage.getItem(key);
    if (!item) return null;
    
    try {
        const parsed = JSON.parse(item);
        if (Date.now() - parsed.timestamp > parsed.maxAge) {
            localStorage.removeItem(key);
            return null;
        }
        return parsed.data;
    } catch {
        return null;
    }
}

function addAnalysisHistory(symbol, mode) {
    const history = getFromStorage(STORAGE_KEYS.ANALYSIS_HISTORY) || [];
    history.unshift({ symbol, mode, time: Date.now() });
    const trimmed = history.slice(0, 20);
    saveToStorage(STORAGE_KEYS.ANALYSIS_HISTORY, trimmed, 30 * 24 * 60 * 60 * 1000);
}

function getAnalysisHistory() {
    return getFromStorage(STORAGE_KEYS.ANALYSIS_HISTORY) || [];
}

function showToast(message, type = 'info', duration = 3000) {
    let container = document.querySelector('.toast-container');
    if (!container) {
        container = document.createElement('div');
        container.className = 'toast-container';
        document.body.appendChild(container);
    }
    
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    
    setTimeout(() => {
        toast.classList.add('hiding');
        setTimeout(() => toast.remove(), 300);
    }, duration);
}

document.addEventListener('DOMContentLoaded', function() {
    checkAllServices();
    setInterval(checkAllServices, 30000);
});