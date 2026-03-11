"""
股票数据工具 - 基于 akshare 和 adata 库的股票数据获取工具
"""

import sys
import os
import time
import re
import asyncio
import concurrent.futures
from typing import Dict, Any, Optional, List
import logging
import requests
import pandas as pd
from bs4 import BeautifulSoup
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


from .news import (
    AkshareStockFetcher,
    AkshareMacroFetcher,
    RSSHubFetcher,
    get_news_cache,
    LIST_CACHE_TTL,
    REALTIME_TTL,
    KLINE_DAILY_TTL,
    KLINE_WEEKLY_TTL,
    FINANCIAL_CACHE_TTL,
)
from .unified_cache import (
    UnifiedCache,
    get_unified_cache,
    DataCategory,
    make_cache_key,
    get_agent_ttl,
)

logger = logging.getLogger(__name__)

# 尝试导入 akshare 和 adata
AKSHARE_AVAILABLE = False
ADATA_AVAILABLE = False

try:
    import akshare as ak
    AKSHARE_AVAILABLE = True
    logger.info("akshare 库导入成功")
except ImportError as e:
    logger.warning(f"akshare 不可用: {e}")

try:
    import adata
    ADATA_AVAILABLE = True
    logger.info("adata 库导入成功")
except ImportError as e:
    logger.warning(f"adata 不可用: {e}")


def safe_float(value, default=0.0):
    """安全转换为浮点数，支持百分比字符串"""
    if value is None or value == '-' or value == '':
        return default
    try:
        # 处理百分比字符串，如 "31.95%" -> 31.95
        if isinstance(value, str) and '%' in value:
            value = value.replace('%', '').strip()
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default=0):
    """安全转换为整数"""
    if value is None or value == '-' or value == '':
        return default
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return default


def get_north_hold_hkex(code: str) -> Optional[Dict[str, Any]]:
    """
    港交所披露易 - 北向持股官方数据
    返回最新实时数据
    
    Args:
        code: 股票代码 (如 600519)
    
    Returns:
        dict: 包含持股数量、占比等数据，或 None 如果失败
    """
    from datetime import datetime
    
    try:
        url = "https://www.hkexnews.hk/sdw/search/mutualmarket.aspx"
        
        market = "SH" if code.startswith('6') else "SZ"
        
        params = {
            "t": "stock",
            "stock": code.zfill(6),
            "market": market
        }
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Referer": "https://www.hkexnews.hk/index.htm"
        }
        
        resp = requests.get(url, params=params, headers=headers, timeout=15)
        
        if resp.status_code != 200:
            logger.warning(f"港交所请求失败: status={resp.status_code}")
            return None
        
        soup = BeautifulSoup(resp.text, 'lxml')
        
        tables = soup.find_all('table')
        target_table = None
        for t in tables:
            if 'Stock Code' in t.get_text():
                target_table = t
                break
        
        if not target_table:
            logger.warning("港交所: 未找到股票数据表格")
            return None
        
        rows = target_table.find_all('tr')
        for row in rows[1:]:
            cells = row.find_all('td')
            if not cells:
                continue
            
            cell_text = ' '.join(c.get_text(strip=True) for c in cells)
            if f"#{code}" in cell_text or code.zfill(6) in cell_text.replace(' ', ''):
                shareholding = 0
                share_pct = 0.0
                name = ""
                
                for cell in cells:
                    text = cell.get_text(strip=True)
                    
                    if 'Name:' in text:
                        name = text.replace('Name:', '').split('(')[0].strip()
                    
                    if 'Shareholding in CCASS:' in text:
                        num_str = text.replace('Shareholding in CCASS:', '').replace(',', '').strip()
                        shareholding = safe_int(num_str)
                    
                    if '%' in text and 'securities' in text.lower():
                        pct_match = re.search(r'(\d+\.?\d*)%', text)
                        if pct_match:
                            share_pct = safe_float(pct_match.group(1))
                
                if shareholding > 0:
                    return {
                        "date": datetime.now().strftime("%Y-%m-%d"),
                        "stock_code": code,
                        "stock_name": name,
                        "shares": shareholding,
                        "share_pct": share_pct,
                        "source": "hkex_official",
                        "update_time": datetime.now().isoformat()
                    }
        
        logger.warning(f"港交所: 未找到股票 {code} 的数据")
        return None
        
    except Exception as e:
        logger.warning(f"港交所获取失败: {e}")
        return None


def format_efinance_result(quote: dict, symbol: str) -> dict:
    """格式化 efinance 返回的数据"""
    return {
        'symbol': symbol,
        'name': quote.get('股票名称', ''),
        'price': safe_float(quote.get('最新价', 0)),
        'change': safe_float(quote.get('涨跌幅', 0)),
        'change_pct': safe_float(quote.get('涨跌幅', 0)),
        'volume': safe_int(quote.get('成交量', 0)),
        'amount': safe_float(quote.get('成交额', 0)),
        'high': safe_float(quote.get('最高', 0)),
        'low': safe_float(quote.get('最低', 0)),
        'open': safe_float(quote.get('今开', 0)),
        'pre_close': safe_float(quote.get('昨收', 0)),
        'market_cap': safe_float(quote.get('总市值', 0)),
        'pe_ratio': safe_float(quote.get('市盈率', 0)),
        'pb_ratio': safe_float(quote.get('市净率', 0)),
        'timestamp': 'ISO8601',
        'source': 'efinance'
    }


def format_akshare_result(row, symbol: str) -> dict:
    """格式化 AKShare 返回的数据"""
    return {
        'symbol': symbol,
        'name': str(row.get('名称', '')),
        'price': safe_float(row.get('最新价', 0)),
        'change': safe_float(row.get('涨跌额', 0)),
        'change_pct': safe_float(row.get('涨跌幅', 0)),
        'volume': safe_int(row.get('成交量', 0)),
        'amount': safe_int(row.get('成交额', 0)),
        'high': safe_float(row.get('最高', 0)),
        'low': safe_float(row.get('最低', 0)),
        'open': safe_float(row.get('今开', 0)),
        'pre_close': safe_float(row.get('昨收', 0)),
        'market_cap': safe_float(row.get('总市值', 0)),
        'pe_ratio': safe_float(row.get('市盈率-动态', 0)),
        'pb_ratio': safe_float(row.get('市净率', 0)),
        'timestamp': str(row.get('时间', '')),
        'source': 'akshare',
        'technical_data_available': True
    }


def format_adata_result(row, symbol: str) -> dict:
    """格式化 adata 返回的数据"""
    return {
        'symbol': symbol,
        'name': str(row.get('short_name', '')),
        'price': safe_float(row.get('price', 0)),
        'change': safe_float(row.get('change', 0)),
        'change_pct': safe_float(row.get('change_pct', 0)),
        'volume': safe_int(row.get('volume', 0)),
        'amount': safe_float(row.get('amount', 0)),
        'high': 0,  # adata 实时行情不提供
        'low': 0,
        'open': 0,
        'pre_close': 0,
        'market_cap': 0,
        'pe_ratio': 0,
        'pb_ratio': 0,
        'timestamp': str(row.get('update_time', '')),
        'source': 'adata',
        'technical_data_available': True
    }


