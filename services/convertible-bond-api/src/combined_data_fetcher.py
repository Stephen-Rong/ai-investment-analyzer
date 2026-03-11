"""
组合数据源模块 v1.0
整合 AKShare + Baostock + 新浪财经 等免费数据源
专门用于强赎博弈策略
"""
import akshare as ak
import baostock as bs
import requests
import pandas as pd
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any


class CombinedDataFetcher:
    """
    组合数据获取器
    策略：优先使用AKShare，Baostock作为备份和验证
    """

    def __init__(self):
        self.data_cache = {}
        self.cache_timeout = 3600  # 1小时缓存

    def get_all_cb_data(self) -> pd.DataFrame:
        """
        获取全部可转债数据（AKShare核心数据）
        """
        print("   [AKShare] 获取可转债基础数据...")

        try:
            df = ak.bond_zh_cov()
            print(f"   [AKShare] 获取到 {len(df)} 条可转债数据")
            return df
        except Exception as e:
            print(f"   [AKShare] 获取失败: {e}")
            return pd.DataFrame()

    def get_redeem_data(self) -> pd.DataFrame:
        """
        获取强赎相关数据
        """
        print("   [AKShare] 获取强赎数据...")

        try:
            df = ak.bond_cb_redeem_jsl()
            print(f"   [AKShare] 获取到 {len(df)} 条强赎数据")
            return df
        except Exception as e:
            print(f"   [AKShare] 强赎数据获取失败: {e}")
            return pd.DataFrame()

    def get_spot_data(self) -> pd.DataFrame:
        """
        获取实时行情数据
        """
        print("   [AKShare] 获取实时行情...")

        try:
            df = ak.bond_zh_hs_cov_spot()
            print(f"   [AKShare] 获取到 {len(df)} 条实时行情")
            return df
        except Exception as e:
            print(f"   [AKShare] 实时行情获取失败: {e}")
            return pd.DataFrame()

    def get_stock_history_baostock(self, stock_code: str, days: int = 30) -> pd.DataFrame:
        """
        从Baostock获取正股历史数据
        """
        try:
            # 转换代码格式
            if stock_code.startswith('6'):
                bs_code = f"sh.{stock_code}"
            elif stock_code.startswith('0') or stock_code.startswith('3'):
                bs_code = f"sz.{stock_code}"
            else:
                return pd.DataFrame()

            end_date = datetime.now().strftime('%Y-%m-%d')
            start_date = (datetime.now() - timedelta(days=days+30)).strftime('%Y-%m-%d')

            rs = bs.query_history_k_data_plus(
                code=bs_code,
                fields="date,open,high,low,close,volume",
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
                # 计算涨跌幅
                df['close'] = pd.to_numeric(df['close'], errors='coerce')
                df['pct_chg'] = df['close'].pct_change() * 100
                return df
        except Exception:
            pass
        return pd.DataFrame()

    def get_stock_trend(self, stock_code: str) -> str:
        """
        获取正股趋势分析
        返回: 'strong', 'neutral', 'weak'
        """
        # 检查缓存
        cache_key = f"trend_{stock_code}"
        if cache_key in self.data_cache:
            cached_time, trend = self.data_cache[cache_key]
            if time.time() - cached_time < self.cache_timeout:
                return trend

        try:
            df = self.get_stock_history_baostock(stock_code)
            if df.empty or len(df) < 15:
                trend = 'neutral'
            else:
                df['pct_chg'] = pd.to_numeric(df['pct_chg'], errors='coerce')
                df = df.dropna(subset=['pct_chg'])

                if len(df) < 15:
                    trend = 'neutral'
                else:
                    avg = df['pct_chg'].mean()
                    last5 = df['pct_chg'].tail(5).mean()
                    last10 = df['pct_chg'].tail(10).mean()
                    up_ratio = (df['pct_chg'] > 0).sum() / len(df)

                    # 判断标准
                    is_strong = avg > 0.3 and last5 > 0 and (up_ratio > 0.5 or last10 > 0.5)
                    is_weak = avg < -0.3 and last5 < 0 and up_ratio < 0.5

                    if is_strong:
                        trend = 'strong'
                    elif is_weak:
                        trend = 'weak'
                    else:
                        trend = 'neutral'

            # 保存缓存
            self.data_cache[cache_key] = (time.time(), trend)
            return trend

        except Exception:
            return 'neutral'

    def get_stock_market_cap_baostock(self, stock_code: str) -> Optional[float]:
        """
        从Baostock获取正股市值（亿元）
        """
        try:
            # 转换代码格式
            if stock_code.startswith('6'):
                bs_code = f"sh.{stock_code}"
            elif stock_code.startswith('0') or stock_code.startswith('3'):
                bs_code = f"sz.{stock_code}"
            else:
                return None

            rs = bs.query_stock_industry(code=bs_code)
            data_list = []
            while (rs.error_code == '0') and rs.next():
                data_list.append(rs.get_row_data())

            if data_list:
                df = pd.DataFrame(data_list, columns=rs.fields)
                if not df.empty and 'market_capitalization' in df.columns:
                    cap = df.iloc[0].get('market_capitalization')
                    if cap:
                        return float(cap) / 100000000  # 转换为亿元
        except Exception:
            pass
        return None

    def get_cb_comparison(self) -> pd.DataFrame:
        """
        获取可转债对比数据
        """
        print("   [AKShare] 获取可转债对比数据...")

        try:
            df = ak.bond_cov_comparison()
            print(f"   [AKShare] 获取到 {len(df)} 条对比数据")
            return df
        except Exception as e:
            print(f"   [AKShare] 对比数据获取失败: {e}")
            return pd.DataFrame()

    def merge_all_data(self) -> pd.DataFrame:
        """
        合并所有数据，创建完整的分析DataFrame
        """
        print("\n   [数据合并] 开始整合多源数据...")

        # 1. 获取核心数据
        df_main = self.get_all_cb_data()
        if df_main.empty:
            print("   [错误] 无法获取核心数据")
            return pd.DataFrame()

        # 2. 获取强赎数据
        df_redeem = self.get_redeem_data()

        # 3. 获取实时行情
        df_spot = self.get_spot_data()

        # 4. 合并数据
        if not df_redeem.empty:
            df_main = df_main.merge(
                df_redeem[['代码', '强赎天计数', '强赎状态']],
                left_on='债券代码',
                right_on='代码',
                how='left'
            )

        if not df_spot.empty:
            df_main = df_main.merge(
                df_spot[['代码', '成交额', '涨跌幅']],
                left_on='债券代码',
                right_on='代码',
                how='left'
            )

        print(f"   [数据合并] 完成，共 {len(df_main)} 条数据")

        return df_main

    def enrich_with_baostock(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        使用Baostock补充正股数据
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
                cap = self.get_stock_market_cap_baostock(stock_code)
                market_caps.append(cap if cap else 0)
            else:
                trends.append('neutral')
                market_caps.append(0)

            if (idx + 1) % 50 == 0:
                print(f"   [Baostock] 已处理 {idx+1}/{total}...")

        df['stock_trend'] = trends
        df['market_cap'] = market_caps

        trend_count = sum(1 for t in trends if t != 'neutral')
        print(f"   [Baostock] 数据补充完成，趋势分析成功 {trend_count}/{total}")

        return df


class SinaBackupFetcher:
    """
    新浪财经备份数据源
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })

    def get_cb_list(self) -> pd.DataFrame:
        """获取可转债列表"""
        try:
            url = "http://push2.eastmoney.com/api/qt/clist/get"
            params = {
                "pn": 1,
                "pz": 2000,
                "po": 1,
                "np": 1,
                "fid": "f3",
                "fs": "m:BK0508",
                "fields": "f2,f3,f12,f14,f17,f18"
            }
            resp = self.session.get(url, params=params, timeout=20)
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
                    'f18': 'conversion_value'
                })
                return df
        except Exception:
            pass
        return pd.DataFrame()


def fetch_combined_data() -> Dict[str, Any]:
    """
    组合数据获取入口函数
    返回所有分析所需数据
    """
    print("\n=== 组合数据获取 ===")

    results = {}

    # 连接Baostock
    bs.login()

    try:
        fetcher = CombinedDataFetcher()

        # 获取核心数据
        results['main'] = fetcher.get_all_cb_data()
        results['redeem'] = fetcher.get_redeem_data()
        results['spot'] = fetcher.get_spot_data()

        # 合并数据
        if not results['main'].empty:
            df_merged = fetcher.merge_all_data()

            # 补充Baostock数据
            df_enriched = fetcher.enrich_with_baostock(df_merged)
            results['enriched'] = df_enriched

    finally:
        bs.logout()

    return results


def quick_get_stock_trend(stock_code: str) -> str:
    """快速获取股票趋势"""
    bs.login()
    try:
        fetcher = CombinedDataFetcher()
        return fetcher.get_stock_trend(stock_code)
    finally:
        bs.logout()


def quick_get_market_cap(stock_code: str) -> Optional[float]:
    """快速获取市值"""
    bs.login()
    try:
        fetcher = CombinedDataFetcher()
        return fetcher.get_stock_market_cap_baostock(stock_code)
    finally:
        bs.logout()
