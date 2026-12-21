from base64 import b64decode
from datetime import date, datetime, timezone
from io import BytesIO
from types import SimpleNamespace

from docx import Document

from app.services import case_export
from app.services.case_export import build_case_export_bytes
from app.services.case_monthly_export import MonthlyComment


def _configure_template(tmp_path, monkeypatch):
    """仓库不随附学校底稿，用同结构的空白 DOCX 覆盖模板分支。"""
    template = tmp_path / "template.docx"
    cover = tmp_path / "cover.png"
    doc = Document()
    doc.add_paragraph("01学生基本信息")
    doc.add_table(rows=9, cols=4)
    doc.add_table(rows=2, cols=2)
    doc.add_paragraph("学科方案（每科一表）")
    doc.add_paragraph("科目 一生一案")
    doc.add_table(rows=6, cols=4)
    doc.add_paragraph("3.1 本学科任务")
    doc.add_table(rows=2, cols=5)
    doc.add_paragraph("如有多学科方案")
    doc.add_paragraph("督查、整改与阶段复盘")
    doc.add_table(rows=2, cols=8)
    doc.add_table(rows=3, cols=4)
    doc.add_table(rows=2, cols=5)
    doc.save(template)
    cover.write_bytes(b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="))
    monkeypatch.setattr(case_export, "CASE_EXPORT_TEMPLATE", template)
    monkeypatch.setattr(case_export, "COVER_IMAGE", cover)


def test_export_uses_configured_template_and_repeats_subject_pages(tmp_path, monkeypatch):
    """正式导出应以用户确认的底稿为基础，且每科都有独立的模板页。"""
    if not (case_export.CASE_EXPORT_TEMPLATE.exists() and case_export.COVER_IMAGE.exists()):
        _configure_template(tmp_path, monkeypatch)
    now = datetime(2026, 9, 1, tzinfo=timezone.utc)
    case = SimpleNamespace(
        overall_problem="函数与阅读理解存在短板",
        admission_target="一本院校",
        current_summary="执行第一阶段计划",
        version=2,
        status="executing",
        updated_at=now,
        created_at=now,
    )
    profile = SimpleNamespace(
        student_name="测试学生", gender="女", ethnicity="汉族", grade="高三",
        source_school="测试中学", parent_name="测试家长", parent_phone="13800138000",
        parent_evaluation="学习态度认真", primary_needs="提升时间管理", health_visible=True,
        other_health_notes="无", underlying_conditions="无", allergy_history="无",
        entrance_chinese=105, entrance_math=98, entrance_english=110, entrance_physics=82,
        entrance_chemistry=76, entrance_biology=80, entrance_politics=85,
        entrance_history=None, entrance_geography=None, entrance_total_score=636,
    )
    plans = [
        SimpleNamespace(subject="数学", teacher_id=2, problem_location="函数综合题失分", cause_analysis="审题不完整", struggle_goal="函数得分提升", gaokao_requirement="掌握导数应用", reinforcement="每日一题"),
        SimpleNamespace(subject="英语", teacher_id=3, problem_location="阅读速度偏慢", cause_analysis="词汇量不足", struggle_goal="阅读正确率提升", gaokao_requirement="阅读理解", reinforcement="每日精读"),
    ]
    tasks = [
        SimpleNamespace(id=1, subject="数学", title="函数专题训练", due_on=date(2026, 9, 10)),
        SimpleNamespace(id=2, subject="英语", title="阅读精练", due_on=date(2026, 9, 12)),
    ]
    checkins = [SimpleNamespace(task_id=1, checked_in_at=now, completion_rate=80, self_check="已完成基础题")]
    doc = Document(BytesIO(build_case_export_bytes(
        case, "测试学生", "高三1班", "第一阶段", plans, tasks, checkins, [],
        profile=profile, goals=[], teacher_names={2: "张老师", 3: "李老师"},
        monthly_comments=[MonthlyComment("2026-09", "数学", "张老师", "九月数学评语", True)],
    )))
    text = "\n".join(p.text for p in doc.paragraphs)
    table_text = "\n".join(cell.text for table in doc.tables for row in table.rows for cell in row.cells)
    assert "01学生基本信息" in text
    assert "数学一生一案" in text
    assert "英语一生一案" in text
    assert "科目一生一案" not in text
    assert "测试学生" in table_text
    assert "数学" in table_text
    assert "英语" in table_text
    assert "函数专题训练" in table_text
    assert "阅读精练" in table_text
    assert "月度评定" in text and "九月数学评语" in table_text
    assert "督查" not in text and "已完成基础题" not in table_text
    assert len(doc.sections) >= 2
    assert doc.sections[0].left_margin == 0
    assert doc.inline_shapes[0].width >= 21 * 360000
    assert doc.inline_shapes[0].height >= 29.7 * 360000
    assert "易飞特菁英全日制学校" in doc.sections[1].header.paragraphs[0].text
    assert "NUMPAGES" in doc.sections[1].footer._element.xml


def test_export_preserves_long_monthly_text_but_not_old_tasks_or_checkins(tmp_path, monkeypatch):
    monkeypatch.setattr(case_export, "CASE_EXPORT_TEMPLATE", tmp_path / "missing.docx")
    case = SimpleNamespace(version=3, status="executing", created_at=None, updated_at=None,
                           overall_problem="", current_summary="", admission_target="")
    plan = SimpleNamespace(subject="数学", teacher_name="示例老师", problem_location="", cause_analysis="",
                           struggle_goal="", gaokao_requirement="", reinforcement="")
    tasks = [SimpleNamespace(id=v, version=v, title=f"阶段{v}任务", subject="数学", due_on=date(2026, 10, 3))
             for v in (2, 3)]
    long_text = "本月学习情况与建议。" * 150 + "最后一条建议。"
    comments = [MonthlyComment("2026-10", "数学", "示例老师", long_text, True)]
    doc = Document(BytesIO(build_case_export_bytes(
        case, "学生", "班级", "周期", [plan], tasks,
        checkins=[SimpleNamespace(task_id=3, self_check="打卡样本")], monthly_comments=comments,
    )))
    cells = [c.text for table in doc.tables for row in table.rows for c in row.cells]
    assert "阶段2任务" not in cells and "阶段3任务" in cells and "打卡样本" not in cells
    assert long_text in cells
    assert doc.tables[-1].rows[0]._tr.xpath("./w:trPr/w:tblHeader")


def test_builtin_export_uses_case_data_and_live_page_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(case_export, "CASE_EXPORT_TEMPLATE", tmp_path / "missing.docx")
    now = datetime(2026, 9, 1, 18, tzinfo=timezone.utc)
    case = SimpleNamespace(version=4, status="adjusted", created_at=None, updated_at=now,
                           overall_problem="阅读理解", admission_target="提升阅读速度", current_summary="")
    profile = dict(student_name="档案姓名", gender="女", ethnicity="汉族", grade="九年级",
                   source_school="原学校", entrance_math=0, health_visible=False, allergy_history="隐藏健康内容")
    plans = [SimpleNamespace(subject=subject, teacher_name=name, teacher_id=1, problem_location="问题",
                             cause_analysis="", struggle_goal="", gaokao_requirement="", reinforcement="练习")
             for subject, name in [("语文", "语文老师"), ("数学", "数学老师"), ("德育", "班主任")]]
    review = SimpleNamespace(reviewed_at=now, subject="", review_level="school", problem="综合问题",
                             corrective_action="", correction_due_on=None, recheck_result="")
    doc = Document(BytesIO(build_case_export_bytes(
        case, "账号姓名", "九年级一班", "本学年", plans, [], [], [review],
        profile=profile, teacher_names={1: "占位老师"},
    )))
    text = "\n".join(p.text for p in doc.paragraphs)
    cells = "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert [c.text for c in doc.tables[0].rows[0].cells] == ["姓名", "档案姓名", "性别", "女"]
    assert [c.text for c in doc.tables[0].rows[1].cells] == ["民族", "汉族", "年级", "九年级"]
    assert [c.text for c in doc.tables[0].rows[3].cells] == ["建档日期", "—", "更新日期", "2026/09/02"]
    assert "0" == doc.tables[1].cell(1, 0).text
    assert "易飞特菁英全日制学校" in text and "账号姓名" not in text
    assert "数学老师" in text and "语文老师" in text and "占位老师" not in text
    assert "中考目标" in cells and "高考要求" not in cells and "规范要求" in cells
    assert "隐藏健康内容" not in cells and "综合问题" not in cells
    assert "任务清单" not in text and cells.count("尚未安排任务。") == 3
    assert all(p.paragraph_format.keep_with_next for p in doc.paragraphs if p.style.name.startswith("Heading"))
    section = doc.sections[0]
    assert section.different_first_page_header_footer
    assert "易飞特菁英全日制学校" in section.header.paragraphs[0].text
    for footer in [section.first_page_footer, section.footer]:
        assert [e.text.strip() for e in footer._element.xpath(".//w:instrText")] == ["PAGE", "NUMPAGES"]
        assert len(footer._element.xpath(".//w:fldChar")) == 6

def test_export_matches_detail_and_preserves_family_masking(client, auth, db, seed_users, tmp_path, monkeypatch):
    from app.models.class_ import Class, ClassTeacher
    from app.models.monthly_report import MonthlyReport, MonthlyReportEvaluation
    from app.models.student_case import CaseCycle, CaseReview, CaseStudentProfile, StudentCase, SubjectPlan

    monkeypatch.setattr(case_export, "CASE_EXPORT_TEMPLATE", tmp_path / "missing.docx")
    cls = Class(name="验证班", grade="九年级", education_stage="初中", teacher_id=seed_users["teacher1"])
    cycle = CaseCycle(name="验证周期", school_year="2026", starts_on=date(2026, 9, 1), ends_on=date(2027, 7, 1))
    db.add_all([cls, cycle])
    db.flush()
    case = StudentCase(student_id=seed_users["student1"], owner_teacher_id=cls.teacher_id, class_id=cls.id,
                       cycle_id=cycle.id, status="executing")
    db.add(case)
    db.flush()
    db.add_all([
        CaseStudentProfile(student_case_id=case.id, student_name="展示姓名", parent_phone="家长电话样本",
                           allergy_history="健康样本", grade="九年级"),
        ClassTeacher(class_id=cls.id, teacher_id=seed_users["teacher2"], role="subject_teacher", subject="数学"),
        SubjectPlan(student_case_id=case.id, subject="数学", teacher_id=cls.teacher_id, teacher_name=""),
        SubjectPlan(student_case_id=case.id, subject="语文", teacher_id=cls.teacher_id, teacher_name="另填姓名"),
        CaseReview(student_case_id=case.id, review_level="school", reviewer_id=seed_users["admin"], problem="督查样本"),
    ])
    def report(month, text, status="published", **kwargs):
        start = date.fromisoformat(f"{month}-01")
        return MonthlyReport(student_id=case.student_id, class_id=cls.id, period_start=start, period_end=start.replace(day=28),
                             month_label=month, status=status, final_content=text, **kwargs)

    content = "【总结】\n本月表现\n\n【问题】\n仍有困难\n\n【计划】\n下月安排"
    published = report("2026-10", content, input_snapshot={"transfer_published_evaluations": [
        dict(teacher_role="subject_teacher", subject="历史", teacher_name="原班教师", teacher_id=100, content="转班发布评语")
    ]})
    published.evaluations = [
        MonthlyReportEvaluation(teacher_id=cls.teacher_id, teacher_name="班主任姓名", teacher_role="head_teacher",
                                content=content, subject=""),
        MonthlyReportEvaluation(teacher_id=seed_users["teacher2"], teacher_name="数学教师", teacher_role="subject_teacher",
                                content="数学自由评语", subject="数学"),
    ]
    db.add_all([published, report("2026-11", "校内评语", "generated", student_case_id=case.id),
                report("2025-10", "往年评语"), report("2026-09", "", ai_content="不可使用的草案")])
    db.commit()
    url = f"/api/student-cases/{case.id}/export"

    def export(viewer):
        response = client.get(url, headers=auth(viewer))
        assert response.status_code == 200, response.text[:100]
        doc = Document(BytesIO(response.content))
        return "\n".join([p.text for p in doc.paragraphs] +
                         [c.text for t in doc.tables for row in t.rows for c in row.cells])

    teacher = export("teacher1")
    assert "展示姓名" in teacher and "张三" not in teacher
    assert "验证班" in teacher and "验证周期" in teacher and "中考目标" in teacher
    assert "李老师" in teacher and "另填姓名" in teacher and "王老师" not in teacher
    assert teacher.index("2026年11月") < teacher.index("2026年10月")
    assert "总结\n本月表现\n问题\n仍有困难\n计划\n下月安排" in teacher
    assert teacher.count("本月表现") == 1
    assert all(item not in teacher for item in ("往年评语", "督查样本", "不可使用的草案", "执行记录", "复盘"))
    private = ("校内评语", "家长电话样本", "健康样本", "待发布")
    assert all(item in teacher for item in private)
    family = export("student1")
    assert "展示姓名" in family and all(item not in family for item in private)
    assert "数学自由评语" in family and "转班发布评语" in family and "本月表现" in family
    subject = export("teacher2")
    assert "数学自由评语" in subject and "本月表现" not in subject and "校内评语" not in subject
    assert client.get(url, headers=auth("student2")).status_code == 403