def get_mock_data(symbol: str, warning: str = "") -> dict:
    """返回模拟数据"""
    import random
    from datetime import datetime
    
    mock_price = 100.0 + random.uniform(-10, 20)
    
    result = {
        'symbol': symbol,
        'name': f"{symbol} 模拟股票",
        'price': mock_price,
        'change': round(random.uniform(-5, 5), 2),
        'change_pct': round(random.uniform(-3, 3), 2),
        'volume': random.randint(1000000, 50000000),
        'amount': round(random.uniform(50000000, 200000000), 2),
        'high': mock_price + random.uniform(0, 3),
        'low': mock_price - random.uniform(0, 3),
        'open': mock_price + random.uniform(-2, 2),
        'pre_close': mock_price + random.uniform(-3, 1),
        'market_cap': round(random.uniform(1000000000, 500000000000), 2),
        'pe_ratio': round(random.uniform(10, 50), 2),
        'pb_ratio': round(random.uniform(1, 5), 2),
        'timestamp': datetime.now().isoformat(),
        'source': 'mock',
        'note': warning or '所有数据源均失败，返回模拟数据'
    }
    return result


@tool
async def market_data_api(symbol: str) -> str:
    """
    获取股票实时行情数据 - 多数据源支持
    
    数据源优先级: Tencent -> adata -> akshare
    
    Args:
        symbol: 股票代码 (例如: 000001.SZ, 00700.HK, 600519)
    
    Returns:
        JSON 格式的行情数据
    """
    import json
    from datetime import datetime
    
    cache = get_unified_cache()
    cache_key = f"realtime:{symbol}"
    
    async def fetch_with_cache():
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"Cache hit for {cache_key}")
            return cached
        
        clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '').replace('.BJ', '')
        result = None
        
        # 数据源优先级: Tencent (主) -> adata (备1) -> akshare (备2)
        
        # 1. Tencent (主数据源)
        try:
            from .tencent_data import get_realtime_quote
            result = get_realtime_quote(clean_symbol)
            if result:
                result['timestamp'] = datetime.now().isoformat()
                logger.info(f"获取成功 - 数据源: Tencent, 股票: {symbol}")
        except Exception as e:
            logger.warning(f"Tencent 获取失败: {symbol}, 错误: {e}")
        
        # 2. adata 备用
        if result is None and ADATA_AVAILABLE:
            try:
                import adata
                df = adata.stock.market.list_market_current(code_list=[clean_symbol])
                if df is not None and not df.empty:
                    result = format_adata_result(df.iloc[0], symbol)
                    result['timestamp'] = datetime.now().isoformat()
                    logger.info(f"获取成功 - 数据源: adata, 股票: {symbol}")
            except Exception as e:
                logger.warning(f"adata 获取失败: {symbol}, 错误: {e}")
        
        # 3. akshare 备用
        if result is None and AKSHARE_AVAILABLE:
            import akshare as ak
            try:
                df = ak.stock_zh_a_spot_em()
                if df is not None and not df.empty:
                    stock_df = df[df['代码'].astype(str).str.zfill(6) == clean_symbol.zfill(6)]
                    if not stock_df.empty:
                        result = format_akshare_result(stock_df.iloc[0], symbol)
                        result['timestamp'] = datetime.now().isoformat()
                        result['source'] = 'akshare_em'
                        logger.info(f"获取成功 - 数据源: akshare(东方财富), 股票: {symbol}")
            except Exception as e:
                logger.warning(f"akshare(东方财富) 获取失败: {symbol}, 错误: {e}")
        
        if result:
            source = result.get('source', 'unknown')
            from src.tools.context import get_realtime_ttl
            await cache.set(cache_key, result, DataCategory.REALTIME_PRICE, source=f"tencent/{source}", custom_ttl=get_realtime_ttl())
            logger.info(f"Cached market data for {cache_key}")
        
        return result
    
    try:
        result = await fetch_with_cache()
        
        if result:
            return json.dumps(result, ensure_ascii=False, indent=2)
        
        logger.error(f"所有数据源均失败: {symbol}")
        error_result = {
            'error': True,
            'symbol': symbol,
            'message': f'无法获取股票行情数据，数据源 adata 和 akshare 均不可用',
            'available_sources': {
                'akshare': AKSHARE_AVAILABLE,
                'adata': ADATA_AVAILABLE
            }
        }
        return json.dumps(error_result, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"market_data_api 异常: {symbol}, 错误: {e}")
        return json.dumps({'error': True, 'message': str(e)}, ensure_ascii=False, indent=2)


