"""
Sina API 数据获取器

作为 akshare 的后备数据源
"""

import json
import logging
import time
from datetime import datetime
from typing import Dict, Any, List, Optional

import requests

logger = logging.getLogger(__name__)

_last_request_time = 0
MIN_REQUEST_INTERVAL = 3.0  # 最小请求间隔（秒），避免被限流
MAX_RETRIES = 3
RETRY_DELAY = 5  # 重试间隔（秒）


class SinaDataFetcher:
    """Sina API 数据获取器"""
    
    BASE_URL = "https://quotes.sina.cn/cn/api/jsonp.php"
    
    @staticmethod
    def _wait_for_rate_limit():
        """等待以避免被限流"""
        global _last_request_time
        now = time.time()
        elapsed = now - _last_request_time
        if elapsed < MIN_REQUEST_INTERVAL:
            wait_time = MIN_REQUEST_INTERVAL - elapsed
            logger.debug(f"Rate limit: waiting {wait_time:.1f}s")
            time.sleep(wait_time)
        _last_request_time = time.time()
    
    @staticmethod
    def get_kline(symbol: str, scale: str = "240", num: int = 1000) -> Optional[List[Dict]]:
        """
        获取K线数据
        
        Args:
            symbol: 股票代码，如 sh000001, sz000651
            scale: K线周期，如 240(4小时), 60(1小时), 30(30分), 15(15分), 5(5分)
            num: 数据条数
        
        Returns:
            K线数据列表
        """
        last_error = None
        
        for attempt in range(MAX_RETRIES):
            try:
                SinaDataFetcher._wait_for_rate_limit()
                
                url = f"{SinaDataFetcher.BASE_URL}/var%20_{symbol}=/CN_MarketDataService.getKLineData"
                params = {
                    "symbol": symbol,
                    "scale": scale,
                    "ma": "no",
                    "datalen": num
                }
                
                response = requests.get(url, params=params, timeout=30)
                response.raise_for_status()
                
                text = response.text
                
                # 解析 JSONP 响应
                start = text.find("([")
                end = text.rfind("])")
                
                if start > 0 and end > start:
                    json_str = text[start+1:end+1]
                    data = json.loads(json_str)
                    return data
                
                logger.warning(f"Sina API 返回数据格式异常: {text[:100]}")
                return None
                
            except requests.RequestException as e:
                last_error = e
                error_msg = str(e)
                if '456' in error_msg:
                    # 限流，等待更长时间
                    wait_time = RETRY_DELAY * (attempt + 2)
                    logger.warning(f"Sina 限流 (456)，等待 {wait_time}s 后重试...")
                    time.sleep(wait_time)
                    continue
                elif 'RemoteDisconnected' in error_msg:
                    wait_time = RETRY_DELAY * (attempt + 1)
                    logger.warning(f"Sina 连接断开，等待 {wait_time}s 后重试...")
                    time.sleep(wait_time)
                    continue
                else:
                    logger.error(f"Sina API 请求失败: {e}")
                    return None
            except json.JSONDecodeError as e:
                logger.error(f"Sina API JSON 解析失败: {e}")
                return None
        
        logger.error(f"Sina API 重试 {MAX_RETRIES} 次后仍失败: {last_error}")
        return None
    
    @staticmethod
    def convert_to_akshare_format(kline_data: List[Dict]) -> List[Dict]:
        """
        将Sina格式转换为akshare格式
        
        Sina格式: {"day": "2025-09-26", "open": "3839.855", "high": "3856.606", ...}
        akshare格式: {"date": "2025-09-26", "open": 3839.855, "high": 3856.606, ...}
        """
        result = []
        for item in kline_data:
            result.append({
                "date": item.get("day", ""),
                "open": float(item.get("open", 0)),
                "high": float(item.get("high", 0)),
                "low": float(item.get("low", 0)),
                "close": float(item.get("close", 0)),
                "volume": int(item.get("volume", 0))
            })
        return result
    
    @staticmethod
    def get_daily_kline(symbol: str, num: int = 756) -> Optional[List[Dict]]:
        """
        获取日K线
        
        Args:
            symbol: 股票代码，如 sh000001, sz000651
            num: 天数
        
        Returns:
            日K线数据列表
        """
        # Sina的日K线使用 scale=240
        data = SinaDataFetcher.get_kline(symbol, scale="240", num=num)
        if data:
            return SinaDataFetcher.convert_to_akshare_format(data)
        return None


def fetch_with_sina_fallback(symbol: str, num: int = 756) -> Optional[List[Dict]]:
    """
    尝试使用Sina API获取K线数据
    
    Args:
        symbol: 股票代码，如 000001, 000651
        num: 天数
    
    Returns:
        K线数据列表，失败返回None
    """
    # 转换为Sina格式
    if symbol.startswith("sh") or symbol.startswith("sz"):
        sina_symbol = symbol
    elif len(symbol) == 6:
        # 判断沪市还是深市
        if symbol.startswith(("600", "601", "603", "605", "688")):
            sina_symbol = f"sh{symbol}"
        else:
            sina_symbol = f"sz{symbol}"
    else:
        logger.warning(f"无法识别的股票代码: {symbol}")
        return None
    
    logger.info(f"使用Sina API获取 {sina_symbol} K线数据")
    return SinaDataFetcher.get_daily_kline(sina_symbol, num)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # 测试
    data = fetch_with_sina_fallback("000001", 10)
    if data:
        print(f"获取到 {len(data)} 条K线")
        print("首条:", data[0])
        print("末条:", data[-1])
    else:
        print("获取失败")
