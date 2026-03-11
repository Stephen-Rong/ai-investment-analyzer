"""
数据获取模块
同时支持 AKShare 和 集思录(Jisilu) 数据源
使用 curl + API 方式从集思录直接获取数据
"""
import os
import json
import time
import hashlib
import subprocess
import functools
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from pathlib import Path
import pandas as pd
import requests
import akshare as ak
import baostock as bs
from .config import get_config
from .jqdata_client import JQDataClient
from .smart_cache import SmartCache, get_cache


# ========== API响应缓存装饰器 (Web迁移标记: 当前使用内存字典，Web阶段可替换为SQLite/Redis) ==========

def api_cache(ttl_seconds: int = 3600):
    """
    API响应缓存装饰器
    
    Args:
        ttl_seconds: 缓存有效期（秒），默认1小时
    
    Web迁移说明:
    - 当前使用内存字典缓存
    - Web阶段可无缝替换为SQLite/Redis缓存
    - 装饰器模式保持API不变
    """
    def decorator(func):
        cache = {}
        
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            # 生成缓存键
            key_parts = [func.__name__]
            key_parts.extend([str(arg) for arg in args])
            key_parts.extend([f"{k}={v}" for k, v in sorted(kwargs.items())])
            cache_key = hashlib.md5(
                ":".join(key_parts).encode()
            ).hexdigest()
            
            # 检查缓存
            if cache_key in cache:
                result, timestamp = cache[cache_key]
                if time.time() - timestamp < ttl_seconds:
                    print(f"   [缓存命中] {func.__name__}")
                    return result
            
            # 调用API
            result = func(*args, **kwargs)
            cache[cache_key] = (result, time.time())
            return result
        
        return wrapper
    return decorator


