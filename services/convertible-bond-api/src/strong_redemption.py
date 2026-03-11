"""
强赎博弈策略模块 v2.0
核心逻辑：潜伏「还没触发强赎、但快达标」的可转债，赌上市公司为了「不还转债的钱」，会主动把股价拉到强赎价，带动转债大涨。
铁律3条（必背）：
1. 只做「公告前」- 一旦公司发强赎公告，立刻结束博弈，利好出尽就是顶
2. 不碰高溢价 - 溢价率＞30%，正股拉不动转债，白涨
3. 不恋战 - 达标后3～5天不公告，或股价跌破强赎价，直接止损走

v2.0 新增两阶段评分：
- Phase 1: 粗筛（3维评分：progress/willingness/value）
- Phase 2: 精筛（5维评分：补充elasticity/safety，仅对"可做"以上标的）
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import pandas as pd
import akshare as ak
from .config import get_config


# 股票趋势缓存（避免重复请求）
_stock_trend_cache: Dict[str, str] = {}

# 市值缓存（避免重复请求）
_market_cap_cache: Dict[str, Optional[float]] = {}

# Baostock 全局实例（避免重复登录）
_baostock_fetcher = None

def _get_baostock_fetcher():
    """获取全局 BaostockFetcher 实例（单例模式）"""
    global _baostock_fetcher
    if _baostock_fetcher is None:
        from .data_fetcher import BaostockFetcher
        _baostock_fetcher = BaostockFetcher()
    return _baostock_fetcher

def cleanup_baostock():
    """清理 Baostock 连接（在程序退出时调用）"""
    global _baostock_fetcher
    if _baostock_fetcher is not None:
        _baostock_fetcher.logout()
        _baostock_fetcher = None


def get_stock_trend(stock_code: str) -> str:
    """
    获取正股近30日走势趋势
    返回: "strong" (偏强), "neutral" (震荡), "weak" (偏弱)
    使用缓存避免重复请求
    """
    global _stock_trend_cache

    if not stock_code:
        return "neutral"

    if stock_code in _stock_trend_cache:
        return _stock_trend_cache[stock_code]

    try:
        start_date = (datetime.now() - timedelta(days=30)).strftime('%Y%m%d')
        end_date = datetime.now().strftime('%Y%m%d')

        df = ak.stock_zh_a_hist(
            symbol=stock_code,
            period="daily",
            start_date=start_date,
            end_date=end_date,
            adjust="qfq"
        )

        if df is None or df.empty or len(df) < 5:
            _stock_trend_cache[stock_code] = "neutral"
            return "neutral"

        df['涨跌幅'] = pd.to_numeric(df['涨跌幅'], errors='coerce')
        df = df.dropna(subset=['涨跌幅'])

        if len(df) < 5:
            _stock_trend_cache[stock_code] = "neutral"
            return "neutral"

        avg_change = df['涨跌幅'].mean()
        last_5_avg = df['涨跌幅'].tail(5).mean()
        up_days_ratio = (df['涨跌幅'] > 0).sum() / len(df)

        if avg_change > 0.3 and last_5_avg > 0 and up_days_ratio > 0.55:
            trend = "strong"
        elif avg_change < -0.3 and last_5_avg < 0 and up_days_ratio < 0.45:
            trend = "weak"
        else:
            trend = "neutral"

        _stock_trend_cache[stock_code] = trend
        return trend

    except Exception:
        _stock_trend_cache[stock_code] = "neutral"
        return "neutral"


def get_market_cap(stock_code: str) -> Optional[float]:
    """
    获取正股市值（单位：亿元）
    优先使用 akshare stock_zh_a_spot_em 接口，失败时使用 Baostock 备用
    返回: 市值（亿元）或 None（获取失败）
    使用缓存避免重复请求
    """
    global _market_cap_cache

    if not stock_code:
        return None

    if stock_code in _market_cap_cache:
        return _market_cap_cache[stock_code]

    market_cap = None

    # 尝试1: AKShare 实时数据
    try:
        df = ak.stock_zh_a_spot_em()

        if df is not None and not df.empty:
            for _, row in df.iterrows():
                code_val = str(row.get('代码', ''))
                if code_val == stock_code:
                    cap_val = row.get('总市值', row.get('市值'))
                    if pd.notna(cap_val):
                        try:
                            if isinstance(cap_val, str):
                                cap_str = cap_val.replace('亿', '').replace('万', '').replace(',', '').strip()
                                market_cap = float(cap_str)
                            else:
                                market_cap = float(cap_val)
                        except:
                            pass
                    break

        if market_cap is not None and market_cap > 0:
            _market_cap_cache[stock_code] = market_cap
            return market_cap
    except Exception:
        pass

    # 尝试2: Baostock 备用数据源（使用全局实例，避免重复登录）
    if market_cap is None or market_cap <= 0:
        try:
            fetcher = _get_baostock_fetcher()
            result_df = fetcher.get_stock_valuation([stock_code])
            # 注意：这里不调用logout，保持连接复用

            if not result_df.empty and 'market_cap' in result_df.columns:
                cap_value = result_df['market_cap'].iloc[0]
                if cap_value > 0:
                    market_cap = float(cap_value)
        except Exception:
            pass

    _market_cap_cache[stock_code] = market_cap
    return market_cap


def get_market_caps_batch(stock_codes: List[str]) -> Dict[str, Optional[float]]:
    """
    批量获取正股市值（单位：亿元）- 优化版本
    优先使用 Baostock 批量获取，减少API调用次数
    返回: {stock_code: market_cap} 字典
    """
    global _market_cap_cache
    
    if not stock_codes:
        return {}
    
    # 过滤已缓存的股票
    codes_to_fetch = []
    result = {}
    
    for code in stock_codes:
        if code in _market_cap_cache:
            result[code] = _market_cap_cache[code]
        else:
            codes_to_fetch.append(code)
    
    if not codes_to_fetch:
        return result
    
    # 使用 Baostock 批量获取
    try:
        fetcher = _get_baostock_fetcher()
        result_df = fetcher.get_stock_valuation(codes_to_fetch)
        
        if not result_df.empty:
            for _, row in result_df.iterrows():
                code = row.get('stock_code', '')
                cap = row.get('market_cap', 0)
                if code and pd.notna(cap) and cap > 0:
                    _market_cap_cache[code] = float(cap)
                    result[code] = float(cap)
        
        # 标记未获取到的股票为None
        for code in codes_to_fetch:
            if code not in result:
                _market_cap_cache[code] = None
                result[code] = None
                
    except Exception as e:
        print(f"   ⚠️ 批量获取市值失败: {e}")
        # 回退到逐个获取
        for code in codes_to_fetch:
            result[code] = get_market_cap(code)
    
    return result


def estimate_ytm(
    price: float,
    remaining_years: float,
    coupon_rate: float = 0.5,
    face_value: float = 100.0
) -> Optional[float]:
    """
    估算到期收益率（YTM）
    基于简化的债券定价模型

    Args:
        price: 当前价格
        remaining_years: 剩余年限
        coupon_rate: 票面利率（默认0.5%）
        face_value: 面值（默认100元）

    Returns:
        YTM估算值（%）或 None（无法估算）
    """
    if remaining_years <= 0 or remaining_years > 10:
        return None
    if price <= 0:
        return None

    # 简化YTM公式: YTM ≈ (票面利率 + (面值-价格)/剩余年限) / ((面值+价格)/2)
    total_coupon = coupon_rate * face_value
    capital_gain = face_value - price
    annual_gain = capital_gain / remaining_years
    avg_price = (face_value + price) / 2

    ytm = (total_coupon + annual_gain) / avg_price * 100
    return round(ytm, 2)


@dataclass
class RedemptionScore:
    """强赎博弈打分结果"""
    symbol: str
    name: str

    # 基础数据
    price: float
    stock_price: float
    conversion_price: float
    strong_redemption_price: float
    distance_to_redemption: float
    premium_rate: float
    remaining_years: float
    market_cap: float = 0
    ytm: float = 0
    stock_code: str = ""
    redeem_days: int = 0  # 强赎天计数

    # 打分明细（Phase 1: 3维，满分70）
    score_progress: int = 0       # 强赎进度 (0-30)
    score_willingness: int = 0    # 公司强赎意愿 (0-25)
    score_value: int = 0           # 转债性价比 (0-15)
    phase1_total: int = 0         # Phase 1总分 (满分70)
    phase1_level: str = ""        # Phase 1评级

    # 打分明细（Phase 2: 5维，满分100）
    score_elasticity: int = 0      # 正股拉升弹性 (0-20)
    score_safety: int = 0         # 安全垫 (0-10)

    # 最终总分
    total_score: int = 0
    level: str = ""               # 最终评级: 重点标的/可做/观望/拉黑
    reason: str = ""

    # 数据状态标记
    market_cap_fetched: bool = False
    ytm_fetched: bool = False


class StrongRedemptionStrategy:
    """强赎博弈策略 v1.0"""
    
    def __init__(self, config_path: str = None):
        self.config = get_config(config_path)
        self.strategy_config = self.config.get('strong_redemption', {})
    
    def calculate_strong_redemption_price(self, conversion_price: float) -> float:
        """计算强赎触发价（转股价×130%）"""
        return conversion_price * 1.30
    
    def calculate_distance_to_redemption(self, stock_price: float, conversion_price: float) -> float:
        """计算距离强赎价的百分比"""
        redemption_price = self.calculate_strong_redemption_price(conversion_price)
        return (stock_price - redemption_price) / redemption_price * 100
    
    def score_progress(self, distance: float, days_to_redemption: Optional[int] = None) -> int:
        """
        强赎进度打分 (0-30分) - 参考答案标准优化版
        核心逻辑：距强赎价比例95-100%最佳，配合强赎天数评估
        
        参考答案标准（福22转债99.2%得95分，能辉转债98.7%得92分）：
        - 距强赎价 98-100%：28-30分 ⭐⭐⭐ 最佳（即将触发）
        - 距强赎价 96-98%：25-27分 ⭐⭐ 优秀（接近触发）
        - 距强赎价 94-96%：22-24分 ⭐ 良好（有潜力）
        - 距强赎价 <94%：15-20分（较远）
        
        强赎天计数权重（辅助，参考答案6-12天）：
        - 10-12天：+2分（最佳窗口）
        - 8-9天：+1分（次佳窗口）
        - 6-7天：0分（起步）
        """
        # 计算距强赎价比例（distance_ratio = 正股价/强赎价 * 100）
        # 注意：distance是百分比偏差，distance_ratio = 100 + distance
        distance_ratio = 100 + distance
        
        base_score = 0
        
        # 根据距强赎价比例打分（核心指标，参考答案95.2-99.2%）
        if 98 <= distance_ratio <= 100:
            base_score = 28  # ⭐⭐⭐ 最佳区间（福22转债99.2%）
        elif 97 <= distance_ratio < 98:
            base_score = 26  # ⭐⭐⭐ 次佳（能辉转债98.7%）
        elif 96 <= distance_ratio < 97:
            base_score = 24  # ⭐⭐ 优秀
        elif 95 <= distance_ratio < 96:
            base_score = 22  # ⭐⭐ 良好
        elif 94 <= distance_ratio < 95:
            base_score = 20  # ⭐ 有潜力
        elif 90 <= distance_ratio < 94:
            base_score = 15  # 较远
        else:
            base_score = 10  # 差太远
        
        # 强赎天计数加成（参考答案6-12天）
        bonus = 0
        if days_to_redemption is not None:
            if 10 <= days_to_redemption <= 12:
                bonus = 2  # 10-12天最佳（参考答案主要区间）
            elif 8 <= days_to_redemption <= 9:
                bonus = 1  # 8-9天次佳
            elif 6 <= days_to_redemption <= 7:
                bonus = 0  # 6-7天起步
            elif days_to_redemption < 6:
                bonus = -2  # 太早
            elif days_to_redemption > 12:
                bonus = -1  # 接近或已达标，风险增大
        
        return min(30, base_score + bonus)
    
    def score_willingness(self, remaining_years: float, is_state_owned: bool = False) -> int:
        """
        公司强赎意愿打分 (0-25分) - 优化版
        核心逻辑：剩余年限越短，公司越不想还钱，强赎动力越强
        
        评分标准（更精细）：
        - 剩余年限 ≤ 1年：22-25分 ⭐⭐⭐ 还钱压力极大，必须强赎
        - 剩余年限 1-2年：18-21分 ⭐⭐ 还钱压力大，强赎动力强
        - 剩余年限 2-3年：12-17分 ⭐ 还钱压力中等
        - 剩余年限 > 3年：0-11分 时间还长，强赎意愿弱
        
        国企/民企差异：
        - 国企：资金相对充裕，强赎意愿-3分
        - 民企：资金压力大，强赎意愿正常
        """
        base_score = 0
        
        # 根据剩余年限计算基础分
        if remaining_years <= 1.0:
            base_score = 24  # ≤1年：还钱压力极大
        elif remaining_years <= 1.5:
            base_score = 22  # 1-1.5年：还钱压力很大
        elif remaining_years <= 2.0:
            base_score = 19  # 1.5-2年：还钱压力大
        elif remaining_years <= 2.5:
            base_score = 16  # 2-2.5年：还钱压力中等
        elif remaining_years <= 3.0:
            base_score = 13  # 2.5-3年：还钱压力一般
        elif remaining_years <= 4.0:
            base_score = 9   # 3-4年：时间还充裕
        else:
            base_score = 5   # >4年：时间很充裕，强赎意愿弱
        
        # 国企调整（国企资金相对充裕，强赎意愿略低）
        if is_state_owned:
            base_score = max(0, base_score - 3)
        
        return min(25, base_score)
    
    def score_elasticity(self, distance: float, market_cap: Optional[float] = None, price_trend: Optional[str] = None) -> int:
        """
        正股拉升弹性打分 (0-20分)
        评分标准：
        - 市值＜100 亿 + 走势偏强：16～20 分
        - 市值 100～300 亿 + 震荡：8～15 分
        - 市值＞300 亿 / 阴跌：0～7 分
        """
        # 市值维度
        market_cap_val = market_cap or 0
        if market_cap_val < 100:
            if price_trend == "strong":
                return 18  # 小市值 + 偏强
            elif price_trend == "neutral":
                return 12  # 小市值 + 震荡
            else:
                return 8   # 小市值 + 偏弱
        elif market_cap_val < 300:
            if price_trend == "strong":
                return 15  # 中市值 + 偏强
            elif price_trend == "neutral":
                return 10  # 中市值 + 震荡
            else:
                return 6   # 中市值 + 偏弱
        else:  # market_cap >= 300
            if price_trend == "strong":
                return 7   # 大市值 + 偏强
            elif price_trend == "neutral":
                return 4   # 大市值 + 震荡
            else:
                return 2   # 大市值 + 偏弱
    
    def score_value(self, price: float, premium_rate: float) -> int:
        """
        转债性价比打分 (0-15分) - 优化版
        核心逻辑：溢价率决定转债跟涨能力，价格决定风险
        
        评分标准（更精细）：
        ⭐⭐⭐ 最佳：溢价率 5-15% + 价格 120-135 → 13-15分
        ⭐⭐ 良好：溢价率 15-25% + 价格 120-140 → 10-12分
        ⭐ 一般：溢价率 25-35% + 价格 110-150 → 6-9分
        ⚠️ 较差：溢价率 >35% 或 价格 >160 → 0-5分
        
        特殊处理：
        - 负溢价（<0%）：价格<130给12分，价格>130给10分（有套利空间但需防强赎公告）
        - 极低溢价（0-5%）：给11分（跟涨能力强但波动大）
        """
        # 处理负溢价（转股溢价率为负）
        if premium_rate < 0:
            if price < 120:
                return 12  # 负溢价+低价，防御性好且有套利空间
            elif price < 130:
                return 11  # 负溢价+中等价
            else:
                return 9   # 负溢价+高价，需防强赎公告后下跌
        
        # 处理极低溢价
        if premium_rate < 5:
            if price < 125:
                return 11  # 极低溢价+低价，跟涨能力强
            else:
                return 10  # 极低溢价+高价
        
        # 标准溢价区间评估
        if 5 <= premium_rate <= 15:
            # 最佳溢价区间
            if 120 <= price <= 135:
                return 15  # ⭐⭐⭐ 完美：溢价合理+价格适中
            elif 115 <= price < 120:
                return 14  # 溢价合理+略低价
            elif 135 < price <= 145:
                return 13  # 溢价合理+略高价
            else:
                return 11  # 溢价合理但价格偏离
        elif 15 < premium_rate <= 25:
            # 良好溢价区间
            if 120 <= price <= 140:
                return 12  # ⭐⭐ 良好：溢价略高但价格适中
            elif price < 120:
                return 11  # 溢价略高+低价
            else:
                return 9   # 溢价略高+高价
        elif 25 < premium_rate <= 35:
            # 一般溢价区间（正股拉不动转债）
            if price < 130:
                return 8   # 溢价高但价格安全
            elif price < 150:
                return 6   # 溢价高+价格中等
            else:
                return 4   # 溢价高+价格高，风险大
        elif 35 < premium_rate <= 50:
            # 较差溢价区间
            return 3
        else:  # premium_rate > 50
            # 极差溢价区间（几乎不跟涨）
            return 1
    
    def score_safety(self, ytm: float, price: float) -> int:
        """
        安全垫打分 (0-10分)
        评分标准：
        - 债底保护强，YTM 为正：8～10 分
        - 债底一般，略亏息：4～7 分
        - 纯投机，债底无效：0～3 分
        """
        # YTM 作为主要判断依据
        if ytm > 0:
            # YTM为正，防守好
            if ytm >= 2:
                return 9  # YTM较好
            elif ytm >= 1:
                return 8  # YTM一般正
            else:
                return 7  # YTM略正
        elif ytm >= -1:
            # 略亏息，债底一般
            return 5
        elif ytm >= -3:
            # 亏息较多
            return 3
        else:
            # 纯投机，债底无效
            return 1
    
    def get_level(self, total_score: int, max_score: int = 100) -> str:
        """根据总分返回评级
        total_score: 总分
        max_score: 满分（100=Phase2，70=Phase1）
        """
        if max_score == 70:
            threshold_重点 = 56  # 80% of 70
            threshold_可做 = 42  # 60% of 70
            threshold_观望 = 28  # 40% of 70
        else:
            threshold_重点 = 80  # 80% of 100
            threshold_可做 = 60  # 60% of 100
            threshold_观望 = 40  # 40% of 100

        if total_score >= threshold_重点:
            return "重点标的"
        elif total_score >= threshold_可做:
            return "可做"
        elif total_score >= threshold_观望:
            return "观望"
        else:
            return "拉黑"
    
    def get_reason(self, level: str) -> str:
        """根据评级返回操作建议"""
        reasons = {
            "重点标的": "重仓博弈确定性极高，公司有动力护盘，胜率大",
            "可做": "轻仓参与有博弈价值，但存在一定不确定性",
            "观望": "不买性价比一般，容易白等或吃套",
            "拉黑": "坚决不博，强赎概率极低，纯送钱"
        }
        return reasons.get(level, "")
    
    def score_bond(
        self,
        symbol: str,
        name: str,
        price: float,
        stock_price: float,
        conversion_price: float,
        premium_rate: float,
        remaining_years: float,
        stock_code: str = "",
        market_cap: Optional[float] = None,
        ytm: Optional[float] = None,
        price_trend: Optional[str] = None,
        is_state_owned: bool = False,
        days_to_redemption: Optional[int] = None,
    ) -> RedemptionScore:
        """对单只转债打分"""
        
        redemption_price = self.calculate_strong_redemption_price(conversion_price)
        distance = self.calculate_distance_to_redemption(stock_price, conversion_price)
        
        score_p = self.score_progress(distance, days_to_redemption)
        score_w = self.score_willingness(remaining_years, is_state_owned)
        score_e = self.score_elasticity(distance, market_cap, price_trend)
        score_v = self.score_value(price, premium_rate)
        score_s = self.score_safety(ytm if ytm else 0, price)
        
        total = score_p + score_w + score_e + score_v + score_s
        level = self.get_level(total)
        reason = self.get_reason(level)
        
        return RedemptionScore(
            symbol=symbol,
            name=name,
            price=price,
            stock_price=stock_price,
            conversion_price=conversion_price,
            strong_redemption_price=redemption_price,
            distance_to_redemption=distance,
            premium_rate=premium_rate,
            remaining_years=remaining_years,
            market_cap=market_cap or 0,
            ytm=ytm or 0,
            stock_code=stock_code,
            score_progress=score_p,
            score_willingness=score_w,
            score_elasticity=score_e,
            score_value=score_v,
            score_safety=score_s,
            total_score=total,
            level=level,
            reason=reason
        )
    
    def _safe_float(self, val, default: float = 0.0) -> float:
        """安全转换为 float"""
        if val is None:
            return default
        try:
            return float(val)
        except (ValueError, TypeError):
            return default

    def _safe_str(self, val, default: str = "") -> str:
        """安全转换为 str"""
        if val is None:
            return default
        try:
            return str(val)
        except (ValueError, TypeError):
            return default

    def _get_parsed_redeem_days(self, redeem_days_str: str) -> Optional[int]:
        """解析强赎天数"""
        try:
            if '/' in redeem_days_str:
                parts = redeem_days_str.split('/')
                first_part = parts[0].strip()
                import re
                numbers = re.findall(r'\d+', first_part)
                if numbers:
                    return int(numbers[0])
        except:
            pass
        return None

    def _phase1_score(
        self,
        distance: float,
        remaining_years: float,
        price: float,
        premium_rate: float,
        days_to_redemption: Optional[int] = None,
    ) -> tuple[int, str]:
        """Phase 1: 3维评分（满分70）
        返回: (总分, 评级)
        评分维度: progress(30) + willingness(25) + value(15) = 70分
        """
        score_p = self.score_progress(distance, days_to_redemption)
        score_w = self.score_willingness(remaining_years)
        score_v = self.score_value(price, premium_rate)

        phase1_total = score_p + score_w + score_v
        phase1_level = self.get_level(phase1_total, max_score=70)

        return phase1_total, phase1_level

    def _phase2_score(
        self,
        distance: float,
        remaining_years: float,
        price: float,
        premium_rate: float,
        ytm: Optional[float],
        market_cap: Optional[float],
        stock_code: str,
        days_to_redemption: Optional[int] = None,
    ) -> tuple[int, int, int, int, int]:
        """Phase 2: 5维评分（满分100）
        返回: (progress, willingness, elasticity, safety, total)
        """
        score_p = self.score_progress(distance, days_to_redemption)
        score_w = self.score_willingness(remaining_years)
        score_v = self.score_value(price, premium_rate)
        score_e = self.score_elasticity(distance, market_cap)
        score_s = self.score_safety(ytm if ytm else 0, price)

        total = score_p + score_w + score_e + score_v + score_s

        return score_p, score_w, score_e, score_s, total

    def filter_and_score(self, bonds: pd.DataFrame, min_level: str = "观望") -> List[RedemptionScore]:
        """
        两阶段评分筛选
        Phase 1: 粗筛，3维评分（满分70），筛选所有符合条件的债券
        Phase 2: 精筛，对"可做"以上债券获取市值数据，5维评分（满分100）

        min_level: 最低评级筛选 (重点标的/可做/观望/拉黑)
        """
        level_priority = {"重点标的": 4, "可做": 3, "观望": 2, "拉黑": 1}
        min_priority = level_priority.get(min_level, 2)

        # 存储 Phase 1 结果（临时数据）
        phase1_data: List[Dict[str, Any]] = []

        # ========== Phase 1: 粗筛 ==========
        for _, row in bonds.iterrows():
            try:
                # 跳过退市转债
                name = self._safe_str(row.get('name', ''))
                if "退" in name:
                    continue

                # 跳过转股价值为0的无效转债
                conv_value = self._safe_float(row.get('conversion_value', row.get('转股价值', 0)))
                if conv_value <= 0:
                    continue

                # 获取基础数据
                price_val = self._safe_float(row.get('price', 0))
                premium_rate_val = self._safe_float(row.get('premium_rate', 0))
                remaining_years_val = self._safe_float(row.get('remaining_years', 999))
                amount_val = self._safe_float(row.get('amount', 0))
                stock_price_val = self._safe_float(row.get('stock_price', row.get('正股价', 0)))
                conversion_price_val = self._safe_float(row.get('conversion_price', row.get('转股价', 0)))

                # 筛选条件
                if price_val > 160:
                    continue
                if premium_rate_val > 20:
                    continue
                if remaining_years_val > 3.5:
                    continue
                if amount_val < 20000000:
                    continue

                # 距强赎价比例
                distance = 0.0
                if conversion_price_val > 0:
                    redemption_price = conversion_price_val * 1.30
                    distance_ratio = stock_price_val / redemption_price * 100
                    if not (85 <= distance_ratio <= 110):
                        continue
                    distance = (stock_price_val - redemption_price) / redemption_price * 100

                # 强赎天数
                redeem_days_str = self._safe_str(row.get('redeem_days', ''))
                redeem_days = self._get_parsed_redeem_days(redeem_days_str)
                if redeem_days is None or redeem_days < 5:
                    continue

                # Phase 1 评分
                phase1_total, phase1_level = self._phase1_score(
                    distance=distance,
                    remaining_years=remaining_years_val,
                    price=price_val,
                    premium_rate=premium_rate_val,
                    days_to_redemption=redeem_days,
                )

                # 存储 Phase 1 结果
                phase1_data.append({
                    'row': row,
                    'phase1_total': phase1_total,
                    'phase1_level': phase1_level,
                    'price': price_val,
                    'stock_price': stock_price_val,
                    'conversion_price': conversion_price_val,
                    'distance': distance,
                    'premium_rate': premium_rate_val,
                    'remaining_years': remaining_years_val,
                    'redeem_days': redeem_days,
                    'stock_code': self._safe_str(row.get('stock_code', row.get('正股代码', ''))),
                })

            except Exception:
                continue

        # ========== Phase 2: 精筛 ==========
        results: List[RedemptionScore] = []
        level_for_refine = ["可做", "重点标的"]
        
        # 批量获取市值：收集所有需要获取市值的股票代码
        stock_codes_for_market_cap = []
        for item in phase1_data:
            if item['phase1_level'] in level_for_refine:
                stock_code = item['stock_code']
                if stock_code:
                    stock_codes_for_market_cap.append(stock_code)
        
        # 批量获取市值（如果有）
        market_caps = {}
        if stock_codes_for_market_cap:
            print(f"   [批量获取] 正在获取 {len(stock_codes_for_market_cap)} 只股票市值...")
            market_caps = get_market_caps_batch(stock_codes_for_market_cap)
            print(f"   [批量获取] 成功获取 {len([v for v in market_caps.values() if v is not None])} 只股票市值")

        for item in phase1_data:
            row = item['row']
            phase1_total = item['phase1_total']
            phase1_level = item['phase1_level']
            stock_code = item['stock_code']
            name = self._safe_str(row.get('name', ''))

            # 创建基础 RedemptionScore
            score = RedemptionScore(
                symbol=self._safe_str(row.get('code', '')),
                name=name,
                price=item['price'],
                stock_price=item['stock_price'],
                conversion_price=item['conversion_price'],
                strong_redemption_price=item['conversion_price'] * 1.30,
                distance_to_redemption=item['distance'],
                premium_rate=item['premium_rate'],
                remaining_years=item['remaining_years'],
                stock_code=stock_code,
                redeem_days=item.get('redeem_days', 0),
                score_progress=0,
                score_willingness=0,
                score_value=0,
                phase1_total=phase1_total,
                phase1_level=phase1_level,
                score_elasticity=0,
                score_safety=0,
                total_score=phase1_total,
                level=phase1_level,
            )

            # Phase 2: 获取市值并完整评分
            if phase1_level in level_for_refine:
                # 从批量获取的结果中读取市值
                market_cap = market_caps.get(stock_code)
                if market_cap is not None:
                    score.market_cap = market_cap
                    score.market_cap_fetched = True

                # 估算YTM（如果API无法获取）
                ytm = estimate_ytm(
                    price=item['price'],
                    remaining_years=item['remaining_years'],
                    coupon_rate=0.5
                )
                if ytm is not None:
                    score.ytm = ytm
                    score.ytm_fetched = True

                # Phase 2 评分
                score_p, score_w, score_e, score_s, total = self._phase2_score(
                    distance=item['distance'],
                    remaining_years=item['remaining_years'],
                    price=item['price'],
                    premium_rate=item['premium_rate'],
                    ytm=score.ytm,
                    market_cap=score.market_cap if score.market_cap > 0 else None,
                    stock_code=stock_code,
                    days_to_redemption=item['redeem_days'],
                )

                score.score_progress = score_p
                score.score_willingness = score_w
                score.score_value = self.score_value(item['price'], item['premium_rate'])
                score.score_elasticity = score_e
                score.score_safety = score_s
                score.total_score = total
                score.level = self.get_level(total, max_score=100)

            # 按 Phase 1 评级筛选（min_level）
            if level_priority.get(score.level, 0) >= min_priority:
                results.append(score)

        # 按总分排序
        results.sort(key=lambda x: x.total_score, reverse=True)

        return results


def run_redemption_analysis(bonds: pd.DataFrame, config_path: str = None) -> Dict[str, Any]:
    """运行强赎博弈分析"""
    strategy = StrongRedemptionStrategy(config_path)
    scores = strategy.filter_and_score(bonds, min_level="观望")
    
    return {
        'scores': scores,
        'count': len(scores),
        'run_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    }
