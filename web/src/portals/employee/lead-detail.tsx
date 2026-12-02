import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { request } from "../../shared/api-client";
import type { Me } from "../../shared/auth";
import { dayjs } from "../../shared/format";
import { CONTRACT_AI_STATE, CONTRACT_STATUS, FOLLOW_TYPE, GENDER, LEAD_FLOW, LEAD_STATUS, SOURCE, useStaffNames } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Button, Card, Chip, errMsg, Facts, Field, FilePicker, FormGrid, inputCls, Modal, PageHead, Select, toast } from "../../shared/ui/kit";
import { BoardState, Skeleton } from "../../shared/ui/state";
import { Stamp } from "../../shared/ui/stamp";
import p from "../../shared/ui/page.module.css";
import { AssessDrawer, AssessmentDetails } from "./assessment";
import css from "./employee.module.css";
import { ProfileBackground } from "./profile-background";

type Detail = S["LeadDetail"];
type Status = S["Lead"]["status"];

const MATCH: Record<string, { zh: string; tone: "green" | "orange" | "muted" }> = {
  matched: { zh: "匹配", tone: "green" },
  partial: { zh: "部分匹配", tone: "orange" },
  not_matched: { zh: "不匹配", tone: "muted" },
};

/** 匹配分可能是 0–1 或 0–100，统一成百分数。 */
const pct = (v: number) => Math.round(Math.min(100, v <= 1 ? v * 100 : v));

const BLANK_ACCOUNT = {
  username: "", password: "", student_no: "", school: "", major: "",
  grade: "", abroad_country: "", enroll_date: "", class_teacher_id: "",
};

const STUDENT_STATUS: Record<string, string> = { active: "在读", graduated: "已毕业", suspended: "休学", withdrawn: "退学" };
const BLANK_PROFILE = {
  student_no: "", school: "", major: "", grade: "", abroad_country: "",
  enroll_date: "", status: "active",
};

/** 从列表打开时记住来源模块；直接打开链接时按线索阶段落到对应模块。 */
const BACK_LABEL: Record<string, string> = {
  "/employee/leads": "线索列表",
  "/employee/follow-ups": "沟通跟进",
  "/employee/contracts": "签约管理",
};
const STATUS_BACK: Record<Status, string> = {
  new: "/employee/leads",
  qualified: "/employee/leads",
  contacting: "/employee/follow-ups",
  signed: "/employee/contracts",
  lost: "/employee/leads",
};

