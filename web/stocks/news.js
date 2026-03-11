// 当前选中的新闻类型
let currentType = 'macro';
let currentNews = [];
let currentOffset = 0;
let totalNews = 0;
const PAGE_SIZE = 20;
let isLoadingMore = false;

// 页面加载完成后初始化
document.addEventListener('DOMContentLoaded', function() {
    initTabs();
    loadNews('macro');
});

// 初始化Tab切换
function initTabs() {
    const tabs = document.querySelectorAll('.news-tab');
    tabs.forEach(tab => {
        tab.addEventListener('click', function() {
            // 移除所有active状态
            tabs.forEach(t => t.classList.remove('active'));
            // 添加当前active状态
            this.classList.add('active');
            // 获取类型并加载
            const type = this.getAttribute('data-type');
            currentType = type;
            loadNews(type);
        });
    });
}

// 加载新闻
async function loadNews(type = 'macro', append = false) {
    const newsList = document.getElementById('news-list');
    const countEl = document.getElementById('news-count');
    
    if (!append) {
        currentOffset = 0;
        currentNews = [];
    }
    
    if (append && isLoadingMore) return;
    isLoadingMore = append;
    
    if (!append) {
        newsList.innerHTML = `
            <div class="empty-state">
                <div class="loading-spinner"></div>
                <p>正在加载新闻...</p>
            </div>
        `;
    }
    countEl.textContent = '加载中...';
    
    try {
        const response = await fetch(`${API_CONFIG.STOCKS.NEWS}?type=${type}&limit=${PAGE_SIZE}&offset=${currentOffset}`);
        const data = await response.json();
        
        if (!response.ok) {
            throw new Error(data.detail || '加载失败');
        }
        
        totalNews = data.total || 0;
        
        if (append) {
            currentNews = [...currentNews, ...(data.news || [])];
        } else {
            currentNews = data.news || [];
        }
        
        renderNews(currentNews, append);
        
        const displayed = currentNews.length;
        countEl.textContent = `共 ${totalNews} 条新闻，显示 ${displayed} 条`;
        
    } catch (error) {
        console.error('Load news error:', error);
        if (!append) {
            newsList.innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon">⚠️</div>
                    <p>加载失败: ${error.message}</p>
                </div>
            `;
        }
        countEl.textContent = '加载失败';
    } finally {
        isLoadingMore = false;
    }
}

// 渲染新闻列表
function renderNews(news, append = false) {
    const newsList = document.getElementById('news-list');
    
    if (!news || news.length === 0) {
        if (!append) {
            newsList.innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon">📭</div>
                    <p>暂无新闻数据</p>
                </div>
            `;
        }
        return;
    }
    
    const newsHtml = news.map((item, index) => {
        const timeText = formatTime(item.publish_time);
        const symbolTag = item.symbol && item.symbol !== 'MACRO' 
            ? `<span class="news-symbol">${item.symbol}</span>` 
            : '';
        const summary = item.content 
            ? truncateText(item.content, 120) 
            : '暂无摘要';
        
        return `
            <div class="news-item" onclick="openModal(${index})">
                <div class="news-header">
                    <div class="news-title">${symbolTag}${escapeHtml(item.title)}</div>
                    <span class="news-source">${escapeHtml(item.source || '未知来源')}</span>
                </div>
                <div class="news-meta">
                    <span>🕐 ${timeText}</span>
                </div>
                <div class="news-summary">${escapeHtml(summary)}</div>
            </div>
        `;
    }).join('');
    
    // 添加加载更多按钮
    const hasMore = currentNews.length < totalNews;
    const loadMoreHtml = hasMore ? `
        <div class="load-more-container">
            <button id="load-more-btn" class="load-more-btn" onclick="loadMoreNews()">
                加载更多 (${currentNews.length}/${totalNews})
            </button>
        </div>
    ` : (currentNews.length > 0 ? `
        <div class="load-more-container">
            <span class="no-more">没有更多新闻了</span>
        </div>
    ` : '');
    
    if (append) {
        // 移除旧的加载更多按钮
        const existingBtn = document.getElementById('load-more-btn');
        if (existingBtn) existingBtn.parentElement.remove();
        const existingNoMore = document.querySelector('.no-more');
        if (existingNoMore) existingNoMore.parentElement.remove();
        
        // 追加新闻
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = newsHtml;
        const loadMoreContainer = document.createElement('div');
        loadMoreContainer.className = 'load-more-container';
        loadMoreContainer.innerHTML = loadMoreHtml;
        
        // 移除旧的内容并重新渲染
        newsList.innerHTML = news.map((item, index) => {
            const timeText = formatTime(item.publish_time);
            const symbolTag = item.symbol && item.symbol !== 'MACRO' 
                ? `<span class="news-symbol">${item.symbol}</span>` 
                : '';
            const summary = item.content 
                ? truncateText(item.content, 120) 
                : '暂无摘要';
            
            return `
                <div class="news-item" onclick="openModal(${index})">
                    <div class="news-header">
                        <div class="news-title">${symbolTag}${escapeHtml(item.title)}</div>
                        <span class="news-source">${escapeHtml(item.source || '未知来源')}</span>
                    </div>
                    <div class="news-meta">
                        <span>🕐 ${timeText}</span>
                    </div>
                    <div class="news-summary">${escapeHtml(summary)}</div>
                </div>
            `;
        }).join('') + (hasMore ? `
            <div class="load-more-container">
                <button id="load-more-btn" class="load-more-btn" onclick="loadMoreNews()">
                    加载更多 (${currentNews.length}/${totalNews})
                </button>
            </div>
        ` : (currentNews.length > 0 ? `
            <div class="load-more-container">
                <span class="no-more">没有更多新闻了</span>
            </div>
        ` : ''));
    } else {
        newsList.innerHTML = newsHtml + loadMoreHtml;
    }
}

