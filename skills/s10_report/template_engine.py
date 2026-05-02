"""
S10.3 - 模板引擎
==================
python-docx 完整渲染：封面 + 目录 + 12章内容 + 表格 + 样式
"""

from pathlib import Path
from typing import Optional

try:
    from docx import Document
    from docx.shared import Inches, Pt, Cm, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.style import WD_STYLE_TYPE
    from docx.oxml.ns import qn
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False


# ─────────────────── 样式常量 ───────────────────

STYLE_CONFIG = {
    "cover_title": {"size": 28, "bold": True, "color": RGBColor(0, 51, 102)},
    "cover_subtitle": {"size": 16, "bold": False, "color": RGBColor(102, 102, 102)},
    "heading1": {"size": 18, "bold": True, "color": RGBColor(0, 51, 102)},
    "heading2": {"size": 14, "bold": True, "color": RGBColor(51, 51, 51)},
    "body": {"size": 11, "bold": False, "color": RGBColor(51, 51, 51)},
    "table_header_bg": RGBColor(0, 51, 102),
    "table_header_fg": RGBColor(255, 255, 255),
    "decision_go": RGBColor(0, 153, 51),
    "decision_nogo": RGBColor(204, 0, 0),
    "decision_cond": RGBColor(255, 153, 0),
}


