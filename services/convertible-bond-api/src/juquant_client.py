"""
掘金量化数据源模块
官网: https://www.myquant.cn/docs2/
Python SDK文档: https://www.myquant.cn/docs2/sdk/python/快速开始.html

使用说明:
1. 下载安装掘金量化终端
2. 获取token (用户设置-密钥管理)
3. 设置token后使用

免费功能:
- get_symbol_infos() - 标的基本信息
- get_history_symbol() - 历史行情
- get_symbols() - 指定交易日数据
"""
import os
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta


class JuQuantClient:
    """
    掘金量化客户端

    使用前请设置token:
    - 方式1: 设置环境变量 JQ_TOKEN
    - 方式2: 直接传入token参数
    """

    def __init__(self, token: str = None):
        self.token = token or os.getenv("JQ_TOKEN", "")
        self._gm = None
        self._api = None
        self._connected = False

    def connect(self, token: str = None) -> bool:
        """
        连接掘金量化服务

        Returns:
            bool: 连接是否成功
        """
        self.token = token or self.token

        if not self.token:
            print("   [掘金] 未设置token，请通过以下方式设置:")
            print("   方式1: 设置环境变量 JQ_TOKEN")
            print("   方式2: client.connect(token='your_token')")
            return False

        try:
            from gm import api
            api.set_token(self.token)
            self._gm = api
            self._api = api
            self._connected = True
            print(f"   [掘金] 连接成功")
            return True
        except ImportError:
            print("   [掘金] gm库未安装，请安装:")
            print("   pip install gm")
            print("   或访问 https://www.myquant.cn 下载终端")
            return False
        except Exception as e:
            print(f"   [掘金] 连接失败: {e}")
            return False

    def get_all_cb_info(self) -> List[Dict]:
        """
        获取所有可转债基础信息

        Returns:
            List[Dict]: 可转债信息列表
        """
        if not self._connected:
            return []

        try:
            result = self._api.get_symbol_infos(
                sec_type1=1030,  # 债券
                sec_type2=103001,  # 可转债
                df=False
            )
            if result:
                return result
        except Exception as e:
            print(f"   [掘金] 获取可转债信息失败: {e}")

        return []

    def get_cb_info(self, symbol: str) -> Optional[Dict]:
        """
        获取指定可转债信息

        Args:
            symbol: 可转债代码 (如 'SHSE.113527')

        Returns:
            Dict: 可转债信息
        """
        if not self._connected:
            return None

        try:
            result = self._api.get_symbol_infos(
                sec_type1=1030,
                sec_type2=103001,
                symbols=symbol,
                df=False
            )
            if result:
                return result[0]
        except Exception as e:
            print(f"   [掘金] 获取可转债 {symbol} 失败: {e}")

        return None

    def get_cb_history(self, symbol: str, days: int = 30) -> List[Dict]:
        """
        获取可转债历史行情

        Args:
            symbol: 可转债代码
            days: 获取天数

        Returns:
            List[Dict]: 历史行情列表
        """
        if not self._connected:
            return []

        try:
            end_date = datetime.now().strftime('%Y-%m-%d')
            start_date = (datetime.now() - timedelta(days=days*2)).strftime('%Y-%m-%d')

            result = self._api.get_history_symbol(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                df=False
            )
            if result:
                return result
        except Exception as e:
            print(f"   [掘金] 获取历史数据失败: {e}")

        return []

    def get_stock_info(self, symbol: str) -> Optional[Dict]:
        """
        获取股票基础信息

        Args:
            symbol: 股票代码 (如 'SHSE.600000')

        Returns:
            Dict: 股票信息
        """
        if not self._connected:
            return None

        try:
            result = self._api.get_symbol_infos(
                sec_type1=1010,  # 股票
                symbols=symbol,
                df=False
            )
            if result:
                return result[0]
        except Exception as e:
            print(f"   [掘金] 获取股票 {symbol} 失败: {e}")

        return None

    def get_trading_dates(self, year: int = None) -> List[str]:
        """
        获取交易日历

        Args:
            year: 年份，默认当前年

        Returns:
            List[str]: 交易日列表
        """
        if not self._connected:
            return []

        try:
            year = year or datetime.now().year
            result = self._api.get_trading_dates_by_year(year=year)
            if result and 'trading_dates' in result:
                return result['trading_dates']
        except Exception as e:
            print(f"   [掘金] 获取交易日历失败: {e}")

        return []


def get_stock_market_cap(symbol: str, token: str = None) -> Optional[float]:
    """
    获取股票市值（亿元）

    Args:
        symbol: 股票代码 (如 '600000' 或 'SHSE.600000')
        token: 掘金token

    Returns:
        float: 市值（亿元），失败返回None
    """
    client = JuQuantClient(token)
    if not client.connect():
        return None

    # 转换代码格式
    if not symbol.startswith('SHSE.') and not symbol.startswith('SZSE.'):
        if symbol.startswith('6'):
            symbol = f"SHSE.{symbol}"
        else:
            symbol = f"SZSE.{symbol}"

    info = client.get_stock_info(symbol)
    if info and 'circulation_market_cap' in info:
        cap = info['circulation_market_cap']
        if cap:
            return float(cap) / 100000000  # 转换为亿元

    return None


def get_stock_trend(symbol: str, token: str = None, days: int = 30) -> str:
    """
    获取股票趋势

    Args:
        symbol: 股票代码
        token: 掘金token
        days: 分析天数

    Returns:
        str: 'strong', 'neutral', 或 'weak'
    """
    import pandas as pd

    client = JuQuantClient(token)
    if not client.connect():
        return 'neutral'

    # 转换代码格式
    if not symbol.startswith('SHSE.') and not symbol.startswith('SZSE.'):
        if symbol.startswith('6'):
            symbol = f"SHSE.{symbol}"
        else:
            symbol = f"SZSE.{symbol}"

    history = client.get_cb_history(symbol, days)
    if not history:
        return 'neutral'

    # 转换为DataFrame计算
    df = pd.DataFrame(history)
    if 'close' not in df.columns or len(df) < 15:
        return 'neutral'

    # 计算涨跌幅
    closes = df['close'].dropna()
    if len(closes) < 15:
        return 'neutral'

    pct_changes = closes.pct_change().dropna() * 100
    avg = pct_changes.mean()
    last5 = pct_changes.tail(5).mean()
    up_ratio = (pct_changes > 0).sum() / len(pct_changes)

    if avg > 0.3 and last5 > 0 and up_ratio > 0.5:
        return 'strong'
    elif avg < -0.3 and last5 < 0 and up_ratio < 0.5:
        return 'weak'
    else:
        return 'neutral'


def test_connection(token: str = None) -> bool:
    """
    测试掘金连接

    Args:
        token: token字符串

    Returns:
        bool: 连接是否成功
    """
    client = JuQuantClient(token)
    return client.connect()


if __name__ == "__main__":
    import sys

    print("=== 掘金量化连接测试 ===")
    print("请确保已安装gm库: pip install gm")
    print("并获取token: https://www.myquant.cn")
    print()

    # 测试连接
    token = sys.argv[1] if len(sys.argv) > 1 else None
    success = test_connection(token)

    if success:
        print("\n连接成功！可以使用掘金数据源。")
    else:
        print("\n连接失败，请检查token设置。")
