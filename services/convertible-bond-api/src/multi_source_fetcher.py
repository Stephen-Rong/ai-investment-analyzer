"""
多数据源获取模块
从东方财富、新浪、交易所等获取可转债和正股数据
用于补充AKShare的不足
"""
import json
import time
import requests
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import pandas as pd


class EastMoneyFetcher:
    """东方财富数据获取器"""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Referer': 'http://quote.eastmoney.com/',
        })

    def get_stock_info(self, stock_code: str) -> Dict[str, Any]:
        """获取正股详细信息（市值、行业等）"""
        try:
            url = f"http://push2.eastmoney.com/api/qt/stock/get"
            params = {
                "fltt": 2,
                "fields": "f2,f3,f4,f5,f6,f8,f12,f13,f14,f15,f16,f17,f18,f20,f21,f24,f25,f26,f43,f44,f45,f57,f58,f59,f60,f61,f62,f63,f64,f65,f66,f69,f70,f84,f85,f86,f87,f107,f110,f111,f112,f113,f114",
                "secid": self._convert_code(stock_code)
            }
            resp = self.session.get(url, params=params, timeout=10)
            data = resp.json()

            if data.get('data') and data['data'].get(self._convert_code(stock_code)):
                item = data['data'][self._convert_code(stock_code)]
                return {
                    'stock_code': stock_code,
                    'name': item.get('f14', ''),
                    'price': item.get('f2', 0),
                    'change_pct': item.get('f3', 0),
                    'market_cap': item.get('f20', 0) / 100000000,  # 转换为亿元
                    'pe': item.get('f23', 0),
                    'pb': item.get('f24', 0),
                    'industry': item.get('f124', ''),
                }
        except Exception:
            pass
        return {}

    def _convert_code(self, code: str) -> str:
        """转换股票代码格式"""
        if code.startswith('6'):
            return f"1.{code}"
        return f"0.{code}"

    def get_convertible_bond_list(self) -> pd.DataFrame:
        """从东方财富获取可转债列表"""
        try:
            url = "http://push2.eastmoney.com/api/qt/clist/get"
            params = {
                "pn": 1,
                "pz": 2000,
                "po": 1,
                "np": 1,
                "fid": "f3",
                "fs": "m:BK0508",
                "fields": "f2,f3,f12,f14,f17,f18,f4,f5,f6,f13,f15,f16"
            }
            resp = self.session.get(url, params=params, timeout=15)
            data = resp.json()

            if data.get('data') and data['data'].get('list'):
                items = data['data']['list']
                df = pd.DataFrame(items)
                df = df.rename(columns={
                    'f2': 'price',
                    'f3': 'change_pct',
                    'f12': 'bond_code',
                    'f14': 'bond_name',
                    'f17': 'premium_rate',
                    'f18': 'conversion_value',
                    'f4': 'change_amount',
                    'f5': 'volume',
                    'f6': 'amount',
                    'f13': 'market',
                    'f15': 'high',
                    'f16': 'low'
                })
                return df
        except Exception:
            pass
        return pd.DataFrame()

    def get_stock_hist(self, stock_code: str, days: int = 30) -> pd.DataFrame:
        """获取正股历史行情"""
        try:
            code = self._convert_code(stock_code)
            url = "http://push2.eastmoney.com/api/qt/stock/kline/get"
            params = {
                "fields1": "f1,f2,f3,f4,f5,f6",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f116",
                "klt": 101,  # 日K
                "fqt": 1,    # 前复权
                "secid": code,
                "beg": 0,
                "end": 20500101
            }
            resp = self.session.get(url, params=params, timeout=10)
            data = resp.json()

            if data.get('data') and data['data'].get('klines'):
                klines = data['data']['klines'][-days:]
                records = []
                for kline in klines:
                    parts = kline.split(',')
                    records.append({
                        'date': parts[0],
                        'open': float(parts[1]),
                        'close': float(parts[2]),
                        'high': float(parts[3]),
                        'low': float(parts[4]),
                        'volume': float(parts[5]),
                        'amount': float(parts[6]),
                        'pct_change': float(parts[8]) if len(parts) > 8 else 0
                    })
                return pd.DataFrame(records)
        except Exception:
            pass
        return pd.DataFrame()


class SinaFetcher:
    """新浪数据获取器"""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })

    def get_stock_quote(self, stock_code: str) -> Dict[str, Any]:
        """获取股票实时行情"""
        try:
            url = f"http://hq.sinajs.cn/list={stock_code}"
            resp = self.session.get(url, timeout=10)
            if resp.status_code == 200:
                content = resp.text
                if content and len(content) > 20:
                    parts = content.split('=')[1].split(',')
                    return {
                        'stock_code': stock_code,
                        'name': parts[0],
                        'open': float(parts[1]),
                        'pre_close': float(parts[2]),
                        'price': float(parts[3]),
                        'high': float(parts[4]),
                        'low': float(parts[5]),
                        'volume': float(parts[6]) / 10000,  # 手
                        'amount': float(parts[9]) / 100000000,  # 亿元
                    }
        except Exception:
            pass
        return {}

    def get_bond_quote(self, bond_code: str) -> Dict[str, Any]:
        """获取可转债实时行情"""
        try:
            url = f"http://hq.sinajs.cn/list={bond_code}"
            resp = self.session.get(url, timeout=10)
            if resp.status_code == 200:
                content = resp.text
                if content and len(content) > 20:
                    parts = content.split('=')[1].split(',')
                    return {
                        'bond_code': bond_code,
                        'name': parts[0],
                        'price': float(parts[1]),
                        'open': float(parts[2]),
                        'pre_close': float(parts[3]),
                        'high': float(parts[4]),
                        'low': float(parts[5]),
                        'volume': float(parts[6]) / 100,  # 手
                    }
        except Exception:
            pass
        return {}


