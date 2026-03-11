"""
财务数据缓存读取器
"""

import json
import logging
from langchain_core.tools import tool


logger = logging.getLogger(__name__)


@tool
async def get_cached_financial_reports(symbol: str) -> str:
    """
    从缓存读取财务报告数据，如果缓存缺失或数据异常则自动刷新
    
    Args:
        symbol: 股票代码
    
    Returns:
        JSON格式的缓存财务数据
    """
    from src.tools.unified_cache import get_unified_cache, DataCategory
    
    try:
        cache = get_unified_cache()
        
        symbol_norm = symbol.replace('.SH', '').replace('.SZ', '')
        income_key = f"fin:income:{symbol_norm}"
        balance_key = f"fin:balance:{symbol_norm}"
        cashflow_key = f"fin:cf:{symbol_norm}"
        
        income_data = await cache.get(income_key)
        balance_data = await cache.get(balance_key)
        cashflow_data = await cache.get(cashflow_key)
        
        need_refresh = False
        if not any([income_data, balance_data, cashflow_data]):
            need_refresh = True
            logger.info(f"[FINANCIAL_READER] Cache miss for {symbol}, will refresh")
        elif balance_data and isinstance(balance_data, dict):
            debt_ratio = balance_data.get('debt_ratio')
            if debt_ratio is not None:
                try:
                    dr_val = float(debt_ratio)
                    if dr_val < 2.0:
                        need_refresh = True
                        logger.warning(f"[FINANCIAL_READER] Abnormal debt_ratio {dr_val}% for {symbol}, will recalculate")
                except:
                    pass
        
        if need_refresh:
            try:
                from src.tools.stock_data import financial_report_parser
                logger.info(f"[FINANCIAL_READER] Refreshing financial data for {symbol}")
                fresh_result = await financial_report_parser.ainvoke({"symbol": symbol, "report_type": "latest"})
                if fresh_result:
                    income_data = await cache.get(income_key)
                    balance_data = await cache.get(balance_key)
                    cashflow_data = await cache.get(cashflow_key)
                    logger.info(f"[FINANCIAL_READER] Refreshed data for {symbol}")
            except Exception as e:
                logger.error(f"[FINANCIAL_READER] Failed to refresh data for {symbol}: {e}")
        
        recalculated = False
        if balance_data and isinstance(balance_data, dict):
            debt_ratio = balance_data.get('debt_ratio')
            if debt_ratio is not None:
                try:
                    dr_val = float(debt_ratio)
                    if dr_val < 2.0:
                        logger.warning(f"[FINANCIAL_READER] Debt ratio still abnormal after refresh: {dr_val}%, trying alternative sources")
                        
                        def parse_amount(value):
                            if not value or value == '-':
                                return 0
                            value = str(value).strip()
                            if '亿' in value:
                                return float(value.replace('亿', '')) * 100000000
                            elif '万' in value:
                                return float(value.replace('万', '')) * 10000
                            else:
                                try:
                                    return float(value)
                                except:
                                    return 0
                        
                        try:
                            import akshare as ak
                            clean_sym = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
                            
                            df = ak.stock_financial_debt_ths(symbol=clean_sym, indicator="按报告期")
                            if df is not None and not df.empty:
                                latest_row = df.iloc[0]
                                total_assets = parse_amount(latest_row.get('*资产合计', 0))
                                total_liabilities = parse_amount(latest_row.get('*负债合计', 0))
                                
                                if total_assets > 0 and total_liabilities > 0:
                                    calculated_ratio = (total_liabilities / total_assets) * 100
                                    logger.info(f"[FINANCIAL_READER] Recalculated from THS: {calculated_ratio:.2f}%")
                                    
                                    balance_data['debt_ratio'] = round(calculated_ratio, 2)
                                    balance_data['debt_ratio_calculated'] = True
                                    balance_data['debt_ratio_source'] = 'calculated_from_ths_balance_sheet'
                                    balance_data['debt_ratio_note'] = f'Original baostock value {dr_val}% was abnormal, recalculated from Tonghuashun raw data'
                                    recalculated = True
                            
                            if not recalculated:
                                df = ak.stock_financial_report_sina(stock=clean_sym, symbol='资产负债表')
                                if df is not None and not df.empty:
                                    latest_row = df.iloc[0]
                                    total_assets = parse_amount(latest_row.get('资产总计', 0))
                                    total_liabilities = parse_amount(latest_row.get('负债合计', 0))
                                    
                                    if total_assets > 0 and total_liabilities > 0:
                                        calculated_ratio = (total_liabilities / total_assets) * 100
                                        logger.info(f"[FINANCIAL_READER] Recalculated from Sina: {calculated_ratio:.2f}%")
                                        
                                        balance_data['debt_ratio'] = round(calculated_ratio, 2)
                                        balance_data['debt_ratio_calculated'] = True
                                        balance_data['debt_ratio_source'] = 'calculated_from_sina_balance_sheet'
                                        balance_data['debt_ratio_note'] = f'Original baostock value {dr_val}% was abnormal, recalculated from Sina raw data'
                                        recalculated = True
                                        
                        except ImportError:
                            logger.warning(f"[FINANCIAL_READER] akshare not available for recalculation")
                        except Exception as e:
                            logger.warning(f"[FINANCIAL_READER] Failed to recalculate debt ratio: {e}")
                        
                        if not recalculated:
                            balance_data['debt_ratio_original'] = dr_val
                            balance_data['debt_ratio_unreliable'] = True
                            balance_data['debt_ratio_warning'] = f'Abnormal value {dr_val}%, all alternative sources failed. Data may be incorrect.'
                            logger.warning(f"[FINANCIAL_READER] Could not recalculate debt ratio, marked as unreliable")
                            
                except (ValueError, TypeError, KeyError):
                    pass
        
        if income_data and isinstance(income_data, dict) and not recalculated:
            debt_ratio = income_data.get('debt_ratio')
            if debt_ratio is not None:
                try:
                    dr_val = float(debt_ratio)
                    if dr_val < 2.0:
                        logger.warning(f"[FINANCIAL_READER] Debt ratio in income_statement is abnormal: {dr_val}%, trying alternative sources")
                        
                        def parse_amount(value):
                            if not value or value == '-':
                                return 0
                            value = str(value).strip()
                            if '亿' in value:
                                return float(value.replace('亿', '')) * 100000000
                            elif '万' in value:
                                return float(value.replace('万', '')) * 10000
                            else:
                                try:
                                    return float(value)
                                except:
                                    return 0
                        
                        try:
                            import akshare as ak
                            clean_sym = symbol.replace('.SZ', '').replace('.SH', '').replace('.HK', '').zfill(6)
                            
                            df = ak.stock_financial_debt_ths(symbol=clean_sym, indicator="按报告期")
                            if df is not None and not df.empty:
                                latest_row = df.iloc[0]
                                total_assets = parse_amount(latest_row.get('*资产合计', 0))
                                total_liabilities = parse_amount(latest_row.get('*负债合计', 0))
                                
                                if total_assets > 0 and total_liabilities > 0:
                                    calculated_ratio = (total_liabilities / total_assets) * 100
                                    logger.info(f"[FINANCIAL_READER] Recalculated from THS: {calculated_ratio:.2f}%")
                                    
                                    income_data['debt_ratio'] = round(calculated_ratio, 2)
                                    income_data['debt_ratio_calculated'] = True
                                    income_data['debt_ratio_source'] = 'calculated_from_ths_balance_sheet'
                                    income_data['debt_ratio_note'] = f'Original baostock value {dr_val}% was abnormal, recalculated from Tonghuashun raw data'
                                    recalculated = True
                            
                            if not recalculated:
                                df = ak.stock_financial_report_sina(stock=clean_sym, symbol='资产负债表')
                                if df is not None and not df.empty:
                                    latest_row = df.iloc[0]
                                    total_assets = parse_amount(latest_row.get('资产总计', 0))
                                    total_liabilities = parse_amount(latest_row.get('负债合计', 0))
                                    
                                    if total_assets > 0 and total_liabilities > 0:
                                        calculated_ratio = (total_liabilities / total_assets) * 100
                                        logger.info(f"[FINANCIAL_READER] Recalculated from Sina: {calculated_ratio:.2f}%")
                                        
                                        income_data['debt_ratio'] = round(calculated_ratio, 2)
                                        income_data['debt_ratio_calculated'] = True
                                        income_data['debt_ratio_source'] = 'calculated_from_sina_balance_sheet'
                                        income_data['debt_ratio_note'] = f'Original baostock value {dr_val}% was abnormal, recalculated from Sina raw data'
                                        recalculated = True
                                        
                        except ImportError:
                            logger.warning(f"[FINANCIAL_READER] akshare not available for recalculation")
                        except Exception as e:
                            logger.warning(f"[FINANCIAL_READER] Failed to recalculate debt ratio: {e}")
                        
                        if not recalculated:
                            income_data['debt_ratio_original'] = dr_val
                            income_data['debt_ratio_unreliable'] = True
                            income_data['debt_ratio_warning'] = f'Abnormal value {dr_val}%, all alternative sources failed. Data may be incorrect.'
                            logger.warning(f"[FINANCIAL_READER] Could not recalculate debt ratio, marked as unreliable")
                            
                except (ValueError, TypeError, KeyError):
                    pass
        
        if not any([income_data, balance_data, cashflow_data]):
            return json.dumps({
                "data": None,
                "stale": False,
                "error": "Cache miss",
                "message": f"无法获取 {symbol} 的财务数据",
                "category": DataCategory.DAILY_FINANCIAL.value,
                "source": "cache"
            }, ensure_ascii=False, indent=2)
        
        income_status = await cache.get_cache_status(income_key)
        
        return json.dumps({
            "data": {
                "income_statement": income_data,
                "balance_sheet": balance_data,
                "cash_flow": cashflow_data
            },
            "stale": income_status.get("expired", False) if income_status else False,
            "timestamp": income_status.get("timestamp") if income_status else None,
            "ttl_remaining": income_status.get("ttl_remaining") if income_status else None,
            "source": "cache"
        }, ensure_ascii=False, indent=2)
        
    except Exception as e:
        logger.error(f"get_cached_financial_reports 异常: {symbol}, 错误: {e}")
        return json.dumps({"error": True, "message": str(e)}, ensure_ascii=False, indent=2)
