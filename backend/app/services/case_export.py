"""一生一案 Word 导出。支持学校底稿及不依赖外部资源的 A4 版式。"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any, TYPE_CHECKING

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.models.student_case import CaseCycle, CaseReview, CaseTask, StudentCase, SubjectPlan, TaskCheckin

if TYPE_CHECKING:
    from app.services.case_monthly_export import MonthlyComment

SUBJECT_ORDER = ["语文", "数学", "英语", "物理", "化学", "生物", "政治", "历史", "地理", "德育"]

STATUS_LABEL = {
    "draft": "草稿",
    "pending_confirmation": "待德育审查",
    "revision_required": "需整改",
    "executing": "执行中",
    "pending_review": "待复盘",
    "adjusted": "已调整",
    "archived": "已归档",
}

SCHOOL_NAME = "易飞特菁英全日制学校"
SCHOOL_TZ = timezone(timedelta(hours=8))
NAVY = RGBColor(0x1B, 0x2F, 0x4A)
ACCENT = RGBColor(0x2F, 0x6F, 0xED)
MUTED = RGBColor(0x64, 0x74, 0x8B)
BORDER_COLOR = "E2E8F0"
HEADER_FILL = "F1F5F9"
HEADER_FILL_DARK = "1E3A5F"

# 用户确认的正式导出底稿。缺失时才退回旧版程序化版式，避免部署漏带模板时导出中断。
CASE_EXPORT_TEMPLATE = Path(__file__).resolve().parents[3] / "docx" / "一生一案" / "导出模板" / "一生一案_导出模板.docx"
COVER_IMAGE = Path(__file__).resolve().parents[3] / "docx" / "一生一案" / "导出模板" / "学生阶段发展规划封面.png"


def _prepend_cover_image(doc: Document) -> None:
    """把学校封面作为独立的 A4 零边距分节，正文继续沿用模板边距。"""
    if not COVER_IMAGE.exists():
        return
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.left_indent = Cm(0)
    paragraph.paragraph_format.right_indent = Cm(0)
    # 强制按 A4 成品尺寸拉伸，确保图片覆盖整页，不留下上下或左右白边。
    paragraph.add_run().add_picture(str(COVER_IMAGE), width=Cm(21.0), height=Cm(29.7))
    body = doc._body._element
    body.remove(paragraph._p)
    body.insert(0, paragraph._p)

    # 段落级 sectPr 结束封面分节，并从下一页开始恢复模板正文分节。
    section_break = OxmlElement("w:p")
    p_pr = OxmlElement("w:pPr")
    sect_pr = OxmlElement("w:sectPr")
    section_type = OxmlElement("w:type")
    section_type.set(qn("w:val"), "nextPage")
    sect_pr.append(section_type)
    page_size = OxmlElement("w:pgSz")
    page_size.set(qn("w:w"), "11906")
    page_size.set(qn("w:h"), "16838")
    sect_pr.append(page_size)
    page_margins = OxmlElement("w:pgMar")
    for margin in ("top", "right", "bottom", "left"):
        page_margins.set(qn(f"w:{margin}"), "0")
    sect_pr.append(page_margins)
    p_pr.append(sect_pr)
    section_break.append(p_pr)
    body.insert(1, section_break)


def _format_date(d) -> str:
    if not d:
        return ""
    try:
        if isinstance(d, datetime) and d.tzinfo is not None:
            d = d.astimezone(SCHOOL_TZ)
        return d.strftime("%Y/%m/%d")
    except Exception:
        return str(d).strip()


def _status_label(s: str) -> str:
    return STATUS_LABEL.get(s, s or "")


def _set_cell_shading(cell, fill: str) -> None:
    tcPr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def _set_cell_margins(cell, top=60, bottom=60, left=120, right=120) -> None:
    tcPr = cell._element.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for k, v in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        el = OxmlElement(f"w:{k}")
        el.set(qn("w:w"), str(v))
        el.set(qn("w:type"), "dxa")
        tcMar.append(el)
    tcPr.append(tcMar)


def _set_table_borders(tbl, color=BORDER_COLOR, size="6") -> None:
    tblPr = tbl._element.find(qn("w:tblPr"))
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl._element.insert(0, tblPr)
    borders = OxmlElement("w:tblBorders")
    for name in ["top", "left", "bottom", "right", "insideH", "insideV"]:
        el = OxmlElement(f"w:{name}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), size)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tblPr.append(borders)


def _set_fonts(run, size=9, bold=False, color=None, name="微软雅黑", east_asia="微软雅黑") -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), name)
    rFonts.set(qn("w:hAnsi"), name)
    rFonts.set(qn("w:eastAsia"), east_asia)
    rFonts.set(qn("w:hint"), "eastAsia")


def _pv(profile: Any | None, key: str):
    if profile is None:
        return None
    if isinstance(profile, dict):
        return profile.get(key)
    return getattr(profile, key, None)


def _ensure_a4_margins(doc: Document) -> None:
    for sec in doc.sections:
        sec.page_width = Cm(21)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(1.8)
        sec.bottom_margin = Cm(1.8)
        sec.left_margin = Cm(1.9)
        sec.right_margin = Cm(1.9)
        sec.header_distance = Cm(1)
        sec.footer_distance = Cm(1)


def _run(p, text, size=10.5, *, bold=False, color=NAVY):
    run = p.add_run(str(text))
    _set_fonts(run, size=size, bold=bold, color=color)
    return run


def _page_field(p, name: str) -> None:
    """保留可刷新域和初始结果，兼容 Word 和 WPS 的分页计算。"""
    def marker(kind):
        node = OxmlElement("w:fldChar")
        node.set(qn("w:fldCharType"), kind)
        _run(p, "", 9, color=MUTED)._r.append(node)

    marker("begin")
    code = OxmlElement("w:instrText")
    code.set(qn("xml:space"), "preserve")
    code.text = f" {name} "
    p.add_run()._r.append(code)
    marker("separate")
    _run(p, "1", 9, color=MUTED)
    marker("end")


def _add_header_footer(doc, student_name, *, cover=False, compact_title=False):
    # 独立图片封面不加页眉页脚。文字首页只隐藏重复的校名，仍显示页码。
    section = doc.sections[1 if cover else 0]
    section.different_first_page_header_footer = compact_title
    header = section.header
    if header.is_linked_to_previous:
        header.is_linked_to_previous = False
    p = header.paragraphs[0]
    p.clear()
    p.style = doc.styles["Normal"]
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    fmt = p.paragraph_format
    fmt.space_after = Pt(0)
    width = section.page_width - section.left_margin - section.right_margin
    fmt.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
    _run(p, SCHOOL_NAME, 9, color=MUTED)
    _run(p, f"\t{student_name}　 一生一案", 9, color=MUTED)
    for footer in ([section.footer, section.first_page_footer] if compact_title else [section.footer]):
        if footer.is_linked_to_previous:
            footer.is_linked_to_previous = False
        p = footer.paragraphs[0]
        p.clear()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _run(p, "第 ", 9, color=MUTED)
        _page_field(p, "PAGE")
        _run(p, " 页　共 ", 9, color=MUTED)
        _page_field(p, "NUMPAGES")
        _run(p, " 页", 9, color=MUTED)


def _heading(doc, title, detail="", *, level=1):
    p = doc.add_heading(level=level)
    fmt = p.paragraph_format
    fmt.space_before = Pt(12 if level == 1 else 7)
    fmt.space_after = Pt(4)
    fmt.keep_with_next = True
    fmt.keep_together = True
    fmt.line_spacing = 1.15
    if level == 1:
        number, title = title.split("　", 1)
        _run(p, f"{number}　", 11, bold=True, color=ACCENT)
    _run(p, title, 14 if level == 1 else 11, bold=True, color=NAVY if level == 1 else ACCENT)
    if detail:
        _run(p, f"　{detail}", 9.5, color=MUTED)
    return p


def _add_title(doc, case, student_name, class_name, cycle_name):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    _run(p, SCHOOL_NAME, 12, bold=True, color=ACCENT)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_after = Pt(7)
    _run(p, "一生一案", 25, bold=True)
    _run(p, "　个性化学习发展指导方案", 14)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    _run(p, student_name, 14, bold=True)
    for value in (class_name, cycle_name, f"V{case.version}  {_status_label(case.status)}"):
        if value:
            _run(p, f"　{value}", 10, color=MUTED)


def _table(doc, widths):
    table = doc.add_table(rows=0, cols=len(widths))
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(table, size="5")
    for col, width in zip(table.columns, widths):
        col.width = Cm(width)
    return table


def _row(table, values, *, labels=(), header=False, center=(), merge_tail=False, keep=False):
    row = table.add_row()
    cells = row.cells
    if merge_tail:
        cells[1].merge(cells[-1])
    if header:
        row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    # 短行整体换页，较长的评语和方案允许自然跨页，避免留下大块空白。
    if all(len(str(v)) <= 125 and str(v).count("\n") < 4 for v in values):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for index, value in enumerate(values):
        cell = cells[index]
        label = index in labels
        if header or label:
            _set_cell_shading(cell, HEADER_FILL_DARK if header else HEADER_FILL)
        _set_cell_margins(cell, top=55, bottom=55, left=105, right=105)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.12
        p.paragraph_format.keep_with_next = header or keep
        if header or label or index in center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        text = str(value).strip() if value is not None else ""
        _run(p, text or "—", 9.5 if header or label else 10.5, bold=header or label,
             color=RGBColor(255, 255, 255) if header else NAVY)


def _details(doc, entries):
    table = _table(doc, [2.9, 14.3])
    # 将短方案放在同一页。长评语允许拆页，避免把多行长文全部连锁到下一页。
    compact = sum(len(str(v)) + 34 * str(v).count("\n") for _, v in entries) <= 240
    for index, (label, value) in enumerate(entries):
        keep = index < len(entries) - 1 and (compact or (len(entries) > 3 and index in (0, len(entries) - 2)))
        _row(table, (label, value), labels=(0,), keep=keep)


SCORES = [
    ("总分", "entrance_total_score"), ("语文", "entrance_chinese"), ("数学", "entrance_math"),
    ("英语", "entrance_english"), ("物理", "entrance_physics"), ("化学", "entrance_chemistry"),
    ("生物", "entrance_biology"), ("政治", "entrance_politics"), ("历史", "entrance_history"),
    ("地理", "entrance_geography"),
]


def _add_profile_section(doc, profile, student_name, class_name, case):
    _heading(doc, "01　学生基本信息")
    table = _table(doc, [2.9, 5.7, 2.9, 5.7])
    def value(key):
        return _profile_value(profile, key, "")

    _row(table, ["姓名", student_name, "性别", value("gender")], labels=(0, 2))
    _row(table, ["民族", value("ethnicity"), "年级", value("grade")], labels=(0, 2))
    _row(table, ["班级", class_name, "生源学校", value("source_school")], labels=(0, 2))
    _row(table, ["建档日期", _format_date(case.created_at), "更新日期", _format_date(case.updated_at)], labels=(0, 2))
    parent = "　".join(filter(None, [value("parent_name"), value("parent_relationship")]))
    phone = value("parent_phone")
    if parent or phone:
        _row(table, ["家长", parent, "联系电话", phone], labels=(0, 2))
    for label, key in [("家长评价", "parent_evaluation"), ("主要需求", "primary_needs")]:
        if value(key):
            _row(table, [label, value(key)], labels=(0,), merge_tail=True)
    if _pv(profile, "health_visible") is not False:
        for label, key in [("过敏史", "allergy_history"), ("基础疾病", "underlying_conditions"), ("健康备注", "other_health_notes")]:
            if value(key):
                _row(table, [label, value(key)], labels=(0,), merge_tail=True)
    scores = [(label, value(key)) for label, key in SCORES if value(key)]
    if scores:
        _heading(doc, "入学成绩", level=2)
        table = _table(doc, [17.2 / len(scores)] * len(scores))
        _row(table, [label for label, _ in scores], header=True)
        _row(table, [score for _, score in scores], center=range(len(scores)))
    if value("entrance_scores"):
        _details(doc, [("成绩备注", value("entrance_scores"))])


def _add_overview_section(doc, case, goals):
    _heading(doc, "02　学习情况与升学目标")
    _details(doc, [("总体问题", case.overall_problem), ("升学目标", case.admission_target),
                   ("当前状态", case.current_summary)])
    if goals:
        _heading(doc, "阶段目标", level=2)
        table = _table(doc, [8.2, 2.5, 2.5, 4])
        _row(table, ["目标", "基线", "目标值", "截止日期"], header=True)
        for goal in goals:
            _row(table, [goal.title, goal.baseline_value, goal.target_value, _format_date(getattr(goal, "deadline", None))],
                 center=(1, 2, 3))


def _requirement_label(subject, education_stage, profile):
    if subject == "德育":
        return "规范要求"
    # 与详情页一致，优先取班级学段，历史数据缺失时才按年级判断。
    grade = _profile_value(profile, "grade", "")
    junior = education_stage == "初中" if education_stage else re.match(r"^(?:初[中一二三123]|[七八九789]年级)", grade)
    return "中考目标" if junior else "高考要求"


def _teacher_name(plan, teacher_names):
    return (getattr(plan, "teacher_name", "") or "").strip() or (teacher_names or {}).get(getattr(plan, "teacher_id", None), "")


def _add_subject_section(doc, plan, tasks, teacher_name, requirement):
    subject = plan.subject
    moral = subject == "德育"
    _heading(doc, f"{subject}一生一案", f"授课老师　{teacher_name}" if teacher_name else "", level=2)
    entries = [
        ("行为表现" if moral else "问题定位", plan.problem_location),
        ("原因背景" if moral else "原因剖析", plan.cause_analysis),
        ("养成目标" if moral else "奋斗目标", plan.struggle_goal),
        (requirement, plan.gaokao_requirement),
        ("日常优化" if moral else "具体强化", plan.reinforcement),
    ]
    if not tasks:
        entries.append(("任务清单", "尚未安排任务。"))
    _details(doc, entries)
    if tasks:
        _add_tasks(doc, subject, tasks)


def _add_tasks(doc, subject, tasks):
    _heading(doc, f"{subject}任务清单", f"共 {len(tasks)} 项", level=3)
    table = _table(doc, [7.6, 2.6, 4.5, 2.5])
    _row(table, ["任务内容", "频次", "执行日期", "状态"], header=True)
    statuses = {"pending": "待执行", "in_progress": "执行中", "completed": "已完成", "overdue": "已逾期", "cancelled": "已取消"}
    for task in tasks:
        description = (getattr(task, "description", "") or "").strip()
        title = task.title or ""
        if description and description != title:
            title += f"\n{description}"
        cadence = getattr(task, "cadence", "")
        frequency = {"daily": "每日", "weekly": "每周", "monthly": "每月"}.get(cadence, cadence)
        if cadence == "weekly" and getattr(task, "weekly_times", None):
            frequency += f"{task.weekly_times}次"
        start = _format_date(getattr(task, "starts_on", None))
        due = _format_date(task.due_on)
        dates = f"{start}\n至 {due}" if start and start != due else due
        status = getattr(task, "status", "")
        state = statuses.get(status, status)
        if getattr(task, "version", None):
            state += f"\nV{task.version}"
        _row(table, [title, frequency, dates, state], center=(1, 2, 3))


def _monthly_rows(content):
    """与月评表单的三段格式一致。旧自由文本整体保留，避免按标点误拆。"""
    text = content.replace("\r\n", "\n").strip()
    match = re.fullmatch(r"【总结】\n(.*?)\n+【问题】\n(.*?)\n+【计划】\n(.*)", text, re.S)
    if not match:
        return [("评语", text)]
    return list(zip(("总结", "问题", "计划"), match.groups()))


def _add_monthly_section(doc, comments: list[MonthlyComment] | None, number="03"):
    if comments is None:
        return
    by_month = {}
    for comment in comments:
        by_month.setdefault(comment.month, []).append(comment)
    _heading(doc, f"{number}　月度评定", f"共 {len(by_month)} 个月" if by_month else "")
    if not by_month:
        _run(doc.add_paragraph(), "本周期暂无可查看的月度评定。", color=MUTED)
        return
    order = {name: index for index, name in enumerate(SUBJECT_ORDER)}
    order["德育"] = -1
    for month in sorted(by_month, reverse=True):
        entries = by_month[month]
        label = re.sub(r"^(\d{4})-(\d{2})$", r"\1年\2月", month)
        _heading(doc, label, level=2)
        for item in sorted(entries, key=lambda entry: order.get(entry.subject, len(order))):
            teacher = item.teacher or ("班主任" if item.subject == "德育" else "")
            status = "已发布" if item.published else "待发布"
            title = _heading(doc, item.subject, "　".join(filter(None, (teacher, status))), level=3)
            title.runs[0].font.color.rgb = NAVY
            title.paragraph_format.space_before = Pt(4)
            _details(doc, _monthly_rows(item.content))


def _template_cell_text(cell, value: object) -> None:
    """替换模板单元格文字，同时保留原段落及首个文字的版式。"""
    text = str(value or "—")
    paragraph = cell.paragraphs[0]
    saved_rpr = None
    for run in paragraph.runs:
        if run._r.rPr is not None:
            saved_rpr = deepcopy(run._r.rPr)
            break
    for run in list(paragraph.runs):
        paragraph._p.remove(run._r)
    new_run = paragraph.add_run(text)
    if saved_rpr is not None:
        new_run._r.insert(0, saved_rpr)
    paragraph.paragraph_format.space_after = Pt(0)


def _template_paragraph_text(paragraph, value: object) -> None:
    """替换模板段落文字，同时保留标题段落的字体和对齐样式。"""
    text = str(value or "—")
    saved_rpr = None
    for run in paragraph.runs:
        if run._r.rPr is not None:
            saved_rpr = deepcopy(run._r.rPr)
            break
    for run in list(paragraph.runs):
        paragraph._p.remove(run._r)
    new_run = paragraph.add_run(text)
    if saved_rpr is not None:
        new_run._r.insert(0, saved_rpr)


def _profile_value(profile: Any | None, key: str, default: str = "—") -> str:
    value = _pv(profile, key)
    if value is None:
        return default
    value = str(value).strip()
    return value or default


def _page_break_element() -> OxmlElement:
    paragraph = OxmlElement("w:p")
    p_pr = OxmlElement("w:pPr")
    page_break = OxmlElement("w:pageBreakBefore")
    p_pr.append(page_break)
    paragraph.append(p_pr)
    return paragraph


def _paragraph_element(doc: Document, marker: str) -> OxmlElement | None:
    for paragraph in doc.paragraphs:
        if marker in (paragraph.text or ""):
            return paragraph._p
    return None


def _clone_subject_template_pages(doc: Document, count: int) -> Document:
    """按模板原样复制“每科一表”和任务表；克隆后重开以获得新的表格包装对象。"""
    if count <= 1:
        return doc
    subject_heading = _paragraph_element(doc, "学科方案（每科一表）")
    subject_title = _paragraph_element(doc, "科目 一生一案")
    task_heading = _paragraph_element(doc, "3.1 本学科任务")
    following_text = _paragraph_element(doc, "如有多学科方案")
    review_heading = _paragraph_element(doc, "督查、整改与阶段复盘")
    if any(element is None for element in (subject_heading, subject_title, task_heading, following_text, review_heading)) or len(doc.tables) < 4:
        raise ValueError("导出模板缺少学科方案复制所需的固定区域")

    source_elements = [subject_heading, subject_title, doc.tables[2]._tbl, task_heading, doc.tables[3]._tbl, following_text]
    # 依次在督查章节前插入副本，确保所有学科都保持模板的固定顺序与页面结构。
    for _ in range(count - 1):
        review_heading.addprevious(_page_break_element())
        for element in source_elements:
            clone = deepcopy(element)
            if element is subject_heading:
                # 模板首个学科标题自带分页；副本前已插入分页，须移除重复属性，避免空白页。
                p_pr = clone.find(qn("w:pPr"))
                if p_pr is not None:
                    page_break = p_pr.find(qn("w:pageBreakBefore"))
                    if page_break is not None:
                        p_pr.remove(page_break)
            review_heading.addprevious(clone)
    bio = BytesIO()
    doc.save(bio)
    bio.seek(0)
    return Document(bio)


def _fill_template_profile(table, profile: Any | None, student_name: str, class_name: str) -> None:
    """模板第 1 表：学生基本信息。模板结构固定，按行列填值而不修改单元格结构。"""
    if len(table.rows) < 9:
        raise ValueError("导出模板的学生基本信息表结构不完整")
    data = {
        (0, 1): student_name or _profile_value(profile, "student_name"),
        (0, 3): _profile_value(profile, "gender"),
        (1, 1): _profile_value(profile, "ethnicity"),
        (1, 3): _profile_value(profile, "grade"),
        (2, 1): class_name or "—",
        (2, 3): _profile_value(profile, "source_school"),
        (3, 1): _profile_value(profile, "parent_name"),
        (3, 3): _profile_value(profile, "parent_phone"),
        (7, 1): _profile_value(profile, "parent_evaluation"),
        (8, 1): _profile_value(profile, "primary_needs"),
    }
    for (row, col), value in data.items():
        _template_cell_text(table.cell(row, col), value)
    scores = "  ".join([
        f"语文 {_profile_value(profile, 'entrance_chinese', '—')}",
        f"数学 {_profile_value(profile, 'entrance_math', '—')}",
        f"英语 {_profile_value(profile, 'entrance_english', '—')}",
        f"物理 {_profile_value(profile, 'entrance_physics', '—')}",
        f"化学 {_profile_value(profile, 'entrance_chemistry', '—')}",
        f"生物 {_profile_value(profile, 'entrance_biology', '—')}",
        f"政治 {_profile_value(profile, 'entrance_politics', '—')}",
        f"历史 {_profile_value(profile, 'entrance_history', '—')}",
        f"地理 {_profile_value(profile, 'entrance_geography', '—')}",
        f"总分 {_profile_value(profile, 'entrance_total_score', '—')}",
    ])
    _template_cell_text(table.cell(6, 1), scores)
    if _pv(profile, "health_visible") is False:
        health = "健康信息已设为仅校长可见，本次导出不展示具体内容。"
        for row in (4, 5):
            _template_cell_text(table.cell(row, 1), health)
    else:
        _template_cell_text(table.cell(4, 1), _profile_value(profile, "other_health_notes"))
        _template_cell_text(table.cell(4, 3), _profile_value(profile, "underlying_conditions"))
        _template_cell_text(table.cell(5, 1), _profile_value(profile, "allergy_history"))


def _fill_template_subject(plan_table, plan: SubjectPlan, teacher_name: str) -> None:
    if len(plan_table.rows) < 6:
        raise ValueError("导出模板的学科方案区域不完整")
    subject = plan.subject or "—"
    fields = {
        (0, 1): subject,
        (0, 3): teacher_name or "—",
        (1, 1): plan.problem_location or "—",
        (2, 1): plan.cause_analysis or "—",
        (3, 1): plan.struggle_goal or "—",
        (4, 1): plan.gaokao_requirement or "—",
        (5, 1): plan.reinforcement or "—",
    }
    for (row, col), value in fields.items():
        _template_cell_text(plan_table.cell(row, col), value)


def _fill_template_subject_titles(doc: Document, plans: list[SubjectPlan]) -> None:
    """将模板固定标题“科目一生一案”替换成各学科名称，避免导出后仍显示占位词。"""
    title_paragraphs = [
        paragraph
        for paragraph in doc.paragraphs
        if "科目" in (paragraph.text or "") and "一生一案" in (paragraph.text or "")
    ]
    for paragraph, plan in zip(title_paragraphs, plans):
        _template_paragraph_text(paragraph, f"{plan.subject or '—'}一生一案")


def _build_template_export_bytes(
    case: StudentCase,
    student_name: str,
    class_name: str,
    education_stage: str | None,
    subject_plans: list[SubjectPlan],
    tasks: list[CaseTask],
    monthly_comments: list[MonthlyComment] | None,
    *,
    profile: Any | None,
    goals: list | None,
    teacher_names: dict[int, str] | None,
) -> bytes:
    """基于用户确认的 DOCX 底稿填充实际一生一案数据。"""
    doc = Document(CASE_EXPORT_TEMPLATE)
    _prepend_cover_image(doc)
    plan_map = {plan.subject: plan for plan in (subject_plans or [])}
    ordered_subjects = [subject for subject in SUBJECT_ORDER if subject in plan_map]
    ordered_subjects.extend(subject for subject in plan_map if subject not in ordered_subjects)
    ordered_plans = [plan_map[subject] for subject in ordered_subjects]
    doc = _clone_subject_template_pages(doc, len(ordered_plans))
    if len(doc.tables) < 7:
        raise ValueError("导出模板表格数量不足")

    _add_header_footer(doc, student_name, cover=COVER_IMAGE.exists())
    _fill_template_profile(doc.tables[0], profile, student_name, class_name)
    overview = doc.tables[1]
    _template_cell_text(overview.cell(0, 1), (case.overall_problem or "—") + (f"\n当前学习状态：{case.current_summary}" if case.current_summary else ""))
    _template_cell_text(overview.cell(1, 1), case.admission_target or "—")

    # 底稿后段原为督查、整改和流转记录，截去该区域后写入可见月评。
    review_heading = _paragraph_element(doc, "督查、整改与阶段复盘" if ordered_plans else "学科方案（每科一表）")
    if review_heading is None:
        raise ValueError("导出模板缺少督查章节边界")
    body = doc._element.body
    for node in list(body)[body.index(review_heading):]:
        if node.tag != qn("w:sectPr"):
            body.remove(node)
    for paragraph in doc.paragraphs:
        if "如有多学科方案" in paragraph.text:
            body.remove(paragraph._p)
    if goals:
        _template_cell_text(overview.cell(1, 1), "\n".join(filter(None, [
            case.admission_target,
            *(f"{g.title}　{_profile_value(g, 'baseline_value')} → {_profile_value(g, 'target_value')}" for g in goals),
        ])))
    _fill_template_subject_titles(doc, ordered_plans)
    tables = doc.tables
    for index, plan in enumerate(ordered_plans):
        plan_table, task_table = tables[2 + index * 2: 4 + index * 2]
        teacher_name = _teacher_name(plan, teacher_names)
        _template_cell_text(plan_table.cell(4, 0), _requirement_label(plan.subject, education_stage, profile))
        _fill_template_subject(plan_table, plan, teacher_name)
        # 替换自带打卡、完成率和确认日期的历史表，保留本阶段任务。
        plan_tasks = sorted([task for task in tasks if task.subject == plan.subject], key=lambda task: task.due_on)
        previous = task_table._tbl.getprevious()
        if previous is not None and previous.tag == qn("w:p") and "本学科任务" in "".join(previous.itertext()):
            body.remove(previous)
        start = len(body) - 1
        if plan_tasks:
            _add_tasks(doc, plan.subject, plan_tasks)
        else:
            _details(doc, [("任务清单", "尚未安排任务。")])
        for node in list(body)[start:-1]:
            task_table._tbl.addprevious(node)
        body.remove(task_table._tbl)
    _add_monthly_section(doc, monthly_comments, number="04" if ordered_plans else "03")

    bio = BytesIO()
    doc.save(bio)
    return bio.getvalue()


def build_case_export_bytes(
    case: StudentCase,
    student_name: str,
    class_name: str,
    cycle_name: str,
    subject_plans: list[SubjectPlan],
    tasks: list[CaseTask],
    checkins: list[TaskCheckin] | None = None,
    reviews: list[CaseReview] | None = None,
    cycle: CaseCycle | None = None,
    *,
    profile: Any | None = None,
    goals: list | None = None,
    guardians: list | None = None,
    teacher_names: dict[int, str] | None = None,
    education_stage: str | None = None,
    monthly_comments: list[MonthlyComment] | None = None,
) -> bytes:
    """生成正式版式 DOCX（A4、分节、可打印）。

    保留旧调用的打卡与督查参数以兼容已有客户端，导出不再包含历史记录。
    """
    student_name = _profile_value(profile, "student_name", student_name or "—")
    tasks = [task for task in (tasks or []) if getattr(task, "version", case.version) == case.version]
    if CASE_EXPORT_TEMPLATE.exists():
        return _build_template_export_bytes(
            case=case,
            student_name=student_name,
            class_name=class_name,
            education_stage=education_stage,
            subject_plans=subject_plans,
            tasks=tasks,
            monthly_comments=monthly_comments,
            profile=profile,
            goals=goals,
            teacher_names=teacher_names,
        )

    doc = Document()
    _ensure_a4_margins(doc)
    style = doc.styles["Normal"]
    style.font.name = "微软雅黑"
    style._element.get_or_add_rPr().find(qn("w:rFonts")).set(qn("w:eastAsia"), "微软雅黑")
    style.font.size = Pt(10.5)
    style.paragraph_format.line_spacing = 1.15
    style.paragraph_format.space_after = Pt(3)
    style.paragraph_format.widow_control = True
    _add_header_footer(doc, student_name, compact_title=True)
    _add_title(doc, case, student_name, class_name, cycle_name)
    _add_profile_section(doc, profile, student_name, class_name, case)
    _add_overview_section(doc, case, goals)
    _add_monthly_section(doc, monthly_comments)

    plan_map = {p.subject: p for p in (subject_plans or [])}
    ordered = [s for s in SUBJECT_ORDER if s in plan_map] + [s for s in plan_map if s not in SUBJECT_ORDER]
    _heading(doc, "04　学科方案" if monthly_comments is not None else "03　学科方案", f"共 {len(ordered)} 科" if ordered else "")
    if not ordered:
        _run(doc.add_paragraph(), "尚未建立学科方案。", color=MUTED)
    for subject in ordered:
        plan = plan_map[subject]
        subject_tasks = sorted((t for t in (tasks or []) if t.subject == subject), key=lambda t: t.due_on)
        _add_subject_section(doc, plan, subject_tasks, _teacher_name(plan, teacher_names),
                             _requirement_label(subject, education_stage, profile))

    # Word 会在表格末尾补段落，显式压缩末段，防止刚好满页时多出空白尾页。
    end = doc.add_paragraph()
    end.paragraph_format.line_spacing = Pt(1)
    end.paragraph_format.space_after = Pt(0)
    bio = BytesIO()
    doc.save(bio)
    return bio.getvalue()


def _convert_docx_to_pdf(docx_bytes: bytes) -> bytes:
    """使用本机办公转换器把已排版 DOCX 转成 PDF；无转换器时明确失败。"""
    with tempfile.TemporaryDirectory(prefix="case-export-") as temp_dir:
        temp = Path(temp_dir)
        source = temp / "case.docx"
        source.write_bytes(docx_bytes)
        output = temp / "case.pdf"
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if soffice:
            lo_profile = temp / "lo-profile"
            result = subprocess.run(
                [soffice, "--headless", f"-env:UserInstallation=file:///{lo_profile.as_posix()}", "--convert-to", "pdf", "--outdir", str(temp), str(source)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if result.returncode == 0 and output.exists():
                return output.read_bytes()
        # Windows 部署常见为已安装 Microsoft Word 但未安装 LibreOffice。
        if shutil.which("powershell.exe"):
            script = (
                "$inputPath=$args[0]; $outputPath=$args[1]; "
                "$word=New-Object -ComObject Word.Application; $word.Visible=$false; "
                "try { $doc=$word.Documents.Open($inputPath, $false, $true); "
                "$doc.SaveAs2($outputPath, 17); $doc.Close($false) } "
                "finally { $word.Quit() }"
            )
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script, str(source), str(output)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if result.returncode == 0 and output.exists():
                return output.read_bytes()
        raise RuntimeError("PDF 导出需要 LibreOffice 或 Microsoft Word 转换器，请在服务环境安装其一")


def build_case_export_pdf_bytes(*args, **kwargs) -> bytes:
    """生成学校格式 PDF；底层仍复用已验收的 DOCX 模板填充逻辑。"""
    return _convert_docx_to_pdf(build_case_export_bytes(*args, **kwargs))


def _register_pdf_font() -> str:
    """选择部署环境已有的中文字体；找不到时退回 Helvetica，避免接口启动失败。"""
    candidates = [
        Path(r"C:\Windows\Fonts\msyh.ttc"),
        Path(r"C:\Windows\Fonts\msyh.ttf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf"),
    ]
    for font_path in candidates:
        if font_path.exists():
            name = "CaseExportCJK"
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(font_path), subfontIndex=0))
            return name
    return "Helvetica"


def _pdf_text(value: Any, fallback: str = "—") -> str:
    text = "" if value is None else str(value).strip()
    return escape(text or fallback).replace("\n", "<br/>")


def _pdf_value(obj: Any, name: str, fallback: str = "—") -> str:
    return _pdf_text(getattr(obj, name, None), fallback)


def _pdf_paragraph(value: Any, style: ParagraphStyle, fallback: str = "—") -> Paragraph:
    return Paragraph(_pdf_text(value, fallback), style)


def _pdf_table(rows: list[list[Any]], widths: list[float], styles: dict[str, ParagraphStyle], *, header: bool = True) -> Table:
    converted: list[list[Any]] = []
    for row_index, row in enumerate(rows):
        converted.append([
            cell if isinstance(cell, (Paragraph, Image)) else _pdf_paragraph(cell, styles["table_header" if header and row_index == 0 else "table"])
            for cell in row
        ])
    table = Table(converted, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        commands.extend([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A5F")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ])
    table.setStyle(TableStyle(commands))
    return table


def _native_pdf_page(canvas, doc, font_name: str) -> None:
    canvas.saveState()
    canvas.setFont(font_name, 8)
    canvas.setFillColor(colors.HexColor("#64748B"))
    canvas.drawString(2 * cm, 1.15 * cm, f"{SCHOOL_NAME}　 一生一案")
    canvas.drawRightString(A4[0] - 2 * cm, 1.15 * cm, f"第 {doc.page} 页")
    canvas.restoreState()


def _build_native_pdf_bytes(
    case: StudentCase,
    student_name: str,
    class_name: str,
    cycle_name: str,
    subject_plans: list[SubjectPlan],
    tasks: list[CaseTask],
    checkins: list[TaskCheckin],
    reviews: list[CaseReview],
    cycle: CaseCycle | None = None,
    *,
    profile: Any | None = None,
    goals: list | None = None,
    guardians: list | None = None,
    teacher_names: dict[int, str] | None = None,
) -> bytes:
    """按现有 DOCX 导出内容生成原生 PDF；所有内容在内存中完成。"""
    font_name = _register_pdf_font()
    styles = getSampleStyleSheet()
    styles_map = {
        "title": ParagraphStyle("case-title", parent=styles["Title"], fontName=font_name, fontSize=22, leading=30, textColor=colors.HexColor("#1B2F4A"), alignment=TA_CENTER, spaceAfter=18),
        "subtitle": ParagraphStyle("case-subtitle", parent=styles["Normal"], fontName=font_name, fontSize=11, leading=18, textColor=colors.HexColor("#64748B"), alignment=TA_CENTER),
        "section": ParagraphStyle("case-section", parent=styles["Heading1"], fontName=font_name, fontSize=15, leading=22, textColor=colors.HexColor("#1B2F4A"), spaceBefore=8, spaceAfter=8),
        "subject": ParagraphStyle("case-subject", parent=styles["Heading2"], fontName=font_name, fontSize=13, leading=19, textColor=colors.HexColor("#2F6FED"), spaceBefore=7, spaceAfter=6),
        "body": ParagraphStyle("case-body", parent=styles["BodyText"], fontName=font_name, fontSize=9, leading=14, textColor=colors.HexColor("#334155"), spaceAfter=4),
        "table": ParagraphStyle("case-table", parent=styles["BodyText"], fontName=font_name, fontSize=8.5, leading=12, textColor=colors.HexColor("#334155")),
        "table_header": ParagraphStyle("case-table-header", parent=styles["BodyText"], fontName=font_name, fontSize=8.5, leading=12, textColor=colors.white),
        "small": ParagraphStyle("case-small", parent=styles["BodyText"], fontName=font_name, fontSize=7.5, leading=11, textColor=colors.HexColor("#64748B")),
    }
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=2 * cm, leftMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=f"{student_name} 一生一案")
    story: list[Any] = [Spacer(1, 2.2 * cm)]
    if COVER_IMAGE.exists():
        story.extend([Image(str(COVER_IMAGE), width=15.8 * cm, height=8.8 * cm), Spacer(1, 1.2 * cm)])
    story.extend([
        Paragraph("个性化学习发展指导方案", styles_map["title"]),
        Paragraph(_pdf_text(student_name), styles_map["subtitle"]),
        Paragraph(f"{_pdf_text(class_name)} · {_pdf_text(cycle_name)} · V{getattr(case, 'version', 1)} · {_pdf_text(_status_label(getattr(case, 'status', '')))}", styles_map["subtitle"]),
        PageBreak(),
        Paragraph("01  学生基本信息", styles_map["section"]),
    ])
    profile_rows = [["项目", "内容", "项目", "内容"]]
    profile = profile or object()
    profile_rows.extend([
        ["姓名", _pdf_value(profile, "student_name", student_name), "性别", _pdf_value(profile, "gender")],
        ["年级", _pdf_value(profile, "grade"), "来源学校", _pdf_value(profile, "source_school")],
        ["家长", _pdf_value(profile, "parent_name"), "联系电话", _pdf_value(profile, "parent_phone")],
        ["主要需求", _pdf_value(profile, "primary_needs"), "家长评价", _pdf_value(profile, "parent_evaluation")],
    ])
    story.append(_pdf_table(profile_rows, [2.2 * cm, 6.3 * cm, 2.2 * cm, 6.3 * cm], styles_map))
    score_fields = [("语文", "entrance_chinese"), ("数学", "entrance_math"), ("英语", "entrance_english"), ("物理", "entrance_physics"), ("化学", "entrance_chemistry"), ("生物", "entrance_biology"), ("政治", "entrance_politics"), ("历史", "entrance_history"), ("地理", "entrance_geography")]
    story.extend([Spacer(1, 8), Paragraph("入学成绩", styles_map["subject"]), _pdf_table([["科目", "分数"]] + [[subject, _pdf_value(profile, field)] for subject, field in score_fields], [4 * cm, 4 * cm], styles_map)])
    story.extend([Spacer(1, 8), Paragraph("02  总案概览", styles_map["section"]), _pdf_table([
        ["总体问题", _pdf_value(case, "overall_problem")],
        ["升学目标", _pdf_value(case, "admission_target")],
        ["当前状态", _pdf_value(case, "current_summary")],
    ], [3.2 * cm, 14 * cm], styles_map, header=False)])
    if goals:
        story.extend([Spacer(1, 8), Paragraph("阶段目标", styles_map["subject"]), _pdf_table([["目标", "基线", "目标值"]] + [[getattr(g, "title", ""), getattr(g, "baseline_value", "") or "—", getattr(g, "target_value", "") or "—"] for g in goals], [7 * cm, 5 * cm, 5.2 * cm], styles_map)])
    story.extend([PageBreak(), Paragraph("03  学科方案", styles_map["section"])])
    plan_map = {p.subject: p for p in (subject_plans or [])}
    ordered = [s for s in SUBJECT_ORDER if s in plan_map] + [s for s in plan_map if s not in SUBJECT_ORDER]
    for index, subject in enumerate(ordered):
        plan = plan_map[subject]
        if index:
            story.append(PageBreak())
        teacher = (teacher_names or {}).get(getattr(plan, "teacher_id", None), "")
        story.extend([Paragraph(f"{subject}一生一案", styles_map["subject"]), _pdf_table([
            ["负责教师", teacher or "—"], ["问题定位", getattr(plan, "problem_location", "")], ["原因分析", getattr(plan, "cause_analysis", "")],
            ["攻坚目标", getattr(plan, "struggle_goal", "")], ["高考要求", getattr(plan, "gaokao_requirement", "")], ["强化安排", getattr(plan, "reinforcement", "")],
        ], [3.2 * cm, 14 * cm], styles_map, header=False)])
        subject_tasks = sorted([t for t in (tasks or []) if getattr(t, "subject", None) == subject], key=lambda t: getattr(t, "due_on", None) or "")
        if subject_tasks:
            task_rows = [["任务", "截止日期", "完成率", "打卡记录"]]
            checkin_map = {getattr(c, "task_id", None): c for c in (checkins or [])}
            for task in subject_tasks:
                checkin = checkin_map.get(getattr(task, "id", None))
                task_rows.append([getattr(task, "title", ""), _format_date(getattr(task, "due_on", None)), f"{getattr(checkin, 'completion_rate', '—')}%" if checkin else "—", getattr(checkin, "self_check", "") if checkin else "未打卡"])
            story.extend([Spacer(1, 6), Paragraph("任务与执行", styles_map["body"]), _pdf_table(task_rows, [5.2 * cm, 3.2 * cm, 2.6 * cm, 6.2 * cm], styles_map)])
    if not ordered:
        story.append(Paragraph("尚未建立学科方案。", styles_map["body"]))
    story.extend([PageBreak(), Paragraph("04  版本与说明", styles_map["section"]), Paragraph("家长仅可见已确认版本；健康与体检信息按当前权限控制，不在无权导出内容中展示。", styles_map["body"]), Paragraph(f"版本信息：V{getattr(case, 'version', 1)} · {_pdf_text(_status_label(getattr(case, 'status', '')))} · 创建 {_pdf_text(_format_date(getattr(case, 'created_at', None)))} · 更新 {_pdf_text(_format_date(getattr(case, 'updated_at', None)))}", styles_map["small"])])
    doc.build(story, onFirstPage=lambda c, d: _native_pdf_page(c, d, font_name), onLaterPages=lambda c, d: _native_pdf_page(c, d, font_name))
    return buffer.getvalue()
