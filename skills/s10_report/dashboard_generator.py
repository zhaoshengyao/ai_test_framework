"""
S10.4 - Dashboard生成器
=======================
生成HTML ECharts交互式Dashboard，4图 + 解释说明：
1. 质量评分雷达图
2. 风险矩阵热力图
3. 各域通过率柱状图
4. 趋势折线图
5. 指标说明面板
"""

from dataclasses import dataclass, field
from typing import Optional
import json


@dataclass
class DashboardConfig:
    """Dashboard配置"""
    title: str = "AI测试自动化 Dashboard"
    theme: str = "dark"          # dark / light
    charts: list = field(default_factory=list)


# ────────── 中文映射 ──────────

DECISION_ZH = {"Go": "通过发布", "No-Go": "拒绝发布", "Conditional": "条件发布"}
RISK_LEVEL_ZH = {"critical": "严重", "high": "高", "medium": "中", "low": "低", "minimal": "极低"}
DIMENSION_ZH = {"functional": "功能", "api": "接口", "performance": "性能", "security": "安全", "overall": "综合"}
GRADE_DESC = {
    "A": "优秀（≥90分）：可放心发布",
    "B": "良好（80-89分）：可正常发布",
    "C": "一般（70-79分）：建议修复后发布",
    "D": "较差（60-69分）：需条件发布",
    "F": "不及格（<60分）：禁止发布",
}