export function Component() {
  const nav = useNavigate();
  const { id } = useParams();
  const location = useLocation();
  const me = useOutletContext<Me>();
  const qc = useQueryClient();
  const { name, list: staff } = useStaffNames();
  const [losing, setLosing] = useState(false);
  const [lostReason, setLostReason] = useState("");
  const [accountOpen, setAccountOpen] = useState(false);
  const [account, setAccount] = useState<S["StudentAccount"] | null>(null);
  const [af, setAf] = useState(BLANK_ACCOUNT);
  const [profileOpen, setProfileOpen] = useState(false);
  const [pf, setPf] = useState(BLANK_PROFILE);
  const [draftBasis, setDraftBasis] = useState<Record<string, string>>({});
  const [contractOpen, setContractOpen] = useState(false);
  const [contractFile, setContractFile] = useState<File | null>(null);
  const [contractNote, setContractNote] = useState("");
  const [reviewing, setReviewing] = useState<S["LeadContract"] | null>(null);
  const [reviewComment, setReviewComment] = useState("");
  const [assessing, setAssessing] = useState(false);

  const q = useQuery({
    queryKey: ["lead", id],
    queryFn: async () => (await request<Detail>("getLead", { path: { lead_id: id! } })).data,
  });
  const assessmentQ = useQuery({
    queryKey: ["lead-profile", id, q.data?.customer_profile_id],
    enabled: q.data?.customer_profile_id != null,
    queryFn: async () => (await request<S["Profile"]>("getLeadProfile", {
      path: { lead_id: id! },
    })).data,
  });
  const profileQ = useQuery({
    queryKey: ["student-profile", q.data?.student_id],
    enabled: q.data?.student_id != null,
    queryFn: async () => (await request<S["StudentProfile"]>("getStudentProfile", {
      path: { student_id: q.data!.student_id! },
    })).data,
  });
  const contractsQ = useQuery({
    queryKey: ["lead-contracts", id],
    queryFn: async () => (await request<S["ContractList"]>("listLeadContracts", {
      path: { lead_id: id! },
    })).data,
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["lead", id] });
    qc.invalidateQueries({ queryKey: ["lead-contracts", id] });
    qc.invalidateQueries({ queryKey: ["leads"] });
    qc.invalidateQueries({ queryKey: ["today"] });
    qc.invalidateQueries({ queryKey: ["todos"] });
  };
  const update = useMutation({
    mutationFn: async (body: S["LeadUpdateRequest"]) => (await request<S["Lead"]>("updateLead", { path: { lead_id: id! }, data: body })).data,
    onSuccess: (l) => {
      toast(`已更新为「${LEAD_STATUS[l.status].zh}」`);
      setLosing(false);
      setLostReason("");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const startCommunication = useMutation({
    mutationFn: async () => (await request<S["Lead"]>("startLeadCommunication", { path: { lead_id: id! } })).data,
    onSuccess: (l) => {
      toast(`已进入「${LEAD_STATUS[l.status].zh}」`);
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const release = useMutation({
    mutationFn: () => request("releaseLead", { path: { lead_id: id! } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["today"] });
      qc.invalidateQueries({ queryKey: ["todos"] });
      nav("/employee/leads");
      toast("已退回公共池");
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const createAccount = useMutation({
    mutationFn: async () => (await request<S["StudentAccount"]>("convertLeadToStudent", {
      path: { lead_id: id! },
      data: {
        username: af.username.trim(),
        password: af.password || undefined,
        student_no: af.student_no.trim() || undefined,
        school: af.school.trim() || undefined,
        major: af.major.trim() || undefined,
        grade: af.grade.trim() || undefined,
        abroad_country: af.abroad_country.trim() || undefined,
        enroll_date: af.enroll_date || undefined,
        class_teacher_id: af.class_teacher_id ? Number(af.class_teacher_id) : undefined,
      },
    })).data,
    onSuccess: (a) => {
      setAccount(a);
      refresh();
      qc.invalidateQueries({ queryKey: ["todos"] });
      toast("学生账号已开通");
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const openAccount = () => {
    const l = q.data;
    if (!l) return;
    const contact = (l.contact_info ?? "").replace(/[^0-9A-Za-z_.-]/g, "");
    setAf({
      ...BLANK_ACCOUNT,
      username: /^[0-9A-Za-z_.-]{3,32}$/.test(contact) ? contact.slice(0, 32) : `stu${l.id}`,
      major: l.intended_major ?? "",
      abroad_country: l.intended_country ?? "",
    });
    setDraftBasis({});
    setAccount(null);
    setAccountOpen(true);
  };

  const draft = useMutation({
    mutationFn: async () => (await request<S["StudentDraft"]>("draftLeadStudent", {
      path: { lead_id: id! },
    })).data,
    onSuccess: (d) => {
      setAf((prev) => ({
        ...prev,
        username: d.username ?? prev.username,
        school: d.school ?? prev.school,
        major: d.major ?? prev.major,
        grade: d.grade ?? prev.grade,
        abroad_country: d.abroad_country ?? prev.abroad_country,
        enroll_date: d.enroll_date ?? prev.enroll_date,
        class_teacher_id: d.class_teacher_id ? String(d.class_teacher_id) : prev.class_teacher_id,
      }));
      setDraftBasis(d.basis ?? {});
      toast("已填入 AI 建议，请核对后提交");
    },
    onError: (e) => toast(errMsg(e, "AI 起草暂不可用，请手动填写"), "err"),
  });

  const [contractStage, setContractStage] = useState<"idle" | "upload" | "review">("idle");
  const submitContract = useMutation({
    mutationFn: async () => {
      if (!contractFile) throw new Error("请先选择合同文件");
      setContractStage("upload");
      const form = new FormData();
      form.append("file", contractFile);
      const uploaded = (await request<S["FileRef"]>("uploadFile", { data: form })).data;
      setContractStage("review");
      return (await request<S["LeadContract"]>("submitLeadContract", {
        path: { lead_id: id! },
        data: { file_id: uploaded.file_id, note: contractNote.trim() || undefined },
      })).data;
    },
    onSuccess: (c) => {
      toast(c.status === "auto_approved" ? "AI 审核通过，线索已签约" : "已提交，等待人工复核");
      setContractOpen(false);
      setContractFile(null);
      setContractNote("");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
    onSettled: () => setContractStage("idle"),
  });

  const reviewContract = useMutation({
    mutationFn: async (decision: "approve" | "reject") => (await request<S["LeadContract"]>("reviewLeadContract", {
      path: { lead_id: id!, contract_id: reviewing!.id },
      data: { decision, comment: reviewComment.trim() || undefined },
    })).data,
    onSuccess: (c) => {
      toast(c.status === "approved" ? "已放行，线索已签约" : "已退回");
      setReviewing(null);
      setReviewComment("");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const downloadContract = async (c: S["LeadContract"]) => {
    try {
      const blob = await request<Blob>("downloadFile", {
        path: { file_id: c.file_id }, responseType: "blob",
      });
      const url = URL.createObjectURL(blob.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = c.file_name ?? "合同";
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      toast(errMsg(e), "err");
    }
  };
  const usernameOk = /^[a-zA-Z0-9_.-]{3,32}$/.test(af.username.trim());
  const passwordOk = !af.password || af.password.length >= 8;

  const saveProfile = useMutation({
    mutationFn: async () => (await request<S["StudentProfile"]>("updateStudentProfile", {
      path: { student_id: q.data!.student_id! },
      data: {
        student_no: pf.student_no.trim(),
        school: pf.school.trim(),
        major: pf.major.trim(),
        grade: pf.grade.trim(),
        abroad_country: pf.abroad_country.trim(),
        enroll_date: pf.enroll_date || undefined,
        status: pf.status as S["StudentProfileUpdateRequest"]["status"],
      },
    })).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["student-profile"] });
      setProfileOpen(false);
      toast("学生档案已更新");
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const openProfile = () => {
    const s = profileQ.data;
    if (!s) return;
    setPf({
      student_no: s.student_no ?? "",
      school: s.school ?? "",
      major: s.major ?? "",
      grade: s.grade ?? "",
      abroad_country: s.abroad_country ?? "",
      enroll_date: s.enroll_date ?? "",
      status: s.status,
    });
    setProfileOpen(true);
  };

  const stateBack = (location.state as { back?: string } | null)?.back;
  const backTo = stateBack && BACK_LABEL[stateBack] ? stateBack : STATUS_BACK[q.data?.status ?? "new"];
  const backLabel = `返回${BACK_LABEL[backTo]}`;

  if (q.isPending) return <div className={p.page}><Skeleton h={300} /></div>;
  if (q.isError || !q.data) {
    return (
      <div className={p.page}>
        <Link to={backTo} className={css.back}>← {backLabel}</Link>
        <BoardState code="加载失败" title={errMsg(q.error, "这条线索不存在或你没有权限查看")} />
      </div>
    );
  }
  const l = q.data;
  const terminal = l.status === "signed" || l.status === "lost";
  const idx = LEAD_FLOW.indexOf(l.status);
  const canReassign = me.role_code === "admin" || me.role_code === "manager" || me.role_code === "team_leader";
  const canReview = me.user_type !== "student";
  const contracts = contractsQ.data?.items ?? [];

  return (
    <div className={p.page}>
      <Link to={backTo} className={css.back}>← {backLabel}</Link>
      <PageHead
        title={l.customer_name}
        sub={
          <span className={p.row}>
            <Chip tone={LEAD_STATUS[l.status].tone}>{LEAD_STATUS[l.status].zh}</Chip>
            <span>负责人 {name(l.owner_employee_id)}</span>
            {l.chat_session_id && <Chip tone="navy">来自 AI 对话</Chip>}
          </span>
        }
        actions={
          !terminal && (
            <>
              <Button disabled={release.isPending} onClick={() => release.mutate()}>退回公共池</Button>
              <Button kind="danger" onClick={() => setLosing(true)}>标记流失</Button>
              {l.status === "qualified" && (
                <Button kind="accent" disabled={startCommunication.isPending} onClick={() => startCommunication.mutate()}>
                  开始沟通
                </Button>
              )}
              <Button kind="primary" onClick={() => setAssessing(true)}>
                {l.customer_profile_id ? "重新研判" : "去研判"}
              </Button>
            </>
          )
        }
      />

      <div className={css.flow} aria-label="跟进阶段">
        {LEAD_FLOW.map((s, i) => (
          <span key={s} className={p.row}>
            {i > 0 && <span className={css.flowLine} />}
            <span className={css.flowStep} data-state={l.status === "lost" ? "past" : i < idx ? "past" : i === idx ? "now" : "next"}>
              <i />
              {LEAD_STATUS[s].zh}
            </span>
          </span>
        ))}
        {l.status === "lost" && <Chip tone="muted">已流失{l.lost_reason ? `：${l.lost_reason}` : ""}</Chip>}
      </div>

      <div className={p.two}>
        <div className={p.stack}>
          <Card title="客户信息">
            <div className={p.stampBox}>
              <Facts
                items={[
                  { k: "联系方式", v: l.contact_info },
                  { k: "性别 / 年龄", v: [l.gender ? GENDER[l.gender] : "", l.age ? `${l.age} 岁` : ""].filter(Boolean).join(" · ") || "—" },
                  { k: "学历", v: l.education_level },
                  { k: "来源", v: SOURCE[l.source_channel ?? ""] ?? l.source_channel },
                  { k: "意向国家", v: l.intended_country },
                  { k: "意向专业", v: l.intended_major },
                  { k: "创建时间", v: l.create_time ? dayjs(l.create_time).format("YYYY年M月D日") : "—" },
                  { k: "最近联系", v: l.last_contact_time ? dayjs(l.last_contact_time).format("M月D日 HH:mm") : "未联系" },
                  { k: "备注", v: l.remark, span: 2 },
                ]}
              />
              <div style={{ marginTop: 16 }}>
                <ProfileBackground value={l.background_info} title="背景信息" />
              </div>
              {l.status === "signed" && <Stamp className={p.stampCorner} label="已签约" tone="blue" size="lg" />}
            </div>
          </Card>

          {l.profile_summary && (
            <Card title={assessmentQ.data ? "研判详情" : "AI 研判摘要"}>
              {assessmentQ.data ? (
                <AssessmentDetails profile={assessmentQ.data} />
              ) : (
                <div className={css.match}>
                  {l.profile_summary.match_score != null && (
                    <span className={css.score} style={{ ["--v" as string]: pct(l.profile_summary.match_score) }}>
                      <span>{pct(l.profile_summary.match_score)}</span>
                    </span>
                  )}
                  <div className={p.stack}>
                    <span className={p.row}>
                      {l.profile_summary.match_result && (
                        <Chip tone={MATCH[l.profile_summary.match_result]?.tone ?? "neutral"}>{MATCH[l.profile_summary.match_result]?.zh ?? l.profile_summary.match_result}</Chip>
                      )}
                      {l.profile_summary.matched_product && <b>{l.profile_summary.matched_product}</b>}
                    </span>
                    {l.profile_summary.match_reason && <p className={p.muted} style={{ margin: 0 }}>{l.profile_summary.match_reason}</p>}
                  </div>
                </div>
              )}
            </Card>
          )}

          {["qualified", "contacting", "signed"].includes(l.status) && (
            <Card
              title="签约材料"
              extra={(l.status === "qualified" || l.status === "contacting") && (
                <Button size="sm" kind="accent" onClick={() => { setContractFile(null); setContractNote(""); setContractOpen(true); }}>
                  提交签约材料
                </Button>
              )}
            >
              <div className={p.stack}>
                {(l.status === "qualified" || l.status === "contacting") && (
                  <span className={p.small}>提交合同后由 AI 初审；通过自动签约，不通过转人工复核。</span>
                )}
                {contractsQ.isPending && <Skeleton h={80} />}
                {contracts.map((c) => (
                  <div key={c.id} className={p.stack} style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
                    <div className={p.spread}>
                      <span className={p.row}>
                        <Chip tone={CONTRACT_STATUS[c.status]?.tone ?? "neutral"}>{CONTRACT_STATUS[c.status]?.zh ?? c.status}</Chip>
                        <b>{c.file_name ?? "合同文件"}</b>
                        <span className={p.small}>{name(c.submitter_id)} · {dayjs(c.submit_time).format("M月D日 HH:mm")}</span>
                      </span>
                      <span className={p.row} style={{ gap: 6 }}>
                        <Button size="sm" onClick={() => downloadContract(c)}>下载</Button>
                        {c.status === "pending" && canReview && (
                          <Button size="sm" kind="primary" onClick={() => { setReviewing(c); setReviewComment(""); }}>复核</Button>
                        )}
                      </span>
                    </div>
                    <span className={p.small}>
                      {CONTRACT_AI_STATE[c.ai_state]}{(c.ai_issues ?? []).length ? ` · ${(c.ai_issues ?? []).length} 项问题` : ""}
                    </span>
                    {(c.ai_issues ?? []).length > 0 && (
                      <ul className={css.bullets}>{(c.ai_issues ?? []).map((issue, i) => <li key={i}>{issue}</li>)}</ul>
                    )}
                    {Object.keys(c.ai_key_facts ?? {}).length > 0 && (
                      <Facts items={Object.entries(c.ai_key_facts ?? {}).slice(0, 6).map(([k, v]) => ({ k, v: String(v) }))} />
                    )}
                    {c.note && <span className={p.small}>备注：{c.note}</span>}
                    {c.reviewer_id && (
                      <span className={p.small}>
                        复核：{name(c.reviewer_id)} · {c.review_time ? dayjs(c.review_time).format("M月D日 HH:mm") : ""}
                        {c.review_comment ? ` · ${c.review_comment}` : ""}
                      </span>
                    )}
                  </div>
                ))}
                {!contractsQ.isPending && contracts.length === 0 && (
                  <span className={p.small}>还没有提交过签约材料。</span>
                )}
              </div>
            </Card>
          )}

          {l.status === "signed" && (
            <Card title="学生账号">
              {l.student_id ? (
                <div className={p.stack}>
                  <Facts items={[
                    { k: "学生档案", v: `#${l.student_id}` },
                    { k: "学号", v: profileQ.data?.student_no ?? "—" },
                    { k: "就读状态", v: STUDENT_STATUS[profileQ.data?.status ?? "active"] },
                    { k: "学校", v: profileQ.data?.school ?? "—" },
                    { k: "专业", v: profileQ.data?.major ?? "—" },
                    { k: "年级", v: profileQ.data?.grade ?? "—" },
                    { k: "留学国家", v: profileQ.data?.abroad_country ?? "—" },
                    { k: "班主任", v: name(profileQ.data?.class_teacher_id) },
                  ]} />
                  <div className={p.row}>
                    <Button onClick={openProfile} disabled={!profileQ.data}>编辑档案</Button>
                    <Link to={`/employee/students/${l.student_id}/scores`} className={p.row}>查看学生成绩 →</Link>
                  </div>
                </div>
              ) : (
                <div className={p.spread}>
                  <span className={p.small}>签约后可开通学生登录账号并建立学生档案。</span>
                  <Button kind="accent" onClick={openAccount}>开通学生账号</Button>
                </div>
              )}
            </Card>
          )}

          {canReassign && !terminal && (
            <Card title="转交负责人">
              <div className={p.row}>
                <Select
                  defaultValue=""
                  onChange={(e) => e.target.value && update.mutate({ owner_employee_id: Number(e.target.value) })}
                >
                  <option value="">选择新的负责人</option>
                  {staff.filter((u) => u.id !== l.owner_employee_id).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </Select>
              </div>
            </Card>
          )}
        </div>

        <FollowUps lead={l} onAdded={refresh} name={name} />
      </div>

      <AssessDrawer
        open={assessing}
        onClose={() => setAssessing(false)}
        lead={l}
        onDone={() => {
          qc.invalidateQueries({ queryKey: ["lead-profile", id] });
          refresh();
        }}
      />

      <Modal
        open={losing}
        onClose={() => setLosing(false)}
        title="标记为流失"
        footer={
          <>
            <Button onClick={() => setLosing(false)}>取消</Button>
            <Button kind="danger" disabled={!lostReason.trim() || update.isPending} onClick={() => update.mutate({ status: "lost", lost_reason: lostReason.trim() })}>确认流失</Button>
          </>
        }
      >
        <Field label="流失原因 *" hint="标记后线索不可再修改。">
          <textarea className={inputCls} rows={3} value={lostReason} onChange={(e) => setLostReason(e.target.value)} placeholder="如：预算不足、选择了其他机构" />
        </Field>
      </Modal>

      <Modal
        open={accountOpen}
        onClose={() => setAccountOpen(false)}
        title={account ? "学生账号已开通" : "开通学生账号"}
        footer={
          account ? (
            <Button kind="primary" onClick={() => setAccountOpen(false)}>完成</Button>
          ) : (
            <>
              <Button onClick={() => setAccountOpen(false)}>取消</Button>
              <Button
                kind="accent"
                disabled={!usernameOk || !passwordOk || createAccount.isPending}
                onClick={() => createAccount.mutate()}
              >
                {createAccount.isPending ? "开通中…" : "开通账号"}
              </Button>
            </>
          )
        }
      >
        {account ? (
          <div className={p.stack}>
            <p style={{ margin: 0 }}>请把以下信息交给学生。临时密码只显示这一次，关闭后无法再次查看。</p>
            <Facts items={[
              { k: "登录账号", v: account.username },
              { k: "临时密码", v: account.temporary_password },
              { k: "学号", v: account.student_no },
              { k: "学生档案", v: `#${account.student_id}` },
            ]} />
          </div>
        ) : (
          <div className={p.stack}>
            <div className={p.spread}>
              <span className={p.small}>根据线索档案、研判结果和跟进记录给你建议；只填入表单，不会自动开通。</span>
              <Button kind="primary" disabled={draft.isPending} onClick={() => draft.mutate()}>
                {draft.isPending ? "起草中…" : "AI 起草"}
              </Button>
            </div>
            <FormGrid>
              <Field label="登录账号 *" hint={draftBasis.username || "字母、数字、下划线、点或连字符，3–32 位"}>
                <input className={inputCls} autoComplete="off" value={af.username} aria-invalid={!usernameOk} onChange={(e) => setAf({ ...af, username: e.target.value })} />
              </Field>
              <Field label="初始密码" hint="留空自动生成 12 位临时密码；至少 8 位">
                <input className={inputCls} type="password" autoComplete="new-password" value={af.password} aria-invalid={!passwordOk} onChange={(e) => setAf({ ...af, password: e.target.value })} />
              </Field>
              <Field label="学号" hint="留空按 S+年份+用户ID 生成">
                <input className={inputCls} value={af.student_no} onChange={(e) => setAf({ ...af, student_no: e.target.value })} />
              </Field>
              <Field label="入学日期" hint={draftBasis.enroll_date}>
                <input className={inputCls} type="date" value={af.enroll_date} onChange={(e) => setAf({ ...af, enroll_date: e.target.value })} />
              </Field>
              <Field label="学校" hint={draftBasis.school}>
                <input className={inputCls} value={af.school} onChange={(e) => setAf({ ...af, school: e.target.value })} />
              </Field>
              <Field label="专业" hint={draftBasis.major}>
                <input className={inputCls} value={af.major} onChange={(e) => setAf({ ...af, major: e.target.value })} />
              </Field>
              <Field label="年级" hint={draftBasis.grade}>
                <input className={inputCls} value={af.grade} onChange={(e) => setAf({ ...af, grade: e.target.value })} />
              </Field>
              <Field label="留学国家" hint={draftBasis.abroad_country}>
                <input className={inputCls} value={af.abroad_country} onChange={(e) => setAf({ ...af, abroad_country: e.target.value })} />
              </Field>
              <Field label="班主任" hint={draftBasis.class_teacher_id || `留空默认线索负责人：${name(l.owner_employee_id)}`}>
                <Select value={af.class_teacher_id} onChange={(e) => setAf({ ...af, class_teacher_id: e.target.value })}>
                  <option value="">默认（线索负责人）</option>
                  {staff.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </Select>
              </Field>
            </FormGrid>
          </div>
        )}
      </Modal>

      <Modal
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        title="编辑学生档案"
        footer={
          <>
            <Button onClick={() => setProfileOpen(false)}>取消</Button>
            <Button kind="accent" disabled={saveProfile.isPending} onClick={() => saveProfile.mutate()}>
              {saveProfile.isPending ? "保存中…" : "保存"}
            </Button>
          </>
        }
      >
        <FormGrid>
          <Field label="学号">
            <input className={inputCls} value={pf.student_no} onChange={(e) => setPf({ ...pf, student_no: e.target.value })} />
          </Field>
          <Field label="就读状态">
            <Select value={pf.status} onChange={(e) => setPf({ ...pf, status: e.target.value })}>
              {Object.entries(STUDENT_STATUS).map(([v, zh]) => <option key={v} value={v}>{zh}</option>)}
            </Select>
          </Field>
          <Field label="学校">
            <input className={inputCls} value={pf.school} onChange={(e) => setPf({ ...pf, school: e.target.value })} />
          </Field>
          <Field label="专业">
            <input className={inputCls} value={pf.major} onChange={(e) => setPf({ ...pf, major: e.target.value })} />
          </Field>
          <Field label="年级">
            <input className={inputCls} value={pf.grade} onChange={(e) => setPf({ ...pf, grade: e.target.value })} />
          </Field>
          <Field label="留学国家">
            <input className={inputCls} value={pf.abroad_country} onChange={(e) => setPf({ ...pf, abroad_country: e.target.value })} />
          </Field>
          <Field label="入学日期">
            <input className={inputCls} type="date" value={pf.enroll_date} onChange={(e) => setPf({ ...pf, enroll_date: e.target.value })} />
          </Field>
        </FormGrid>
      </Modal>

      <Modal
        open={contractOpen}
        onClose={() => !submitContract.isPending && setContractOpen(false)}
        title="提交签约材料"
        footer={
          <>
            <Button onClick={() => setContractOpen(false)} disabled={submitContract.isPending}>取消</Button>
            <Button
              kind="accent"
              disabled={!contractFile || submitContract.isPending}
              onClick={() => submitContract.mutate()}
            >
              {contractStage === "upload" ? "上传中…" : contractStage === "review" ? "AI 审核中…" : "提交并审核"}
            </Button>
          </>
        }
      >
        <div className={p.stack}>
          <Field label="合同文件 *" hint="支持 PDF / Word，单个不超过 10MB；提交后 AI 先审，可能需要几十秒。">
            <FilePicker
              file={contractFile}
              accept=".pdf,.docx"
              onFile={(chosen) => {
                if (chosen && chosen.size > 10 * 1024 * 1024) {
                  toast("文件超过 10MB", "err");
                  return;
                }
                setContractFile(chosen);
              }}
            />
          </Field>
          <Field label="备注">
            <textarea className={inputCls} rows={3} value={contractNote} onChange={(e) => setContractNote(e.target.value)} placeholder="可填写其他材料说明" />
          </Field>
        </div>
      </Modal>

      <Modal
        open={reviewing != null}
        onClose={() => !reviewContract.isPending && setReviewing(null)}
        title="复核签约材料"
        footer={
          <>
            <Button onClick={() => setReviewing(null)} disabled={reviewContract.isPending}>取消</Button>
            <Button kind="danger" disabled={reviewContract.isPending || !reviewComment.trim()} onClick={() => reviewContract.mutate("reject")}>退回</Button>
            <Button kind="primary" disabled={reviewContract.isPending} onClick={() => reviewContract.mutate("approve")}>放行签约</Button>
          </>
        }
      >
        {reviewing && (
          <div className={p.stack}>
            <Facts items={[
              { k: "合同文件", v: reviewing.file_name ?? reviewing.file_id },
              { k: "提交人", v: name(reviewing.submitter_id) },
              { k: "提交时间", v: dayjs(reviewing.submit_time).format("YYYY年M月D日 HH:mm") },
              { k: "AI 结论", v: CONTRACT_AI_STATE[reviewing.ai_state] ?? reviewing.ai_state },
            ]} />
            {(reviewing.ai_issues ?? []).length > 0 && (
              <div className={p.stack}>
                <span className={p.muted}>AI 列出的问题</span>
                <ul className={css.bullets}>{(reviewing.ai_issues ?? []).map((issue, i) => <li key={i}>{issue}</li>)}</ul>
              </div>
            )}
            <Field label="复核意见" hint="退回时必填；放行可留空。">
              <textarea className={inputCls} rows={3} value={reviewComment} onChange={(e) => setReviewComment(e.target.value)} />
            </Field>
          </div>
        )}
      </Modal>
    </div>
  );
}

function FollowUps({ lead, onAdded, name }: { lead: Detail; onAdded: () => void; name: (id?: number | null) => string }) {
  const [f, setF] = useState({ follow_type: "phone" as NonNullable<S["FollowUp"]["follow_type"]>, content: "", next_plan: "" });
  const m = useMutation({
    mutationFn: async () =>
      (await request<S["FollowUp"]>("addFollowUp", {
        path: { lead_id: lead.id },
        data: { follow_type: f.follow_type, content: f.content.trim(), next_plan: f.next_plan.trim() || undefined },
      })).data,
    onSuccess: () => {
      toast("跟进记录已添加");
      setF({ ...f, content: "", next_plan: "" });
      onAdded();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  const items = [...(lead.follow_ups ?? [])].sort((a, b) => +new Date(b.create_time ?? 0) - +new Date(a.create_time ?? 0));
  const closed = lead.status === "signed" || lead.status === "lost";

  return (
    <Card title={`跟进记录（${items.length}）`}>
      {!closed && (
        <div className={p.stack} style={{ marginBottom: 18 }}>
          <FormGrid>
            <Field label="方式">
              <Select value={f.follow_type} onChange={(e) => setF({ ...f, follow_type: e.target.value as typeof f.follow_type })}>
                {(Object.keys(FOLLOW_TYPE) as (keyof typeof FOLLOW_TYPE)[]).map((k) => <option key={k} value={k}>{FOLLOW_TYPE[k]}</option>)}
              </Select>
            </Field>
            <Field label="下一步计划"><input className={inputCls} value={f.next_plan} onChange={(e) => setF({ ...f, next_plan: e.target.value })} /></Field>
            <Field label="沟通内容 *" span={2}>
              <textarea className={inputCls} rows={3} value={f.content} onChange={(e) => setF({ ...f, content: e.target.value })} />
            </Field>
          </FormGrid>
          <div className={p.spread}>
            <span className={p.small}>
              {lead.status === "new"
                ? "记录接触不会改变阶段；资料齐了再发起研判。"
                : lead.status === "qualified"
                  ? "记录接触不会改变阶段；需要正式沟通时点上方「开始沟通」。"
                  : ""}
            </span>
            <Button kind="primary" disabled={!f.content.trim() || m.isPending} onClick={() => m.mutate()}>{m.isPending ? "保存中…" : "添加跟进"}</Button>
          </div>
        </div>
      )}
      {items.length === 0 ? (
        <BoardState code="暂无" title="还没有跟进记录" />
      ) : (
        <ul className={p.timeline}>
          {items.map((fu) => (
            <li key={fu.id}>
              <span className={p.row}>
                <b>{fu.follow_type ? FOLLOW_TYPE[fu.follow_type] : "跟进"}</b>
                <span className={p.small}>{name(fu.employee_id)} · {fu.create_time ? dayjs(fu.create_time).format("M月D日 HH:mm") : ""}</span>
              </span>
              <p>{fu.content}</p>
              {fu.next_plan && <p className={p.small}>下一步：{fu.next_plan}</p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
