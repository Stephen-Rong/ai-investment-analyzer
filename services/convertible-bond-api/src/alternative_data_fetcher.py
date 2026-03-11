"""
替代数据源获取模块
支持 Baostock、新浪财经等免费数据源
"""
import baostock as bs
import pandas as pd
import requests
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any


class BaostockFetcher:
    """Baostock 数据获取器"""

    def __init__(self):
        self.connected = False
        self._connect()

    def _connect(self):
        """连接Baostock"""
        try:
            lg = bs.login()
            if lg.error_code == '0':
                self.connected = True
        except Exception:
            pass

    def logout(self):
        """断开连接"""
        if self.connected:
            try:
                bs.logout()
            except Exception:
                pass

    def get_stock_list(self) -> pd.DataFrame:
        """获取所有A股股票列表"""
        if not self.connected:
            return pd.DataFrame()

        try:
            rs = bs.query_stock_basic()
            data_list = []
            while (rs.error_code == '0') and rs.next():
                data_list.append(rs.get_row_data())
            if data_list:
                df = pd.DataFrame(data_list, columns=rs.fields)
                return df
        except Exception:
            pass
        return pd.DataFrame()

    def get_stock_history(self, code: str, fields: str = "date,open,high,low,close,volume") -> pd.DataFrame:
        """
        获取股票历史K线数据
        code格式: 'sh.600000' 或 'sz.000001'
        """
        if not self.connected:
            return pd.DataFrame()

        try:
            # 最近30个交易日
            end_date = datetime.now().strftime('%Y-%m-%d')
            start_date = (datetime.now() - timedelta(days=60)).strftime('%Y-%m-%d')

            rs = bs.query_history_k_data_plus(
                code=code,
                fields=fields,
                start_date=start_date,
                end_date=end_date,
                frequency="d",
                adjustflag="2"  # 前复权
            )

            data_list = []
            while (rs.error_code == '0') and rs.next():
                data_list.append(rs.get_row_data())
            if data_list:
                df = pd.DataFrame(data_list, columns=rs.fields)
                return df
        except Exception:
            pass
        return pd.DataFrame()

    def get_bond_list(self) -> pd.DataFrame:
        """获取可转债列表"""
        if not self.connected:
            return pd.DataFrame()

        try:
            rs = bs.query_bond_basic()
            data_list = []
            while (rs.error_code == '0') and rs.next():
                data_list.append(rs.get_row_data())
            if data_list:
                df = pd.DataFrame(data_list, columns=rs.fields)
                return df
        except Exception:
            pass
        return pd.DataFrame()

    def get_stock_industry(self, code: str) -> str:
        """获取股票所属行业"""
        if not self.connected:
            return ""

        try:
            stock_list = self.get_stock_list()
            if not stock_list.empty:
                match = stock_list[stock_list['code'] == code]
                if not match.empty:
                    return match.iloc[0].get('industry', '')
        except Exception:
            pass
        return ""


class SinaFetcher:
    """新浪财经数据获取器"""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://finance.sina.com.cn/',
        })

    def get_convertible_bonds(self) -> pd.DataFrame:
        """获取可转债列表"""
        try:
            url = "https://stock.finance.sina.com.cn/bondinfo/api/openapi.php/ConsBondService.getConsBondList"
            resp = self.session.get(url, timeout=20)
            data = resp.json()

            if data.get('result') and data['result'].get('status'):
                bonds = data['result']['data']['list']
                if bonds:
                    df = pd.DataFrame(bonds)
                    return df
        except Exception:
            pass
        return pd.DataFrame()

    def get_bond_detail(self, bond_code: str) -> Dict[str, Any]:
        """获取可转债详情"""
        try:
            url = f"https://finance.sina.com.cn/bond/info/{bond_code}.html"
            resp = self.session.get(url, timeout=15)
            # 解析HTML获取数据
            # 这里简化处理，返回空
        except Exception:
            pass
        return {}

    def get_stock_realtime(self, stock_code: str) -> Dict[str, Any]:
        """获取股票实时行情"""
        try:
            url = f"http://hq.sinajs.cn/list={stock_code}"
            resp = self.session.get(url, timeout=10)
            if resp.status_code == 200 and len(resp.text) > 20:
                content = resp.text.split('=')[1].rstrip(';')
                parts = content.split(',')
                return {
                    'stock_code': stock_code,
                    'name': parts[0],
                    'price': float(parts[1]),
                    'change_pct': float(parts[2]),
                    'open': float(parts[3]),
                    'high': float(parts[4]),
                    'low': float(parts[5]),
                    'volume': float(parts[6]) / 10000,  # 手
                }
        except Exception:
            pass
        return {}