class DashboardGenerator:
    """
    S10.4 Dashboard生成器
    生成交互式HTML ECharts Dashboard（含解释说明）
    """

    def generate(self, data, output_path: str = "", config: DashboardConfig = None) -> str:
        """
        生成Dashboard HTML

        Args:
            data: ReportData 报告数据
            output_path: 输出路径
            config: Dashboard配置

        Returns:
            HTML字符串
        """
        cfg = config or DashboardConfig()
        title = cfg.title
        if data and hasattr(data, 'project') and data.project.name and cfg.title == "AI测试自动化 Dashboard":
            title = f"{data.project.name} 测试Dashboard"

        # 提取图表数据
        radar_option = self._build_radar_chart(data)
        heatmap_option = self._build_heatmap_chart(data)
        bar_option = self._build_bar_chart(data)
        trend_option = self._build_trend_chart(data)

        # 决策状态
        decision_badge = ""
        if data and data.release_decision:
            d = data.release_decision.decision.value
            d_zh = DECISION_ZH.get(d, d)
            color_map = {"Go": "#00cc44", "No-Go": "#cc0000", "Conditional": "#ff9900"}
            decision_badge = f'<div class="decision-badge" style="background:{color_map.get(d, "#666")}">发布决策: {d_zh}（{d}）</div>'

        # 质量评分
        score_display = ""
        grade_tooltip = ""
        if data and data.quality_score:
            q = data.quality_score
            grade_colors = {"A": "#00cc44", "B": "#66cc00", "C": "#ff9900", "D": "#ff6600", "F": "#cc0000"}
            score_display = f'<div class="score-display"><span class="score-grade" style="color:{grade_colors.get(q.grade, "#fff")}">{q.grade}</span><span class="score-num">{q.total_score:.0f}分</span></div>'
            grade_tooltip = GRADE_DESC.get(q.grade, "")

        # 关键指标摘要
        summary_cards = self._build_summary_cards(data)

        # 解释说明
        explanation_panel = self._build_explanation_panel(data)

        html = DASHBOARD_TEMPLATE.format(
            title=title,
            decision_badge=decision_badge,
            score_display=score_display,
            grade_tooltip=grade_tooltip,
            summary_cards=summary_cards,
            radar_option=json.dumps(radar_option, ensure_ascii=False),
            heatmap_option=json.dumps(heatmap_option, ensure_ascii=False),
            bar_option=json.dumps(bar_option, ensure_ascii=False),
            trend_option=json.dumps(trend_option, ensure_ascii=False),
            explanation_panel=explanation_panel,
        )

        if output_path:
            from pathlib import Path
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as f:
                f.write(html)

        return html

    # ────────── 关键指标摘要卡片 ──────────

    def _build_summary_cards(self, data) -> str:
        """生成顶部关键指标摘要卡片"""
        cards = []

        if data and data.aggregated_result:
            agg = data.aggregated_result
            # 用例通过率
            pass_rate = agg.overall_pass_rate * 100
            cards.append(self._card_html("总通过率", f"{pass_rate:.1f}%",
                          "#2ecc71" if pass_rate >= 80 else "#ff6600" if pass_rate >= 60 else "#e74c3c"))
            # 用例总数
            cards.append(self._card_html("总用例数", str(agg.overall_total), "#00d2ff"))
            # 失败用例
            cards.append(self._card_html("失败用例", str(agg.overall_failed),
                          "#e74c3c" if agg.overall_failed > 0 else "#2ecc71"))

        if data and data.risk_assessment:
            risk = data.risk_assessment
            risk_count = len(risk.risks)
            cards.append(self._card_html("风险项", str(risk_count),
                          "#e74c3c" if risk_count > 5 else "#ff9900" if risk_count > 0 else "#2ecc71"))

        if data and data.quality_score:
            q = data.quality_score
            grade_colors = {"A": "#00cc44", "B": "#66cc00", "C": "#ff9900", "D": "#ff6600", "F": "#cc0000"}
            cards.append(self._card_html("质量等级", q.grade, grade_colors.get(q.grade, "#fff")))

        if not cards:
            cards.append(self._card_html("状态", "无数据", "#666"))

        return "\n".join(cards)

    def _card_html(self, label: str, value: str, color: str) -> str:
        return f'''<div class="summary-card">
            <div class="card-value" style="color:{color}">{value}</div>
            <div class="card-label">{label}</div>
        </div>'''

    # ────────── 解释说明面板 ──────────

    def _build_explanation_panel(self, data) -> str:
        """生成指标解释说明面板"""
        panels = []

        # 1. 评分等级说明
        panels.append("""
        <div class="explain-section">
            <h3>📊 质量评分等级说明</h3>
            <table class="explain-table">
                <tr><td class="grade-a">A</td><td>优秀（≥90分）：可放心发布，各维度表现优异</td></tr>
                <tr><td class="grade-b">B</td><td>良好（80-89分）：可正常发布，个别指标需关注</td></tr>
                <tr><td class="grade-c">C</td><td>一般（70-79分）：建议修复主要问题后发布</td></tr>
                <tr><td class="grade-d">D</td><td>较差（60-69分）：需条件发布，发布后限期整改</td></tr>
                <tr><td class="grade-f">F</td><td>不及格（<60分）：禁止发布，必须全面整改</td></tr>
            </table>
        </div>""")

        # 2. 四维维度说明
        panels.append("""
        <div class="explain-section">
            <h3>🎯 四维评估维度</h3>
            <table class="explain-table">
                <tr><td style="color:#00d2ff;font-weight:bold">功能</td><td>UI自动化测试通过率、缺陷密度、P0用例覆盖等</td></tr>
                <tr><td style="color:#2ecc71;font-weight:bold">接口</td><td>API接口测试通过率、接口缺陷密度、CRUD链路覆盖等</td></tr>
                <tr><td style="color:#ff9900;font-weight:bold">性能</td><td>响应时间、吞吐量、错误率、SLA达标率等</td></tr>
                <tr><td style="color:#e74c3c;font-weight:bold">安全</td><td>漏洞发现数、越权检测、攻击链可行性、误报过滤等</td></tr>
            </table>
        </div>""")

        # 3. 风险矩阵说明
        panels.append("""
        <div class="explain-section">
            <h3>⚠️ 风险矩阵说明</h3>
            <table class="explain-table">
                <tr><td style="font-weight:bold">P1-P5（横轴）</td><td>风险发生概率，P1极低→P5极高</td></tr>
                <tr><td style="font-weight:bold">I1-I5（纵轴）</td><td>风险影响程度，I1极低→I5极高</td></tr>
                <tr><td style="font-weight:bold">颜色深浅</td><td>颜色越深表示该区域风险项越多，需重点关注</td></tr>
                <tr><td style="font-weight:bold">风险分</td><td>= 影响度 × 概率，1-6低风险，7-14中风险，15-25高风险</td></tr>
            </table>
        </div>""")

        # 4. 发布决策说明
        panels.append("""
        <div class="explain-section">
            <h3>🚀 发布决策说明</h3>
            <table class="explain-table">
                <tr><td style="color:#00cc44;font-weight:bold">通过发布（Go）</td><td>所有关键指标达标，P0用例全通过，无严重安全漏洞，质量评分≥90</td></tr>
                <tr><td style="color:#ff9900;font-weight:bold">条件发布（Conditional）</td><td>存在可控风险，需满足特定条件方可发布（如限期修复、监控加强等）</td></tr>
                <tr><td style="color:#cc0000;font-weight:bold">拒绝发布（No-Go）</td><td>存在严重问题：P0用例失败、严重安全漏洞、质量评分<60等</td></tr>
            </table>
        </div>""")

        # 5. 当前项目的具体说明
        if data and data.quality_score:
            q = data.quality_score
            panels.append(f"""
            <div class="explain-section">
                <h3>📋 本次评估说明</h3>
                <table class="explain-table">""")
            for dim in q.dimensions:
                dim_name = DIMENSION_ZH.get(dim.dimension, dim.dimension)
                status = "✅ 达标" if dim.raw_score >= 80 else "⚠️ 需关注" if dim.raw_score >= 60 else "❌ 不达标"
                panels.append(f"""
                    <tr><td>{dim_name}</td><td>原始分 {dim.raw_score:.1f}，权重 {dim.weight:.0%}，加权分 {dim.weighted_score:.1f}</td><td>{status}</td></tr>""")
            panels.append("""
                </table>
            </div>""")

        return "\n".join(panels)

    # ────────── 雷达图 ──────────

    def _build_radar_chart(self, data) -> dict:
        """构建质量评分雷达图"""
        if not data or not data.quality_score:
            return {"title": {"text": "质量评分"}, "series": []}

        dims = data.quality_score.dimensions
        indicators = []
        values = []

        for d in dims:
            label = DIMENSION_ZH.get(d.dimension, d.dimension)
            indicators.append({"name": label, "max": 100})
            values.append(round(d.raw_score, 1))

        return {
            "title": {"text": "质量评分雷达图", "textStyle": {"color": "#eee"}},
            "radar": {"indicator": indicators, "axisName": {"color": "#eee"}},
            "series": [{
                "type": "radar",
                "data": [{"value": values, "name": "评分", "areaStyle": {"opacity": 0.3}}],
            }],
        }

    # ────────── 热力图 ──────────

    def _build_heatmap_chart(self, data) -> dict:
        """构建5×5风险矩阵热力图"""
        heat_data = []
        max_val = 0

        if data and data.risk_assessment and data.risk_assessment.risk_matrix:
            matrix = data.risk_assessment.risk_matrix.matrix
            for key, count in matrix.items():
                parts = key.split("x")
                impact = int(parts[0])
                prob = int(parts[1])
                heat_data.append([prob - 1, impact - 1, count])
                max_val = max(max_val, count)

        # 如果没有数据，填充空矩阵
        if not heat_data:
            for i in range(1, 6):
                for j in range(1, 6):
                    heat_data.append([j - 1, i - 1, i * j])

        return {
            "title": {"text": "风险矩阵热力图", "textStyle": {"color": "#eee", "fontSize": 14}},
            "tooltip": {
                "position": "top",
                "formatter": """function(params) {
                    var probLabels = ['极低(P1)', '低(P2)', '中(P3)', '高(P4)', '极高(P5)'];
                    var impactLabels = ['极低(I1)', '低(I2)', '中(I3)', '高(I4)', '极高(I5)'];
                    return '概率: ' + probLabels[params.value[0]] + '<br/>影响: ' + impactLabels[params.value[1]] + '<br/>风险数: ' + params.value[2];
                }""",
            },
            "grid": {"top": "18%", "bottom": "18%", "left": "15%", "right": "8%"},
            "xAxis": {
                "type": "category",
                "data": ["极低", "低", "中", "高", "极高"],
                "name": "发生概率",
                "nameLocation": "middle",
                "nameGap": 30,
                "nameTextStyle": {"color": "#eee", "fontSize": 12},
                "axisLabel": {"color": "#eee"},
                "splitArea": {"show": True},
            },
            "yAxis": {
                "type": "category",
                "data": ["极低", "低", "中", "高", "极高"],
                "name": "影响程度",
                "nameLocation": "middle",
                "nameGap": 40,
                "nameTextStyle": {"color": "#eee", "fontSize": 12},
                "axisLabel": {"color": "#eee"},
                "splitArea": {"show": True},
            },
            "visualMap": {
                "min": 0, "max": max(max_val, 5),
                "calculable": True, "orient": "horizontal",
                "left": "center", "bottom": "0%",
                "textStyle": {"color": "#eee"},
                "inRange": {"color": ["#16213e", "#e74c3c"]},
            },
            "series": [{
                "type": "heatmap",
                "data": heat_data,
                "label": {"show": True, "color": "#eee"},
            }],
        }

    # ────────── 柱状图 ──────────

    def _build_bar_chart(self, data) -> dict:
        """构建各域通过率柱状图"""
        categories = ["功能", "接口", "性能", "安全"]
        pass_rates = [0, 0, 0, 0]
        fail_rates = [0, 0, 0, 0]

        if data and data.aggregated_result:
            agg = data.aggregated_result
            for i, domain in enumerate(["functional", "api", "performance", "security"]):
                dr = getattr(agg, domain, None)
                if dr and dr.total > 0:
                    pass_rates[i] = round(dr.pass_rate * 100, 1)
                    fail_rates[i] = round(dr.failed / dr.total * 100, 1)

        return {
            "title": {"text": "各域通过率", "textStyle": {"color": "#eee"}},
            "tooltip": {"trigger": "axis"},
            "legend": {"data": ["通过率", "失败率"], "textStyle": {"color": "#eee"}},
            "xAxis": {
                "type": "category",
                "data": categories,
                "axisLabel": {"color": "#eee"},
            },
            "yAxis": {
                "type": "value",
                "max": 100,
                "axisLabel": {"color": "#eee", "formatter": "{value}%"},
            },
            "series": [
                {
                    "name": "通过率",
                    "type": "bar",
                    "stack": "total",
                    "data": pass_rates,
                    "itemStyle": {"color": "#2ecc71"},
                },
                {
                    "name": "失败率",
                    "type": "bar",
                    "stack": "total",
                    "data": fail_rates,
                    "itemStyle": {"color": "#e74c3c"},
                },
            ],
        }

    # ────────── 趋势图 ──────────

    def _build_trend_chart(self, data) -> dict:
        """构建趋势折线图"""
        build_ids = []
        pass_rates = []
        failed_counts = []

        if data and data.aggregated_result and data.aggregated_result.trends:
            for t in data.aggregated_result.trends:
                build_ids.append(t.build_id or "unknown")
                pass_rates.append(round(t.pass_rate * 100, 1))
                failed_counts.append(t.failed)

        # 无数据时给默认
        if not build_ids:
            build_ids = ["无数据"]
            pass_rates = [0]
            failed_counts = [0]

        return {
            "title": {"text": "通过率趋势", "textStyle": {"color": "#eee"}},
            "tooltip": {"trigger": "axis"},
            "legend": {"data": ["通过率%", "失败数"], "textStyle": {"color": "#eee"}},
            "xAxis": {
                "type": "category",
                "data": build_ids,
                "axisLabel": {"color": "#eee"},
            },
            "yAxis": [
                {"type": "value", "max": 100, "axisLabel": {"color": "#eee", "formatter": "{value}%"}},
                {"type": "value", "axisLabel": {"color": "#eee"}},
            ],
            "series": [
                {
                    "name": "通过率%",
                    "type": "line",
                    "data": pass_rates,
                    "smooth": True,
                    "itemStyle": {"color": "#2ecc71"},
                },
                {
                    "name": "失败数",
                    "type": "line",
                    "yAxisIndex": 1,
                    "data": failed_counts,
                    "smooth": True,
                    "itemStyle": {"color": "#e74c3c"},
                },
            ],
        }


