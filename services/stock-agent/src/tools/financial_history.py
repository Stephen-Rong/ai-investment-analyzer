"""
多期财务数据获取模块

功能：
- 获取多期财务数据（12期季度）
- 支持利润表、资产负债表、现金流量表
- 自动计算同比、环比增长率
- 写入统一缓存
"""

import json
import logging
import asyncio
from typing import Dict, Any, Optional, List
from datetime import datetime
from langchain_core.tools import tool


def _run_async(coro):
    """安全地运行异步代码 - 在已有loop时使用新task，否则创建新loop"""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    else:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as executor:
            def run_in_new_loop():
                new_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(new_loop)
                try:
                    return new_loop.run_until_complete(coro)
                finally:
                    new_loop.close()
            future = executor.submit(run_in_new_loop)
            return future.result()


logger = logging.getLogger(__name__)

AKSHARE_AVAILABLE = False

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
except ImportError as e:
    logger.warning(f"akshare 不可用: {e}")


def safe_float(value, default=0.0):
    """安全转换为浮点数"""
    if value is None or value == '-' or value == '' or value == 'nan':
        return default
    try:
        if isinstance(value, str) and '%' in value:
            value = value.replace('%', '').strip()
        return float(value)
    except (ValueError, TypeError):
        return default


def normalize_symbol(s: str) -> str:
    """将股票代码转换为 baostock 格式"""
    s = s.replace('.SZ', '').replace('.SH', '').replace('.HK', '').replace('.BJ', '').zfill(6)
    if s.startswith('6'):
        return f"sh.{s}"
    else:
        return f"sz.{s}"


def get_quarter_list(periods: int = 12) -> List[tuple]:
    """获取需要查询的季度列表"""
    from datetime import datetime
    import calendar
    
    now = datetime.now()
    year = now.year
    month = now.month
    
    # 确定最新财报季度
    if month >= 4:
        current_quarter = 1  # Q1 (一季报刚发布)
    elif month >= 8:
        current_quarter = 2  # Q2 (半年报刚发布)
    elif month >= 11:
        current_quarter = 3  # Q3 (三季报刚发布)
    else:
        current_quarter = 4  # Q4 (年报未发布)
        year -= 1
    
    quarters = []
    y, q = year, current_quarter
    
    for _ in range(periods):
        quarters.append((str(y), str(q)))
        q -= 1
        if q < 1:
            q = 4
            y -= 1
    
    return quarters