// 加载更多新闻
function loadMoreNews() {
    currentOffset += PAGE_SIZE;
    loadNews(currentType, true);
}

// 刷新新闻
async function refreshNews() {
    const btn = document.getElementById('refresh-btn');
    btn.classList.add('spinning');
    btn.disabled = true;
    
    await loadNews(currentType);
    
    btn.classList.remove('spinning');
    btn.disabled = false;
}

// 打开新闻详情弹窗
function openModal(index) {
    const item = currentNews[index];
    if (!item) return;
    
    document.getElementById('modal-title').textContent = item.title || '无标题';
    document.getElementById('modal-source').textContent = `📰 ${item.source || '未知来源'}`;
    document.getElementById('modal-time').textContent = `🕐 ${formatTime(item.publish_time)}`;
    document.getElementById('modal-content').textContent = item.content || '暂无内容';
    
    // 股票代码显示
    const symbolEl = document.getElementById('modal-symbol');
    if (item.symbol && item.symbol !== 'MACRO') {
        symbolEl.textContent = `📈 ${item.symbol}`;
        symbolEl.style.display = 'inline';
    } else {
        symbolEl.style.display = 'none';
    }
    
    // 原文链接
    const linkEl = document.getElementById('modal-link');
    if (item.url) {
        linkEl.href = item.url;
        linkEl.style.display = 'inline-flex';
    } else {
        linkEl.style.display = 'none';
    }
    
    // 显示弹窗
    document.getElementById('news-modal').classList.add('active');
    document.body.style.overflow = 'hidden';
}

// 关闭弹窗
function closeModal() {
    document.getElementById('news-modal').classList.remove('active');
    document.body.style.overflow = '';
}

// 点击弹窗外部关闭
document.getElementById('news-modal').addEventListener('click', function(e) {
    if (e.target === this) {
        closeModal();
    }
});

// ESC键关闭弹窗
document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
        closeModal();
    }
});

// 格式化时间（相对时间）
function formatTime(timestamp) {
    if (!timestamp) return '未知时间';
    
    let date;
    if (typeof timestamp === 'number') {
        // Unix时间戳（秒）
        date = new Date(timestamp * 1000);
    } else if (typeof timestamp === 'string') {
        // ISO字符串
        date = new Date(timestamp);
    } else {
        return '未知时间';
    }
    
    if (isNaN(date.getTime())) {
        return '未知时间';
    }
    
    const now = new Date();
    const diff = now - date;
    const minutes = Math.floor(diff / 60000);
    const hours = Math.floor(diff / 3600000);
    const days = Math.floor(diff / 86400000);
    
    if (minutes < 1) {
        return '刚刚';
    } else if (minutes < 60) {
        return `${minutes}分钟前`;
    } else if (hours < 24) {
        return `${hours}小时前`;
    } else if (days < 7) {
        return `${days}天前`;
    } else {
        return date.toLocaleDateString('zh-CN', {
            year: 'numeric',
            month: '2-digit',
            day: '2-digit'
        });
    }
}

// 截断文本
function truncateText(text, maxLength) {
    if (!text) return '';
    if (text.length <= maxLength) return text;
    return text.substring(0, maxLength) + '...';
}

// 转义HTML
function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