class TemplateEngine:
    """
    S10.3 模板引擎
    将报告数据渲染为docx文件
    """

    def __init__(self):
        if not HAS_DOCX:
            raise ImportError("python-docx 未安装，请执行: pip install python-docx")

    def render_docx(self, chapters: list, output_path: str,
                    data=None, project_name: str = "") -> str:
        """
        渲染docx报告

        Args:
            chapters: ReportChapter列表
            output_path: 输出路径
            data: ReportData（用于封面信息）
            project_name: 项目名称

        Returns:
            输出文件路径
        """
        doc = Document()

        # 设置默认字体
        self._set_default_font(doc)

        # 封面
        self._render_cover(doc, data, project_name)

        # 目录（占位页）
        self._render_toc(doc)

        # 12章内容
        for chapter in chapters:
            self._render_chapter(doc, chapter)

        # 保存
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        doc.save(output_path)
        return output_path

    def render_html(self, chapters: list, output_path: str,
                    data=None, project_name: str = "") -> str:
        """
        渲染HTML报告

        Args:
            chapters: ReportChapter列表
            output_path: 输出路径
            data: ReportData
            project_name: 项目名称

        Returns:
            输出文件路径
        """
        html_parts = [self._html_head(project_name or "测试报告")]

        for chapter in chapters:
            html_parts.append(self._render_chapter_html(chapter))

        html_parts.append("</body></html>")

        html = "\n".join(html_parts)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)
        return output_path

    # ────────── DOCX 封面 ──────────

    def _render_cover(self, doc, data, project_name: str):
        """渲染封面页"""
        # 空行
        for _ in range(6):
            doc.add_paragraph("")

        # 标题
        title = doc.add_paragraph()
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = title.add_run(f"{project_name or 'AI测试自动化'} 测试报告")
        run.font.size = Pt(STYLE_CONFIG["cover_title"]["size"])
        run.bold = STYLE_CONFIG["cover_title"]["bold"]
        run.font.color.rgb = STYLE_CONFIG["cover_title"]["color"]

        # 副标题
        if data:
            version = getattr(data.project, 'version', '') if data else ''
            if version:
                sub = doc.add_paragraph()
                sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = sub.add_run(f"版本: {version}")
                run.font.size = Pt(STYLE_CONFIG["cover_subtitle"]["size"])
                run.font.color.rgb = STYLE_CONFIG["cover_subtitle"]["color"]

        # 日期
        import datetime
        date_p = doc.add_paragraph()
        date_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = date_p.add_run(f"生成日期: {datetime.date.today().isoformat()}")
        run.font.size = Pt(12)
        run.font.color.rgb = STYLE_CONFIG["cover_subtitle"]["color"]

        # 分页
        doc.add_page_break()

    # ────────── DOCX 目录 ──────────

    def _render_toc(self, doc):
        """渲染目录页"""
        doc.add_heading("目录", level=1)
        doc.add_paragraph("（目录需在Word中手动更新：右键 → 更新域）")
        doc.add_page_break()

    # ────────── DOCX 章节 ──────────

    def _render_chapter(self, doc, chapter):
        """渲染单个章节"""
        # 章节标题
        doc.add_heading(f"第{chapter.chapter_id}章 {chapter.title}", level=1)

        # 内容
        if chapter.content:
            self._render_content(doc, chapter.content)

        # 表格
        for table_data in chapter.tables:
            self._render_table(doc, table_data)

        # 子章节
        for sub in chapter.sub_sections:
            doc.add_heading(sub.get("title", ""), level=2)
            if sub.get("content"):
                self._render_content(doc, sub["content"])

        # 分页（除最后一章外）
        if chapter.chapter_id < 12:
            doc.add_page_break()

    def _render_content(self, doc, content: dict):
        """渲染内容字典为段落"""
        if not content:
            return

        # 防御：LLM 可能传字符串 content
        if isinstance(content, str):
            p = doc.add_paragraph(content)
            return

        # 特殊处理：发布决策
        DECISION_ZH = {"Go": "通过发布", "No-Go": "拒绝发布", "Conditional": "条件发布"}
        if "decision" in content and content.get("decision") in ("Go", "No-Go", "Conditional"):
            decision_text = content["decision"]
            decision_zh = DECISION_ZH.get(decision_text, decision_text)
            p = doc.add_paragraph()
            run = p.add_run(f"发布决策: {decision_zh}（{decision_text}）")
            run.bold = True
            run.font.size = Pt(16)
            if decision_text == "Go":
                run.font.color.rgb = STYLE_CONFIG["decision_go"]
            elif decision_text == "No-Go":
                run.font.color.rgb = STYLE_CONFIG["decision_nogo"]
            else:
                run.font.color.rgb = STYLE_CONFIG["decision_cond"]

        # 特殊处理：风险矩阵可视化
        if "matrix_visual" in content:
            p = doc.add_paragraph()
            run = p.add_run(str(content["matrix_visual"]))
            run.font.name = "Consolas"
            run.font.size = Pt(9)

        # 通用键值对
        skip_keys = {"decision", "matrix_visual", "summary", "trend"}
        for key, value in content.items():
            if key in skip_keys:
                continue
            if isinstance(value, (dict, list)):
                p = doc.add_paragraph()
                run = p.add_run(f"{key}: ")
                run.bold = True
                p.add_run(str(value))
            else:
                p = doc.add_paragraph()
                run = p.add_run(f"{key}: ")
                run.bold = True
                p.add_run(str(value))

        # 摘要
        if "summary" in content and content["summary"]:
            p = doc.add_paragraph()
            run = p.add_run(f"摘要: {content['summary']}")
            run.font.size = Pt(10)

        # 趋势
        if "trend" in content and isinstance(content["trend"], dict):
            t = content["trend"]
            p = doc.add_paragraph()
            p.add_run(f"趋势方向: {t.get('direction', 'N/A')}，"
                      f"新增风险: {t.get('new_risks', 0)}，"
                      f"已缓解: {t.get('resolved_risks', 0)}")

    # ────────── DOCX 表格 ──────────

    def _render_table(self, doc, table_data: dict):
        """渲染表格"""
        title = table_data.get("title", "")
        headers = table_data.get("headers", [])
        rows = table_data.get("rows", [])

        if not headers or not rows:
            return

        # 表格标题
        if title:
            p = doc.add_paragraph()
            run = p.add_run(title)
            run.bold = True
            run.font.size = Pt(11)

        # 创建表格
        table = doc.add_table(rows=1 + len(rows), cols=len(headers))
        table.style = 'Table Grid'
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        # 表头
        for i, header in enumerate(headers):
            cell = table.rows[0].cells[i]
            cell.text = str(header)
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
                    run.font.size = Pt(10)
                    run.font.color.rgb = STYLE_CONFIG["table_header_fg"]

        # 数据行
        for row_idx, row_data in enumerate(rows):
            for col_idx, cell_value in enumerate(row_data):
                if col_idx < len(headers):
                    cell = table.rows[row_idx + 1].cells[col_idx]
                    cell.text = str(cell_value)
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.font.size = Pt(9)

        # 空行
        doc.add_paragraph("")

    # ────────── HTML 渲染 ──────────

    def _html_head(self, title: str) -> str:
        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
    <style>
        body {{ font-family: 'Microsoft YaHei', sans-serif; max-width: 1200px; margin: 0 auto; padding: 20px; background: #f5f5f5; }}
        h1 {{ color: #003366; border-bottom: 2px solid #003366; padding-bottom: 10px; }}
        h2 {{ color: #333; }}
        .chapter {{ background: white; padding: 20px; margin: 20px 0; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
        table {{ border-collapse: collapse; width: 100%; margin: 10px 0; }}
        th {{ background: #003366; color: white; padding: 8px 12px; text-align: left; }}
        td {{ border: 1px solid #ddd; padding: 8px 12px; }}
        tr:nth-child(even) {{ background: #f9f9f9; }}
        .decision-Go {{ color: #009933; font-weight: bold; font-size: 1.2em; }}
        .decision-No-Go {{ color: #cc0000; font-weight: bold; font-size: 1.2em; }}
        .decision-Conditional {{ color: #ff9900; font-weight: bold; font-size: 1.2em; }}
        .key-value {{ margin: 5px 0; }}
        .key {{ font-weight: bold; }}
        .matrix {{ font-family: Consolas, monospace; background: #f0f0f0; padding: 10px; white-space: pre; }}
    </style>
</head>
<body>
<h1>{title}</h1>"""

    def _render_chapter_html(self, chapter) -> str:
        parts = [f'<div class="chapter">',
                 f'<h2>第{chapter.chapter_id}章 {chapter.title}</h2>']

        # 内容
        if chapter.content:
            content = chapter.content
            # 防御：LLM 可能传字符串 content
            if isinstance(content, str):
                parts.append(f'<p>{content}</p>')
            else:
                if "decision" in content and content.get("decision") in ("Go", "No-Go", "Conditional"):
                    d = content["decision"]
                    DECISION_ZH = {"Go": "通过发布", "No-Go": "拒绝发布", "Conditional": "条件发布"}
                    d_zh = DECISION_ZH.get(d, d)
                    parts.append(f'<p class="decision-{d}">发布决策: {d_zh}（{d}）</p>')

                if "matrix_visual" in content:
                    parts.append(f'<div class="matrix">{content["matrix_visual"]}</div>')

                skip_keys = {"decision", "matrix_visual", "summary", "trend"}
                for key, value in content.items():
                    if key in skip_keys:
                        continue
                    parts.append(f'<p class="key-value"><span class="key">{key}:</span> {value}</p>')

                if "summary" in content and content["summary"]:
                    parts.append(f'<p><em>摘要: {content["summary"]}</em></p>')

        # 表格
        for table_data in chapter.tables:
            title = table_data.get("title", "")
            headers = table_data.get("headers", [])
            rows = table_data.get("rows", [])
            if title:
                parts.append(f'<h3>{title}</h3>')
            if headers and rows:
                parts.append('<table>')
                parts.append('<tr>' + ''.join(f'<th>{h}</th>' for h in headers) + '</tr>')
                for row in rows:
                    parts.append('<tr>' + ''.join(f'<td>{v}</td>' for v in row) + '</tr>')
                parts.append('</table>')

        parts.append('</div>')
        return '\n'.join(parts)

    # ────────── 默认字体 ──────────

    def _set_default_font(self, doc):
        """设置文档默认字体"""
        style = doc.styles['Normal']
        font = style.font
        font.name = 'Microsoft YaHei'
        font.size = Pt(STYLE_CONFIG["body"]["size"])
        # 设置中文回退字体
        style.element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')
