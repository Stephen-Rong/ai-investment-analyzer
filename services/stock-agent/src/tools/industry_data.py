"""
行业数据获取模块

功能：
- 获取行业指数K线
- 获取行业成分股列表
- 计算行业估值（PE/PB中位数）
- 写入统一缓存
"""

import json
import logging
import asyncio
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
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


# 行业指数代码映射（中证行业指数）
INDUSTRY_INDEX_MAP = {
    "新能源": "884035",
    "医药": "399989",
    "半导体": "881171",
    "消费": "399932",
    "金融": "399940",
    "非银金融": "399986",
    "电器": "884001",
    "AI": "399808",
    "机器人": "884021",
    "铁路公路": "881010",
}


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


async def fetch_industry_index_kline(industry: str, days: int = 756) -> Dict[str, Any]:
    """获取行业指数K线"""
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    index_code = INDUSTRY_INDEX_MAP.get(industry)
    if not index_code:
        return {"error": f"未知行业: {industry}"}
    
    try:
        import akshare as ak
        
        df = None
        err_msg = None
        
        # Try multiple APIs for index daily
        for api_name in ['stock_zh_index_daily', 'index_zh_a_hist', 'index_zh_index_daily']:
            try:
                if api_name == 'index_zh_a_hist':
                    # Different API, use index code directly
                    df = ak.index_zh_a_hist(symbol=index_code, period='daily')
                else:
                    df = getattr(ak, api_name)(symbol=f"sh{index_code}")
                if df is not None and not df.empty:
                    break
            except Exception as e:
                err_msg = str(e)
                if 'dlsym' in str(e):
                    # py_mini_racer crash - skip this API
                    continue
                if 'symbol not found' in str(e).lower():
                    continue
        
        if df is None or df.empty:
            return {"error": f"暂无法获取 {industry} 指数数据: {err_msg}", "industry": industry}
        
        df = df.tail(days)
        
        klines = []
        for _, row in df.iterrows():
            klines.append({
                'date': str(row.get('date', '')),
                'open': float(row.get('open', 0)),
                'high': float(row.get('high', 0)),
                'low': float(row.get('low', 0)),
                'close': float(row.get('close', 0)),
                'volume': int(row.get('volume', 0))
            })
        
        return {
            "industry": industry,
            "index_code": index_code,
            "days": len(klines),
            "klines": klines,
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
    except Exception as e:
        logger.warning(f"获取行业指数K线失败 {industry}: {e}")
        return {"error": str(e), "industry": industry}


async def fetch_industry_constituents(industry: str) -> Dict[str, Any]:
    """获取行业成分股列表"""
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    # 行业成分股接口映射
    industry_concept_map = {
        "新能源": "光伏",
        "医药": "医药",
        "半导体": "半导体",
        "消费": "食品饮料",
        "金融": "银行",
        "非银金融": "保险",
        "电器": "家电",
        "AI": "人工智能",
        "机器人": "机器人",
        "铁路公路": "铁路",
    }
    
    concept = industry_concept_map.get(industry, industry)
    
    try:
        import akshare as ak
        
        df = None
        for attr_name in ['stock_board_concept_cons_em', 'stock_board_industry_cons_em', 'stock_board_concept_cons_ths']:
            try:
                df = getattr(ak, attr_name)(symbol=concept)
                if df is not None and not df.empty:
                    break
            except AttributeError:
                continue
            except Exception as e:
                if 'dlsym' in str(e) or 'Connection' in str(e):
                    continue
                logger.warning(f"{attr_name} failed: {e}")
        
        if df is None or df.empty:
            return {"error": f"暂无法获取 {industry} 成分股", "industry": industry}
        
        if df is None or df.empty:
            return {"error": f"无法获取 {industry} 成分股", "industry": industry}
        
        # 取前50只
        constituents = []
        for _, row in df.head(50).iterrows():
            code = str(row.get('代码', ''))
            name = str(row.get('名称', ''))
            if code:
                constituents.append({
                    "symbol": code,
                    "name": name
                })
        
        return {
            "industry": industry,
            "concept": concept,
            "count": len(constituents),
            "constituents": constituents,
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
    except Exception as e:
        logger.warning(f"获取行业成分股失败 {industry}: {e}")
        return {"error": str(e), "industry": industry}


async def fetch_industry_valuation(industry: str, max_stocks: int = 30) -> Dict[str, Any]:
    """获取行业估值（PE/PB中位数）"""
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    # 先获取成分股
    constituents_result = await fetch_industry_constituents(industry)
    
    if 'error' in constituents_result:
        return constituents_result
    
    constituents = constituents_result.get('constituents', [])[:max_stocks]
    
    if not constituents:
        return {"error": "无成分股数据", "industry": industry}
    
    try:
        import akshare as ak
        
        pe_list = []
        pb_list = []
        
        for stock in constituents:
            symbol = stock.get('symbol', '')
            if not symbol:
                continue
            
            try:
                # 获取个股信息（包含PE/PB）
                df = ak.stock_individual_info_em(symbol=symbol)
                
                if df is not None and not df.empty:
                    for _, row in df.iterrows():
                        item = str(row.get('item', ''))
                        value = row.get('value', '')
                        
                        if '市盈率' in item:
                            pe = safe_float(value)
                            if pe > 0 and pe < 1000:  # 过滤异常值
                                pe_list.append(pe)
                        elif '市净率' in item:
                            pb = safe_float(value)
                            if pb > 0 and pb < 100:  # 过滤异常值
                                pb_list.append(pb)
                
            except Exception:
                continue
        
        # 计算中位数
        def median(lst):
            if not lst:
                return 0
            sorted_lst = sorted(lst)
            n = len(sorted_lst)
            if n % 2 == 0:
                return (sorted_lst[n//2-1] + sorted_lst[n//2]) / 2
            else:
                return sorted_lst[n//2]
        
        return {
            "industry": industry,
            "pe_median": round(median(pe_list), 2) if pe_list else 0,
            "pb_median": round(median(pb_list), 2) if pb_list else 0,
            "pe_count": len(pe_list),
            "pb_count": len(pb_list),
            "stocks_analyzed": len(constituents),
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
    except Exception as e:
        logger.error(f"获取行业估值失败 {industry}: {e}")
        return {"error": str(e), "industry": industry}


@tool
def get_industry_index_kline(industry: str, days: int = 756) -> str:
    """
    获取行业指数K线
    
    Args:
        industry: 行业名称
        days: K线天数（默认756天 = 3年）
    
    Returns:
        JSON格式的行业指数K线数据
    """
    import asyncio
    result = _run_async(fetch_industry_index_kline(industry, days))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_industry_constituents(industry: str) -> str:
    """
    获取行业成分股列表
    
    Args:
        industry: 行业名称
    
    Returns:
        JSON格式的行业成分股列表
    """
    import asyncio
    result = _run_async(fetch_industry_constituents(industry))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_industry_valuation(industry: str) -> str:
    """
    获取行业估值（PE/PB中位数）
    
    Args:
        industry: 行业名称
    
    Returns:
        JSON格式的行业估值数据
    """
    import asyncio
    result = _run_async(fetch_industry_valuation(industry))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_industry_data(industry: str) -> str:
    """
    获取完整行业数据（指数K线 + 成分股 + 估值）
    
    Args:
        industry: 行业名称
    
    Returns:
        JSON格式的完整行业数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    cache = get_unified_cache()
    
    async def fetch_all():
        # 尝试缓存
        cache_key = f"industry:data:{industry}"
        cached = await cache.get(cache_key)
        if cached:
            logger.info(f"[industry_data] Cache hit for {cache_key}")
            return cached
        
        # 获取各部分数据
        kline = await fetch_industry_index_kline(industry, 756)
        constituents = await fetch_industry_constituents(industry)
        valuation = await fetch_industry_valuation(industry)
        
        result = {
            "industry": industry,
            "kline": kline if 'error' not in kline else None,
            "constituents": constituents if 'error' not in constituents else None,
            "valuation": valuation if 'error' not in valuation else None,
            "timestamp": datetime.now().isoformat()
        }
        
        # 缓存
        if result.get('kline') or result.get('constituents'):
            await cache.set(cache_key, result, DataCategory.DAILY_KLINE, source="akshare")
            logger.info(f"[industry_data] Cached {cache_key}")
        
        return result
    
    try:
        import asyncio
        result = _run_async(fetch_all())
        return json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"get_industry_data failed: {e}")
        return json.dumps({"error": str(e)}, ensure_ascii=False, indent=2)


# 测试
if __name__ == "__main__":
    import sys
    industry = sys.argv[1] if len(sys.argv) > 1 else "新能源"
    
    print(f"获取 {industry} 行业数据...")
    
    print("\n=== 成分股 ===")
    result = get_industry_constituents(industry)
    print(result[:500] if len(result) > 500 else result)
    
    print("\n=== 估值 ===")
    result = get_industry_valuation(industry)
    print(result)