class AlternativeDataManager:
    """
    替代数据源管理器
    整合Baostock、新浪等数据源
    """

    def __init__(self):
        self.baostock = BaostockFetcher()
        self.sina = SinaFetcher()

    def get_stock_trend(self, stock_code: str) -> str:
        """
        获取股票趋势分析
        返回: 'strong', 'neutral', 'weak'
        """
        if not self.baostock.connected:
            return 'neutral'

        try:
            # 转换代码格式
            if stock_code.startswith('6'):
                bs_code = f"sh.{stock_code}"
            elif stock_code.startswith('0') or stock_code.startswith('3'):
                bs_code = f"sz.{stock_code}"
            else:
                return 'neutral'

            df = self.baostock.get_stock_history(bs_code)
            if df.empty or len(df) < 10:
                return 'neutral'

            # 计算趋势指标
            df['pct_change'] = pd.to_numeric(df['pct_change'], errors='coerce')
            df = df.dropna(subset=['pct_change'])

            if len(df) < 10:
                return 'neutral'

            avg_change = df['pct_change'].mean()
            last_5_avg = df['pct_change'].tail(5).mean()
            up_days_ratio = (df['pct_change'] > 0).sum() / len(df)

            if avg_change > 0.3 and last_5_avg > 0 and up_days_ratio > 0.55:
                return 'strong'
            elif avg_change < -0.3 and last_5_avg < 0 and up_days_ratio < 0.45:
                return 'weak'
            else:
                return 'neutral'

        except Exception:
            pass
        return 'neutral'

    def get_stock_market_cap(self, stock_code: str) -> Optional[float]:
        """获取股票市值（亿元）"""
        if not self.baostock.connected:
            return None

        try:
            stock_list = self.baostock.get_stock_list()
            if stock_list.empty:
                return None

            # 匹配代码
            if stock_code.startswith('6'):
                bs_code = f"sh.{stock_code}"
            else:
                bs_code = f"sz.{stock_code}"

            match = stock_list[stock_list['code'] == bs_code]
            if not match.empty:
                market_cap = match.iloc[0].get('market_capitalization')
                if market_cap and float(market_cap) > 0:
                    return float(market_cap) / 100000000  # 转换为亿元
        except Exception:
            pass
        return None

    def get_bond_info_from_sina(self) -> pd.DataFrame:
        """从新浪获取可转债信息"""
        return self.sina.get_convertible_bonds()

    def enrich_bond_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        补充债券数据
        返回增强版DataFrame
        """
        if df.empty:
            return df

        print("   [Baostock] 补充正股数据...")

        trends = []
        market_caps = []

        total = len(df)
        for idx, row in df.iterrows():
            stock_code = str(row.get('正股代码', ''))

            if len(stock_code) == 6:
                # 获取趋势
                trend = self.get_stock_trend(stock_code)
                trends.append(trend)

                # 获取市值
                cap = self.get_stock_market_cap(stock_code)
                market_caps.append(cap if cap else 0)
            else:
                trends.append('neutral')
                market_caps.append(0)

            if (idx + 1) % 50 == 0:
                print(f"   [Baostock] 已处理 {idx+1}/{total}...")

        df['stock_trend'] = trends
        df['market_cap'] = market_caps

        print(f"   [Baostock] 数据补充完成")

        return df

    def close(self):
        """关闭连接"""
        self.baostock.logout()


def get_stock_trend_baostock(stock_code: str) -> str:
    """快速获取股票趋势"""
    manager = AlternativeDataManager()
    trend = manager.get_stock_trend(stock_code)
    manager.close()
    return trend


def get_stock_market_cap_baostock(stock_code: str) -> Optional[float]:
    """快速获取股票市值"""
    manager = AlternativeDataManager()
    cap = manager.get_stock_market_cap(stock_code)
    manager.close()
    return cap