# ─────────────────── Dashboard HTML 模板 ───────────────────

DASHBOARD_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
    <script src="https://cdn.jsdelivr.net/npm/echarts@5/dist/echarts.min.js"></script>
    <style>
        body {{ background: #1a1a2e; color: #eee; font-family: 'Microsoft YaHei', sans-serif; margin: 0; padding: 20px; }}
        h1 {{ text-align: center; color: #00d2ff; }}
        .header-bar {{ display: flex; justify-content: space-between; align-items: center; padding: 10px 20px; background: #16213e; border-radius: 8px; margin-bottom: 10px; }}
        .decision-badge {{ padding: 8px 16px; border-radius: 20px; color: white; font-weight: bold; font-size: 1.1em; }}
        .score-display {{ display: flex; align-items: baseline; gap: 8px; }}
        .score-grade {{ font-size: 2em; font-weight: bold; }}
        .score-num {{ font-size: 1.2em; color: #aaa; }}
        .grade-tooltip {{ font-size: 0.9em; color: #aaa; text-align: center; margin-bottom: 10px; }}

        /* 摘要卡片 */
        .summary-cards {{ display: flex; justify-content: space-around; gap: 15px; margin-bottom: 20px; flex-wrap: wrap; }}
        .summary-card {{ background: #16213e; border-radius: 8px; padding: 15px 25px; text-align: center; min-width: 120px; flex: 1; }}
        .card-value {{ font-size: 1.8em; font-weight: bold; }}
        .card-label {{ font-size: 0.85em; color: #aaa; margin-top: 5px; }}

        /* 图表区域 */
        .chart-container {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin: 20px 0; }}
        .chart-box {{ background: #16213e; border-radius: 8px; padding: 15px; min-height: 400px; }}

        /* 解释说明面板 */
        .explain-panel {{ margin: 30px 0; }}
        .explain-section {{ background: #16213e; border-radius: 8px; padding: 15px 20px; margin-bottom: 15px; border-left: 4px solid #00d2ff; }}
        .explain-section h3 {{ color: #00d2ff; margin-top: 0; font-size: 1.1em; }}
        .explain-table {{ width: 100%; border-collapse: collapse; }}
        .explain-table td {{ padding: 6px 12px; border-bottom: 1px solid #2a2a4e; font-size: 0.9em; }}
        .explain-table td:first-child {{ white-space: nowrap; width: 180px; }}

        /* 评分等级色块 */
        .grade-a {{ color: #00cc44; font-weight: bold; font-size: 1.2em; }}
        .grade-b {{ color: #66cc00; font-weight: bold; font-size: 1.2em; }}
        .grade-c {{ color: #ff9900; font-weight: bold; font-size: 1.2em; }}
        .grade-d {{ color: #ff6600; font-weight: bold; font-size: 1.2em; }}
        .grade-f {{ color: #cc0000; font-weight: bold; font-size: 1.2em; }}
    </style>
</head>
<body>
    <h1>{title}</h1>
    <div class="header-bar">
        {decision_badge}
        {score_display}
    </div>
    <div class="grade-tooltip">{grade_tooltip}</div>
    <div class="summary-cards">
        {summary_cards}
    </div>
    <div class="chart-container">
        <div id="quality-chart" class="chart-box"></div>
        <div id="risk-chart" class="chart-box"></div>
        <div id="domain-chart" class="chart-box"></div>
        <div id="trend-chart" class="chart-box"></div>
    </div>
    <div class="explain-panel">
        {explanation_panel}
    </div>
    <script>
        var qualityChart = echarts.init(document.getElementById('quality-chart'), 'dark');
        qualityChart.setOption({radar_option});

        var riskChart = echarts.init(document.getElementById('risk-chart'), 'dark');
        riskChart.setOption({heatmap_option});

        var domainChart = echarts.init(document.getElementById('domain-chart'), 'dark');
        domainChart.setOption({bar_option});

        var trendChart = echarts.init(document.getElementById('trend-chart'), 'dark');
        trendChart.setOption({trend_option});

        window.addEventListener('resize', function() {{
            qualityChart.resize();
            riskChart.resize();
            domainChart.resize();
            trendChart.resize();
        }});
    </script>
</body>
</html>"""
