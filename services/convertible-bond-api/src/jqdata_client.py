"""
聚宽(JQData)数据源模块 - 强赎博弈专用
官网: https://www.joinquant.com
安装: pip install jqdatasdk

注意: 当前版本(1.9.8)可用API:
- get_all_securities(types=['conbond']) - 获取可转债列表
- get_price() - 获取历史价格
"""
import os
import jqdatasdk as jq
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import pandas as pd


class JQDataClient:
    """聚宽数据客户端"""

    def __init__(self, username: str = None, password: str = None):
        self.username = username or os.getenv("JQ_USERNAME", "")
        self.password = password or os.getenv("JQ_PASSWORD", "")
        self._connected = False

    def connect(self) -> bool:
        """连接聚宽"""
        if not self.username or not self.password:
            print("   [聚宽] 请设置 JQ_USERNAME 和 JQ_PASSWORD")
            return False

        try:
            jq.auth(self.username, self.password)
            self._connected = True
            print(f"   [聚宽] 连接成功")
            return True
        except Exception as e:
            print(f"   [聚宽] 连接失败: {e}")
            return False

    def get_all_cb_info(self) -> pd.DataFrame:
        """获取所有可转债基础信息"""
        if not self._connected:
            return pd.DataFrame()

        try:
            securities = jq.get_all_securities(types=['conbond'])
            # 过滤未退市
            securities = securities[securities['end_date'] > pd.Timestamp.now()]
            return securities
        except Exception as e:
            print(f"   [聚宽] 获取可转债信息失败: {e}")
            return pd.DataFrame()

    def get_cb_basic_info(self) -> pd.DataFrame:
        """
        获取可转债基础信息（用于数据合并验证）
        返回字段：
        - code: 转债代码（聚宽格式如 110033.XSHG）
        - name: 转债名称
        - stock_code: 正股代码（聚宽格式）
        - stock_name: 正股名称
        - start_date: 上市日期
        - end_date: 退市日期
        - conversion_start_date: 转股起始日
        """
        if not self._connected:
            return pd.DataFrame()

        try:
            # 获取可转债列表
            securities = jq.get_all_securities(types=['conbond'])
            
            if securities.empty:
                return pd.DataFrame()
            
            # 重置索引，将代码变为列
            securities = securities.reset_index()
            securities = securities.rename(columns={'index': 'jq_code'})
            
            # 转换日期格式
            today = pd.Timestamp.now()
            
            # 过滤已退市的（保留未退市或最近退市的）
            securities = securities[securities['end_date'] > today - pd.Timedelta(days=30)]
            
            # 提取正股代码（underlying_symbol列）
            # 聚宽格式：正股代码为 underlying_symbol 列
            if 'underlying_symbol' in securities.columns:
                securities['stock_code_jq'] = securities['underlying_symbol']
                # 转换为普通格式（去掉 .XSHG/.XSHE 后缀）
                securities['stock_code'] = securities['underlying_symbol'].apply(
                    lambda x: str(x).split('.')[0] if pd.notna(x) else ''
                )
            else:
                securities['stock_code'] = ''
                securities['stock_code_jq'] = ''
            
            # 提取纯转债代码（去掉后缀）
            securities['code'] = securities['jq_code'].apply(
                lambda x: str(x).split('.')[0] if pd.notna(x) else ''
            )
            
            # 选择需要的字段（只选存在的字段）
            available_cols = ['code', 'jq_code', 'name', 'display_name',
                'stock_code', 'stock_code_jq',
                'start_date', 'end_date']
            
            # 如果存在 conversion_start_date 则添加
            if 'conversion_start_date' in securities.columns:
                available_cols.append('conversion_start_date')
            
            result = securities[available_cols].copy()
            
            print(f"   [聚宽] 获取到 {len(result)} 只可转债基础信息")
            return result
            
        except Exception as e:
            print(f"   [聚宽] 获取可转债基础信息失败: {e}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()

    def get_price(self, security: str, count: int = 30) -> pd.DataFrame:
        """获取历史价格"""
        if not self._connected:
            return pd.DataFrame()

        try:
            df = jq.get_price(
                security=security,
                count=count,
                panel=False
            )
            return df
        except Exception as e:
            print(f"   [聚宽] 获取价格失败: {e}")
            return pd.DataFrame()

    def get_stock_trend(self, stock_code: str, days: int = 30) -> str:
        """获取正股趋势"""
        # 转换代码格式
        if stock_code.startswith('6') or stock_code.startswith('8'):
            jq_code = f"{stock_code}.XSHG"
        else:
            jq_code = f"{stock_code}.XSHE"

        df = self.get_price(jq_code, days)

        if df is None or df.empty or len(df) < 15:
            return 'neutral'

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

    def get_stock_financial_data(self, stock_codes: List[str]) -> pd.DataFrame:
        """
        批量获取正股估值数据（使用 jqdatasdk get_valuation）
        
        返回字段：
        - stock_code: 正股代码（普通格式）
        - market_cap: 总市值（亿元）
        - pe_ratio: 市盈率
        - pb_ratio: 市净率
        - circulating_market_cap: 流通市值（亿元）
        """
        if not self._connected or not stock_codes:
            return pd.DataFrame()

        try:
            # 转换为聚宽格式
            jq_codes = []
            for code in stock_codes:
                if code.startswith('6') or code.startswith('8'):
                    jq_codes.append(f"{code}.XSHG")
                else:
                    jq_codes.append(f"{code}.XSHE")
            
            print(f"   [聚宽] 正在查询 {len(jq_codes)} 只股票估值数据...")
            
            try:
                # 使用 get_valuation 获取估值数据
                # 使用允许的时间范围（免费版限制：2024-11-04 至 2025-11-11）
                # 使用范围内的固定日期
                end_date = '2025-02-01'  # 在免费版允许的范围内
                
                df = jq.get_valuation(jq_codes, end_date=end_date, count=1)
                
                if df is not None and not df.empty:
                    # 转换代码格式
                    df['stock_code'] = df['code'].apply(
                        lambda x: str(x).split('.')[0] if pd.notna(x) else ''
                    )
                    
                    # 重命名字段并转换单位
                    result = pd.DataFrame({
                        'stock_code': df['stock_code'],
                        'jq_market_cap': df['market_cap'],  # 总市值（亿元）
                        'jq_pe_ratio': df['pe_ratio'],  # 市盈率
                        'jq_pb_ratio': df['pb_ratio'],  # 市净率
                        'jq_circulating_cap': df['circulating_market_cap'],  # 流通市值（亿元）
                        'jq_turnover_ratio': df['turnover_ratio'],  # 换手率
                    })
                    
                    print(f"   [聚宽] 获取到 {len(result)} 只股票估值数据")
                    return result
                else:
                    print("   [聚宽] get_valuation 返回空数据")
                    return pd.DataFrame()
                    
            except Exception as e2:
                print(f"   [聚宽] get_valuation 调用失败: {e2}")
                return pd.DataFrame()
            
        except Exception as e:
            print(f"   [聚宽] 获取估值数据失败: {e}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()


def convert_to_jq_code(code: str) -> str:
    """转换代码为聚宽格式"""
    if code.startswith('6') or code.startswith('8'):
        return f"{code}.XSHG"
    elif code.startswith('0') or code.startswith('3'):
        return f"{code}.XSHE"
    return code


def enrich_bond_data(df: pd.DataFrame) -> pd.DataFrame:
    """使用聚宽数据增强债券DataFrame"""
    if df.empty:
        return df

    print("   [聚宽] 补充数据...")

    client = JQDataClient()
    if not client.connect():
        return df

    trends = []

    for _, row in df.iterrows():
        stock_code = str(row.get('正股代码', row.get('stock_code', '')))
        if len(stock_code) == 6:
            trend = client.get_stock_trend(stock_code)
            trends.append(trend)
        else:
            trends.append('neutral')

    df['stock_trend'] = trends
    print(f"   [聚宽] 数据补充完成")
    return df


def test_connection():
    """测试连接"""
    print("=== 测试聚宽连接 ===")
    client = JQDataClient()

    if not client.connect():
        print("连接失败")
        return False

    try:
        # 测试获取可转债
        print("\n测试获取可转债...")
        cb = client.get_all_cb_info()
        print(f"可转债数量: {len(cb)}")

        if not cb.empty:
            print("\n可转债示例:")
            print(cb.head(3))

        # 测试获取价格
        print("\n测试获取价格...")
        price_df = client.get_price('118039.XSHG', count=5)
        if not price_df.empty:
            print(f"获取成功: {len(price_df)} 条")
            print(price_df.tail(2))
        else:
            print("获取失败")

        print("\n连接测试成功！")
        return True

    except Exception as e:
        print(f"测试失败: {e}")
        return False


if __name__ == "__main__":
    test_connection()
