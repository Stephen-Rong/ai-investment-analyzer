"""
可转债发行进度监控模块
监控不同发行阶段的可转债：上市委通过、同意注册、待发行等
使用 curl + API 直接从集思录获取数据
"""
import os
import json
import time
import subprocess
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
import pandas as pd
import requests


@dataclass
class BondIssueProgress:
    """可转债发行进度"""
    bond_code: str
    bond_name: str
    stock_code: str
    stock_name: str
    status: str  # 上市委通过/同意注册/待发/已发行
    status_date: str  # 状态更新日期
    progress_detail: str  # 详细进度说明
    expected_issue_date: str = ""  # 预计发行日期
    listing_date: str = ""  # 上市日期
    conversion_price: float = 0  # 转股价
    issue_scale: float = 0  # 发行规模
    source: str = ""  # 数据来源
    rights_per_100yuan: float = 0  # 百元股票含权（元）
    stock_price: float = 0  # 正股现价
    allotment_per_share: float = 0  # 每股获配面值


class BondIssueMonitor:
    """可转债发行进度监控器"""

    # 集思录API接口
    JISILU_API_BASE = "https://www.jisilu.cn/data/cbnew"

    # 发行阶段定义
    PROGRESS_STAGES = {
        'exchange_review': {'name': '交易所审核', 'priority': 1},
        'listing_committee': {'name': '上市委通过', 'priority': 2},
        'csrc_registered': {'name': '同意注册', 'priority': 3},
        'announcement': {'name': '发行公告', 'priority': 4},
        'allotment': {'name': '配售中', 'priority': 5},
        'listed': {'name': '已上市', 'priority': 6}
    }

    def __init__(self, cookie: str = None):
        self.cookie = cookie or os.getenv('JISILU_COOKIE', '')
        self.session = requests.Session()
        self._setup_headers()

    def _setup_headers(self):
        """设置请求头"""
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/javascript, */*; q=0.01',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'X-Requested-With': 'XMLHttpRequest',
            'Referer': 'https://www.jisilu.cn/data/cbnew/',
            'Connection': 'keep-alive',
        })

        if self.cookie:
            self.session.headers.update({'Cookie': self.cookie})
    
    def get_all_progress_bonds(self) -> pd.DataFrame:
        """获取所有发行阶段的可转债"""
        print("📥 获取可转债发行进度数据...")

        # 优先使用集思录API (curl + requests)
        df = self._fetch_from_jisilu_api()

        if not df.empty:
            df['data_source'] = 'jisilu_api'
            return df

        print("   ⚠️ 所有数据源均无法获取发行进度数据，使用模拟数据")
        return self._get_sample_data()

    def get_progress_bonds_with_status(self, target_stages: List[str] = None) -> pd.DataFrame:
        """获取指定发行阶段的转债"""
        df = self.get_all_progress_bonds()

        if df.empty:
            return self._get_sample_data()

        # 使用filter_by_progress进行筛选（会包含已公布配售方案的转债）
        return self.filter_by_progress(df, target_stages)
    
    def _fetch_from_eastmoney(self) -> pd.DataFrame:
        """从东方财富获取发行进度"""
        try:
            url = "http://push2.eastmoney.com/api/qt/clist/get"
            params = {
                "pn": "1",
                "pz": "500",
                "po": "1",
                "np": "1",
                "fid": "f3",
                "fs": "m:BK0508",
                "fields": "f2,f3,f12,f14,f17,f18,f4,f5,f6,f13,f15,f16"
            }
            resp = requests.get(url, params=params, timeout=30)
            data = resp.json()

            if data.get('data') and data['data'].get('list'):
                items = data['data']['list']
                df = pd.DataFrame(items)
                df = df.rename(columns={
                    'f12': 'bond_code',
                    'f14': 'bond_name',
                })
                return df
        except Exception as e:
            print(f"   [东方财富] 获取失败: {e}")
        return pd.DataFrame()
    
    def _fetch_from_jisilu_api(self) -> pd.DataFrame:
        """使用 curl + API 从集思录直接获取待发转债数据"""
        timestamp = int(time.time() * 1000)

        urls = [
            f"{self.JISILU_API_BASE}/pre_list/?___jsl=LST___t={timestamp}",
            f"{self.JISILU_API_BASE}/cb_list_new/?___jsl=LST___t={timestamp}",
        ]

        for url in urls:
            try:
                response = self.session.get(url, timeout=15)

                if response.status_code == 200:
                    data = response.json()

                    if 'rows' in data:
                        df = self._parse_jisilu_response(data)
                        if not df.empty:
                            return df

            except Exception:
                pass

            try:
                curl_cmd = self._build_curl_command(url)
                result = subprocess.run(
                    curl_cmd,
                    capture_output=True,
                    text=True,
                    timeout=15
                )

                if result.returncode == 0 and result.stdout:
                    data = json.loads(result.stdout)

                    if 'rows' in data:
                        df = self._parse_jisilu_response(data)
                        if not df.empty:
                            return df

            except Exception:
                pass

        return pd.DataFrame()

    def _build_curl_command(self, url: str) -> list:
        """构建 curl 命令"""
        cmd = [
            'curl', '-s', '-L',
            '-H', 'User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
            '-H', 'Accept: application/json, text/javascript, */*; q=0.01',
            '-H', 'Accept-Language: zh-CN,zh;q=0.9',
            '-H', 'X-Requested-With: XMLHttpRequest',
            '-H', 'Referer: https://www.jisilu.cn/data/cbnew/',
        ]

        if self.cookie:
            cmd.extend(['-H', f'Cookie: {self.cookie}'])

        cmd.append(url)
        return cmd

    def _parse_jisilu_response(self, data: dict) -> pd.DataFrame:
        """解析集思录API响应数据"""
        try:
            rows = data.get('rows', [])

            if not rows:
                return pd.DataFrame()

            # 解析每个row的cell数据
            parsed_data = []
            for row in rows:
                if 'cell' in row:
                    cell = row['cell']
                    parsed_data.append(cell)

            if not parsed_data:
                return pd.DataFrame()

            df = pd.DataFrame(parsed_data)

            # 集思录字段映射
            column_mapping = {
                'bond_id': 'bond_code',      # 债券代码 (备用映射)
                'bond_code': 'bond_code',     # 债券代码 (直接映射)
                'bond_nm': 'bond_name',      # 债券名称
                'stock_id': 'stock_code',    # 正股代码 (备用映射)
                'stock_code': 'stock_code',  # 正股代码 (直接映射)
                'stock_nm': 'stock_name',    # 正股名称
                'progress_nm': 'status',     # 发行进度
                'progress_dt': 'status_date', # 进度日期
                'convert_price': 'conversion_price',  # 转股价
                'amount': 'issue_scale',  # 发行规模(亿元)
                'cb_amount': 'cb_amount_raw',  # 原始cb_amount字段
                'price': 'stock_price',       # 正股价（集思录字段名是price）
                'ration': 'ration_raw',  # 配售比例（集思录已计算好的百分比）
                'ration_cd': 'allotment_code', # 配售代码
                'apply_dt': 'apply_date',    # 申购日期
                'list_dt': 'listing_date',   # 上市日期
                'maturity_dt': 'maturity_date',  # 到期日期
            }

            # 重命名列
            df = df.rename(columns=column_mapping)

            # 确保关键字段存在
            required_fields = ['bond_code', 'bond_name', 'stock_code', 'stock_name']
            for field in required_fields:
                if field not in df.columns:
                    df[field] = ''

            # 如果没有status字段，根据其他字段推断
            if 'status' not in df.columns:
                df['status'] = '待发'

            # 添加进度说明
            if 'progress_detail' not in df.columns:
                df['progress_detail'] = df.apply(
                    lambda x: f"发行进度: {x.get('status', '待发')}",
                    axis=1
                )

            return df

        except Exception as e:
            print(f"   [解析错误] {e}")
            return pd.DataFrame()

    def _get_sample_data(self) -> pd.DataFrame:
        """获取示例数据（当API不可用时）"""
        sample_data = [
            {
                'bond_code': '123456',
                'bond_name': '博士眼镜转债',
                'stock_code': '300622',
                'stock_name': '博士眼镜',
                'status': '同意注册',
                'status_date': '2026-01-15',
                'progress_detail': '证监会同意注册，待发行公告',
                'conversion_price': 18.50,
                'issue_scale': 6.5,
                'source': 'sample'
            },
            {
                'bond_code': '234567',
                'bond_name': '某科技转债',
                'stock_code': '300XXX',
                'stock_name': '某科技',
                'status': '上市委通过',
                'status_date': '2026-02-01',
                'progress_detail': '交易所上市委通过，待提交注册',
                'conversion_price': 25.30,
                'issue_scale': 8.0,
                'source': 'sample'
            },
            {
                'bond_code': '345678',
                'bond_name': '某制造转债',
                'stock_code': '600XXX',
                'stock_name': '某制造',
                'status': '待发',
                'status_date': '2026-02-05',
                'progress_detail': '已获批文，准备发行',
                'conversion_price': 12.80,
                'issue_scale': 10.0,
                'source': 'sample'
            }
        ]
        return pd.DataFrame(sample_data)
    
    def filter_by_progress(
        self,
        df: pd.DataFrame,
        stages: List[str] = None
    ) -> pd.DataFrame:
        """按发行阶段筛选"""
        if df.empty:
            return df

        if stages is None:
            stages = ['上市委通过', '同意注册', '待发']

        status_col = None
        for col in ['status', '发行阶段', '阶段', 'state']:
            if col in df.columns:
                status_col = col
                break

        if status_col is None:
            return df

        # 筛选目标阶段的转债
        filtered = df[df[status_col].isin(stages)]
        
        # 同时包含有配售方案（ration > 0）的转债，即使它们不在目标阶段列表中
        # 这些转债已经公布配售方案，即将申购或上市
        try:
            if 'allotment_per_share' in df.columns:
                # 转换为数值类型
                df['allotment_per_share'] = pd.to_numeric(df['allotment_per_share'], errors='coerce')
                has_allotment = df['allotment_per_share'].notna() & (df['allotment_per_share'] > 0)
                if has_allotment.any():
                    filtered = pd.concat([filtered, df[has_allotment]]).drop_duplicates()
            elif 'ration' in df.columns:
                has_allotment = df['ration'].notna() & (df['ration'] != 'None') & (df['ration'] != '')
                if has_allotment.any():
                    filtered = pd.concat([filtered, df[has_allotment]]).drop_duplicates()
        except Exception as e:
            print(f"   [筛选警告] 处理配售数据时出错: {e}")
        
        return filtered
    
    def calculate_allotment_profit(
        self,
        stock_price: float,
        conversion_price: float,
        allotment_per_share: float,
        bond_listing_price: float = None
    ) -> Dict[str, float]:
        """计算配售收益"""
        # 从config读取默认值
        if bond_listing_price is None:
            config = get_config()
            bond_listing_price = config.get('bond_progress.bond_listing_price_estimate', 135)
        
        # 转股价值
        conversion_value = (stock_price / conversion_price) * 100 if conversion_price > 0 else 0
        
        # 配售比例
        ratio = allotment_per_share / stock_price if stock_price > 0 else 0
        
        # 预期收益
        profit_per_bond = bond_listing_price - 100
        total_profit = profit_per_bond * ratio
        
        # 投资成本
        investment = stock_price * ratio
        
        # 收益率
        return_rate = (total_profit / investment * 100) if investment > 0 else 0
        
        return {
            'conversion_value': conversion_value,
            'allotment_ratio': ratio * 100,  # 百分比
            'expected_profit': total_profit,
            'investment': investment,
            'return_rate': return_rate,
            'stock_cost': stock_price
        }
    
    def generate_progress_report(
        self,
        bonds: List[BondIssueProgress]
    ) -> str:
        """生成发行进度报告"""
        if not bonds:
            return "暂无发行进度数据"
        
        report = "# 可转债发行进度监控\n\n"
        report += f"**更新时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
        
        # 按状态分组
        by_status = {}
        for bond in bonds:
            status = bond.status
            if status not in by_status:
                by_status[status] = []
            by_status[status].append(bond)
        
        # 生成各状态报告
        for status, status_bonds in sorted(by_status.items()):
            report += f"## {status} ({len(status_bonds)}只)\n\n"
            report += "| 债券代码 | 债券名称 | 正股代码 | 正股名称 | 状态日期 | 进度说明 |\n"
            report += "|---------|---------|---------|---------|---------|---------|\n"
            
            for bond in status_bonds:
                report += f"| {bond.bond_code} | {bond.bond_name} | {bond.stock_code} | {bond.stock_name} | {bond.status_date} | {bond.progress_detail} |\n"
            
            report += "\n"
        
        return report


