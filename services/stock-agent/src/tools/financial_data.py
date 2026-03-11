"""
财务数据获取工具 - 利润表、资产负债表、现金流量表
基于 akshare 库获取 A股/港股通 财务数据
"""

import json
import logging
import asyncio
from typing import Dict, Any, Optional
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
    """安全转换为浮点数，支持百分比字符串"""
    if value is None or value == '-' or value == '' or value == 'nan':
        return default
    try:
        # 处理百分比字符串，如 "31.95%" -> 31.95
        if isinstance(value, str) and '%' in value:
            value = value.replace('%', '').strip()
        return float(value)
    except (ValueError, TypeError):
        return default


def _is_bank_stock(symbol: str) -> bool:
    """判断是否为银行股票"""
    bank_codes = [
        '601398', '601939', '601288', '601988',  # 四大行
        '600000', '600015', '601328', '600016', '600036',  # 股份制银行
        '601229', '601998', '601916', '600919', '002142', '002807', '002936', '002948',
        '002839', '002966', '300368', '600926'  # 其他银行
    ]
    clean = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
    return clean in bank_codes


async def fetch_income_statement(symbol: str) -> Dict[str, Any]:
    """
    获取利润表数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        利润表数据字典
    """
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    try:
        clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
        
        df = ak.stock_financial_abstract_ths(symbol=clean_symbol, indicator="按报告期")
        
        if df is None or df.empty:
            return {"error": "无利润表数据", "symbol": symbol}
        
        latest = df.iloc[0] if len(df) > 0 else None
        
        result = {
            "symbol": symbol,
            "report_type": "income_statement",
            "data": [],
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
        is_bank = _is_bank_stock(symbol)
        
        for idx, row in df.head(8).iterrows():
            year = str(row.get('报告日期', ''))
            revenue = safe_float(row.get('营业总收入', row.get('营业收入', 0)))
            net_profit = safe_float(row.get('归属净利润', 0))
            
            if is_bank:
                net_margin = None
            else:
                net_margin = safe_float(net_profit / revenue * 100) if revenue > 0 else 0
            
            result["data"].append({
                "period": year,
                "revenue": revenue,
                "net_profit": net_profit,
                "gross_margin": 0,
                "net_margin": net_margin
            })
        
        return result
        
    except Exception as e:
        logger.error(f"获取利润表失败 {symbol}: {e}")
        return {"error": str(e), "symbol": symbol}


async def fetch_balance_sheet(symbol: str) -> Dict[str, Any]:
    """
    获取资产负债表数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        资产负债表数据字典
    """
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    try:
        clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
        
        df = ak.stock_financial_abstract_ths(symbol=clean_symbol, indicator="按报告期")
        
        if df is None or df.empty:
            return {"error": "无资产负债表数据", "symbol": symbol}
        
        result = {
            "symbol": symbol,
            "report_type": "balance_sheet",
            "data": [],
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
        for idx, row in df.head(4).iterrows():
            year = str(row.get('报告日期', ''))
            total_assets = safe_float(row.get('资产总计', 0))
            total_liabilities = safe_float(row.get('负债合计', 0))
            equity = safe_float(row.get('股东权益合计', 0))
            
            result["data"].append({
                "period": year,
                "total_assets": total_assets,
                "total_liabilities": total_liabilities,
                "equity": equity,
                "debt_ratio": safe_float(total_liabilities / total_assets * 100) if total_assets > 0 else 0
            })
        
        return result
        
    except Exception as e:
        logger.error(f"获取资产负债表失败 {symbol}: {e}")
        return {"error": str(e), "symbol": symbol}


async def fetch_cash_flow(symbol: str) -> Dict[str, Any]:
    """
    获取现金流量表数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        现金流量表数据字典
    """
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    try:
        clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
        
        df = ak.stock_financial_abstract_ths(symbol=clean_symbol, indicator="按报告期")
        
        if df is None or df.empty:
            return {"error": "无现金流量表数据", "symbol": symbol}
        
        result = {
            "symbol": symbol,
            "report_type": "cash_flow",
            "data": [],
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
        for idx, row in df.head(4).iterrows():
            year = str(row.get('报告日期', ''))
            operating_cf = safe_float(row.get('经营活动产生的现金流量净额', 0))
            investing_cf = safe_float(row.get('投资活动产生的现金流量净额', 0))
            financing_cf = safe_float(row.get('筹资活动产生的现金流量净额', 0))
            
            result["data"].append({
                "period": year,
                "operating_cash_flow": operating_cf,
                "investing_cash_flow": investing_cf,
                "financing_cash_flow": financing_cf,
                "free_cash_flow": operating_cf + investing_cf
            })
        
        return result
        
    except Exception as e:
        logger.error(f"获取现金流量表失败 {symbol}: {e}")
        return {"error": str(e), "symbol": symbol}


async def fetch_stock_info(symbol: str) -> Dict[str, Any]:
    """
    获取股票基本信息
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        股票基本信息字典
    """
    from .stock_data import market_data_api
    
    if not AKSHARE_AVAILABLE:
        return {"error": "akshare 不可用"}
    
    try:
        clean_symbol = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '')
        
        df = ak.stock_individual_info_em(symbol=clean_symbol)
        
        if df is None or df.empty:
            return {"error": "无股票信息", "symbol": symbol}
        
        info = {}
        for _, row in df.iterrows():
            item = row.get('item', '')
            value = row.get('value', '')
            if item and value:
                info[item] = value
        
        market_data_json = await market_data_api.ainvoke(symbol)
        market_data = json.loads(market_data_json) if isinstance(market_data_json, str) else market_data_json
        
        if isinstance(market_data, dict) and not market_data.get('error'):
            info['实时行情'] = market_data
        
        return {
            "symbol": symbol,
            "info": info,
            "timestamp": datetime.now().isoformat(),
            "source": "akshare"
        }
        
    except Exception as e:
        logger.error(f"获取股票信息失败 {symbol}: {e}")
        return {"error": str(e), "symbol": symbol}


@tool
def get_income_statement(symbol: str) -> str:
    """
    获取利润表数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        JSON 格式的利润表数据，包含营收、净利润等
    """
    import asyncio
    result = _run_async(fetch_income_statement(symbol))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_balance_sheet(symbol: str) -> str:
    """
    获取资产负债表数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        JSON 格式的资产负债表数据，包含资产、负债、权益等
    """
    import asyncio
    import asyncio
    result = _run_async(fetch_balance_sheet(symbol))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_cash_flow(symbol: str) -> str:
    """
    获取现金流量表数据
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        JSON 格式的现金流量表数据，包含经营、投资、筹资现金流
    """
    import asyncio
    import asyncio
    result = _run_async(fetch_cash_flow(symbol))
    return json.dumps(result, ensure_ascii=False, indent=2)


@tool
def get_stock_info(symbol: str) -> str:
    """
    获取股票基本信息
    
    Args:
        symbol: 股票代码 (e.g., "600519", "000001")
    
    Returns:
        JSON 格式的股票基本信息，包含市值、行业、实时行情等
    """
    import asyncio
    import asyncio
    result = _run_async(fetch_stock_info(symbol))
    return json.dumps(result, ensure_ascii=False, indent=2)