async def fetch_financial_history(symbol: str, periods: int = 12) -> Dict[str, Any]:
    """获取多期财务数据"""
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    try:
        import akshare as ak
        
        clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
        
        # 获取财务摘要数据（多期）
        df = ak.stock_financial_abstract_ths(symbol=clean_symbol, indicator="按报告期")
        
        if df is None or df.empty:
            return {"error": "无财务数据", "symbol": symbol}
        
        # 提取可用年份列
        year_cols = [c for c in df.columns if c.isdigit() and len(c) == 8]
        year_cols = sorted(year_cols, reverse=True)[:periods]
        
        if not year_cols:
            return {"error": "无可用财务年份", "symbol": symbol}
        
        periods_data = []
        
        for year_col in year_cols:
            quarter = year_col[4:6]
            period = f"{year_col[:4]}Q{quarter}"
            
            row_data = {}
            for _, row in df.iterrows():
                indicator = str(row.get('指标', '')).strip()
                
                if '营业收入' in indicator or '营业总收入' in indicator:
                    row_data['revenue'] = safe_float(row.get(year_col, 0))
                elif '归属净利润' in indicator or '净利润' in indicator:
                    row_data['net_profit'] = safe_float(row.get(year_col, 0))
                elif '净资产收益率' in indicator or 'ROE' in indicator:
                    row_data['roe'] = safe_float(row.get(year_col, 0))
                elif '资产负债率' in indicator:
                    row_data['debt_ratio'] = safe_float(row.get(year_col, 0))
                elif '毛利率' in indicator:
                    row_data['gross_margin'] = safe_float(row.get(year_col, 0))
                elif '净利率' in indicator:
                    row_data['net_margin'] = safe_float(row.get(year_col, 0))
                elif '基本每股收益' in indicator or 'EPS' in indicator:
                    row_data['eps'] = safe_float(row.get(year_col, 0))
            
            if row_data:
                row_data['period'] = period
                periods_data.append(row_data)
        
        # 计算同比/环比增长率
        for i in range(1, len(periods_data)):
            curr = periods_data[i]
            prev = periods_data[i-1]
            
            # 同比（相同季度）
            if curr['period'][5:7] == prev['period'][5:7]:
                if prev.get('revenue', 0) > 0:
                    curr['yoy_revenue_growth'] = (curr.get('revenue', 0) - prev.get('revenue', 0)) / prev.get('revenue', 0)
                if prev.get('net_profit', 0) > 0:
                    curr['yoy_profit_growth'] = (curr.get('net_profit', 0) - prev.get('net_profit', 0)) / prev.get('net_profit', 0)
            
            # 环比（上季度）
            if prev.get('revenue', 0) > 0:
                curr['qoq_revenue_growth'] = (curr.get('revenue', 0) - prev.get('revenue', 0)) / prev.get('revenue', 0)
            if prev.get('net_profit', 0) > 0:
                curr['qoq_profit_growth'] = (curr.get('net_profit', 0) - prev.get('net_profit', 0)) / prev.get('net_profit', 0)
        
        # 计算3年平均增长率
        growth = {}
        yoy_revenues = [p.get('yoy_revenue_growth', 0) for p in periods_data if 'yoy_revenue_growth' in p]
        yoy_profits = [p.get('yoy_profit_growth', 0) for p in periods_data if 'yoy_profit_growth' in p]
        
        if yoy_revenues:
            growth['revenue_yoy_3y_avg'] = sum(yoy_revenues) / len(yoy_revenues)
        if yoy_profits:
            growth['profit_yoy_3y_avg'] = sum(yoy_profits) / len(yoy_profits)
        
        result = {
            "symbol": symbol,
            "periods_requested": periods,
            "periods_received": len(periods_data),
            "periods": periods_data,
            "growth": growth,
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
        return result
        
    except Exception as e:
        logger.error(f"获取多期财务数据失败 {symbol}: {e}")
        return {"error": str(e), "symbol": symbol}


@tool
def get_financial_history(symbol: str, periods: int = 12) -> str:
    """
    获取多期财务数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
        periods: 期数（默认12期 = 3年）
    
    Returns:
        JSON格式的多期财务数据，包含：
        - periods: 各期财务数据
        - growth: 同比/环比增长率
    """
    import asyncio
    result = _run_async(fetch_financial_history(symbol, periods))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_financial_history_with_cache(symbol: str, periods: int = 12) -> str:
    """
    获取多期财务数据（带缓存）
    
    Args:
        symbol: 股票代码
        periods: 期数（默认12期）
    
    Returns:
        JSON格式的财务数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    cache = get_unified_cache()
    cache_key = f"fin:history:{symbol}:{periods}"
    
    async def fetch_with_cache():
        # 尝试从缓存获取
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"[financial_history] Cache hit for {cache_key}")
            return cached
        
        # 获取新数据
        logger.info(f"[financial_history] Fetching fresh data for {symbol}")
        data = await fetch_financial_history(symbol, periods)
        
        if data and 'error' not in data:
            await cache.set(cache_key, data, DataCategory.DAILY_FINANCIAL, source="akshare")
            logger.info(f"[financial_history] Cached {cache_key}")
        
        return data
    
    try:
        import asyncio
        result = _run_async(fetch_with_cache())
        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"get_financial_history_with_cache failed: {e}")
        return json.dumps({"error": str(e)}, ensure_ascii=False, indent=2)


# 测试
if __name__ == "__main__":
    import sys
    symbol = sys.argv[1] if len(sys.argv) > 1 else "601398"
    periods = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    
    print(f"获取 {symbol} 的 {periods} 期财务数据...")
    result = get_financial_history_with_cache(symbol, periods)
    print(result)
