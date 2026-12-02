import { useQuery } from "@tanstack/react-query";
import { request } from "./api-client";
import type { S } from "./types";
import type { Tone } from "./ui/kit";

/** 各业务状态的中文名与配色，全站统一。 */
type Label = { zh: string; tone: Tone };
const L = (zh: string, tone: Tone = "neutral"): Label => ({ zh, tone });

export const LEAD_STATUS: Record<S["Lead"]["status"], Label> = {
  new: L("新线索", "orange"),
  contacting: L("沟通中", "navy"),
  qualified: L("已研判", "navy"),
  signed: L("已签约", "green"),
  lost: L("已流失", "muted"),
};
export const LEAD_FLOW: S["Lead"]["status"][] = ["new", "qualified", "contacting", "signed"];

export const FOLLOW_TYPE: Record<NonNullable<S["FollowUp"]["follow_type"]>, string> = {
  phone: "电话",
  wechat: "微信",
  meeting: "面谈",
  email: "邮件",
  other: "其他",
};

export const CONTRACT_STATUS: Record<S["LeadContract"]["status"], Label> = {
  pending: L("待复核", "orange"),
  auto_approved: L("AI 通过", "green"),
  approved: L("人工放行", "green"),
  rejected: L("已退回", "red"),
};
export const CONTRACT_AI_STATE: Record<S["LeadContract"]["ai_state"], string> = {
  passed: "AI 判定通过",
  failed: "AI 判定不通过",
  uncertain: "AI 存疑",
  unavailable: "AI 不可用",
};

export const GENDER: Record<NonNullable<S["Lead"]["gender"]>, string> = { M: "男", F: "女", U: "未知" };

export const STUDENT_STATUS: Record<S["StudentInfo"]["status"], Label> = {
  active: L("在读", "green"),
  graduated: L("已毕业", "navy"),
  suspended: L("休学", "orange"),
  withdrawn: L("退学", "muted"),
};

export const LEAVE_STATUS: Record<S["LeaveRequest"]["status"], Label> = {
  pending: L("待审批", "orange"),
  approved: L("已批准", "green"),
  rejected: L("已驳回", "red"),
  cancelled: L("已撤销", "muted"),
};
export const LEAVE_TYPE: Record<S["LeaveRequest"]["leave_type"], string> = { sick: "病假", personal: "事假", emergency: "紧急" };

export const MATERIAL_STATUS: Record<S["StudentMaterial"]["status"], Label> = {
  pending: L("待上传", "orange"),
  uploaded: L("待审核", "navy"),
  received: L("已收", "green"),
  returned: L("需补交", "red"),
  void: L("已作废", "muted"),
};

export const TICKET_STATUS: Record<S["FeedbackTicket"]["status"], Label> = {
  pending: L("待受理", "orange"),
  processing: L("处理中", "navy"),
  resolved: L("已解决", "green"),
  closed: L("已关闭", "muted"),
};
export const TICKET_TYPE: Record<S["FeedbackTicket"]["ticket_type"], string> = { complaint: "投诉", suggestion: "建议", consult: "咨询" };
export const TICKET_CATEGORIES = ["签证办理", "院校申请", "生活服务", "其他"];

export const PRIORITY: Record<NonNullable<S["Todo"]["priority"]>, Label & { rank: number }> = {
  urgent: { ...L("紧急", "red"), rank: 0 },
  high: { ...L("高", "orange"), rank: 1 },
  medium: { ...L("中"), rank: 2 },
  low: { ...L("低", "muted"), rank: 3 },
};

export const RISK: Record<S["PsychAlert"]["risk_level"], Label> = {
  high: L("高危", "red"),
  medium: L("中危", "orange"),
  low: L("低危", "neutral"),
};
export const ALERT_STATUS: Record<S["PsychAlert"]["status"], Label> = {
  pending: L("待跟进", "orange"),
  following: L("跟进中", "navy"),
  resolved: L("已解除", "green"),
  dismissed: L("已忽略", "muted"),
};

export const TODO_STATUS: Record<S["Todo"]["status"], Label> = {
  pending: L("待处理", "orange"),
  in_progress: L("进行中", "navy"),
  done: L("已完成", "green"),
  cancelled: L("已取消", "muted"),
};
export const TODO_TYPE: Record<S["Todo"]["todo_type"], { zh: string; to: string }> = {
  leave_approval: { zh: "请假审批", to: "/employee/leave-requests" },
  complaint_follow: { zh: "反馈跟进", to: "/employee/tickets" },
  report_remind: { zh: "日报提醒", to: "/employee/daily-reports" },
  custom: { zh: "事项", to: "/employee/todos" },
};

export const REPORT_STATUS: Record<S["DailyReport"]["status"], Label> = {
  draft: L("草稿", "orange"),
  submitted: L("已提交", "green"),
};
export const REPORT_MODIFIED = L("已修改", "orange");

export const STAGES: { key: S["ApplicationProgress"]["stage"]; zh: string }[] = [
  { key: "document_prep", zh: "材料准备" },
  { key: "submitted", zh: "已递交" },
  { key: "under_review", zh: "审核中" },
  { key: "offer_received", zh: "获得录取" },
  { key: "visa_processing", zh: "签证办理" },
  { key: "enrolled", zh: "已入学" },
];
export const stageIndex = (s: S["ApplicationProgress"]["stage"]) => STAGES.findIndex((x) => x.key === s);

export const DEADLINE_TYPE: Record<S["Deadline"]["deadline_type"], string> = { paper: "论文", exam: "考试", application: "申请", visa: "签证", other: "事项" };
export const DEADLINE_STATUS: Record<S["Deadline"]["status"], Label> = {
  pending: L("待完成", "navy"),
  reminded: L("已提醒", "orange"),
  done: L("已完成", "green"),
  missed: L("已错过", "red"),
};

export const ROLE: Record<S["CurrentUser"]["role_code"], string> = {
  admin: "管理员",
  manager: "经理",
  team_leader: "组长",
  employee: "员工",
  student: "学生",
};
export const USER_TYPE: Record<S["User"]["user_type"], string> = { student: "学生", employee: "员工", admin: "管理员" };

export const REG_STATUS: Record<S["Registration"]["status"], Label> = {
  registered: L("已报名", "navy"),
  attended: L("已到场", "green"),
  cancelled: L("已取消", "muted"),
  no_show: L("未到场", "red"),
};

export const SOURCE: Record<string, string> = { event: "活动报名", site: "官网咨询", chat: "AI 对话" };

/** 员工 id → 姓名。数据来自 /org 组织树（所有登录用户可读）。 */
export function useStaffNames() {
  const q = useQuery({
    queryKey: ["org", "tree"],
    staleTime: 10 * 60_000,
    queryFn: async () => (await request<S["OrganizationTreeNode"][]>("getOrgTree")).data,
  });
  const map = new Map<number, string>();
  const walk = (nodes: S["OrganizationTreeNode"][] = []) => {
    for (const n of nodes) {
      n.employees?.forEach((e) => e.id != null && e.real_name && map.set(e.id, e.real_name));
      walk(n.children);
    }
  };
  walk(q.data);
  const list = Array.from(map, ([id, name]) => ({ id, name }));
  return { name: (id?: number | null) => (id == null ? "—" : map.get(id) ?? `#${id}`), list, tree: q.data };
}
