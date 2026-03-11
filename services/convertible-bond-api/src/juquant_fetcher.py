"""
掘金量化数据源模块
https://www.myquant.cn/docs2/
支持：AKShare + 掘金量化 组合

免费功能：
- 可转债基础信息 (sec_type1=1030)
- 股票历史行情
- 实时/历史Bar数据

需要token认证
"""
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass


@dataclass
class JuQuantConfig:
    """掘金量化配置"""
    token: str = ""
    mode: str = "backtest"  # backtest 或 live


class JuQuantFetcher:
    """
    掘金量化数据获取器
    需要先安装: pip install gm
    """

    def __init__(self, config: JuQuantConfig = None):
        self.config = config
        self._gm_available = False
        self._check_gm()

    def _check_gm(self):
        """检查gm库是否可用"""
        try:
            from gm import api
            self._gm_available = True
        except ImportError:
            print("   [掘金] gm库未安装，请运行: pip install gm")
            self._gm_available = False

    def set_token(self, token: str):
        """设置token"""
        if self._gm_available:
            from gm import api
            api.set_token(token)

    def get_cb_info(self, symbol: str = None) -> List[Dict]:
        """
        获取可转债基础信息
        sec_type1=1030 表示可转债
        """
        if not self._gm_available:
            return []

        from gm import api

        try:
            if symbol:
                # 获取指定转债
                result = api.get_symbol_infos(sec_type1=1030, symbols=symbol)
            else:
                # 获取所有可转债
                result = api.get_symbol_infos(sec_type1=1030)

            if result and len(result) > 0:
                return result
        except Exception as e:
            print(f"   [掘金] 获取可转债信息失败: {e}")

        return []

    def get_stock_info(self, symbol: str) -> Dict:
        """获取股票基础信息"""
        if not self._gm_available:
            return {}

        from gm import api

        try:
            result = api.get_symbol_infos(sec_type1=1, symbols=symbol)  # sec_type1=1 表示股票
            if result:
                return result[0]
        except Exception as e:
            print(f"   [掘金] 获取股票信息失败: {e}")

        return {}

    def get_history_bars(self, symbol: str, frequency: str = "1d",
                         start_date: str = None, end_date: str = None,
                         count: int = 100) -> pd.DataFrame:
        """
        获取历史Bar数据
        frequency: 1d(日), 60s(1分钟), 300s(5分钟)等
        """
        if not self._gm_available:
            return pd.DataFrame()

        from gm import api

        try:
            if start_date and end_date:
                result = api.history(symbol=symbol, frequency=frequency,
                                   start_time=start_date, end_time=end_date,
                                   fields="symbol,open,high,low,close,volume,amount,eob",
                                   adjust=api.ADJUST_PREV, df=True)
            else:
                # 使用count获取最近N条
                result = api.history(symbol=symbol, frequency=frequency,
                                   count=count,
                                   fields="symbol,open,high,low,close,volume,amount,eob",
                                   adjust=api.ADJUST_PREV, df=True)

            if result is not None and len(result) > 0:
                return result
        except Exception as e:
            print(f"   [掘金] 获取历史数据失败: {e}")

        return pd.DataFrame()

    def get_cb_history(self, symbol: str, frequency: str = "1d",
                      start_date: str = None, end_date: str = None) -> pd.DataFrame:
        """获取可转债历史行情"""
        return self.get_history_bars(symbol, frequency, start_date, end_date)

    def get_trading_dates(self, year: int = None) -> List[str]:
        """获取交易日历"""
        if not self._gm_available:
            return []

        from gm import api

        try:
            if year:
                result = api.get_trading_dates_by_year(year=year)
            else:
                # 默认当年
                result = api.get_trading_dates_by_year(year=datetime.now().year)

            if result and 'trading_dates' in result:
                return result['trading_dates']
        except Exception as e:
            print(f"   [掘金] 获取交易日历失败: {e}")

        return []


def fetch_cb_with_juquant(symbol: str = None, token: str = None) -> List[Dict]:
    """
    使用掘金量化获取可转债信息

    使用示例:
        # 设置token
        data = fetch_cb_with_juquant(token="your_token")
        data = fetch_cb_with_juquant(symbol="SHSE.113527")
    """
    fetcher = JuQuantFetcher()

    if token:
        fetcher.set_token(token)

    return fetcher.get_cb_info(symbol)


def get_stock_trend_juquant(stock_code: str, token: str = None) -> str:
    """
    从掘金量化获取股票趋势

    返回: 'strong', 'neutral', 'weak'
    """
    # 转换代码格式
    if stock_code.startswith('6'):
        symbol = f"SHSE.{stock_code}"
    else:
        symbol = f"SZSE.{stock_code}"

    fetcher = JuQuantFetcher()

    if token:
        fetcher.set_token(token)

    # 获取最近30个交易日数据
    df = fetcher.get_history_bars(symbol, frequency="1d", count=30)

    if df.empty or len(df) < 15:
        return 'neutral'

    # 计算趋势
    if 'close' in df.columns:
        df['pct_chg'] = df['close'].pct_change() * 100
        df = df.dropna(subset=['pct_chg'])

        if len(df) >= 15:
            avg = df['pct_chg'].mean()
            last5 = df['pct_chg'].tail(5).mean()
            up_ratio = (df['pct_chg'] > 0).sum() / len(df)

            if avg > 0.3 and last5 > 0 and up_ratio > 0.5:
                return 'strong'
            elif avg < -0.3 and last5 < 0 and up_ratio < 0.5:
                return 'weak'
            else:
                return 'neutral'

    return 'neutral'


def get_stock_market_cap_juquant(stock_code: str, token: str = None) -> Optional[float]:
    """
    从掘金量化获取股票市值（亿元）
    """
    # 转换代码格式
    if stock_code.startswith('6'):
        symbol = f"SHSE.{stock_code}"
    else:
        symbol = f"SZSE.{stock_code}"

    fetcher = JuQuantFetcher()

    if token:
        fetcher.set_token(token)

    info = fetcher.get_stock_info(symbol)

    if info and 'circulation_market_cap' in info:
        cap = info['circulation_market_cap']
        if cap:
            return float(cap) / 100000000  # 转换为亿元

    return None