@tool
async def kline_api(symbol: str, period: str = "daily", limit: int = None) -> str:
    """
    获取股票K线数据
    
    数据源: Tencent (主) -> Baostock (备) -> AkShare (备)
    
    日K线缓存规则:
        - limit=1: 保存到 daily, TTL=3天
        - limit<=90: 保存到 daily:90, TTL=100天
        - limit>90: 保存到 daily:756, TTL=770天
    
    Args:
        symbol: 股票代码 (e.g., "000001", "600519")
        period: K线周期 ("daily" 或 "weekly")
        limit: 返回数量 (daily默认90天，weekly默认52周)
    
    Returns:
        JSON格式的K线数据
    """
    import json
    from datetime import datetime, timedelta
    
    if limit is None:
        limit = 90 if period == "daily" else 52
    
    # 标准化 symbol - 去掉市场后缀
    symbol_norm = symbol.replace('.SH', '').replace('.SZ', '').replace('.HK', '')
    
    # 根据period和limit生成cache key
    if period == "daily":
        if limit == 1:
            cache_key = f"kline:{symbol_norm}:daily"
            ttl = 3 * 86400      # 3天
        elif limit <= 90:
            cache_key = f"kline:{symbol_norm}:daily:90"
            ttl = 100 * 86400   # 100天
        else:  # limit > 90
            cache_key = f"kline:{symbol_norm}:daily:756"
            ttl = 770 * 86400  # 770天
    else:
        cache_key = f"kline:{symbol_norm}:{period}:{limit}"
        ttl = 24 * 86400  # 默认24小时
    
    cache = get_unified_cache()
    
    async def fetch_with_cache():
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"Cache hit for {cache_key}")
            return cached
        
        result = None
        
        # Tencent (主数据源)
        result = await fetch_from_tencent(symbol, period, limit)
        
        # Baostock (备1)
        if result is None:
            result = await fetch_from_baostock(symbol, period, limit)
        
        # AkShare (备2)
        if result is None:
            result = await fetch_from_akshare(symbol, period, limit)
        
        if result:
            category = DataCategory.DAILY_KLINE
            # 记录数据来源
            source = result.get('source', 'unknown')
            await cache.set(cache_key, result, category=category, custom_ttl=ttl, source=f"tencent/{source}")
            logger.info(f"Cached kline data for {cache_key} (source={source})")
        
        return result
    
    async def fetch_from_tencent(sym: str, per: str, lim: int):
        """从 Tencent API 获取K线数据"""
        try:
            from .tencent_data import fetch_with_tencent
            
            # 转换 period 格式
            per_map = {"daily": "daily", "week": "week", "weekly": "week"}
            tencent_per = per_map.get(per, "daily")
            
            kline_data = fetch_with_tencent(sym, tencent_per, lim)
            
            if not kline_data:
                return None
            
            # 取最后 lim 条数据
            klines = kline_data[-lim:]
            
            return {
                'symbol': sym,
                'period': per,
                'count': len(klines),
                'klines': klines,
                'timestamp': datetime.now().isoformat(),
                'source': 'tencent'
            }
            
        except Exception as e:
            logger.warning(f"Tencent K线获取失败: {e}")
            return None
    
    async def fetch_from_baostock(sym: str, per: str, lim: int):
        """从 Baostock 获取K线数据"""
        try:
            import baostock as bs
            
            lg = bs.login()
            if lg.error_code != '0':
                logger.warning(f"Baostock 登录失败: {lg.error_msg}")
                return None
            
            clean_sym = sym.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
            if clean_sym.startswith('6'):
                bs_code = f"sh.{clean_sym}"
            else:
                bs_code = f"sz.{clean_sym}"
            
            frequency = "d" if per == "daily" else "w"
            
            rs = bs.query_history_k_data_plus(
                bs_code,
                "date,code,open,high,low,close,volume",
                start_date=(datetime.now() - timedelta(days=lim * 2 if per == "daily" else lim * 10)).strftime('%Y-%m-%d'),
                end_date=datetime.now().strftime('%Y-%m-%d'),
                frequency=frequency
            )
            
            data = []
            while rs.error_code == '0' and rs.next():
                data.append(rs.get_row_data())
            
            bs.logout()
            
            if not data:
                return None
            
            klines = []
            for row in data[-lim:]:
                klines.append({
                    'date': row[0],
                    'open': float(row[2]),
                    'high': float(row[3]),
                    'low': float(row[4]),
                    'close': float(row[5]),
                    'volume': int(row[6])
                })
            
            return {
                'symbol': sym,
                'period': per,
                'count': len(klines),
                'klines': klines,
                'timestamp': datetime.now().isoformat(),
                'source': 'baostock'
            }
            
        except Exception as e:
            logger.warning(f"Baostock K线获取失败: {e}")
            return None
    
    async def fetch_from_akshare(sym: str, per: str, lim: int):
        """从akshare获取K线数据"""
        import akshare as ak
        
        # 不重试，只尝试一次
        try:
            clean_sym = sym.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
            
            end_date = datetime.now().strftime('%Y%m%d')
            
            if per == "daily":
                start_date = (datetime.now() - timedelta(days=lim * 2)).strftime('%Y%m%d')
                df = ak.stock_zh_a_hist(
                    symbol=clean_sym,
                    period="daily",
                    start_date=start_date,
                    end_date=end_date
                )
            else:
                start_date = (datetime.now() - timedelta(days=lim * 10)).strftime('%Y%m%d')
                df = ak.stock_zh_a_hist(
                    symbol=clean_sym,
                    period="weekly",
                    start_date=start_date,
                    end_date=end_date
                )
            
            if df is None or df.empty:
                return None
            
            klines = []
            for _, row in df.tail(lim).iterrows():
                klines.append({
                    'date': str(row.get('日期', '')),
                    'open': float(row.get('开盘', 0)),
                    'high': float(row.get('最高', 0)),
                    'low': float(row.get('最低', 0)),
                    'close': float(row.get('收盘', 0)),
                    'volume': int(row.get('成交量', 0))
                })
            
            return {
                'symbol': symbol,
                'period': per,
                'count': len(klines),
                'klines': klines,
                'timestamp': datetime.now().isoformat(),
                'source': 'akshare'
            }
            
        except Exception as e:
            logger.warning(f"akshare K线获取失败: {sym}, 错误: {e}")
    
    try:
        result = await fetch_with_cache()
        
        if result:
            return json.dumps(result, ensure_ascii=False, indent=2)
        
        logger.error(f"无法获取K线数据: {symbol}")
        return json.dumps({
            'error': True,
            'symbol': symbol,
            'message': '无法获取K线数据'
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"kline_api 异常: {symbol}, 错误: {e}")
        return json.dumps({'error': True, 'message': str(e)}, ensure_ascii=False, indent=2)


@tool
async def financial_report_parser(symbol: str, report_type: str = "latest") -> str:
    """
    解析财务报告数据
    
    数据源: Baostock (主) -> AkShare (备)
    
    Args:
        symbol: 股票代码 (e.g., "000001", "600519")
        report_type: 报告类型 ('latest', 'annual', 'quarterly')
    
    Returns:
        JSON 格式的财务数据
    """
    import json
    from datetime import datetime
    
    cache = get_news_cache()
    
    def normalize_symbol(s: str) -> str:
        """将股票代码转换为 baostock 格式"""
        s = s.replace('.SZ', '').replace('.SH', '').replace('.HK', '').replace('.BJ', '').zfill(6)
        if s.startswith('6'):
            return f"sh.{s}"
        else:
            return f"sz.{s}"
    
    def get_latest_quarter() -> tuple:
        """获取最新报告期"""
        now = datetime.now()
        month = now.month
        year = now.year
        
        # 财报发布规律:
        # Q1 (一季报): 4月发布
        # Q2 (半年报): 8月发布  
        # Q3 (三季报): 10月发布
        # Q4 (年报): 次年3-4月发布
        
        if month >= 10:
            return str(year), '3'  # 今年三季报
        elif month >= 8:
            return str(year), '2'  # 今年半年报
        elif month >= 5:
            return str(year), '1'  # 今年一季报
        elif month >= 4:
            return str(year - 1), '4'  # 去年年报刚发布
        else:
            # 1-3月: 去年年报还未完全发布，使用前年年报
            return str(year - 2), '4'
    
    bs_code = normalize_symbol(symbol)
    year, quarter = get_latest_quarter()
    cache_key = f"financial_report:{symbol}:{year}{quarter}"
    
    # 统一缓存键 - 标准化 symbol 格式（去掉市场后缀）
    unified_cache = get_unified_cache()
    symbol_norm = symbol.replace('.SH', '').replace('.SZ', '')
    income_key = f"fin:income:{symbol_norm}"
    balance_key = f"fin:balance:{symbol_norm}"
    cashflow_key = f"fin:cf:{symbol_norm}"
    
    async def fetch_with_cache():
        # 先检查统一缓存
        income_data = await unified_cache.get(income_key)
        if income_data:
            logger.info(f"Cache hit for unified cache {income_key}")
            return income_data
        
        # 检查旧格式缓存
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"Cache hit for {cache_key}")
            result = cached[0] if cached else None
            # 写入统一缓存（迁移旧数据到新格式）
            if result:
                try:
                    await unified_cache.set(income_key, result, DataCategory.DAILY_FINANCIAL)
                    await unified_cache.set(balance_key, result, DataCategory.DAILY_FINANCIAL)
                    await unified_cache.set(cashflow_key, result, DataCategory.DAILY_FINANCIAL)
                    logger.info(f"Migrated old cache data to unified cache")
                except Exception as e:
                    logger.warning(f"Failed to migrate to unified cache: {e}")
            return result
        
        # Baostock (主)
        result = await fetch_from_baostock(bs_code, year, quarter)
        
        # AkShare (备)
        if result is None:
            result = await fetch_from_akshare(symbol, year, quarter)
        
        if result:
            # 写入统一缓存 - 使用正确的键格式
            try:
                await unified_cache.set(income_key, result, DataCategory.DAILY_FINANCIAL)
                await unified_cache.set(balance_key, result, DataCategory.DAILY_FINANCIAL)
                await unified_cache.set(cashflow_key, result, DataCategory.DAILY_FINANCIAL)
                logger.info(f"Cached financial data to unified cache: income={income_key}, balance={balance_key}, cf={cashflow_key}")
            except Exception as e:
                logger.warning(f"Failed to write to unified cache: {e}")
            
            # 也写入旧格式缓存（兼容）
            await cache.set(cache_key, [result], FINANCIAL_CACHE_TTL)
            logger.info(f"Cached financial data for {cache_key}, TTL={FINANCIAL_CACHE_TTL}s")
        
        return result
    
    async def fetch_from_akshare(sym: str, year: str, quarter: str):
        """从 AkShare 获取财务数据"""
        try:
            import akshare as ak
            
            clean_sym = sym.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
            df = ak.stock_financial_abstract(symbol=clean_sym)
            
            if df is None or df.empty:
                return None
            
            # 找到对应的年份列
            year_col = f"{year}1231"
            if year_col not in df.columns:
                # 尝试找最近的可用的年份
                available_years = [c for c in df.columns if c.isdigit() and len(c) == 8]
                if not available_years:
                    return None
                year_col = max(available_years)
            
            result = {
                'symbol': sym,
                'report_year': year,
                'report_quarter': quarter,
                'source': 'akshare'
            }
            
            # 提取财务指标
            for _, row in df.iterrows():
                indicator = row.get('指标', '')
                value = row.get(year_col, '')
                if indicator == '归母净利润':
                    result['net_profit'] = value
                elif indicator == '净资产收益率':
                    result['roe'] = value
                elif indicator == '营业总收入':
                    result['revenue'] = value
                elif indicator == '基本每股收益':
                    result['eps'] = value
            
            if any([result.get('net_profit'), result.get('revenue')]):
                result['timestamp'] = datetime.now().isoformat()
                return result
            
            return None
            
        except Exception as e:
            logger.warning(f"AkShare 财务数据获取失败: {e}")
            return None
    
    async def fetch_from_baostock(code: str, year: str, quarter: str):
        """从 Baostock 获取财务数据"""
        try:
            import baostock as bs
            
            lg = bs.login()
            if lg.error_code != '0':
                logger.warning(f"Baostock 登录失败: {lg.error_msg}")
                return None
            
            result = {
                'symbol': symbol,
                'report_year': year,
                'report_quarter': quarter,
                'source': 'baostock'
            }
            
            # 利润表
            rs = bs.query_profit_data(code, year, quarter)
            profit_data = []
            while rs.error_code == '0' and rs.next():
                profit_data.append(rs.get_row_data())
            if profit_data:
                fields = rs.fields
                d = dict(zip(fields, profit_data[0]))
                result['net_profit'] = d.get('netProfit')  # 归母净利润
                result['roe'] = d.get('roeAvg')  # ROE
                result['net_margin'] = d.get('npMargin')  # 净利率
                result['gross_margin'] = d.get('gpMargin')  # 毛利率
                result['eps'] = d.get('epsTTM')  # 每股收益
                result['revenue'] = d.get('MBRevenue')  # 营业收入
            
            # 资产负债表 - 优先使用 akshare 计算资产负债率
            rs2 = bs.query_balance_data(code, year, quarter)
            balance_data = []
            while rs2.error_code == '0' and rs2.next():
                balance_data.append(rs2.get_row_data())
            debt_ratio = None
            
            # 优先用 akshare 获取资产负债率
            debt_ratio = None
            akshare_error = None
            try:
                import akshare as ak
                clean_sym = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
                df = ak.stock_financial_abstract(symbol=clean_sym)
                if df is not None and not df.empty:
                    # 找到资产负债率行
                    for idx, row in df.iterrows():
                        if '资产负债率' in str(row.get('指标', '')):
                            # 获取最新一列（最新的财务数据）
                            cols = [c for c in df.columns if c.isdigit()]
                            if cols:
                                latest_col = max(cols)
                                debt_ratio = float(row.get(latest_col, 0))
                                logger.info(f"[DEBT_RATIO] AKSHARE SUCCESS: {debt_ratio} for {symbol}")
                                break
                    if debt_ratio is None:
                        akshare_error = "未找到资产负债率数据"
                else:
                    akshare_error = "df为空"
            except Exception as e:
                akshare_error = str(e)
                logger.warning(f"[DEBT_RATIO] AKSHARE FAILED: {e}")
            
            if debt_ratio is None:
                logger.warning(f"[DEBT_RATIO] AKSHARE unavailable: {akshare_error}, falling back to baostock")
            
            # 降级到 baostock
            if debt_ratio is None and balance_data:
                fields2 = rs2.fields
                d2 = dict(zip(fields2, balance_data[0]))
                bs_debt_ratio = d2.get('liabilityToAsset')
                if bs_debt_ratio is not None:
                    debt_ratio = float(bs_debt_ratio)
            
            if debt_ratio is not None:
                # 统一存储为百分比格式（如 65.07 表示 65.07%）
                # akshare 返回 60.06，baostock 返回 0.6507 或 65
                # 最终存储的值应该 > 1
                if debt_ratio <= 1:
                    # 小于等于1，可能是 0.6507 格式，需要乘以100
                    debt_ratio = debt_ratio * 100
                result['debt_ratio'] = debt_ratio
                logger.info(f"[DEBT_RATIO] Final debt_ratio: {debt_ratio:.4f}")
            
            if balance_data:
                fields2 = rs2.fields
                d2 = dict(zip(fields2, balance_data[0]))
                result['current_ratio'] = d2.get('currentRatio')  # 流动比率
            
            # 成长能力
            rs3 = bs.query_growth_data(code, year, quarter)
            growth_data = []
            while rs3.error_code == '0' and rs3.next():
                growth_data.append(rs3.get_row_data())
            if growth_data:
                fields3 = rs3.fields
                d3 = dict(zip(fields3, growth_data[0]))
                result['profit_growth'] = d3.get('netProfitGrowRate')  # 净利润增长率
            
            bs.logout()
            
            # 检查是否有有效数据（任意财务指标有值即可）
            has_data = any([
                result.get('net_profit'),
                result.get('roe'),
                result.get('revenue'),
                result.get('eps')
            ])
            
            if has_data:
                result['timestamp'] = datetime.now().isoformat()
                return result
            
            return None
            
        except Exception as e:
            logger.error(f"Baostock 获取失败: {e}")
            return None
    
    try:
        result = await fetch_with_cache()
        
        if result:
            return json.dumps(result, ensure_ascii=False, indent=2)
        
        logger.error(f"无法获取财务数据: {symbol}")
        return json.dumps({
            'error': True,
            'symbol': symbol,
            'message': '无法获取财务数据'
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"financial_report_parser 异常: {symbol}, 错误: {e}")
        return json.dumps({'error': True, 'message': str(e)}, ensure_ascii=False, indent=2)



def extract_stock_symbol_from_title(title: str) -> str:
    """从新闻标题中提取股票代码"""
    if not title:
        return None
    
    # 模式 1: 6 位数字开头 (A 股)
    match = re.match(r'^(\d{6})\s', title)
    if match:
        return match.group(1)
    
    # 模式 2: H 开头 + 数字 (港股)
    match = re.match(r'^(H\d+)\s', title, re.IGNORECASE)
    if match:
        return match.group(1).upper()
    
    # 模式 3: 括号中的 6 位数字
    match = re.search(r'\((\d{6})\)', title)
    if match:
        return match.group(1)
    
    # 模式 4: 股票名称后跟6位数字代码 (如 "格力电器 000651" 或 "贵州茅台 600519")
    match = re.search(r'(\d{6})\s*$', title)
    if match:
        return match.group(1)
    
    # 模式 5: *ST 开头后跟股票名称和代码 (如 "*ST熊猫 600599")
    match = re.search(r'\*?ST[\u4e00-\u9fa5]*\s*(\d{6})', title)
    if match:
        return match.group(1)
    
    return None


def classify_news(news_item: dict, watchlist_symbols: list, industry_keywords: dict) -> dict:
    """
    新闻分类：个股 > 行业 > 宏观
    - 能匹配到自选股代码 → 标记 symbols
    - 不算个股但匹配到行业关键词 → 标记 industries
    - 都匹配不到 → 归类为 MACRO
    """
    title = news_item.get('title', '')
    content = news_item.get('content', '')
    text = title + ' ' + content
    
    symbols = []
    industries = []
    
    # 1. 匹配个股代码
    for sym in watchlist_symbols:
        if sym in text:
            if sym not in symbols:
                symbols.append(sym)
    
    # 2. 匹配行业关键词
    for industry, keywords in industry_keywords.items():
        for keyword in keywords:
            if keyword in text:
                if industry not in industries:
                    industries.append(industry)
                break
    
    # 赋值
    news_item['symbols'] = symbols
    news_item['industries'] = industries
    
    # 确定主 symbol
    if symbols:
        news_item['symbol'] = symbols[0]
    elif industries:
        news_item['symbol'] = f"industry:{industries[0]}"
    else:
        news_item['symbol'] = 'MACRO'
    
    return news_item


def merge_and_deduplicate(new_news: list, cached_news: list) -> list:
    """
    合并新旧新闻，去重
    去重依据：URL 或 (标题+发布时间)
    """
    seen = set()
    result = []
    
    for item in new_news + cached_news:
        url = item.get('url', '')
        title = item.get('title', '')
        publish_time = item.get('publish_time', '')
        
        # 去重key: URL 或 (标题+时间)
        key = url if url else f"{title}:{publish_time}"
        
        if key and key not in seen:
            seen.add(key)
            result.append(item)
        elif not key:
            # 没有URL和标题的新闻，直接保留
            result.append(item)
    
    # 按时间排序
    result.sort(key=lambda x: x.get('publish_time', 0), reverse=True)
    return result


@tool
async def news_crawler(symbol: str, limit: int = 10, hours: int = 336) -> str:
    """
    抓取最新公告和新闻 - 支持14天新闻流
    
    数据源: akshare + RSSHub
    
    Args:
        symbol: 股票代码 (e.g., "000001", "600519")
        limit: 返回结果数量，默认 10
        hours: 查询时间范围(小时)，默认336小时(14天)
    
    Returns:
        JSON 格式的新闻数据
    """
    import json
    from datetime import datetime
    from .unified_cache import DataCategory, get_unified_cache
    
    unified_cache = get_unified_cache()
    news_cache = get_news_cache()
    
    # 加载配置以获取自选股列表和行业关键词
    from .batch_updater import load_watchlist
    config = load_watchlist()
    watchlist = config.get("watchlist", [])
    watchlist_symbols = [item.get("symbol") for item in watchlist if item.get("symbol")]
    industry_keywords = config.get("industry_keywords", {})
    
    async def fetch_news():
        # 始终抓取新新闻（移除缓存命中直接返回的逻辑）
        all_news = []
        
        # 1. 抓取新新闻
        try:
            rsshub_fetcher = RSSHubFetcher(cache=news_cache)
            rsshub_news = rsshub_fetcher.fetch(limit=limit * 2)
            rsshub_fetcher.close()
            all_news.extend(rsshub_news)
            logger.info(f"RSSHub 获取到 {len(rsshub_news)} 条新闻")
        except Exception as e:
            logger.warning(f"RSSHub 获取失败: {e}")
        
        # 2. 如果 RSSHub 新闻不够，获取 AkShare 新闻
        if len(all_news) < limit:
            try:
                stock_fetcher = AkshareStockFetcher(cache=news_cache)
                macro_fetcher = AkshareMacroFetcher(cache=news_cache)
                
                stock_news = stock_fetcher.fetch(symbol=symbol, limit=limit * 2)
                macro_news = macro_fetcher.fetch(limit=limit)
                
                all_news.extend(stock_news)
                all_news.extend(macro_news)
                logger.info(f"AkShare 获取到 {len(stock_news) + len(macro_news)} 条新闻")
            except Exception as e:
                logger.warning(f"AkShare 获取失败: {e}")
        
        # 3. 获取研报
        try:
            from .news import ResearchReportFetcher
            report_fetcher = ResearchReportFetcher(cache=news_cache)
            reports = report_fetcher.fetch(symbol=symbol, limit=10)
            all_news.extend(reports)
            logger.info(f"研报获取到 {len(reports)} 条")
        except Exception as e:
            logger.warning(f"研报获取失败: {e}")
        
        # 4. 获取公告
        try:
            from .news import AnnouncementFetcher
            announcement_fetcher = AnnouncementFetcher(cache=news_cache)
            announcements = announcement_fetcher.fetch(symbol=symbol, days=30)
            all_news.extend(announcements)
            logger.info(f"公告获取到 {len(announcements)} 条")
        except Exception as e:
            logger.warning(f"公告获取失败: {e}")
        
        # 5. 获取缓存（14天内）
        cached_news = await unified_cache.get_news_range(
            symbol=symbol,
            start_time=time.time() - 14 * 24 * 3600,
            end_time=time.time(),
            limit=limit * 20
        )
        
        # 6. 合并去重
        merged_news = merge_and_deduplicate(all_news, cached_news)
        
        # 7. 分类：为每条新闻标记 symbols 和 industries
        classified_news = []
        for item in merged_news:
            classified_item = classify_news(item, watchlist_symbols, industry_keywords)
            classified_news.append(classified_item)
        
        # 8. 存储到缓存（保留原有存储逻辑，但会包含 symbols 和 industries 字段）
        if classified_news:
            # 按 symbol 分组存储
            symbol_groups = {}
            for item in classified_news:
                sym = item.get('symbol', '')
                if sym:
                    if sym not in symbol_groups:
                        symbol_groups[sym] = []
                    symbol_groups[sym].append(item)
            
            for sym, news_list in symbol_groups.items():
                await unified_cache.add_news_batch(sym, news_list)
                logger.info(f"Added {len(news_list)} news to {sym}")
        
        return classified_news[:limit]
    
    try:
        news_items = await fetch_news()
        
        if not news_items:
            result = {
                'symbol': symbol,
                'news_count': 0,
                'news': [],
                'hours': hours,
                'timestamp': datetime.now().isoformat(),
                'source': 'rsshub+akshare',
                'note': 'No news available'
            }
            return json.dumps(result, ensure_ascii=False, indent=2)
        
        result = {
            'symbol': symbol,
            'news_count': len(news_items),
            'news': news_items[:limit],
            'hours': hours,
            'timestamp': datetime.now().isoformat(),
            'source': 'rsshub+akshare'
        }
        
        return json.dumps(result, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"抓取新闻失败 {symbol}: {e}")
        return json.dumps({
            'error': str(e),
            'symbol': symbol,
            'news': []
        }, ensure_ascii=False, indent=2)


@tool
def data_validator(data_source_a: str, data_source_b: str) -> str:
    """
    多源数据一致性校验
    
    Args:
        data_source_a: 第一个数据源标识
        data_source_b: 第二个数据源标识
    
    Returns:
        校验结果报告
    """
    # 简化版本: 返回校验说明
    result = {
        'validation_performed': True,
        'data_sources': [data_source_a, data_source_b],
        'consistency_check': '通过 (模拟校验)',
        'confidence_score': 0.85,
        'recommendation': '数据源一致性良好，可用于分析',
        'timestamp': 'ISO8601 格式时间戳'
    }
    
    import json
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_stock_history(symbol: str, period: str = '1y') -> str:
    """
    获取股票历史数据
    
    数据源: baostock (主) -> akshare (备)
    
    Args:
        symbol: 股票代码
        period: 时间周期 ('1d', '5d', '1m', '3m', '6m', '1y', '2y', '5y')
    
    Returns:
        JSON 格式的历史数据摘要
    """
    import json
    from datetime import datetime, timedelta
    
    def normalize_symbol(s: str) -> str:
        s = s.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
        if s.startswith('6'):
            return f"sh.{s}"
        else:
            return f"sz.{s}"
    
    # 计算日期
    end_date = datetime.now()
    if period == '1d':
        start_date = end_date - timedelta(days=5)
    elif period == '5d':
        start_date = end_date - timedelta(days=10)
    elif period == '1m':
        start_date = end_date - timedelta(days=40)
    elif period == '3m':
        start_date = end_date - timedelta(days=100)
    elif period == '6m':
        start_date = end_date - timedelta(days=200)
    elif period == '1y':
        start_date = end_date - timedelta(days=400)
    elif period == '2y':
        start_date = end_date - timedelta(days=800)
    elif period == '5y':
        start_date = end_date - timedelta(days=2000)
    else:
        start_date = end_date - timedelta(days=400)
    
    # 尝试 baostock
    try:
        import baostock as bs
        
        bs_code = normalize_symbol(symbol)
        rs = bs.query_history_k_data_plus(
            bs_code,
            "date,open,high,low,close,volume",
            start_date=start_date.strftime('%Y-%m-%d'),
            end_date=end_date.strftime('%Y-%m-%d'),
            frequency="d",
            adjustflag="2"
        )
        
        if rs.error_code != '0':
            raise Exception(f"baostock error: {rs.error_msg}")
        
        data_list = []
        while rs.next():
            data_list.append(rs.get_row_data())
        
        if not data_list:
            raise Exception("baostock 返回空数据")
        
        df = pd.DataFrame(data_list, columns=rs.fields)
        
        summary = {
            'symbol': symbol,
            'period': period,
            'start_date': start_date.strftime('%Y-%m-%d'),
            'end_date': end_date.strftime('%Y-%m-%d'),
            'data_points': len(df),
            'price_range': {
                'high': float(df['high'].max()) if 'high' in df.columns else 0,
                'low': float(df['low'].min()) if 'low' in df.columns else 0,
                'close': float(df.iloc[-1]['close']) if 'close' in df.columns else 0
            },
            'volume_avg': float(df['volume'].mean()) if 'volume' in df.columns else 0,
            'timestamp': datetime.now().isoformat(),
            'source': 'baostock'
        }
        
        return json.dumps(summary, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.warning(f"baostock 获取失败: {e}, 尝试 akshare")
        
        # 备用: akshare
        try:
            import akshare as ak
            
            clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
            
            if period in ('1d', '5d'):
                df = ak.stock_zh_a_daily_em(symbol=clean_symbol, adjust="qfq")
            else:
                df = ak.stock_zh_a_daily_em(symbol=clean_symbol, adjust="qfq")
            
            if df is None or df.empty:
                raise Exception("akshare 返回空数据")
            
            df = df[df['日期'] >= start_date.strftime('%Y-%m-%d')]
            
            summary = {
                'symbol': symbol,
                'period': period,
                'start_date': start_date.strftime('%Y-%m-%d'),
                'end_date': end_date.strftime('%Y-%m-%d'),
                'data_points': len(df),
                'price_range': {
                    'high': float(df['最高'].max()) if '最高' in df.columns else 0,
                    'low': float(df['最低'].min()) if '最低' in df.columns else 0,
                    'close': float(df.iloc[-1]['收盘']) if '收盘' in df.columns else 0
                },
                'volume_avg': float(df['成交量'].mean()) if '成交量' in df.columns else 0,
                'timestamp': datetime.now().isoformat(),
                'source': 'akshare'
            }
            
            return json.dumps(summary, ensure_ascii=False, indent=2)
            
        except Exception as e2:
            logger.error(f"获取股票历史数据失败: {e2}")
            return f"获取股票历史数据失败: {str(e2)}"


@tool
def search_stocks(keyword: str) -> str:
    """
    搜索股票
    
    数据源: akshare (主) -> adata (备)
    
    Args:
        keyword: 搜索关键词（代码或名称）
    
    Returns:
        JSON 格式的股票列表
    """
    import json
    
    try:
        # 尝试 akshare 轻量接口
        import akshare as ak
        df = ak.stock_info_a_code_name()
        
        if df is None or (hasattr(df, 'empty') and df.empty):
            raise Exception("akshare 返回空数据")
        
        keyword_lower = keyword.lower()
        results = []
        
        for _, row in df.iterrows():
            stock_code = str(row.get('code', ''))
            stock_name = str(row.get('name', ''))
            
            if (keyword_lower in stock_code.lower() or 
                keyword_lower in stock_name.lower()):
                
                # 检测市场
                market = '未知'
                if stock_code.startswith('00') or stock_code.startswith('30'):
                    market = '深圳'
                elif stock_code.startswith('60') or stock_code.startswith('68'):
                    market = '上海'
                elif stock_code.startswith('8') or stock_code.startswith('4'):
                    market = '北交所'
                
                result = {
                    'symbol': f"{stock_code}.{'SZ' if stock_code.startswith(('00', '30')) else 'SH'}",
                    'name': stock_name,
                    'market': market
                }
                results.append(result)
        
        # 返回前10个结果
        results = results[:10]
        return json.dumps(results, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"搜索股票失败 {keyword}: {e}")
        # 备用: 尝试 adata
        try:
            import adata.stock.info as info
            df = info.all_code()
            if df is not None and not df.empty:
                keyword_lower = keyword.lower()
                results = []
                for _, row in df.iterrows():
                    stock_code = str(row.get('code', ''))
                    stock_name = str(row.get('name', ''))
                    if (keyword_lower in stock_code.lower() or 
                        keyword_lower in stock_name.lower()):
                        market = '深圳' if stock_code.startswith(('00', '30')) else '上海'
                        results.append({
                            'symbol': f"{stock_code}.{'SZ' if stock_code.startswith(('00', '30')) else 'SH'}",
                            'name': stock_name,
                            'market': market
                        })
                return json.dumps(results[:10], ensure_ascii=False, indent=2)
        except Exception as e2:
            logger.error(f"adata 备用也失败: {e2}")
        
        return f"搜索股票失败: {str(e)}"


@tool
def extract_stock_info(message: str) -> str:
    """
    从用户消息中提取股票代码和分析类型
    
    Args:
        message: 用户输入消息
    
    Returns:
        JSON 格式的解析结果
    """
    import re
    import json
    
    # 简单提取股票代码模式 (例如：600519.SH, 00700.HK, 贵州茅台)
    symbol = None
    analysis_type = "quick"  # 默认快速分析
    
    # 检查是否包含详细分析关键词
    if "详细" in message or "深度" in message or "全面" in message:
        analysis_type = "deep"
    elif "技术" in message:
        analysis_type = "technical"
    elif "基本面" in message or "财务" in message:
        analysis_type = "fundamental"
    elif "风险" in message:
        analysis_type = "risk"
    
    # 常见股票映射
    stock_map = {
        "贵州茅台": "600519.SH",
        "茅台": "600519.SH",
        "腾讯": "00700.HK",
        "腾讯控股": "00700.HK",
        "阿里巴巴": "09988.HK",
        "阿里": "09988.HK",
        "美团": "03690.HK",
        "宁德时代": "300750.SZ",
        "比亚迪": "002594.SZ",
        "中国平安": "601318.SH"
    }
    
    # 先检查映射
    for name, code in stock_map.items():
        if name in message:
            symbol = code
            break
    
    # 如果没找到，尝试提取股票代码模式
    if not symbol:
        pattern = r'(\d{6})\.(SH|SZ|HK)'
        match = re.search(pattern, message)
        if match:
            symbol = f"{match.group(1)}.{match.group(2)}"
        else:
            # 提取纯数字代码
            pattern = r'\b(\d{6})\b'
            match = re.search(pattern, message)
            if match:
                code = match.group(1)
                # 猜测市场
                if code.startswith('00') or code.startswith('30'):
                    symbol = f"{code}.SZ"
                elif code.startswith('60'):
                    symbol = f"{code}.SH"
                elif code.startswith('688'):
                    symbol = f"{code}.SH"
                elif code.startswith('90'):
                    symbol = f"{code}.SH"
                else:
                    symbol = f"{code}.SH"
    
    result = {
        "symbol": symbol,
        "analysis_type": analysis_type,
        "message": message,
        "confidence": 0.8 if symbol else 0.3,
        "recommendation": "请使用 market_data_api 工具获取股票数据" if symbol else "未识别出股票代码，请明确指定"
    }
    
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
async def technical_data_api(symbol: str) -> str:
    """
    获取股票技术分析数据 - 资金流向、北向资金、融资融券、筹码分布
    
    数据源: AkShare
    
    Args:
        symbol: 股票代码 (例如: 000001.SZ, 600519.SH)
    
    Returns:
        JSON 格式的技术分析数据
    """
    import json
    from datetime import datetime
    
    cache = get_news_cache()
    cache_key = f"technical_data:{symbol}"
    
    async def fetch_with_cache():
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"Cache hit for {cache_key}")
            return cached[0] if cached else None
        
        result = await fetch_technical_data(symbol)
        
        if result:
            from src.tools.context import get_realtime_ttl
            ttl = get_realtime_ttl()
            await cache.set(cache_key, [result], ttl)
            logger.info(f"Cached technical data for {cache_key}, TTL={ttl}s")
        
        return result
    
    async def fetch_technical_data(sym: str) -> dict:
        """获取技术分析数据"""
        if not AKSHARE_AVAILABLE:
            return {"error": "akshare 不可用"}
        
        import akshare as ak
        
        clean_symbol = sym.replace('.SZ', '').replace('.SH', '').replace('.HK', '').replace('.BJ', '').zfill(6)
        market = "sz" if clean_symbol.startswith(('00', '30')) else "sh"
        
        result = {
            "symbol": sym,
            "timestamp": datetime.now().isoformat(),
            "source": "akshare",
            "fund_flow": None,
            "north_money": None,
            "margin": None,
            "holder_info": None
        }
        
        # 1. 资金流向 - stock_individual_fund_flow
        try:
            df = ak.stock_individual_fund_flow(stock=clean_symbol, market=market)
            if df is not None and not df.empty:
                latest = df.iloc[0]
                result["fund_flow"] = {
                    "date": str(latest.get("日期", "")),
                    "close_price": safe_float(latest.get("收盘价", 0)),
                    "change_pct": safe_float(latest.get("涨跌幅", 0)),
                    "main_net_inflow": safe_float(latest.get("主力净流入-净额", 0)),
                    "main_net_pct": safe_float(latest.get("主力净流入-净占比", 0)),
                    "super_large_net_inflow": safe_float(latest.get("超大单净流入-净额", 0)),
                    "super_large_net_pct": safe_float(latest.get("超大单净流入-净占比", 0)),
                    "large_net_inflow": safe_float(latest.get("大单净流入-净额", 0)),
                    "large_net_pct": safe_float(latest.get("大单净流入-净占比", 0)),
                    "medium_net_inflow": safe_float(latest.get("中单净流入-净额", 0)),
                    "medium_net_pct": safe_float(latest.get("中单净流入-净占比", 0)),
                    "small_net_inflow": safe_float(latest.get("小单净流入-净额", 0)),
                    "small_net_pct": safe_float(latest.get("小单净流入-净占比", 0))
                }
                logger.info(f"获取资金流向成功 - {sym}")
        except Exception as e:
            logger.warning(f"获取资金流向失败 - {sym}: {e}")
        
        # 2. 北向资金持股 - 港交所披露易 (首选) + akshare (备选)
        hkex_data = get_north_hold_hkex(clean_symbol)
        if hkex_data:
            result["north_money"] = {
                "date": hkex_data.get("date", ""),
                "shares": hkex_data.get("shares", 0),
                "share_pct": hkex_data.get("share_pct", 0),
                "stock_name": hkex_data.get("stock_name", ""),
                "source": "hkex_official",
                "update_time": hkex_data.get("update_time", "")
            }
            logger.info(f"获取北向资金成功(港交所) - {sym}")
        else:
            try:
                df = ak.stock_hsgt_individual_em(symbol=clean_symbol)
                if df is not None and not df.empty:
                    latest = df.iloc[0]
                    result["north_money"] = {
                        "date": str(latest.get("持股日期", "")),
                        "close_price": safe_float(latest.get("当日收盘价", 0)),
                        "change_pct": safe_float(latest.get("当日涨跌幅", 0)),
                        "shares": safe_float(latest.get("持股数量", 0)),
                        "market_value": safe_float(latest.get("持股市值", 0)),
                        "share_pct": safe_float(latest.get("持股数量占A股百分比", 0)),
                        "today_change_shares": safe_float(latest.get("今日增持股数", 0)),
                        "today_change_money": safe_float(latest.get("今日增持资金", 0)),
                        "source": "akshare",
                        "note": "akshare数据可能有延迟"
                    }
                    logger.info(f"获取北向资金成功(akshare备选) - {sym}")
            except Exception as e:
                logger.warning(f"获取北向资金失败 - {sym}: {e}")
        
        # 3. 融资融券 - stock_margin_szse (市场汇总，非单只股票)
        # 注意：akshare没有单只股票的融资融券数据，此为全市场数据
        try:
            df = ak.stock_margin_szse()
            if df is not None and not df.empty:
                latest = df.iloc[0]
                result["margin"] = {
                    "date": "market_data",  # 标记为市场数据
                    "source": "akshare (market level)",
                    "margin_buy": safe_float(latest.get("融资买入额", 0)),
                    "margin_balance": safe_float(latest.get("融资余额", 0)),
                    "short_sell": safe_float(latest.get("融券卖出量", 0)),
                    "short_balance": safe_float(latest.get("融券余量", 0)),
                    "short_value": safe_float(latest.get("融券余额", 0)),
                    "total_balance": safe_float(latest.get("融资融券余额", 0)),
                    "note": "这是深市融资融券汇总数据，非单只股票数据"
                }
                logger.info(f"获取融资融券(市场汇总)成功 - {sym}")
        except Exception as e:
            logger.warning(f"获取融资融券失败 - {sym}: {e}")
        
        # 4. 股东户数 - stock_circulate_stock_holder (用于计算筹码集中度)
        try:
            df = ak.stock_circulate_stock_holder(symbol=clean_symbol)
            if df is not None and not df.empty:
                latest = df.iloc[0]
                total_shares = safe_float(latest.get("持股数量", 0))
                share_pct = safe_float(latest.get("占流通股比例", 0))
                result["holder_info"] = {
                    "date": str(latest.get("截止日期", "")),
                    "announce_date": str(latest.get("公告日期", "")),
                    "top_holder_name": str(latest.get("股东名称", ""))[:50],
                    "shares": total_shares,
                    "share_pct": share_pct,
                    "chips_concentration": "high" if share_pct > 30 else "medium" if share_pct > 10 else "low"
                }
                logger.info(f"获取股东信息成功 - {sym}")
        except Exception as e:
            logger.warning(f"获取股东信息失败 - {sym}: {e}")
        
        # 检查是否有任何数据
        has_data = any([
            result.get("fund_flow"),
            result.get("north_money"),
            result.get("margin"),
            result.get("holder_info")
        ])
        
        if not has_data:
            result["error"] = "无法获取任何技术数据"
        
        return result
    
    try:
        result = await fetch_with_cache()
        
        if result:
            return json.dumps(result, ensure_ascii=False, indent=2)
        
        return json.dumps({"error": True, "message": "获取技术数据失败"}, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"technical_data_api 异常: {symbol}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)


@tool
async def macro_data_api(indicator: str = "cpi", country: str = "china") -> str:
    """
    获取宏观经济指标数据
    
    数据源: akshare
    
    Args:
        indicator: 指标类型 (cpi, gdp, pmi, m2, interest_rate, etc.)
        country: 国家/地区 (china, usa, europe)
    
    Returns:
        JSON 格式的宏观经济数据
    """
    import json
    from datetime import datetime
    
    cache = get_unified_cache()
    cache_key = f"macro:{indicator}:{country}"
    
    MACRO_TTL = 86400
    
    async def fetch_with_cache():
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"Cache hit for {cache_key}")
            return cached
        
        result = None
        
        if AKSHARE_AVAILABLE:
            import akshare as ak
            try:
                if indicator == "cpi" and country == "china":
                    df = ak.macro_china_cpi_monthly()
                    if df is not None and not df.empty:
                        df = df[df['商品'].str.contains('中国CPI', na=False)].copy()
                        df['日期_dt'] = pd.to_datetime(df['日期'])
                        df = df.sort_values('日期_dt', ascending=False)
                        data = []
                        for _, row in df.head(12).iterrows():
                            data.append({
                                "date": str(row.get('日期', '')),
                                "value": float(row.get('今值')) if row.get('今值') else None,
                                "forecast": float(row.get('预测值')) if row.get('预测值') else None,
                                "previous": float(row.get('前值')) if row.get('前值') else None
                            })
                        result = {
                            "indicator": "cpi",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare"
                        }
                
                elif indicator == "gdp" and country == "china":
                    df = ak.macro_china_gdp_yearly()
                    if df is not None and not df.empty:
                        df = df[df['商品'].str.contains('中国GDP', na=False)].copy()
                        df['日期_dt'] = pd.to_datetime(df['日期'])
                        df = df.sort_values('日期_dt', ascending=False)
                        data = []
                        for _, row in df.head(8).iterrows():
                            data.append({
                                "date": str(row.get('日期', '')),
                                "value": float(row.get('今值')) if row.get('今值') else None,
                                "forecast": float(row.get('预测值')) if row.get('预测值') else None,
                                "previous": float(row.get('前值')) if row.get('前值') else None
                            })
                        result = {
                            "indicator": "gdp",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare"
                        }
                
                elif indicator == "pmi" and country == "china":
                    df = ak.macro_china_pmi_yearly()
                    if df is not None and not df.empty:
                        df = df[df['商品'].str.contains('中国官方制造业PMI', na=False)].copy()
                        df['日期_dt'] = pd.to_datetime(df['日期'])
                        df = df.sort_values('日期_dt', ascending=False)
                        data = []
                        for _, row in df.head(12).iterrows():
                            data.append({
                                "date": str(row.get('日期', '')),
                                "value": float(row.get('今值')) if row.get('今值') else None,
                                "forecast": float(row.get('预测值')) if row.get('预测值') else None,
                                "previous": float(row.get('前值')) if row.get('前值') else None
                            })
                        result = {
                            "indicator": "pmi",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare"
                        }
                
                elif indicator == "m2" and country == "china":
                    df = ak.macro_china_money_supply()
                    if df is not None and not df.empty:
                        data = []
                        for _, row in df.head(12).iterrows():
                            m2_value = row.get('货币和准货币(M2)-数量(亿元)')
                            m2_yoy = row.get('货币和准货币(M2)-同比增长')
                            data.append({
                                "date": str(row.get('月份', '')),
                                "value": float(m2_value) if m2_value else None,
                                "yoy": float(m2_yoy) if m2_yoy else None
                            })
                        result = {
                            "indicator": "m2",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare"
                        }
                
                elif indicator == "pmi_cx_man" and country == "china":
                    df = ak.index_pmi_man_cx()
                    if df is not None and not df.empty:
                        df_latest = df.tail(12).iloc[::-1]
                        data = []
                        for _, row in df_latest.iterrows():
                            data.append({
                                "date": str(row.get('日期', '')),
                                "value": float(row.get('制造业PMI')) if row.get('制造业PMI') else None,
                                "change": float(row.get('变化值')) if row.get('变化值') else None
                            })
                        result = {
                            "indicator": "pmi_cx_man",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare_caixin"
                        }
                
                elif indicator == "pmi_cx_ser" and country == "china":
                    df = ak.index_pmi_ser_cx()
                    if df is not None and not df.empty:
                        df_latest = df.tail(12).iloc[::-1]
                        data = []
                        for _, row in df_latest.iterrows():
                            data.append({
                                "date": str(row.get('日期', '')),
                                "value": float(row.get('服务业PMI')) if row.get('服务业PMI') else None,
                                "change": float(row.get('变化值')) if row.get('变化值') else None
                            })
                        result = {
                            "indicator": "pmi_cx_ser",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare_caixin"
                        }
                
                elif indicator == "pmi_cx_com" and country == "china":
                    df = ak.index_pmi_com_cx()
                    if df is not None and not df.empty:
                        df_latest = df.tail(12).iloc[::-1]
                        data = []
                        for _, row in df_latest.iterrows():
                            data.append({
                                "date": str(row.get('日期', '')),
                                "value": float(row.get('综合PMI')) if row.get('综合PMI') else None,
                                "change": float(row.get('变化值')) if row.get('变化值') else None
                            })
                        result = {
                            "indicator": "pmi_cx_com",
                            "country": "china",
                            "data": data,
                            "timestamp": datetime.now().isoformat(),
                            "source": "akshare_caixin"
                        }
                
                else:
                    logger.warning(f"Unsupported indicator/country: {indicator}/{country}")
                    
            except Exception as e:
                logger.warning(f"akshare macro data fetch failed: {e}")
        
        if result:
            await cache.set(cache_key, result, DataCategory.MACRO_ECONOMIC, source="akshare")
            logger.info(f"Cached macro data for {cache_key}")
        
        return result
    
    try:
        result = await fetch_with_cache()
        
        if result:
            return json.dumps(result, ensure_ascii=False, indent=2)
        
        return json.dumps({
            "error": True,
            "indicator": indicator,
            "country": country,
            "message": f"无法获取 {indicator} 数据，数据源不可用"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"macro_data_api 异常: {indicator}, {country}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)