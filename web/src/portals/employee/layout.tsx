import { RequireRole, STAFF } from "../../shared/auth";
import { StaffShell, type NavGroup } from "../../shared/shell/staff-shell";

/** 按员工工作流程分组；成绩管理不进菜单；AI 助手改为右下角气泡（用户要求）。 */
const GROUPS: NavGroup[] = [
  {
    label: "工作台",
    items: [
      { to: "/employee", label: "今日", end: true },
      { to: "/employee/assistant", label: "AI 助手" },
    ],
  },
  {
    label: "客户经营",
    items: [
      { to: "/employee/leads", label: "线索管理", end: true },
      { to: "/employee/follow-ups", label: "沟通跟进" },
      { to: "/employee/contracts", label: "签约管理" },
    ],
  },
  {
    label: "报告",
    items: [
      { to: "/employee/daily-reports/summary", label: "汇总", roles: ["manager", "admin"], sub: true },
      { to: "/employee/smart-reports", label: "智能报告", roles: ["manager", "admin"] },
    ],
  },
  {
    label: "学生服务",
    items: [
      { to: "/employee/students", label: "我的学生" },
      { to: "/employee/deadlines", label: "学业总览" },
      { to: "/employee/materials", label: "材料总览" },
      { to: "/employee/leave-requests", label: "请假审批" },
      { to: "/employee/psych-alerts", label: "心理预警" },
    ],
  },
  {
    label: "模板与配置",
    items: [
      { to: "/employee/deadline-templates", label: "节点模板" },
      { to: "/employee/material-templates", label: "材料模板" },
    ],
  },
  {
    label: "协同与消息",
    items: [
      { to: "/employee/daily-reports", label: "日报", end: true },
      { to: "/employee/tickets", label: "反馈" },
      { to: "/employee/notifications", label: "通知" },
    ],
  },
];

export function Component() {
  return <RequireRole roles={STAFF}>{(me) => <StaffShell me={me} title="员工门户" groups={GROUPS} />}</RequireRole>;
}