class BaostockFetcher:
    """Baostock 数据获取器 - 作为AKShare的备用数据源"""

    def __init__(self):
        self._login_status = False
        self._max_retries = 3

    def _ensure_login(self) -> bool:
        """确保已登录Baostock"""
        if not self._login_status:
            for attempt in range(self._max_retries):
                try:
                    lg = bs.login()
                    if lg.error_code == '0':
                        self._login_status = True
                        return True
                    else:
                        print(f"   ⚠️ Baostock登录失败: {lg.error_msg}")
                        if attempt < self._max_retries - 1:
                            time.sleep(1)
                except Exception as e:
                    print(f"   ⚠️ Baostock登录异常: {e}")
                    if attempt < self._max_retries - 1:
                        time.sleep(1)
            return False
        return True

    def logout(self):
        """登出Baostock"""
        if self._login_status:
            try:
                bs.logout()
                self._login_status = False
            except:
                pass

    def _convert_code_format(self, code: str) -> str:
        """将股票代码转换为Baostock格式"""
        # 6位数字代码
        if len(code) == 6:
            # 60, 68, 69 开头 -> sh
            if code.startswith(('60', '68', '69')):
                return f"sh.{code}"
            # 00, 30, 31 开头 -> sz
            elif code.startswith(('00', '30', '31')):
                return f"sz.{code}"
            # 其他，尝试根据第三位判断
            elif code[0] in ['6', '5', '9']:
                return f"sh.{code}"
            else:
                return f"sz.{code}"
        return code

    def get_stock_valuation(self, stock_codes: List[str]) -> pd.DataFrame:
        """
        批量获取股票估值数据（PE/PB/市值）

        Args:
            stock_codes: 股票代码列表（6位数字格式）

        Returns:
            DataFrame: 包含 stock_code, pe, pb, market_cap
        """
        if not self._ensure_login():
            print("   ⚠️ Baostock登录失败，无法获取数据")
            return pd.DataFrame()

        results = []
        today = datetime.now().strftime("%Y-%m-%d")

        print(f"   [Baostock] 正在获取 {len(stock_codes)} 只股票估值数据...")

        for i, code in enumerate(stock_codes):
            try:
                bs_code = self._convert_code_format(code)

                # 查询历史K线数据（含估值）
                # 使用：close收盘价, peTTM滚动市盈率, pbMRQ市净率
                rs = bs.query_history_k_data_plus(
                    code=bs_code,
                    fields="date,code,close,peTTM,pbMRQ",
                    start_date=today,
                    end_date=today,
                    frequency="d",
                    adjustflag="3"
                )

                if rs.error_code != '0':
                    print(f"   ⚠️ {code} 查询失败: {rs.error_msg}")
                    continue

                # 解析数据
                data_list = []
                while rs.next():
                    data_list.append(rs.get_row_data())

                if not data_list:
                    # 今天无数据，尝试获取最近一天
                    rs = bs.query_history_k_data_plus(
                        code=bs_code,
                        fields="date,code,close,peTTM,pbMRQ",
                        start_date=(datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"),
                        end_date=today,
                        frequency="d",
                        adjustflag="3"
                    )
                    while rs.next():
                        data_list.append(rs.get_row_data())

                    if data_list:
                        # 取最近一天的数据
                        data_list = [data_list[-1]]

                if data_list:
                    df = pd.DataFrame(data_list, columns=rs.fields)

                    # 转换数据类型
                    pe = pd.to_numeric(df['peTTM'].iloc[0], errors='coerce')
                    pb = pd.to_numeric(df['pbMRQ'].iloc[0], errors='coerce')
                    close_price = pd.to_numeric(df['close'].iloc[0], errors='coerce')

                    # 获取总股本计算市值（使用财报数据中的totalShare）
                    total_shares = 0
                    try:
                        # 获取最近季度的财报数据
                        now = datetime.now()
                        year = now.year
                        # 正确计算季度：1-3月=Q1, 4-6月=Q2, 7-9月=Q3, 10-12月=Q4
                        quarter = (now.month - 1) // 3 + 1
                        
                        # 尝试当前季度和过去几个季度
                        attempts = [
                            (2025, 3),  # 优先尝试2025Q3（已知有数据）
                            (year, quarter),
                            (year, quarter-1) if quarter > 1 else (year-1, 4),
                            (year-1, 4),
                        ]
                        
                        for try_year, try_quarter in attempts:
                            if total_shares > 0:
                                break
                            try:
                                rs_profit = bs.query_profit_data(code=bs_code, year=try_year, quarter=try_quarter)
                                
                                if rs_profit.error_code == '0':
                                    if rs_profit.next():
                                        profit_data = rs_profit.get_row_data()
                                        # totalShare是第10个字段（索引9）
                                        if len(profit_data) > 9 and profit_data[9]:
                                            try:
                                                total_shares = float(profit_data[9])
                                                break
                                            except:
                                                pass
                            except:
                                continue
                    except Exception as e:
                        # 静默处理异常
                        pass

                    # 计算市值：股价 * 总股本（亿元）
                    market_cap = 0
                    if pd.notna(close_price) and total_shares > 0:
                        market_cap = (close_price * total_shares) / 100000000

                    results.append({
                        'stock_code': code,
                        'pe': float(pe) if pd.notna(pe) else 0,
                        'pb': float(pb) if pd.notna(pb) else 0,
                        'market_cap': float(market_cap) if market_cap > 0 else 0,
                        'source': 'baostock'
                    })

                # 每10只股票暂停一下，避免请求过快
                if (i + 1) % 10 == 0:
                    time.sleep(0.5)

            except Exception as e:
                print(f"   ⚠️ {code} 处理异常: {e}")
                continue

        if results:
            print(f"   ✅ [Baostock] 成功获取 {len(results)} 只股票估值数据")
            return pd.DataFrame(results)

        return pd.DataFrame()

class AKShareFetcher:
    """AKShare 数据获取器"""
    def __init__(self, cache_dir: str = "data/cache"):
        config = get_config()
        self.cache_hours = config.get('data_sources', {}).get('akshare', {}).get('cache_hours', 2)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        # 初始化智能缓存
        self.smart_cache = SmartCache(cache_dir=cache_dir, default_ttl_hours=self.cache_hours)

    @api_cache(ttl_seconds=1800)  # 30分钟缓存（实时数据更频繁）
    def get_bond_spot(self) -> pd.DataFrame:
        """获取可转债实时数据（价格、涨跌幅等）
        
        Web迁移说明: 已添加 @api_cache 装饰器，当前使用内存缓存
        """
        try:
            df = ak.bond_zh_hs_cov_spot()
            return df
        except Exception as e:
            print(f"AKShare获取实时数据失败: {e}")
            return pd.DataFrame()
    def get_bond_info(self) -> pd.DataFrame:
        """获取可转债基础信息（转股价、正股代码等）"""
        try:
            df = ak.bond_zh_cov_info()
            return df
        except Exception as e:
            print(f"AKShare获取基础信息失败: {e}")
            return pd.DataFrame()
    def get_bond_daily(self, symbol: str) -> pd.DataFrame:
        """获取单只可转债日线"""
        try:
            df = ak.bond_zh_hs_cov_daily(symbol=symbol)
            return df
        except Exception as e:
            print(f"AKShare获取{symbol}日线失败: {e}")
            return pd.DataFrame()
    def get_stock_daily(
        self,
        symbol: str,
        start_date: str = None,
        end_date: str = None
    ) -> pd.DataFrame:
        """获取正股日线数据"""
        if start_date is None:
            start_date = (datetime.now() - timedelta(days=30)).strftime('%Y%m%d')
        if end_date is None:
            end_date = datetime.now().strftime('%Y%m%d')
        try:
            df = ak.stock_zh_a_hist(
                symbol=symbol,
                period="daily",
                start_date=start_date,
                end_date=end_date,
                adjust="qfq"
            )
            return df
        except Exception as e:
            print(f"AKShare获取{symbol}日线失败: {e}")
            return pd.DataFrame()
    def get_allotment_info(self) -> pd.DataFrame:
        """获取配售信息（待发转债）"""
        print("📥 获取配售信息...")
        try:
            # 使用 bond_zh_cov 获取待发转债数据（包含配售信息）
            df = ak.bond_zh_cov()
            if not df.empty:
                print(f"   [AKShare] 获取到 {len(df)} 条转债发行数据")
                # 筛选即将配售的转债（有股权登记日且未上市的）
                # 重命名字段以兼容
                df = df.rename(columns={
                    '债券代码': '债券代码',
                    '债券简称': '债券简称',
                    '正股代码': '正股代码',
                    '正股简称': '正股简称',
                    '正股价': '正股价',
                    '转股价': '转股价',
                    '转股价值': '转股价值',
                    '原股东配售-股权登记日': '配售日',
                    '原股东配售-每股配售额': '每股获配面值',
                    '申购日期': '申购日',
                    '上市时间': '上市日'
                })
                # 过滤有配售信息的记录
                df = df[df['配售日'].notna()]
                print(f"   其中 {len(df)} 条包含配售信息")
                return df
        except Exception as e:
            print(f"   [AKShare] 获取失败: {e}")
        
        # 备用：使用基础信息接口
        print("   尝试备用接口...")
        try:
            df = ak.bond_zh_cov_info()
            if not df.empty:
                print(f"   [AKShare-备用] 获取到 {len(df)} 条记录")
                return df
        except Exception as e:
            print(f"   [AKShare-备用] 失败: {e}")
        
        return pd.DataFrame()
    def get_stock_info(self, symbol: str) -> Dict[str, Any]:
        """获取股票基本信息"""
        try:
            df = ak.stock_info_a_code_name()
            row = df[df['code'] == symbol]
            if not row.empty:
                return {
                    'code': symbol,
                    'name': row['name'].iloc[0],
                    'market': row.get('market', '').iloc[0] if 'market' in row.columns else ''
                }
        except Exception as e:
            print(f"获取股票信息失败: {e}")
        return {'code': symbol, 'name': '', 'market': ''}

    def get_stock_financial_data(self, stock_codes: List[str]) -> pd.DataFrame:
        """
        批量获取正股最新财务数据（使用 AKShare）
        
        返回字段：
        - stock_code: 正股代码
        - debt_ratio: 资产负债率（%）
        - monetary_capital: 货币资金（亿元）
        - operating_cashflow: 经营现金流净额（亿元）
        """
        if not stock_codes:
            return pd.DataFrame()
        
        print(f"   [AKShare] 正在获取 {len(stock_codes)} 只股票财务数据...")
        
        results = []
        
        for stock_code in stock_codes[:50]:  # 限制数量避免请求过多
            try:
                # 使用东方财富的财务指标接口
                # 获取最新一期的财务指标
                df = ak.stock_financial_analysis_indicator(symbol=stock_code)
                
                if not df.empty:
                    # 取最新一期数据
                    latest = df.iloc[0]
                    
                    # 提取关键指标
                    result = {
                        'stock_code': stock_code,
                        'debt_ratio': float(latest.get('资产负债率', 0)),
                        'monetary_capital': float(latest.get('货币资金', 0)) / 100000000,  # 转为亿元
                        'operating_cashflow': float(latest.get('经营活动产生的现金流量净额', 0)) / 100000000,
                        'total_assets': float(latest.get('总资产', 0)) / 100000000,
                    }
                    results.append(result)
                    
            except Exception as e:
                # 单个股票失败不影响其他
                continue
        
        if results:
            df = pd.DataFrame(results)
            print(f"   [AKShare] 成功获取 {len(df)} 只股票财务数据")
            return df
        else:
            print("   [AKShare] 未获取到财务数据")
            return pd.DataFrame()

    def get_institution_holding_data(self, stock_codes: List[str]) -> pd.DataFrame:
        """
        获取机构持仓数据（使用 AKShare - 东方财富股东数据）

        返回字段：
        - stock_code: 正股代码
        - institution_count: 机构数量（十大流通股东中识别为机构的数量）
        - total_institution_holding: 机构合计持股比例（%）
        """
        if not stock_codes:
            return pd.DataFrame()

        print(f"   [AKShare] 正在获取 {len(stock_codes)} 只股票机构持仓数据...")

        results = []
        # 获取最新报告期（格式：YYYYMMDD）
        from datetime import datetime
        current_year = datetime.now().year
        # 尝试获取最新季度的数据（季度末：0331, 0630, 0930, 1231）
        quarters = [
            f"{current_year}0930",
            f"{current_year}0630",
            f"{current_year}0331",
            f"{current_year-1}1231"
        ]

        for stock_code in stock_codes[:30]:  # 限制数量避免请求过多
            for quarter in quarters:
                try:
                    # 使用 stock_gdfx_holding_analyse_em 获取股东数据
                    df = ak.stock_gdfx_holding_analyse_em(date=quarter)

                    if df.empty:
                        continue

                    # 筛选当前股票的股东数据
                    stock_holders = df[df['股票代码'] == stock_code]

                    if stock_holders.empty:
                        continue

                    # 识别机构股东（根据股东类型）
                    # 股东类型包括：投资公司、基金、社保、保险、QFII等
                    institution_types = ['投资公司', '基金', '社保', '保险', 'QFII', '信托', '券商']
                    institution_holders = stock_holders[
                        stock_holders['股东类型'].isin(institution_types)
                    ]

                    # 计算机构数量和持仓
                    institution_count = len(institution_holders)

                    # 如果有机构数据，添加到结果
                    if institution_count > 0:
                        # 计算机构合计持股比例（通过流通市值反推）
                        # 这里简化处理，只记录机构数量
                        result = {
                            'stock_code': stock_code,
                            'institution_count': institution_count,
                            'report_date': quarter,
                        }
                        results.append(result)
                    break  # 成功获取数据，跳出季度循环

                except Exception as e:
                    # 该季度失败，尝试下一季度
                    continue

        if results:
            df = pd.DataFrame(results)
            print(f"   [AKShare] 成功获取 {len(df)} 只股票机构持仓数据")
            return df
        else:
            print("   [AKShare] 未获取到机构持仓数据")
            return pd.DataFrame()

    # ========== 估值数据获取（新增）==========

    VALUATION_SOURCES = [
        {
            "name": "stock_zh_a_spot_em",
            "priority": 1,
            "type": "realtime",
            "fields": {"代码": "stock_code", "市盈率": "pe", "市净率": "pb", "总市值": "market_cap"}
        },
    ]

    def get_stock_valuation(
        self,
        stock_codes: List[str],
        use_cache: bool = True,
        cache_ttl_hours: int = 2
    ) -> pd.DataFrame:
        """
        获取正股估值数据（PE/PB/市值）

        数据源优先级：
        1. SmartCache (本地缓存 - 2小时TTL)
        2. stock_zh_a_spot_em (东方财富实时)
        3. Baostock (备用数据源)
        4. stock_zh_a_hist (历史数据估算)

        Args:
            stock_codes: 正股代码列表
            use_cache: 是否使用缓存（默认True）
            cache_ttl_hours: 缓存过期时间（默认2小时）

        Returns:
            DataFrame: 包含 stock_code, pe, pb, market_cap
        """
        if not stock_codes:
            return pd.DataFrame()

        print(f"   [估值数据] 正在获取 {len(stock_codes)} 只股票估值数据...")

        cache_key = f"stock_valuation_{datetime.now().strftime('%Y%m%d')}"
        ttl = timedelta(hours=cache_ttl_hours)

        # 1. 查缓存（使用SmartCache）
        if use_cache:
            cached_df = self.smart_cache.get_dataframe(
                cache_key,
                filter_key='stock_code',
                filter_values=stock_codes,
                ttl=ttl
            )
            if cached_df is not None and not cached_df.empty:
                print(f"   ✅ [缓存] 获取到 {len(cached_df)} 只股票估值数据")
                return cached_df

        # 2. 尝试主数据源（实时）
        result = self._fetch_valuation_realtime(stock_codes)

        # 3. 尝试Baostock备用
        if result.empty:
            print("   ⚠️ 实时数据获取失败，尝试Baostock备用...")
            baostock_fetcher = BaostockFetcher()
            result = baostock_fetcher.get_stock_valuation(stock_codes)
            baostock_fetcher.logout()

        # 4. 尝试AKShare历史数据估算（最后备用）
        if result.empty:
            print("   ⚠️ Baostock获取失败，尝试历史数据估算...")
            result = self._fetch_valuation_from_history(stock_codes)

        # 5. 保存缓存（使用SmartCache，支持增量更新）
        if not result.empty:
            self.smart_cache.set_dataframe(
                cache_key,
                result,
                merge_key='stock_code',
                use_memory=True
            )
            print(f"   ✅ [数据源] 获取到 {len(result)} 只股票估值数据")
            
            # 打印缓存统计
            stats = self.smart_cache.get_stats()
            if stats['saves'] % 10 == 0:  # 每10次保存打印一次统计
                self.smart_cache.print_stats()
        else:
            print("   ⚠️ 所有数据源均无法获取估值数据")

        return result

    def _fetch_valuation_realtime(self, stock_codes: List[str]) -> pd.DataFrame:
        """从实时数据源获取估值"""
        try:
            # 主数据源
            df = ak.stock_zh_a_spot_em()
            if df is None or df.empty:
                return pd.DataFrame()

            # 字段映射
            field_map = {
                '代码': 'stock_code',
                '市盈率': 'pe',
                '市净率': 'pb',
                '总市值': 'market_cap'
            }
            df = df.rename(columns=field_map)

            # 筛选目标
            df = df[df['stock_code'].isin(stock_codes)]

            # 确保数值类型
            for col in ['pe', 'pb', 'market_cap']:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

            return df

        except Exception as e:
            print(f"   ⚠️ [stock_zh_a_spot_em] 获取失败: {e}")
            return pd.DataFrame()

    def _fetch_valuation_from_history(self, stock_codes: List[str]) -> pd.DataFrame:
        """从历史数据估算估值"""
        results = []

        for stock_code in stock_codes:
            try:
                # 获取最近60个交易日
                df = ak.stock_zh_a_hist(
                    symbol=stock_code,
                    period="daily",
                    start_date=(datetime.now() - timedelta(days=90)).strftime('%Y%m%d'),
                    end_date=datetime.now().strftime('%Y%m%d'),
                    adjust="qfq"
                )

                if df is None or df.empty:
                    continue

                # 计算平均收盘价
                close_col = '收盘' if '收盘' in df.columns else 'close'
                avg_close = df[close_col].mean()

                # 估算PE/PB（需要基本面数据，这里给出0作为占位）
                # 实际使用中需要从财报数据获取每股净资产等
                results.append({
                    'stock_code': stock_code,
                    'pe': 0,  # 无法从K线估算
                    'pb': 0,  # 无法从K线估算
                    'market_cap': 0,  # 无法从K线估算
                    'price': avg_close,
                    'source': 'history'
                })

            except Exception:
                continue

        if results:
            return pd.DataFrame(results)
        return pd.DataFrame()

    def clear_valuation_cache(self):
        """清理估值缓存（使用SmartCache）"""
        self.smart_cache.delete("stock_valuation")
        print("   ✅ 估值缓存已清理")

class DataCalculator:
    """数据计算器 - 计算转股价值和溢价率"""
    @staticmethod
    def calculate_conversion_value(
        stock_price: float,
        conversion_price: float
    ) -> float:
        """计算转股价值
        转股价值 = 正股现价 ÷ 转股价 × 100
        """
        if conversion_price and conversion_price > 0:
            return (stock_price / conversion_price) * 100
        return 0
    @staticmethod
    def calculate_premium_rate(
        bond_price: float,
        conversion_value: float
    ) -> float:
        """计算转股溢价率
        转股溢价率 = (转债现价 - 转股价值) ÷ 转股价值 × 100%
        """
        if conversion_value and conversion_value > 0:
            return ((bond_price - conversion_value) / conversion_value) * 100
        return 0
class EastMoneyFetcher:
    """东方财富数据获取器"""
    
    def get_bond_list(self) -> pd.DataFrame:
        """获取可转债完整数据（包含溢价率、转股价值）"""
        url = "http://push2.eastmoney.com/api/qt/clist/get"
        params = {
            "pn": "1",
            "pz": "600",
            "po": "1",
            "np": "1",
            "fid": "f3",
            "fs": "m:BK0508",
            "fields": "f2,f3,f12,f14,f17,f18,f4,f5,f6,f13,f15,f16"
        }
        
        try:
            resp = requests.get(url, params=params, timeout=30)
            data = resp.json()
            
            items = data['data']['list']
            df = pd.DataFrame(items)
            
            df = df.rename(columns={
                'f2': 'price',
                'f3': 'change_percent',
                'f12': 'code',
                'f14': 'name',
                'f17': 'premium_rate',
                'f18': 'conversion_value',
                'f4': 'change_amount',
                'f5': 'volume',
                'f6': 'amount',
                'f13': 'market',
                'f15': 'high',
                'f16': 'low'
            })
            
            # 确保数值类型
            df['price'] = pd.to_numeric(df['price'], errors='coerce').fillna(0)
            df['premium_rate'] = pd.to_numeric(df['premium_rate'], errors='coerce').fillna(0)
            df['conversion_value'] = pd.to_numeric(df['conversion_value'], errors='coerce').fillna(0)
            df['amount'] = pd.to_numeric(df['amount'], errors='coerce').fillna(0)
            
            return df
            
        except Exception as e:
            print(f"东方财富API失败: {e}")
            return pd.DataFrame()
class BondDataFetcher:
    """可转债数据获取器（统一入口 - 基于AKShare）"""
    def __init__(self, config_path: str = None):
        self.config = get_config(config_path)
        cache_dir = self.config.get('data.cache_dir', 'data/cache')
        self.aksharer = AKShareFetcher(cache_dir=cache_dir)
        self.calculator = DataCalculator()
        self.jqdata_client = None
    
    def _get_jqdata_client(self) -> JQDataClient:
        """获取聚宽客户端（延迟初始化）"""
        if self.jqdata_client is None:
            self.jqdata_client = JQDataClient()
        return self.jqdata_client
    
    @api_cache(ttl_seconds=3600)  # 1小时缓存
    def get_bond_list(self, use_jqdata: bool = True) -> pd.DataFrame:
        """
        获取完整的可转债数据（合并 AKShare + 聚宽）
        
        Args:
            use_jqdata: 是否使用聚宽数据增强（默认True）
        
        Returns:
            DataFrame: 包含所有原有字段 + 聚宽补充字段
        
        Web迁移说明: 已添加 @api_cache 装饰器，当前使用内存缓存
        """
        print("📥 获取可转债数据...")
        print("   [主数据源: AKShare]")

        try:
            # 使用 bond_zh_cov 获取完整数据
            df = ak.bond_zh_cov()
            print(f"   ✅ [bond_zh_cov] 获取到 {len(df)} 条转债数据")

            # 获取实时行情价格（用于更新价格数据）
            try:
                df_spot = ak.bond_zh_hs_cov_spot()
                df_spot['trade'] = pd.to_numeric(df_spot['trade'], errors='coerce').fillna(0)
                df_spot['changepercent'] = pd.to_numeric(df_spot['changepercent'], errors='coerce').fillna(0)
                df_spot['amount'] = pd.to_numeric(df_spot['amount'], errors='coerce').fillna(0)
                df_spot = df_spot.rename(columns={'code': 'bond_code_for_merge', 'name': 'name_spot'})
                print(f"   ✅ [bond_zh_hs_cov_spot] 获取到 {len(df_spot)} 条实时行情")
            except Exception as e:
                print(f"   ⚠️ [实时行情] 获取失败: {e}")
                df_spot = pd.DataFrame()
            
            # 获取债券详细信息（用于到期日期等）
            try:
                # bond_zh_cov_info() 只返回1条数据，改用 bond_zh_cov_info_ths()
                df_info = ak.bond_zh_cov_info_ths()
                if not df_info.empty and '债券代码' in df_info.columns and '到期时间' in df_info.columns:
                    df = df.merge(
                        df_info[['债券代码', '到期时间']],
                        on='债券代码',
                        how='left'
                    )
                    df = df.rename(columns={'到期时间': 'expire_date'})
                    expire_count = df['expire_date'].notna().sum()
                    print(f"   ✅ [bond_zh_cov_info_ths] 获取到 {expire_count} 条到期日期数据")
                else:
                    print(f"   ⚠️ [bond_zh_cov_info_ths] 返回数据不完整")
            except Exception as e:
                print(f"   ⚠️ [债券信息] 获取失败: {e}")

            # 重命名字段以兼容
            rename_map = {
                '债券代码': 'code',
                '债券简称': 'name',
                '正股代码': 'stock_code',
                '正股简称': 'stock_name',
                '正股价': 'stock_price',
                '转股价': 'conversion_price',
                '转股价值': 'conversion_value',
                '剩余年限': 'remaining_years',
                '到期时间': 'maturity_date',
                '发行规模': 'issue_scale',
                '到期税前收益': 'ytm',
                '债现价': 'price_old',
                '转股溢价率': 'premium_rate',
                '成交额': 'amount',
                '纯债价值': 'bond_value',
                '涨跌幅': 'price_change'
            }
            for old, new in rename_map.items():
                if old in df.columns:
                    df = df.rename(columns={old: new})

            # 合并实时行情数据
            if not df_spot.empty and 'bond_code_for_merge' in df_spot.columns:
                df = df.merge(df_spot[['bond_code_for_merge', 'trade', 'changepercent', 'amount']], 
                             left_on='code', right_on='bond_code_for_merge', how='left')
                # 用实时价格更新价格列（如果实时价格有效）
                df['price'] = df.apply(
                    lambda row: row['trade'] if pd.notna(row['trade']) and row['trade'] > 0 else row.get('price_old', 0),
                    axis=1
                )
                df['price_change'] = df.apply(
                    lambda row: row['changepercent'] if pd.notna(row['changepercent']) else row.get('price_change', 0),
                    axis=1
                )
                # 用实时成交额更新（spot数据中的amount已直接合并为amount列）
                # 清理临时列
                df = df.drop(columns=['bond_code_for_merge', 'price_old', 'trade', 'changepercent'], errors='ignore')

            # 获取强赎数据（从集思录 API）
            try:
                redeem_df = ak.bond_cb_redeem_jsl()
                if not redeem_df.empty:
                    redeem_df = redeem_df.rename(columns={
                        '代码': 'code_redeem',
                        '强赎天计数': 'redeem_days',
                        '强赎状态': 'redeem_status',
                        '强赎条款': 'redeem_clause',
                        '强赎触发价': 'redeem_trigger_price'
                    })
                    # 合并强赎数据
                    df = df.merge(
                        redeem_df[['code_redeem', 'redeem_days', 'redeem_status', 'redeem_clause', 'redeem_trigger_price']],
                        left_on='code', right_on='code_redeem', how='left'
                    )
                    print(f"   ✅ [bond_cb_redeem_jsl] 获取到 {len(redeem_df)} 条强赎数据")
            except Exception as e:
                print(f"   ⚠️ [强赎数据] 获取失败: {e}")

            # 计算剩余年限（优先使用到期日期，否则从上市时间+6年估算）
            from datetime import datetime
            today = datetime.now()
            
            if 'expire_date' in df.columns:
                # 使用实际到期日期
                df['remaining_years'] = df['expire_date'].apply(
                    lambda x: (pd.to_datetime(x) - today).days / 365 if pd.notna(x) else None
                )
            
            # 对于没有到期日期的，使用上市时间+6年估算
            if '上市时间' in df.columns:
                # 如果没有remaining_years列，创建它
                if 'remaining_years' not in df.columns:
                    df['remaining_years'] = None
                    
                # 对缺失值使用上市时间+6年估算
                mask = df['remaining_years'].isna() | (df['remaining_years'] == 999)
                if mask.any():
                    df.loc[mask, 'remaining_years'] = df.loc[mask, '上市时间'].apply(
                        lambda x: max(0, 6 - (today - pd.to_datetime(x)).days / 365) if pd.notna(x) else 3.0
                    )
            
            # 填充缺失值（默认3年）
            if 'remaining_years' in df.columns:
                df['remaining_years'] = df['remaining_years'].fillna(3.0)
            
            # 转换数值类型
            numeric_cols = ['price', 'premium_rate', 'amount', 'stock_price', 'conversion_price', 'conversion_value', 'remaining_years', 'ytm', 'bond_value', 'price_change']
            for col in numeric_cols:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

            df['data_source'] = 'akshare_bond_zh_cov'
            
            # 合并聚宽数据（如果启用）
            if use_jqdata:
                try:
                    print("   [聚宽] 尝试获取补充数据...")
                    jq_client = self._get_jqdata_client()
                    
                    if jq_client.connect():
                        jq_df = jq_client.get_cb_basic_info()
                        
                        if not jq_df.empty:
                            # 合并数据（以转债代码匹配）
                            # 聚宽的 code 列是纯数字代码，AKShare的也是
                            # 只选择存在的字段
                            merge_cols = ['code', 'jq_code', 'stock_code_jq', 'start_date', 'end_date']
                            if 'conversion_start_date' in jq_df.columns:
                                merge_cols.append('conversion_start_date')
                            
                            df = df.merge(
                                jq_df[merge_cols],
                                left_on='code',
                                right_on='code',
                                how='left'
                            )
                            
                            # 如果AKShare的stock_code为空，使用聚宽的补充
                            df['stock_code'] = df.apply(
                                lambda row: row['stock_code'] if pd.notna(row.get('stock_code')) and row.get('stock_code') != '' 
                                else row.get('stock_code_jq', ''),
                                axis=1
                            )
                            
                            # 重命名聚宽字段，避免混淆（只重命名存在的字段）
                            rename_cols = {
                                'start_date': 'jq_list_date',
                                'end_date': 'jq_delisted_date'
                            }
                            if 'conversion_start_date' in df.columns:
                                rename_cols['conversion_start_date'] = 'jq_conversion_start_date'
                            df = df.rename(columns=rename_cols)
                            
                            # 清理临时列
                            df = df.drop(columns=['stock_code_jq'], errors='ignore')
                            
                            print(f"   ✅ [聚宽] 基础数据合并完成")
                            
                            # 注意：聚宽估值数据（PE/PB/市值）在免费版有时间限制
                            # 如需完整财务数据，请申请试用/正式版或使用其他数据源
                            # 当前版本仅使用 AKShare + 聚宽基础数据（正股代码映射）
                            
                            # 获取机构持仓数据（使用 AKShare）
                            # 注意：AKShare机构持仓接口较慢，建议减少查询数量或定期缓存
                            try:
                                print("   [AKShare] 获取机构持仓数据（首次加载较慢，请等待）...")
                                # 提取所有有效的正股代码
                                stock_codes = df['stock_code'].dropna().unique().tolist()
                                stock_codes = [code for code in stock_codes if code and len(str(code)) == 6]
                                
                                if stock_codes:
                                    # 限制数量避免请求过多（接口较慢，限制10只股票）
                                    stock_codes = stock_codes[:10]
                                    holding_df = self.aksharer.get_institution_holding_data(stock_codes)
                                    
                                    if not holding_df.empty:
                                        # 合并机构持仓数据（以正股代码匹配）
                                        df = df.merge(
                                            holding_df,
                                            left_on='stock_code',
                                            right_on='stock_code',
                                            how='left'
                                        )
                                        print(f"   ✅ [AKShare] 机构持仓数据合并完成，新增字段: institution_count")
                                    else:
                                        print("   ⚠️ [AKShare] 未获取到机构持仓数据（该股票暂无机构持仓数据）")
                                else:
                                    print("   ⚠️ [AKShare] 无有效正股代码，跳过机构持仓数据")
                            except Exception as e:
                                print(f"   ⚠️ [AKShare] 机构持仓数据获取失败: {e}")
                                print("   提示：如需机构持仓数据，建议申请聚宽正式版或使用其他数据源")
                                # 不影响主流程
                        else:
                            print("   ⚠️ [聚宽] 未获取到基础数据")
                    else:
                        print("   ⚠️ [聚宽] 连接失败，跳过")
                        
                except Exception as e:
                    print(f"   ⚠️ [聚宽] 数据合并失败: {e}")
                    # 不影响主流程，继续返回AKShare数据
            
            print(f"   📊 数据字段: 价格、溢价率、转股价值、成交额")
            return df

        except Exception as e:
            print(f"   ❌ [bond_zh_cov] 获取失败: {e}")
            import traceback
            traceback.print_exc()
        
        # 备用：使用东方财富
        print("   [备用] 尝试东方财富...")
        ef = EastMoneyFetcher()
        result = ef.get_bond_list()
        
        if not result.empty:
            print(f"   ✅ [数据源: 东方财富] 获取到 {len(result)} 只可转债")
            result['data_source'] = 'eastmoney'
            return result
        
        print("   ❌ [错误] 所有数据源都无法获取数据")
        return pd.DataFrame()
    def get_allotment_info(self) -> pd.DataFrame:
        """获取配售信息（基于AKShare）"""
        print("📥 获取配售信息...")

        # 使用AKShare
        akshare_data = self.aksharer.get_allotment_info()
        if not akshare_data.empty:
            print(f"   ✅ [数据源: AKShare] 获取到 {len(akshare_data)} 条配售数据")
            akshare_data['data_source'] = 'akshare'
            return akshare_data

        print("   ❌ [错误] 无法获取配售数据")
        return pd.DataFrame()
    def get_stock_daily(
        self,
        symbol: str,
        start_date: str = None,
        end_date: str = None
    ) -> pd.DataFrame:
        """获取正股日线"""
        return self.aksharer.get_stock_daily(symbol, start_date, end_date)
    
    def get_bond_approval_data(self) -> pd.DataFrame:
        """
        获取可转债批文/同意注册数据
        从发行进度监控获取还未公告发行的转债，用于纯正股抢权博弈
        
        Returns:
            DataFrame with columns:
            - 债券代码, 债券简称, 正股代码, 正股简称
            - 正股价, 百元含权等
        """
        print("📥 获取可转债发行进度数据（用于抢权博弈）...")
        
        df_list = []
        
        # 方法1: 从发行进度监控获取"同意注册"和"待发"状态的债券
        try:
            print("   📥 从发行进度监控获取...")
            from .bond_progress import BondIssueMonitor
            
            monitor = BondIssueMonitor()
            # 获取"同意注册"和"待发"状态 - 这些是还未公告发行的
            progress_df = monitor.get_progress_bonds_with_status(['同意注册', '待发', '上市委通过'])
            
            if not progress_df.empty:
                # 重命名字段
                rename_map = {
                    'bond_code': '债券代码',
                    'bond_name': '债券简称',
                    'stock_code': '正股代码',
                    'stock_name': '正股简称',
                    'stock_price': '正股价',
                    'status': '发行阶段',
                    'status_date': '状态日期',
                    'conversion_price': '转股价',
                    'issue_scale': '发行规模'
                }
                for old, new in rename_map.items():
                    if old in progress_df.columns:
                        progress_df = progress_df.rename(columns={old: new})
                
                # 尝试从集思录获取配售数据（如果已公告但未发行的债券）
                # 这些债券还没有完整的配售数据
                # cb_amount_raw 包含百元含权数据，直接使用
                if 'cb_amount_raw' in progress_df.columns:
                    progress_df['rights_per_100yuan'] = pd.to_numeric(
                        progress_df['cb_amount_raw'], errors='coerce'
                    ).fillna(0)
                else:
                    progress_df['rights_per_100yuan'] = 0
                
                progress_df['allotment_per_share'] = 0
                
                # 用status_date作为批准日期的参考
                progress_df['approval_date'] = progress_df.get('状态日期', None)
                
                print(f"      获取到 {len(progress_df)} 只待发行转债")
                df_list.append(progress_df)
                
        except Exception as e:
            print(f"      ⚠️ 获取失败: {e}")
        
        # 方法2: 从bond_zh_cov获取已公告但未上市的债券
        if not df_list:
            try:
                print("   📥 从配售数据获取已公告未上市债券...")
                cov_df = ak.bond_zh_cov()
                
                if not cov_df.empty:
                    # 筛选已公告（申购日）但未上市
                    if '申购日期' in cov_df.columns and '上市时间' in cov_df.columns:
                        cov_df['申购日期'] = pd.to_datetime(cov_df['申购日期'], errors='coerce')
                        cov_df['上市时间'] = pd.to_datetime(cov_df['上市时间'], errors='coerce')
                        
                        # 有申购日但还没上市的
                        has_apply_date = cov_df['申购日期'].notna()
                        no_listing = cov_df['上市时间'].isna()
                        
                        pending = cov_df[has_apply_date & no_listing]
                        
                        if not pending.empty:
                            rename_map = {
                                '债券代码': '债券代码',
                                '债券简称': '债券简称',
                                '正股代码': '正股代码',
                                '正股简称': '正股简称',
                                '正股价': '正股价',
                                '发行规模': '发行规模',
                                '申购日期': '申购日期'
                            }
                            for old, new in rename_map.items():
                                if old in pending.columns and new not in pending.columns:
                                    pending = pending.rename(columns={old: new})
                            
                            # 计算百元含权
                            allotment_col = None
                            for col in ['原股东配售-每股配售额', '每股获配面值']:
                                if col in pending.columns:
                                    allotment_col = col
                                    break
                            
                            if allotment_col:
                                pending['allotment_per_share'] = pd.to_numeric(pending[allotment_col], errors='coerce').fillna(0)
                            else:
                                pending['allotment_per_share'] = 0
                            
                            pending['正股价'] = pd.to_numeric(pending['正股价'], errors='coerce').fillna(0)
                            pending['rights_per_100yuan'] = pending.apply(
                                lambda r: float(r['allotment_per_share']) / float(r['正股价']) * 100 if float(r['正股价']) > 0 else 0,
                                axis=1
                            )
                            
                            # 估算T日 = 申购日 - 3天
                            pending['估算T日'] = pending['申购日期'] - pd.Timedelta(days=3)
                            pending['approval_date'] = pending['申购日期'] - pd.Timedelta(days=15)
                            
                            print(f"      获取到 {len(pending)} 只已公告未上市转债")
                            df_list.append(pending)
                            
            except Exception as e:
                print(f"      ⚠️ 获取失败: {e}")
        
        if not df_list:
            print("   ⚠️ 未获取到任何数据")
            return pd.DataFrame()
        
        # 合并所有数据
        df = pd.concat(df_list, ignore_index=True)
        
        # 去重
        if '正股代码' in df.columns:
            df = df.drop_duplicates(subset=['正股代码'], keep='first')
        
        print(f"   ✅ 共获取 {len(df)} 只相关转债")
        return df
    
    def get_newly_announced_bonds(self, days: int = 2) -> pd.DataFrame:
        """
        获取最近N天内新发布发行公告的债券
        
        Args:
            days: 查询最近N天内的公告 (默认2天)
        
        Returns:
            DataFrame with newly announced bonds
        """
        print(f"📥 获取最近{days}天内新发布的发行公告...")
        
        try:
            # 获取当前待发债券数据
            current_df = self.get_allotment_info()
            
            if current_df.empty:
                return pd.DataFrame()
            
            # 筛选有实际发行公告日期的债券 (非估算)
            # 通常已公告的债券会有'申购日'或'股权登记日'
            today = datetime.now()
            cutoff_date = today - timedelta(days=days)
            
            announced_bonds = []
            
            for _, row in current_df.iterrows():
                # 检查是否有申购日 (表示已发布发行公告)
                apply_date = row.get('申购日', '') or row.get('purchase_date', '')
                
                if apply_date and apply_date != '':
                    try:
                        apply_dt = pd.to_datetime(apply_date)
                        if apply_dt >= cutoff_date:
                            announced_bonds.append({
                                'bond_code': row.get('债券代码', ''),
                                'bond_name': row.get('债券简称', ''),
                                'stock_code': row.get('正股代码', ''),
                                'stock_name': row.get('正股简称', ''),
                                'apply_date': apply_date,
                                'allotment_date': row.get('配售日', ''),
                                'announcement_date': (apply_dt - timedelta(days=3)).strftime('%Y-%m-%d')
                            })
                    except:
                        continue
            
            if announced_bonds:
                result_df = pd.DataFrame(announced_bonds)
                print(f"   ✅ 发现 {len(result_df)} 只新发布发行公告的债券")
                return result_df
            else:
                print("   ℹ️ 最近{days}天内无新发行公告")
                return pd.DataFrame()
                
        except Exception as e:
            print(f"   ❌ 获取新公告数据失败: {e}")
            return pd.DataFrame()

class DataManager:
    """数据管理器"""
    def __init__(self, config_path: str = None):
        self.config = get_config(config_path)
        self.fetcher = BondDataFetcher(config_path)
        self._ensure_dirs()
    def _ensure_dirs(self):
        """确保目录存在"""
        dirs = [
            self.config.get('data.raw_dir'),
            self.config.get('data.processed_dir'),
            self.config.get('data.cache_dir')
        ]
        for d in dirs:
            if d:
                os.makedirs(d, exist_ok=True)
    def fetch_all_bonds(self) -> pd.DataFrame:
        """获取全部可转债数据"""
        bonds = self.fetcher.get_bond_list()
        cache_dir = self.config.get('data.cache_dir')
        date_str = datetime.now().strftime('%Y%m%d')
        cache_path = os.path.join(cache_dir, f'bonds_{date_str}.csv')
        if not bonds.empty:
            bonds.to_csv(cache_path, index=False, encoding='utf-8-sig')
            print(f"   已缓存: {cache_path}")
        return bonds
    def load_cached_bonds(self, date: str = None) -> Optional[pd.DataFrame]:
        """加载缓存的可转债数据"""
        cache_dir = self.config.get('data.cache_dir')
        if date is None:
            date = datetime.now().strftime('%Y%m%d')
        cache_path = os.path.join(cache_dir, f'bonds_{date}.csv')
        if os.path.exists(cache_path):
            return pd.read_csv(cache_path)
        return None