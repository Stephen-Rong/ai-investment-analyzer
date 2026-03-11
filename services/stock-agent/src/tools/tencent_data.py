"""
Tencent API 数据获取器

支持: 日K、周K、月K (前复权/不复权)
"""

import json
import logging
import time
from datetime import datetime
from typing import Dict, Any, List, Optional

import requests

logger = logging.getLogger(__name__)

_last_request_time = 0
MIN_REQUEST_INTERVAL = 1.0  # 最小请求间隔


INDEX_CODE_MAP = {
    "000300": "sh000300",  # 沪深300
    "000905": "sh000905",  # 中证500
    "000001": "sh000001",  # 上证指数
    "399001": "sz399001",  # 深证成指
    "399006": "sz399006",  # 创业板指
    "399300": "sz399300",  # 沪深300 (深市)
    "000852": "sh000852",  # 中证1000
}


class TencentDataFetcher:
    """Tencent API 数据获取器"""
    
    BASE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
    
    INDEX_CODE_MAP = INDEX_CODE_MAP  # 指数代码映射
    
    # Period 到数据字段的映射
    PERIOD_FIELD_MAP = {
        "daily": "qfqday",
        "day": "qfqday",
        "week": "qfqweek", 
        "month": "qfqmonth",
    }
    
    # Period 名称映射
    PERIOD_NAME_MAP = {
        "daily": "day",
        "day": "day", 
        "week": "week",
        "month": "month",
    }
    
    @staticmethod
    def _wait_for_rate_limit():
        """等待以避免被限流"""
        global _last_request_time
        now = time.time()
        elapsed = now - _last_request_time
        if elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)
        _last_request_time = time.time()
    
    @staticmethod
    def _normalize_symbol(symbol: str) -> str:
        """标准化股票代码格式"""
        # 首先检查是否是指数代码
        if symbol in TencentDataFetcher.INDEX_CODE_MAP:
            return TencentDataFetcher.INDEX_CODE_MAP[symbol]
        
        if symbol.startswith('sh') or symbol.startswith('sz') or \
           symbol.startswith('hk') or symbol.startswith('us'):
            return symbol
        elif symbol.startswith('H') and len(symbol) == 6:
            # 港股如 H00700 -> hk00700
            return f"hk{symbol[1:]}"
        elif len(symbol) == 6:
            if symbol.startswith(('600', '601', '603', '605', '688')):
                return f"sh{symbol}"
            else:
                return f"sz{symbol}"
        else:
            return symbol
    
    @staticmethod
    def get_kline(symbol: str, period: str = "daily", num: int = 756, 
                  qfq: bool = True) -> Optional[List[Dict]]:
        """
        获取K线数据
        
        Args:
            symbol: 股票代码，如 600000, 000001, sh600000
            period: K线周期 ("daily"/"day", "week", "month")
            num: 数据条数
            qfq: 是否前复权 (默认 True)
        
        Returns:
            K线数据列表
        """
        TencentDataFetcher._wait_for_rate_limit()
        
        # 标准化代码
        qs_symbol = TencentDataFetcher._normalize_symbol(symbol)
        
        # 获取周期参数
        period_param = TencentDataFetcher.PERIOD_NAME_MAP.get(period, "day")
        qfq_suffix = "qfq" if qfq else ""
        
        url = TencentDataFetcher.BASE_URL
        params = {
            "_var": f"kline_{period}_{qfq_suffix}" if qfq else f"kline_{period}",
            "param": f"{qs_symbol},{period_param},,,{num},{qfq_suffix}"
        }
        
        try:
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            
            text = response.text
            
            # 解析响应
            var_name = f"kline_{period}_{qfq_suffix}" if qfq else f"kline_{period}"
            prefix = f"{var_name}="
            if not text.startswith(prefix):
                logger.warning(f"Tencent API 返回格式异常: {text[:100]}")
                return None
            
            json_str = text[len(prefix):]
            data = json.loads(json_str)
            
            # 检查响应状态
            if data.get("code") != 0:
                msg = data.get("msg", "unknown error")
                logger.warning(f"Tencent API 错误: {msg}")
                return None
            
            all_data = data.get("data", {})
            if not all_data:
                logger.warning("Tencent API 无数据")
                return None
            
            # 获取对应的K线数据
            stock_data = all_data.get(qs_symbol, {})
            field_name = TencentDataFetcher.PERIOD_FIELD_MAP.get(period, "qfqday")
            
            kline_data = stock_data.get(field_name, [])
            
            # 如果没有前复权数据，尝试获取不复权数据
            if not kline_data and qfq:
                # 尝试获取不复权数据
                if period in ("daily", "day"):
                    kline_data = stock_data.get("day", [])
                elif period == "week":
                    kline_data = stock_data.get("week", [])
                elif period == "month":
                    kline_data = stock_data.get("month", [])
            
            if not kline_data:
                logger.warning(f"Tencent API 无{period}K线数据: {qs_symbol}")
                return None
            
            # 转换为标准格式
            result = []
            for item in kline_data:
                if len(item) >= 5:
                    result.append({
                        "date": item[0],
                        "open": float(item[1]),
                        "close": float(item[2]),
                        "high": float(item[3]),
                        "low": float(item[4]),
                        "volume": float(item[5]) if len(item) > 5 else 0
                    })
            
            logger.info(f"Tencent API 获取 {qs_symbol} {period}K线 {len(result)} 条")
            return result
            
        except requests.RequestException as e:
            logger.error(f"Tencent API 请求失败: {e}")
            return None
        except json.JSONDecodeError as e:
            logger.error(f"Tencent API JSON 解析失败: {e}")
            return None
        except Exception as e:
            logger.error(f"Tencent API 解析错误: {e}")
            return None
    
    @staticmethod
    def get_daily_kline(symbol: str, num: int = 756, qfq: bool = True) -> Optional[List[Dict]]:
        """获取日K线"""
        return TencentDataFetcher.get_kline(symbol, "daily", num, qfq)
    
    @staticmethod
    def get_weekly_kline(symbol: str, num: int = 52, qfq: bool = True) -> Optional[List[Dict]]:
        """获取周K线"""
        return TencentDataFetcher.get_kline(symbol, "week", num, qfq)
    
    @staticmethod
    def get_monthly_kline(symbol: str, num: int = 24, qfq: bool = True) -> Optional[List[Dict]]:
        """获取月K线"""
        return TencentDataFetcher.get_kline(symbol, "month", num, qfq)