class StockExchangeFetcher:
    """交易所数据获取器（上海/深圳）"""

    def get_announcements(self, stock_code: str) -> List[Dict[str, str]]:
        """获取公司公告"""
        try:
            # 使用巨潮资讯网数据（证监会指定披露网站）
            url = "http://www.cninfo.com.cn/new/disclosure/stock"
            params = {
                'stockCode': stock_code,
                'orgId': '',
                'type': 'hgtw',
            }
            resp = requests.get(url, params=params, timeout=15)
            data = resp.json()

            if data and data.get('list'):
                return [{
                    'title': item.get('announcementTitle', ''),
                    'date': item.get('publishDate', '')[:10],
                    'url': item.get('adjunctUrl', '')
                } for item in data['list'][:10]]
        except Exception:
            pass
        return []


class MultiSourceDataFetcher:
    """
    多数据源聚合获取器
    整合AKShare、东方财富、新浪等数据
    """

    def __init__(self):
        self.eastmoney = EastMoneyFetcher()
        self.sina = SinaFetcher()
        self.exchange = StockExchangeFetcher()

    def get_stock_data(self, stock_code: str) -> Dict[str, Any]:
        """获取正股完整数据"""
        data = {}

        # 优先从东方财富获取
        em_data = self.eastmoney.get_stock_info(stock_code)
        if em_data:
            data.update(em_data)

        # 补充新浪数据
        sina_data = self.sina.get_stock_quote(stock_code)
        if sina_data and not data.get('price'):
            data['price'] = sina_data.get('price')

        # 获取历史行情用于计算趋势
        hist_df = self.eastmoney.get_stock_hist(stock_code, days=30)
        if not hist_df.empty:
            data['hist_30d'] = hist_df
            avg_change = hist_df['pct_change'].mean()
            last_5_change = hist_df['pct_change'].tail(5).mean()
            up_days = (hist_df['pct_change'] > 0).sum()
            up_ratio = up_days / len(hist_df)

            if avg_change > 0.3 and last_5_change > 0 and up_ratio > 0.55:
                data['trend'] = 'strong'
            elif avg_change < -0.3 and last_5_change < 0 and up_ratio < 0.45:
                data['trend'] = 'weak'
            else:
                data['trend'] = 'neutral'

        return data

    def get_bond_data(self, bond_code: str) -> Dict[str, Any]:
        """获取可转债数据"""
        sina_data = self.sina.get_bond_quote(bond_code)
        return sina_data

    def merge_bond_data(self, akshare_df: pd.DataFrame) -> pd.DataFrame:
        """
        补充AKShare缺失的数据
        返回增强版DataFrame
        """
        if akshare_df.empty:
            return akshare_df

        print("   [多数据源] 开始补充数据...")

        # 获取所有正股代码
        stock_codes = akshare_df['正股代码'].unique()

        # 获取正股数据（带缓存）
        stock_data_cache = {}
        for code in stock_codes:
            if code and len(str(code)) == 6:
                stock_data_cache[code] = self.get_stock_data(str(code))
            if len(stock_data_cache) % 20 == 0:
                print(f"   [多数据源] 已处理 {len(stock_data_cache)}/{len(stock_codes)} 只正股...")

        # 补充到DataFrame
        market_caps = []
        trends = []
        for _, row in akshare_df.iterrows():
            stock_code = str(row.get('正股代码', ''))
            if stock_code in stock_data_cache:
                sd = stock_data_cache[stock_code]
                market_caps.append(sd.get('market_cap', 0))
                trends.append(sd.get('trend', 'neutral'))
            else:
                market_caps.append(0)
                trends.append('neutral')

        akshare_df['market_cap'] = market_caps
        akshare_df['stock_trend'] = trends

        print(f"   [多数据源] 数据补充完成，新增 {sum(1 for m in market_caps if m > 0)} 条市值数据")

        return akshare_df


def get_stock_market_cap(stock_code: str) -> float:
    """快速获取正股市值"""
    fetcher = EastMoneyFetcher()
    data = fetcher.get_stock_info(stock_code)
    return data.get('market_cap', 0)


def get_stock_trend_from_em(stock_code: str) -> str:
    """从东方财富获取正股趋势"""
    fetcher = EastMoneyFetcher()
    data = fetcher.get_stock_data(stock_code)
    return data.get('trend', 'neutral')