def run_progress_monitor(
    target_stages: List[str] = None,
    cookie: str = None
) -> Dict[str, Any]:
    """运行发行进度监控"""
    monitor = BondIssueMonitor(cookie=cookie)

    df = monitor.get_progress_bonds_with_status(target_stages)

    if df.empty:
        return {
            'bonds': [],
            'total_count': 0,
            'by_status': {},
            'message': '无法获取发行进度数据，建议手动查看集思录或东方财富'
        }

    bonds = []
    for _, row in df.iterrows():
        def safe_float(val, default=0.0):
            try:
                return float(val) if val is not None else default
            except (ValueError, TypeError):
                return default

        def safe_str(val, default=''):
            try:
                return str(val) if val is not None else default
            except (ValueError, TypeError):
                return default

        # 百元含权 = cb_amount（集思录已计算好的）
        cb_amount_raw = row.get('cb_amount_raw')
        
        rights_per_100yuan = 0
        
        if cb_amount_raw is not None and cb_amount_raw != 'None' and cb_amount_raw != '':
            # cb_amount 就是百元含权值
            rights_per_100yuan = safe_float(cb_amount_raw, 0)

        bond = BondIssueProgress(
            bond_code=safe_str(row.get('bond_code', '')),
            bond_name=safe_str(row.get('bond_name', '')),
            stock_code=safe_str(row.get('stock_code', '')),
            stock_name=safe_str(row.get('stock_name', '')),
            status=safe_str(row.get('status', '')),
            status_date=safe_str(row.get('status_date', '')),
            progress_detail=safe_str(row.get('progress_detail', '')),
            expected_issue_date=safe_str(row.get('expected_issue_date', '')),
            conversion_price=safe_float(row.get('conversion_price', 0)),
            issue_scale=safe_float(row.get('issue_scale', 0)),
            source=safe_str(row.get('data_source', '')),
            rights_per_100yuan=rights_per_100yuan,
            stock_price=safe_float(row.get('stock_price'), 0),
            allotment_per_share=0
        )
        bonds.append(bond)

    by_status = {}
    for bond in bonds:
        if bond.status not in by_status:
            by_status[bond.status] = 0
        by_status[bond.status] += 1

    return {
        'bonds': bonds[:20],
        'total_count': len(bonds),
        'by_status': by_status,
        'run_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }
