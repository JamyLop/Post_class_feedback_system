// 菜单仅表达已实现的入口；最终的数据与写操作权限仍由后端校验。
export const ROLE_LABELS = { dorm_manager: '宿管老师', parent: '家长', student: '家长', teacher: '班主任', deyu_director: '德育主任', admin: '校长', consultant: '咨询老师', subject_teacher: '任课老师' }
export const ENTRIES = [
  { roles: ['teacher', 'deyu_director', 'admin'], title: '待办与进展', desc: '查看档案状态与待处理事项', route: '/subTeacher/todo/index', group: '档案工作' },
  { roles: ['teacher', 'deyu_director', 'admin', 'subject_teacher'], title: '学生档案', desc: '查阅学科方案、任务与过程记录', route: '/subTeacher/caseList/index', group: '档案工作' },
  { roles: ['deyu_director'], title: '方案审查', desc: '审查通过或退回班主任整改', route: '/subTeacher/deyuReview/index', group: '档案工作' },
  { roles: ['parent', 'student'], title: '孩子档案', desc: '查看已发布方案与成长记录', route: '/subParent/children/index', group: '成长档案' },
  { roles: ['admin', 'teacher', 'deyu_director', 'dorm_manager'], title: '宿舍管理', desc: '住宿名单、查寝记录与待处理事项', route: '/subDorm/index', group: '学生管理' },
  { roles: ['student', 'parent'], title: '住宿服务', desc: '查看已分配的宿舍和床位', route: '/subDorm/index', group: '成长档案' },
  { roles: ['consultant'], title: '关联学生', desc: '查阅所负责学生的学业档案', route: '/subConsultant/caseList/index', group: '成长档案' },
  { roles: ['consultant'], title: '新建学生', desc: '免班级快捷建学生，自动关联自己', route: '/subConsultant/quickStudent/index', group: '成长档案' },
  { roles: ['consultant'], title: '新建档案', desc: '为关联学生建档，未分班也可建', route: '/subConsultant/createCase/index', group: '成长档案' },
  { roles: ['teacher', 'admin', 'subject_teacher', 'deyu_director'], title: '月考成绩', desc: '查看成绩、班级汇总与教师评价', route: '/subTeacher/weeklyScores/index', group: '教学管理' },
  { roles: ['teacher', 'admin', 'subject_teacher', 'deyu_director'], title: '课程表', desc: '校长听课评价，主管按学段排课，教师查看个人课表', route: '/subTeacher/timetable/index', group: '教学管理' },
  { roles: ['consultant'], title: '学生月考', desc: '查看所负责学生的月考成绩', route: '/subTeacher/weeklyScores/index', group: '成长档案' },
  { roles: ['teacher', 'admin'], title: '月度评定', desc: '手动填写、审阅与发布评定', route: '/subTeacher/monthlyReports/index', group: '教学管理' },
  { roles: ['subject_teacher'], title: '月度评定', desc: '查看所带班级评定，填写学科评价', route: '/subTeacher/monthlyReports/index', group: '教学管理' },
  { roles: ['deyu_director'], title: '月度评定', desc: '查看班主任的德育评定填写进度和原文', route: '/subTeacher/monthlyReports/supervision', group: '教学管理' },
  { roles: ['teacher', 'admin', 'deyu_director'], title: '积分周月报', desc: '一键生成并查看班级积分周报、月报', route: '/subTeacher/pointsReports/index', group: '教学管理' },
  { roles: ['teacher', 'admin', 'deyu_director'], title: '班级管理', desc: '新建班级、分配班主任、管理学生信息', route: '/subTeacher/classManager/index', group: '教学管理' },
  { roles: ['admin'], title: '系统管理', desc: '查看统计、管理用户与邀请码', route: '/subTeacher/adminStats/index', group: '系统管理' },
  { roles: ['admin'], title: '咨询关联', desc: '为咨询老师分配负责学生', route: '/subTeacher/consultantLinks/index', group: '系统管理' },
  { roles: ['admin'], title: '任课关联', desc: '为任课老师分配所带班级与学科', route: '/subTeacher/subjectLinks/index', group: '系统管理' },
  { roles: ['admin', 'deyu_director'], title: '节次时间', desc: '配置每个节次的上课时间', route: '/subTeacher/periodTimes/index', group: '教学管理' },
]
export function entriesForRole(role) { return ENTRIES.filter(entry => entry.roles.includes(role)) }
export function groupsForRole(role) {
  return [...new Set(entriesForRole(role).map(entry => entry.group))].map(title => ({ title, entries: entriesForRole(role).filter(entry => entry.group === title) }))
}
