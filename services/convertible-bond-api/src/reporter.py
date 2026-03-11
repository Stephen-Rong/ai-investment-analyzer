"""
报告生成模块
支持三种筛选方案的报告生成
"""
import os
from datetime import datetime
from typing import Dict, List, Any
from jinja2 import Template
from .dual_low import BondSelection
from .allotment import AllotmentOpportunity
from .strong_redemption import RedemptionScore
from .stock_hunting import HuntingAnalysisResult, StockHuntingOpportunity


class DailyReporter:
    """每日报告生成器"""

    def __init__(self, report_dir: str = "reports"):
        self.report_dir = report_dir
        os.makedirs(report_dir, exist_ok=True)

    @staticmethod
    def _get_display_width(text):
        """计算字符串显示宽度（中文字符算2个宽度）"""
        width = 0
        for char in str(text):
            if ord(char) > 127:  # 中文字符
                width += 2
            else:
                width += 1
        return width

    def _pad_md_cell(self, text, width, align='left'):
        """填充Markdown表格单元格到指定显示宽度"""
        text_str = str(text)
        current_width = self._get_display_width(text_str)
        padding = width - current_width
        
        if align == 'right':
            return ' ' * max(0, padding) + text_str
        else:
            return text_str + ' ' * max(0, padding)

    def generate_daily_report(
        self,
        all_scenarios_results: Dict[str, Any],
        allotment_result: Dict[str, Any],
        progress_result: Dict[str, Any] = None,
        redemption_result: Dict[str, Any] = None,
        hunting_result: Any = None,
        run_time: str = None
    ) -> str:
        """生成每日报告（支持三种方案）"""
        if run_time is None:
            run_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        scenarios = all_scenarios_results.get('scenarios', {})
        opportunities = allotment_result.get('opportunities', [])

        markdown = f"""# 可转债套利日报

**生成时间**: {run_time}

## 一、双低轮动信号（三种方案对比）

"""

        # 添加三种方案的结果
        scenario_order = ['conservative', 'balanced', 'aggressive']
        scenario_names = {
            'conservative': '保守型',
            'balanced': '均衡型', 
            'aggressive': '进取型'
        }
        
        for key in scenario_order:
            if key in scenarios:
                scenario = scenarios[key]
                config = scenario.get('config', {})
                selections = scenario.get('selections', [])
                stats = scenario.get('stats', {})
                desc = scenario.get('scenario_desc', '')
                
                markdown += f"""
### {scenario_names.get(key, key)} - {desc}

**筛选条件**: 价格≤{config.get('price_threshold')}元, 溢价率≤{config.get('premium_rate_threshold')}%, 成交额≥{config.get('min_daily_amount')}万

**选债结果**: 共选出 **{len(selections)}** 只

| 排名 | 代码 | 名称 | 价格 | 溢价率 | 双低值 | 成交额(万) | 到期时间(年) |
|------|------|------|------|--------|--------|-----------|-------------|
"""

                for i, s in enumerate(selections[:10], 1):
                    remaining_years = getattr(s, 'remaining_years', None)
                    remaining_str = f"{remaining_years:.2f}" if remaining_years and remaining_years < 999 else "-"
                    markdown += f"| {i} | {s.symbol} | {s.name} | {s.price:.2f} | {s.premium_rate:.2f}% | {s.dual_low_value:.2f} | {s.amount/10000:.0f} | {remaining_str} |\n"

                markdown += f"""
**组合统计**:
- 平均双低值: {stats.get('avg_dual_low', 0):.2f}
- 平均溢价率: {stats.get('avg_premium', 0):.2f}%
- 平均价格: {stats.get('avg_price', 0):.2f}
- 总成交额: {stats.get('total_amount', 0)/10000:.0f}万

---

"""

        markdown += "## 二、配售套利机会\n\n### 机会列表\n\n"

        if len(opportunities) == 0:
            markdown += "**暂无配售机会**\n\n"
            markdown += "> 当前无可转债发行计划，请等待新转债公告\n"
            markdown += "> 数据来源: AKShare bond_zh_cov (历史配售记录已过滤)\n\n"
        else:
            markdown += f"共发现 **{len(opportunities)}** 个配售机会：\n\n"

            # Markdown表格列宽定义
            col_widths = [4, 10, 10, 12, 10, 12, 10, 12, 10, 6]
            headers = ["序号", "配售日", "债券代码", "债券名称", "正股代码", "正股名称", "配售比例", "百元含权", "预期收益", "风险"]

            # 表头
            header_cells = [self._pad_md_cell(h, col_widths[i]) for i, h in enumerate(headers)]
            markdown += "| " + " | ".join(header_cells) + " |\n"
            markdown += "|" + "|".join(["-" * (w + 2) for w in col_widths]) + "|\n"

            for i, o in enumerate(opportunities[:15], 1):
                date_str = str(o.allotment_date) if o.allotment_date else '-'
                cells = [
                    self._pad_md_cell(str(i), col_widths[0]),
                    self._pad_md_cell(date_str, col_widths[1]),
                    self._pad_md_cell(str(o.bond_symbol), col_widths[2]),
                    self._pad_md_cell(str(o.bond_name), col_widths[3]),
                    self._pad_md_cell(str(o.stock_symbol), col_widths[4]),
                    self._pad_md_cell(str(o.stock_name), col_widths[5]),
                    self._pad_md_cell(f"{o.allotment_ratio*100:.2f}%", col_widths[6], align='right'),
                    self._pad_md_cell(f"{o.rights_per_100yuan:.2f}元", col_widths[7], align='right'),
                    self._pad_md_cell(f"{o.expected_return:.2f}%", col_widths[8], align='right'),
                    self._pad_md_cell(str(o.risk_level), col_widths[9])
                ]
                markdown += "| " + " | ".join(cells) + " |\n"

        # 添加发行进度监控部分（在配售套利后面）
        markdown += self._generate_progress_section(progress_result)

        # 添加纯正股抢权博弈策略部分
        if hunting_result:
            markdown += self._generate_hunting_section(hunting_result)

        markdown += self._generate_redemption_section(redemption_result)

        # 操作建议
        markdown += """

## 五、操作建议

### 双低轮动
- **保守型**: 适合稳健投资者，追求低风险收益
- **均衡型**: 适合大多数投资者，平衡风险与收益
- **进取型**: 适合激进投资者，可承受较高波动
- 建议每2-4周轮动一次
- 持仓不超过10只
- 避开强赎风险标的

### 配售套利
- 关注预期收益率 > 3% 的机会
- 正股买入后持有至配售日（T日）开盘卖出
- 设置正股止损线：亏损5%止损

### 发行进度监控
- 关注"同意注册"阶段的转债，准备配售
- 关注"上市委通过"阶段的转债，预判发行时间
- 提前分析正股基本面和配售比例

---

*免责声明：市场有风险，投资需谨慎*
"""

        filename = f"daily_report_{datetime.now().strftime('%Y%m%d')}.md"
        filepath = os.path.join(self.report_dir, filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(markdown)

        return filepath, markdown

    def _generate_progress_section(self, progress_result: Dict[str, Any] = None) -> str:
        """生成发行进度监控报告"""
        if progress_result is None:
            return ""

        bonds = progress_result.get('bonds', [])
        total_count = progress_result.get('total_count', 0)
        by_status = progress_result.get('by_status', {})
        message = progress_result.get('message', '')

        if message:
            return f"\n## 二（续）、发行进度监控\n\n**注意**: {message}\n"

        if total_count == 0:
            return "\n## 二（续）、发行进度监控\n\n暂无待发行转债数据\n"

        section = f"\n## 二（续）、发行进度监控\n\n"
        section += f"**监控时间**: {progress_result.get('run_time', '')}\n\n"
        section += f"共发现 **{total_count}** 只待发行转债：\n\n"

        for status, count in by_status.items():
            section += f"- **{status}**: {count}只\n"

        section += "\n| 债券代码 | 债券名称 | 正股代码 | 正股名称 | 发行阶段 | 状态日期 | 百元含权 | 转股价 | 发行规模(亿) |\n"
        section += "|---------|---------|---------|---------|---------|---------|---------|--------|-------------|\n"

        for bond in bonds:
            # 百元含权显示
            if bond.rights_per_100yuan > 0:
                rights_str = f"{bond.rights_per_100yuan:.2f}元"
            else:
                rights_str = "-"
            
            section += f"| {bond.bond_code} | {bond.bond_name} | {bond.stock_code} | {bond.stock_name} | {bond.status} | {bond.status_date} | {rights_str} | {bond.conversion_price:.2f} | {bond.issue_scale:.1f} |\n"

        return section

    def _generate_redemption_section(self, redemption_result: Dict[str, Any] = None) -> str:
        """生成强赎博弈策略报告 v1.0"""
        if redemption_result is None:
            return ""

        scores = redemption_result.get('scores', [])
        count = redemption_result.get('count', 0)
        
        section = """
## 四、强赎博弈策略

"""
        
        # 铁律说明
        section += """### 铁律3条（必背）

1. **只做「公告前」** - 一旦公司发强赎公告，立刻结束博弈，利好出尽就是顶
2. **不碰高溢价** - 溢价率＞30%，正股拉不动转债，白涨
3. **不恋战** - 达标后3～5天不公告，或股价跌破强赎价，直接止损走

---

"""
        
        if count == 0:
            section += "暂无符合条件的转债（Phase 1评分28分以上）\n\n"
            return section

        # 按评级分组
        by_level = {"重点标的": [], "可做": [], "观望": []}
        for s in scores:
            if s.level in by_level:
                by_level[s.level].append(s)

        # 评级分布
        section += f"共筛选出 **{count}** 只转债（Phase 1评分28分以上）：\n\n"
        for level in ["重点标的", "可做", "观望"]:
            if level in by_level and by_level[level]:
                section += f"- **{level}**: {len(by_level[level])} 只\n"
        section += "\n"

        # Phase 2 数据获取情况
        refined_count = sum(1 for s in scores if s.phase1_level in ["可做", "重点标的"])
        section += f"**Phase 2精筛**: 其中 {refined_count} 只进入精筛环节，已获取市值/YTM数据\n\n"

        # 核心标的清单（显示 Phase 1 ≥42分 的所有标的）
        section += "### 一、核心标的清单\n\n"
        section += "| 评级 | 代码 | 名称 | Phase1 | Phase2 | 进度 | 意愿 | 弹性 | 性价比 | 安全垫 | 现价 | 溢价率 | 距离强赎 | 到期时间(年) |\n"
        section += "|------|------|------|--------|--------|------|------|------|---------|--------|------|--------|-----------|-------------|\n"

        # 只显示 Phase 1 ≥42分 的标的
        filtered_scores = [s for s in scores if s.phase1_total >= 42]
        for score in filtered_scores:
            level_emoji = "🔴" if score.level == "重点标的" else ("🟡" if score.level == "可做" else "⚪")

            if score.phase1_level in ["可做", "重点标的"]:
                phase1_str = f"{score.phase1_total}/70"
                phase2_str = f"**{score.total_score}**/100" if score.total_score > 0 else "待计算"
            else:
                phase1_str = f"{score.phase1_total}/70"
                phase2_str = "-"

            elasticity_str = f"{score.score_elasticity}/20" if score.phase1_level in ["可做", "重点标的"] else "-"
            safety_str = f"{score.score_safety}/10" if score.phase1_level in ["可做", "重点标的"] else "-"

            # 添加到期时间
            remaining_years = getattr(score, 'remaining_years', None)
            remaining_str = f"{remaining_years:.2f}" if remaining_years and remaining_years < 999 else "-"

            section += f"| {level_emoji}{score.level} | {score.symbol} | {score.name} | {phase1_str} | {phase2_str} | {score.score_progress}/30 | {score.score_willingness}/25 | {elasticity_str} | {score.score_value}/15 | {safety_str} | {score.price:.2f} | {score.premium_rate:.2f}% | {score.distance_to_redemption:+.2f}% | {remaining_str} |\n"

        section += f"\n共 **{len(filtered_scores)}** 只（Phase 1 ≥42分）\n\n"

        # 评分依据说明
        section += """### 附录：评分依据

| 维度 | 满分 | 评分规则 |
|------|------|----------|
| **强赎进度** | 30分 | 距强赎价94-100%得30分，85-94%得25分，低于85%逐级递减 |
| **强赎意愿** | 25分 | 剩余年限<1年=25分，<1.5年=24分，<2年=22分，<2.5年=20分，<3年=18分，<4年=15分 |
| **正股弹性** | 20分 | 市值越大弹性越低，>500亿=8分，100-500亿=12分，<100亿=16-20分 |
| **性价比** | 15分 | 价格<105元=15分，<115元=12分，<130元=8分，<160元=5分；溢价率越低分数越高 |
| **安全垫** | 10分 | YTM>5%=10分，>3%=8分，>0%=5分，<0%=2分 |

**评级标准**：
- Phase 1（满分70）：≥56分=重点标的，≥42分=可做，≥28分=观望，<28分=拉黑
- Phase 2（满分100）：≥80分=重点标的，≥60分=可做，≥40分=观望，<40分=拉黑

"""

        # 深度解析（只对 Top 5 进行详细分析）
        section += "### 二、重点标的/Top5深度解析\n\n"

        # 取 Phase 1 ≥42分 的前5名进行详细分析
        top5_for_analysis = filtered_scores[:5]

        for i, score in enumerate(top5_for_analysis, 1):
            distance_val = abs(score.distance_to_redemption)
            status = "高于" if score.distance_to_redemption > 0 else "低于"

            section += f"#### {i}. {score.name}（{score.symbol}）\n\n"
            section += f"**评级**: {score.level} | **总分**: {score.total_score if score.total_score > 0 else score.phase1_total}/100\n\n"

            # 强赎进度详细分析
            section += f"**强赎进度**（{score.score_progress}/30分）\n"
            section += f"- 触发价: {score.strong_redemption_price:.2f}元\n"
            section += f"- 当前股价: {score.stock_price:.2f}元\n"
            section += f"- 强赎天计数: {score.redeem_days}天\n"
            section += f"- 距离强赎价: {status}{distance_val:.2f}%\n"
            if distance_val <= 5:
                section += "- 距强赎仅一步之遥，博弈价值极高\n"
            elif distance_val <= 10:
                section += "- 距强赎有一定距离，但仍有空间\n"
            else:
                section += "- 距强赎较远，需关注后续走势\n"
            section += "\n"

            # 强赎意愿详细分析
            section += f"**强赎意愿**（{score.score_willingness}/25分）\n"
            section += f"- 剩余期限: {score.remaining_years:.2f}年\n"
            if score.remaining_years < 1:
                section += "- 即将到期，强赎意愿极强\n"
            elif score.remaining_years < 2:
                section += "- 剩余期限较短，公司有动力促强赎\n"
            elif score.remaining_years < 3:
                section += "- 剩余期限中等，需结合其他因素判断\n"
            else:
                section += "- 剩余期限较长，强赎压力不大\n"
            section += "\n"

            # 性价比详细分析
            section += f"**性价比**（{score.score_value}/15分）\n"
            section += f"- 当前价格: {score.price:.2f}元\n"
            section += f"- 转股溢价率: {score.premium_rate:.2f}%\n"
            if score.premium_rate < 0:
                section += "- 负溢价，转股有额外收益\n"
            elif score.premium_rate < 10:
                section += "- 低溢价，性价比高\n"
            elif score.premium_rate < 20:
                section += "- 中等溢价，仍有博弈空间\n"
            else:
                section += "- 溢价较高，正股上涨收益会被稀释\n"
            section += "\n"

            # Phase 2评分（如果已获取）
            if score.phase1_level in ["可做", "重点标的"]:
                # 正股弹性
                section += f"**正股弹性**（{score.score_elasticity}/20分）\n"
                market_cap_str = f"{score.market_cap:.0f}亿" if score.market_cap and score.market_cap > 0 else "暂缺"
                section += f"- 正股市值: {market_cap_str}\n"
                if score.market_cap and score.market_cap > 0:
                    if score.market_cap < 50:
                        section += "- 小市值，弹性高，拉升容易\n"
                    elif score.market_cap < 100:
                        section += "- 中等市值，弹性适中\n"
                    elif score.market_cap < 300:
                        section += "- 中大市值，弹性一般\n"
                    else:
                        section += "- 大市值，弹性较低\n"
                section += "\n"

                # 安全垫
                section += f"**安全垫**（{score.score_safety}/10分）\n"
                ytm_str = f"{score.ytm:.2f}%" if score.ytm and score.ytm != 0 else "暂缺"
                section += f"- 到期收益率: {ytm_str}\n"
                if score.ytm and score.ytm > 5:
                    section += "- 高YTM，安全垫厚实\n"
                elif score.ytm and score.ytm > 0:
                    section += "- 正YTM，有一定安全垫\n"
                elif score.ytm is not None:
                    section += "- 负YTM，无安全垫保护\n"
                section += "\n"

            # 操作建议
            if score.level == "重点标的":
                section += f"**操作建议**: 重仓博弈确定性极高，公司有动力护盘，胜率大\n"
            elif score.level == "可做":
                section += f"**操作建议**: 轻仓参与有博弈价值，但需密切关注强赎动态\n"
            else:
                section += f"**操作建议**: 观望为主，等待更明确的信号\n"

            section += "\n---\n\n"

        return section

    def _generate_hunting_section(self, hunting_result: HuntingAnalysisResult = None) -> str:
        """生成纯正股抢权博弈策略报告（嵌入版）"""
        if hunting_result is None:
            return ""

        total_opps = (len(hunting_result.P0_opportunities) + 
                     len(hunting_result.P1_opportunities) +
                     len(hunting_result.P2_opportunities) +
                     len(hunting_result.P3_opportunities))

        if total_opps == 0:
            return "\n## 三、纯正股抢权博弈策略\n\n暂无符合条件的抢权标的\n"

        section = f"""
## 三、纯正股抢权博弈策略

### 策略说明
基于批文/同意注册日(T)进行埋伏，T-15至T-2期间抢权，T-2 14:30强制离场

### 组合仓位暴露汇总

| 优先级 | 标的数量 | 建议仓位占比 |
|--------|----------|--------------|
| P0核心 | {len(hunting_result.P0_opportunities)}只 | {hunting_result.P0_exposure:.1f}% |
| P1次优 | {len(hunting_result.P1_opportunities)}只 | {hunting_result.P1_exposure:.1f}% |
| P2观察 | {len(hunting_result.P2_opportunities)}只 | {hunting_result.P2_exposure:.1f}% |
| P3谨慎 | {len(hunting_result.P3_opportunities)}只 | {hunting_result.P3_exposure:.1f}% |
| **合计** | **{total_opps}只** | **{hunting_result.total_portfolio_exposure:.1f}%** |

"""

        # 显示前5名标的
        all_opps = (hunting_result.P0_opportunities + 
                   hunting_result.P1_opportunities +
                   hunting_result.P2_opportunities + 
                   hunting_result.P3_opportunities)
        
        # 排序取前5
        all_opps.sort(key=lambda x: x.scoring.overall_score if x.scoring else 0, reverse=True)
        top5 = all_opps[:5]

        if top5:
            section += "### Top 5 抢权标的\n\n"
            section += "| 优先级 | 正股代码 | 正股名称 | 百元含权 | 正股价 | 估算T日 | 综合评分 |\n"
            section += "|--------|----------|----------|----------|--------|----------|----------|\n"

            for opp in top5:
                section += f"| {opp.priority_name} | {opp.stock_symbol} | {opp.stock_name} | {opp.rights_per_100yuan:.2f}元 | {opp.stock_price:.2f}元 | {opp.estimated_announcement_date or '-'} | {opp.scoring.overall_score if opp.scoring else '-'} |\n"

        section += "\n"
        return section

    def generate_hunting_report(
        self,
        hunting_result: HuntingAnalysisResult,
        run_time: str = None
    ) -> str:
        """生成纯正股抢权博弈报告"""
        if run_time is None:
            run_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        markdown = f"""# 纯正股抢权博弈日报

**生成时间**: {run_time}

**策略说明**: 基于批文/同意注册日(T)进行埋伏，T-15至T-2期间抢权，T-2 14:30强制离场

"""

        # 组合仓位暴露汇总
        markdown += self._generate_portfolio_exposure_section(hunting_result)

        # 新发布发行公告
        markdown += self._generate_newly_announced_section(hunting_result)

        # P0 核心池
        markdown += self._generate_priority_section(
            "P0核心池",
            hunting_result.P0_opportunities,
            "流通市值30-80亿 + 百元含权>12元 | 单标的≤5% | 收益>4%止盈 / -3%止损"
        )

        # P1 次优池
        markdown += self._generate_priority_section(
            "P1次优池",
            hunting_result.P1_opportunities,
            "流通市值80-150亿 + 百元含权>15元 | 单标的≤3% | 收益>3%止盈 / -2.5%止损"
        )

        # P2 观察池
        markdown += self._generate_priority_section(
            "P2观察池",
            hunting_result.P2_opportunities,
            "流通市值150-200亿 + 百元含权>18元 | 单标的≤2% | 收益>2%止盈 / -2%止损"
        )

        # P3 谨慎池
        markdown += self._generate_priority_section(
            "P3谨慎池",
            hunting_result.P3_opportunities,
            "流通市值>200亿 + 百元含权>20元 | 单标的≤1% | 收益>1.5%止盈 / -1.5%止损 | 参与时段T-8~T-4"
        )

        # 禁入池
        markdown += self._generate_excluded_section(hunting_result.excluded_bonds)

        # 风险提示
        markdown += """
## 五、风险提示与操作纪律

### 核心纪律
1. **严格止损**: 所有标的必须设置硬止损，触及立刻离场
2. **强制离场**: T-2日14:30必须全部清仓，无论盈亏
3. **分批建仓**: 按照建议的时间节点分批建仓，不要一次性满仓
4. **仓位控制**: 总仓位不超过50%，单标的严格按优先级控制

### 风险提示
- 估算的发行公告日(T)可能与实际公告日有偏差
- 大市值标的(P2/P3)行情启动慢，必须降低收益预期
- 百元含权<12元的债券无论市值大小均不参与

### 数据说明
- T值基于批文/同意注册日 + 17.5天估算(范围15-20天)
- 流通市值数据来自实时行情
- 百元含权 = 每股获配面值 / 正股价 × 100

## 六、指标解读

### 置信度 (Confidence)
时间窗口估计的可信程度，基于批文日期距离当前时间、发行阶段等因素判断：
- **high**: T日偏差<7天，高置信度
- **medium**: T日偏差7-14天，中等置信度  
- **low**: T日偏差>14天，低置信度

### 优先级池 (P0/P1/P2/P3)
根据流通市值和百元含权分的四层优先级策略：
- **P0核心池**: 理想: 流通市值30-80亿 & 百元含权>12元，最优标的
- **P1次优池**: 理想: 流通市值80-150亿 & 百元含权>15元，次优标的
- **P2观察池**: 理想: 流通市值150-200亿 & 百元含权>18元，观察标的
- **P3谨慎池**: 理想: 流通市值>200亿 & 百元含权>20元 (高评分可豁免)，谨慎参与

### 四维评分
综合评价标的抢权价值的四个维度：
- **百元含权**: 每100元正股可配售的转债金额，越高越好
- **技术指标**: 正股技术形态评分
- **流动性**: 正股成交活跃度评分
- **时间窗口**: 距离估算T日的时间合适度评分

---

*免责声明：市场有风险，投资需谨慎。本报告仅供参考，不构成投资建议。*
"""

        return markdown

    def _generate_portfolio_exposure_section(self, result: HuntingAnalysisResult) -> str:
        """生成组合仓位暴露汇总"""
        section = f"""## 一、组合仓位暴露汇总

| 优先级 | 标的数量 | 建议仓位占比 | 合计 |
|--------|----------|--------------|------|
"""

        section += f"| P0核心 | {len(result.P0_opportunities)}只 | {result.P0_exposure:.1f}% | - |\n"
        section += f"| P1次优 | {len(result.P1_opportunities)}只 | {result.P1_exposure:.1f}% | - |\n"
        section += f"| P2观察 | {len(result.P2_opportunities)}只 | {result.P2_exposure:.1f}% | - |\n"
        section += f"| P3谨慎 | {len(result.P3_opportunities)}只 | {result.P3_exposure:.1f}% | - |\n"
        section += f"| **合计** | **{len(result.P0_opportunities) + len(result.P1_opportunities) + len(result.P2_opportunities) + len(result.P3_opportunities)}只** | **{result.total_portfolio_exposure:.1f}%** | **最高50%** |\n"

        section += f"""
**说明**: 
- 当前建议总仓位: **{result.total_portfolio_exposure:.1f}%** (已限制最高50%)
- 优先配置P0核心池标的，其次P1次优池
- P2/P3池标的需谨慎评估，降低仓位参与

"""
        return section

    def _generate_newly_announced_section(self, result: HuntingAnalysisResult) -> str:
        """生成新发布发行公告部分"""
        bonds = result.newly_announced_bonds

        if not bonds:
            return "## 二、新发布发行公告\n\n最近2天内无新发布发行公告的债券\n\n"

        section = f"""## 二、新发布发行公告

最近2天内共发现 **{len(bonds)}** 只债券发布发行公告：

| 债券代码 | 债券名称 | 正股代码 | 正股名称 | 发行公告日 | 申购日 | 配售日 |
|----------|----------|----------|----------|------------|--------|--------|
"""

        for bond in bonds:
            section += f"| {bond.get('bond_code', '-')} | {bond.get('bond_name', '-')} | {bond.get('stock_code', '-')} | {bond.get('stock_name', '-')} | {bond.get('announcement_date', '-')} | {bond.get('apply_date', '-')} | {bond.get('allotment_date', '-')} |\n"

        section += """
**⚠️ 注意**: 以上债券已发布正式发行公告，抢权窗口已过或即将关闭，请等待下一批待发转债。

"""
        return section

    def _generate_priority_section(
        self,
        title: str,
        opportunities: List[StockHuntingOpportunity],
        description: str
    ) -> str:
        """生成优先级池的详细报告"""
        section = f"""## 三、{title}

**筛选标准**: {description}

"""

        if not opportunities:
            section += f"**暂无符合条件的{title}标的**\n\n"
            return section

        section += f"共发现 **{len(opportunities)}** 只符合条件的标的：\n\n"

        # 表头
        section += "| 排名 | 正股代码 | 正股名称 | 百元含权 | 流通市值 | 正股价 | 估算T日 | 置信度 | 综合评分 | 建议仓位 |\n"
        section += "|------|----------|----------|----------|----------|--------|----------|--------|----------|----------|\n"

        # 排序后的标的
        for i, opp in enumerate(opportunities[:20], 1):  # 最多显示20只
            confidence_display = {
                'high': '高🔥',
                'medium': '中⚡',
                'low': '低⚠️'
            }.get(opp.confidence_level.value, opp.confidence_level.value)

            score_display = f"{opp.scoring.overall_score:.0f}" if opp.scoring else "-"

            position_display = f"{opp.max_position_ratio * 100:.0f}%"

            section += f"| {i} | {opp.stock_symbol} | {opp.stock_name} | {opp.rights_per_100yuan:.2f}元 | {opp.market_cap:.1f}亿 | {opp.stock_price:.2f}元 | {opp.estimated_announcement_date or '-'} | {confidence_display} | {score_display} | {position_display} |\n"

        section += "\n"

        # 详细交易计划（前5名）
        if opportunities:
            section += "### 详细交易计划（前5名）\n\n"

            for i, opp in enumerate(opportunities[:5], 1):
                section += f"#### {i}. {opp.stock_name} ({opp.stock_symbol})\n\n"
                section += f"- **优先级**: {opp.priority_name}\n"
                section += f"- **百元含权**: {opp.rights_per_100yuan:.2f}元\n"
                section += f"- **流通市值**: {opp.market_cap:.1f}亿\n"
                section += f"- **批文日期**: {opp.approval_date or '-'}\n"
                section += f"- **估算发行公告日(T)**: {opp.estimated_announcement_date or '-'} (置信度: {opp.confidence_level.value})\n"
                section += f"- **强制离场日**: {opp.forced_exit_date or '-'} 14:30\n\n"

                # 建仓计划
                section += "**建仓计划**:\n\n"
                section += "| 时间节点 | 日期 | 仓位比例 |\n"
                section += "|----------|------|----------|\n"

                for phase in opp.position_phases:
                    timing = f"T{phase.day}" if phase.day < 0 else f"T+{phase.day}"
                    section += f"| {timing} | {phase.estimated_date or '-'} | {phase.ratio * 100:.0f}% |\n"

                section += "\n**风控参数**:\n"
                section += f"- 止盈阈值: {opp.take_profit_threshold:.1f}%\n"
                section += f"- 止损阈值: {opp.stop_loss_threshold:.1f}%\n"
                section += f"- 强制离场: {opp.forced_exit_date or '-'} 14:30\n"

                if opp.scoring:
                    section += f"\n**四维评分** (总分: {opp.scoring.overall_score:.1f}):\n"
                    section += f"- 百元含权: {opp.scoring.rights_score:.1f}/100\n"
                    section += f"- 技术指标: {opp.scoring.technical_score:.1f}/100\n"
                    section += f"- 流动性: {opp.scoring.liquidity_score:.1f}/100\n"
                    section += f"- 时间窗口: {opp.scoring.timing_score:.1f}/100\n"

                section += "\n---\n\n"

        return section

    def _generate_excluded_section(self, excluded_bonds: List[Dict[str, Any]]) -> str:
        """生成禁入池部分"""
        section = """## 四、禁入池

**禁入标准**: 百元含权 < 12元 (无论市值大小)

"""

        if not excluded_bonds:
            section += "当前无禁入池标的\n\n"
            return section

        section += f"共 **{len(excluded_bonds)}** 只债券因百元含权不足被排除：\n\n"
        section += "| 债券代码 | 债券名称 | 正股代码 | 正股名称 | 流通市值 | 百元含权 | 排除原因 |\n"
        section += "|----------|----------|----------|----------|----------|----------|----------|\n"

        for bond in excluded_bonds[:10]:  # 最多显示10只
            section += f"| {bond.get('bond_symbol', '-')} | {bond.get('bond_name', '-')} | {bond.get('stock_symbol', '-')} | {bond.get('stock_name', '-')} | {bond.get('market_cap', 0):.1f}亿 | {bond.get('rights_per_100yuan', 0):.2f}元 | {bond.get('reason', '-')} |\n"

        if len(excluded_bonds) > 10:
            section += f"| ... | ... | ... | ... | ... | ... | 等共{len(excluded_bonds)}只 |\n"

        section += "\n"
        return section


def print_all_scenarios_summary(all_scenarios_results: Dict[str, Any]):
    """打印三种方案结果摘要"""
    scenarios = all_scenarios_results.get('scenarios', {})
    
    print("\n" + "="*60)
    print("📊 双低轮动信号 - 三种方案对比")
    print("="*60)
    
    scenario_names = {
        'conservative': '保守型',
        'balanced': '均衡型',
        'aggressive': '进取型'
    }
    
    for key in ['conservative', 'balanced', 'aggressive']:
        if key in scenarios:
            scenario = scenarios[key]
            selections = scenario.get('selections', [])
            stats = scenario.get('stats', {})
            config = scenario.get('config', {})
            
            print(f"\n【{scenario_names.get(key, key)}】")
            print(f"  筛选: 价格≤{config.get('price_threshold')}元, 溢价率≤{config.get('premium_rate_threshold')}%")
            print(f"  选出: {len(selections)} 只")
            print(f"  平均双低值: {stats.get('avg_dual_low', 0):.2f}")
            
            if selections:
                print(f"  {'代码':<10} {'名称':<8} {'价格':<8} {'溢价率':<8} {'双低值':<8}")
                print("  " + "-"*50)
                for s in selections[:5]:
                    print(f"  {s.symbol:<10} {s.name:<8} {s.price:<8.2f} {s.premium_rate:<8.2f} {s.dual_low_value:<8.2f}")


def print_dual_low_summary(result: Dict[str, Any]):
    """打印双低结果摘要（向后兼容）"""
    selections = result.get('selections', [])
    stats = result.get('stats', {})

    print("\n" + "="*60)
    print("📊 双低轮动信号")
    print("="*60)
    print(f"{'代码':<10} {'名称':<8} {'价格':<8} {'溢价率':<8} {'双低值':<8}")
    print("-"*60)

    for s in selections[:10]:
        print(f"{s.symbol:<10} {s.name:<8} {s.price:<8.2f} {s.premium_rate:<8.2f} {s.dual_low_value:<8.2f}")

    print("-"*60)
    print(f"共{len(selections)}只，平均双低值: {stats.get('avg_dual_low', 0):.2f}")


def _get_str_width(s):
    """获取字符串的显示宽度（中文字符算2个宽度）"""
    width = 0
    for char in str(s):
        if ord(char) > 127:  # 中文字符
            width += 2
        else:
            width += 1
    return width

def _pad_str(s, total_width):
    """填充字符串到指定显示宽度"""
    current_width = _get_str_width(s)
    padding = total_width - current_width
    return str(s) + ' ' * max(0, padding)

def print_allotment_summary(result: Dict[str, Any]):
    """打印配售机会摘要"""
    opportunities = result.get('opportunities', [])

    print("\n" + "="*95)
    print("📈 配售套利机会")
    print("="*95)
    
    # 定义每列的显示宽度
    col_widths = [10, 12, 12, 10, 12, 10, 6]
    headers = ["配售日", "债券", "正股", "配售比", "百元含权", "预期收益", "风险"]
    
    # 打印表头
    header_line = ""
    for i, h in enumerate(headers):
        header_line += _pad_str(h, col_widths[i]) + "  "
    print(header_line.rstrip())
    print("-"*95)

    for o in opportunities[:10]:
        rights_str = f"{o.rights_per_100yuan:.2f}元"
        ratio_str = f"{o.allotment_ratio*100:.2f}%"
        return_str = f"{o.expected_return:.2f}%"
        date_str = str(o.allotment_date) if o.allotment_date else '-'
        
        cols = [date_str, str(o.bond_name), str(o.stock_name), 
                ratio_str, rights_str, return_str, str(o.risk_level)]
        
        row_line = ""
        for i, c in enumerate(cols):
            row_line += _pad_str(c, col_widths[i]) + "  "
        print(row_line.rstrip())

    print("-"*95)
    print(f"共{len(opportunities)}个符合条件的配售机会")


def generate_multi_factor_report(
    result,
    report_dir: str = "reports"
) -> str:
    """生成多因子策略报告
    
    Args:
        result: MultiFactorResult 对象
        report_dir: 报告目录
    
    Returns:
        报告文件路径
    """
    from src.multi_factor import MultiFactorResult
    
    os.makedirs(report_dir, exist_ok=True)
    
    if not isinstance(result, MultiFactorResult):
        return ""
    
    run_time = result.run_time
    weights = result.config.get('weights', {})
    
    markdown = f"""# 可转债量化多因子策略报告

**生成时间**: {run_time}

## 一、策略概述

**因子配置（平衡型）**:

| 因子 | 权重 | 方向 | 说明 |
|------|------|------|------|
| 双低值 | {weights.get('dual_low', 0)*100:.0f}% | 负向 | 越低越好 |
| 20日动量 | {weights.get('momentum', 0)*100:.0f}% | 正向 | 越高越好 |
| 历史波动率(HV) | {weights.get('hv', 0)*100:.0f}% | 负向 | 低HV更有利 |
| 剩余期限 | {weights.get('remaining', 0)*100:.0f}% | 正向 | 越长越好 |

## 二、漏斗筛选结果

| 阶段 | 数量 | 说明 |
|------|------|------|
| 原始转债池 | {result.total_bonds} | AKShare获取的全部转债 |
| Tier1 信用安全筛 | {result.after_tier1} | 价格>100, 溢价>0, 非ST |
| Tier2 条款博弈筛 | {result.after_tier2} | 双低值筛选 |
| 最终选债 | {result.after_tier3} | 综合得分排序 |

## 三、选债结果

共选出 **{result.after_tier3}** 只转债：

| 排名 | 代码 | 名称 | 价格 | 溢价率 | 双低值 | 20日动量 | HV | 到期时间(年) | 综合得分 |
|------|------|------|------|--------|--------|----------|-----|-------------|----------|
"""

    for sel in result.final_selections:
        remaining_years = getattr(sel, 'remaining_years', None)
        remaining_str = f"{remaining_years:.2f}" if remaining_years and remaining_years < 999 else "-"
        markdown += f"| {sel.rank} | {sel.bond_code} | {sel.bond_name} | {sel.price:.2f} | {sel.premium_rate:.2f}% | {sel.dual_low_value:.2f} | {sel.momentum_20d:.2f}% | {sel.hv_20d:.2f}% | {remaining_str} | {sel.composite_score:.4f} |\n"
    
    markdown += """
## 四、因子分析说明

### 1. 双低值
- 计算公式: 价格 + 溢价率
- 权重: 40%
- 方向: 负向（越低越好）

### 2. 20日动量
- 计算方法: (当前价格 / 20日前价格 - 1) × 100%
- 权重: 25%
- 方向: 正向（上涨趋势更好）

### 3. 历史波动率(HV)
- 计算方法: 日收益率标准差 × √252（年化）
- 权重: 25%
- 方向: 负向（低波动更稳定）

### 4. 剩余期限
- 数据来源: AKShare
- 权重: 10%
- 方向: 正向（期限长更有利于转股）

## 五、指标解读

### HV (历史波动率)
- **定义**: 20日年化波动率，反映正股价格波动程度
- **计算方法**: 日收益率标准差 × √252
- **解读**: 
  - 越低表示正股波动小，风险低
  - **目标**: <50%
  - **权重**: 25%（负向，偏好低波动）

### 综合得分
- **定义**: 多因子综合评分，经Z-score标准化后的加权得分
- **范围**: 0-1之间
- **解读**:
  - 越高表示综合因子表现越好
  - 基于双低值(40%)、动量(25%)、HV(25%)、剩余期限(10%)加权

---

*免责声明：市场有风险，投资需谨慎*
"""
    
    filename = f"multi_factor_report_{datetime.now().strftime('%Y%m%d')}.md"
    filepath = os.path.join(report_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(markdown)
    
    return filepath
