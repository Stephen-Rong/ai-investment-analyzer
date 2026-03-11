// web/utils.js - 公共工具函数

function formatNumber(num, decimals = 2) {
    if (num === null || num === undefined) return '-';
    if (typeof num === 'number') {
        return num.toFixed(decimals);
    }
    return num;
}

function formatDate(timestamp) {
    return new Date(timestamp).toLocaleString('zh-CN');
}

function formatPercent(value) {
    if (value === null || value === undefined) return '-';
    return typeof value === 'number' ? value.toFixed(2) + '%' : value;
}

function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

function formatFileSize(bytes) {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return (bytes / Math.pow(k, i)).toFixed(2) + ' ' + sizes[i];
}

function formatCurrency(value, currency = '¥') {
    if (value === null || value === undefined) return '-';
    if (typeof value === 'number') {
        return currency + value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }
    return value;
}