def fetch_with_tencent(symbol: str, period: str = "daily", 
                        num: int = 756) -> Optional[List[Dict]]:
    """使用Tencent API获取K线数据"""
    return TencentDataFetcher.get_kline(symbol, period, num)


# 向后兼容
def fetch_with_tencent_fallback(symbol: str, num: int = 756) -> Optional[List[Dict]]:
    """使用Tencent API获取K线数据 (向后兼容)"""
    return TencentDataFetcher.get_kline(symbol, "daily", num)


# 实时行情
QUOTE_URL = "https://qt.gtimg.cn/q="


def get_realtime_quote(symbol: str) -> Optional[Dict[str, Any]]:
    """
    获取实时行情
    
    Args:
        symbol: 股票代码，如 600000, 000001
    
    Returns:
        实时行情数据
    """
    # 标准化代码
    if symbol.startswith(('sh', 'sz', 'hk', 'us')):
        qs = symbol
    elif len(symbol) == 6:
        if symbol.startswith(('6', '688')):
            qs = f"sh{symbol}"
        elif symbol.startswith(('0', '3')):
            qs = f"sz{symbol}"
        else:
            qs = f"sh{symbol}"
    else:
        logger.warning(f"无法识别的股票代码: {symbol}")
        return None
    
    try:
        response = requests.get(f"{QUOTE_URL}{qs}", timeout=10)
        response.raise_for_status()
        
        text = response.text
        
        # 解析 v_sh600000="..."
        import re
        match = re.search(r'v_\w+="([^"]+)"', text)
        if not match:
            logger.warning(f"Tencent 行情返回格式异常: {text[:100]}")
            return None
        
        data = match.group(1).split('~')
        
        if len(data) < 10:
            logger.warning(f"Tencent 行情数据不完整: {text[:100]}")
            return None
        
        return {
            'symbol': symbol,
            'name': data[1] if len(data) > 1 else '',
            'code': data[2] if len(data) > 2 else '',
            'price': float(data[3]) if data[3] else 0,
            'prev_close': float(data[4]) if data[4] else 0,
            'open': float(data[5]) if data[5] else 0,
            'volume': int(data[6]) if data[6] else 0,
            'amount': float(data[7]) if data[7] else 0,
            'high': float(data[8]) if data[8] else 0,
            'low': float(data[9]) if data[9] else 0,
            'bid1': float(data[11]) if len(data) > 11 and data[11] else 0,
            'ask1': float(data[13]) if len(data) > 13 and data[13] else 0,
            'timestamp': data[30] if len(data) > 30 else '',
            'change': float(data[31]) if len(data) > 31 and data[31] else 0,
            'change_pct': float(data[32]) if len(data) > 32 and data[32] else 0,
            'source': 'tencent'
        }
        
    except requests.RequestException as e:
        logger.error(f"Tencent 行情请求失败: {e}")
        return None
    except Exception as e:
        logger.error(f"Tencent 行情解析错误: {e}")
        return None


def is_index_code(symbol: str) -> bool:
    """判断是否为指数代码"""
    return symbol in INDEX_CODE_MAP


def get_index_name(symbol: str) -> str:
    """获取指数名称"""
    names = {
        "000300": "沪深300",
        "000905": "中证500",
        "000001": "上证指数",
        "399001": "深证成指",
        "399006": "创业板指",
        "399300": "沪深300(深)",
        "000852": "中证1000"
    }
    return names.get(symbol, symbol)


def fetch_index_kline(symbol: str, period: str = "daily", num: int = 756) -> Optional[List[Dict]]:
    """获取指数K线数据"""
    if symbol not in INDEX_CODE_MAP:
        logger.warning(f"未知指数代码: {symbol}")
        return None
    return TencentDataFetcher.get_kline(symbol, period, num)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # 测试日K
    print("=== 测试日K ===")
    data = fetch_with_tencent("600000", "daily", 5)
    if data:
        print(f"获取到 {len(data)} 条日K")
        print("首条:", data[0])
        print("末条:", data[-1])
    else:
        print("日K获取失败")
    
    # 测试周K
    print("\n=== 测试周K ===")
    data = fetch_with_tencent("600000", "week", 5)
    if data:
        print(f"获取到 {len(data)} 条周K")
        print("首条:", data[0])
    else:
        print("周K获取失败")
    
    # 测试月K
    print("\n=== 测试月K ===")
    data = fetch_with_tencent("600000", "month", 5)
    if data:
        print(f"获取到 {len(data)} 条月K")
        print("首条:", data[0])
    else:
        print("月K获取失败")
