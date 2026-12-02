import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useLocation, useNavigate, useOutletContext, useParams } from "react-router-dom";
import { request } from "../../../shared/api-client";
import type { Me } from "../../../shared/auth";
import { dayjs } from "../../../shared/format";
import { LEAVE_STATUS, RISK, STUDENT_STATUS, TICKET_STATUS, useStaffNames } from "../../../shared/labels";
import type { Page, S } from "../../../shared/types";
import {
  Button, Card, Chip, Drawer, errMsg, Facts, Field, FormGrid, inputCls, Modal, Select, toast,
} from "../../../shared/ui/kit";
import { BoardState, Skeleton } from "../../../shared/ui/state";
import p from "../../../shared/ui/page.module.css";
import { DeadlinePanel } from "./deadline-panel";
import { MaterialsPanel } from "./materials-panel";
import { ProgressPanel } from "./progress-panel";
import css from "./students.module.css";

type Profile = S["StudentProfile"];
type StudentStatus = Profile["status"];

/** 员工端学生详情外壳：学籍、成绩、请假、反馈、心理摘要，另留进度/节点/材料挂载位。 */
export function Component() {
  const { id } = useParams();
  const nav = useNavigate();
  const location = useLocation();
  const me = useOutletContext<Me>();
  const studentId = Number(id);
  const [editing, setEditing] = useState(false);

  const [transferring, setTransferring] = useState(false);
  const profile = useQuery({
    queryKey: ["student", studentId],
    queryFn: async () => (await request<Profile>("getStudentProfile", { path: { student_id: studentId } })).data,
    enabled: Number.isFinite(studentId),
  });
  const scores = useQuery({
    queryKey: ["student", studentId, "scores"],
    queryFn: async () => (await request<S["ScoreList"]>("listStudentScores", { path: { student_id: studentId } })).data,
    enabled: Number.isFinite(studentId),
  });
  const leaves = useQuery({
    queryKey: ["student", studentId, "leaves"],
    queryFn: async () => (await request<Page<S["LeaveRequest"]>>("listLeaveRequests", {
      params: { student_id: studentId, page_size: 5 },
    })).data,
    enabled: Number.isFinite(studentId),
  });
  const tickets = useQuery({
    queryKey: ["student", studentId, "tickets"],
    queryFn: async () => (await request<Page<S["FeedbackTicket"]>>("listFeedbackTickets", {
      params: { student_id: studentId, page_size: 5 },
    })).data,
    enabled: Number.isFinite(studentId),
  });
  const psych = useQuery({
    queryKey: ["student", studentId, "psych"],
    queryFn: async () => (await request<S["PsychProfile"]>("getPsychProfile", { path: { student_id: studentId } })).data,
    enabled: Number.isFinite(studentId),
    retry: false,
  });

  useEffect(() => {
    if (!["#materials", "#deadlines"].includes(location.hash) || profile.isPending) return;
    const timer = window.setTimeout(() => {
      document.getElementById(location.hash.slice(1))?.scrollIntoView({ block: "start" });
    }, 0);
    return () => window.clearTimeout(timer);
  }, [location.hash, profile.isPending]);

  if (profile.isPending) return <div className={p.page}><Skeleton h={240} /></div>;
  if (profile.isError || !profile.data) {
    return (
      <div className={p.page}>
        <BoardState code="无法查看" title={errMsg(profile.error, "学生档案加载失败")} hint="请确认该学生在你负责的范围内。" />
      </div>
    );
  }

  const s = profile.data;
  const canEdit = me.role_code === "admin" || (
    (me.role_code === "employee" || me.role_code === "team_leader")
    && s.class_teacher_id === me.id
  );
  const psychOk = psych.isSuccess && psych.data;
  const studentName = s.real_name || s.username || `学生 #${s.id}`;

  return (
    <div className={`${p.page} ${css.page}`}>
      <header className={css.profile}>
        <Button size="sm" className={css.back} onClick={() => nav(-1)}>← 返回</Button>
        <div className={css.identity}>
          <div className={css.avatar} aria-hidden>{studentName.slice(0, 1)}</div>
          <div className={css.identityBody}>
            <div className={css.nameRow}>
              <h1>{studentName}</h1>
              <Chip tone={STUDENT_STATUS[s.status].tone}>{STUDENT_STATUS[s.status].zh}</Chip>
            </div>
            <div className={css.meta}>
              <span>学号 <b>{s.student_no || "未填"}</b></span>
              <span>院校 <b>{s.school || "未填"}</b></span>
              <span>年级 <b>{s.grade || "未填"}</b></span>
              <span>班主任 <b>{s.class_teacher_name || "未分配"}</b></span>
            </div>
          </div>
        </div>
        {canEdit && (
          <div className={css.topActions}>
            <Button size="sm" onClick={() => setTransferring(true)}>转交班主任</Button>
            <Button size="sm" kind="accent" onClick={() => setEditing(true)}>编辑档案</Button>
          </div>
        )}
      </header>

      <div className={css.grid}>
        <Card title="学籍" className={`${css.span8} ${css.academicCard}`}>
          <Facts items={[
            { k: "姓名", v: s.real_name || "—" },
            { k: "登录账号", v: s.username || "—" },
            { k: "学号", v: s.student_no || "—" },
            { k: "联系方式", v: s.contact_info || "—" },
            { k: "院校", v: s.school || "—" },
            { k: "专业", v: s.major || "—" },
            { k: "年级", v: s.grade || "—" },
            { k: "留学国家", v: s.abroad_country || "—" },
            { k: "班主任", v: s.class_teacher_name || "未分配" },
            { k: "入学日期", v: s.enroll_date || "—" },
            { k: "学籍状态", v: STUDENT_STATUS[s.status].zh },
          ]} />
        </Card>

        <Card title="心理摘要" className={css.span4}>
          {psych.isPending && <Skeleton h={80} />}
          {psych.isError && <p className={css.placeholder}>无权查看该学生的心理摘要。</p>}
          {psychOk && (
            <Facts items={[
              { k: "风险级别", v: <Chip tone={RISK[psychOk.risk_level].tone}>{RISK[psychOk.risk_level].zh}</Chip> },
              { k: "最近情绪", v: psychOk.latest_emotion_tag || "—" },
              { k: "最近互动", v: psychOk.last_interaction_time ? dayjs(psychOk.last_interaction_time).format("M月D日 HH:mm") : "—" },
              { k: "待跟进预警", v: String(psychOk.alerts.length) },
            ]} />
          )}
        </Card>

        <div id="materials" className={`${css.panelSlot} ${css.span12} ${css.materialsSlot}`}>
          <MaterialsPanel studentId={s.id} />
        </div>
        <div className={`${css.panelSlot} ${css.span8}`}><ProgressPanel studentId={s.id} /></div>
        <div id="deadlines" className={`${css.panelSlot} ${css.span4} ${css.deadlineSlot}`}>
          <DeadlinePanel studentId={s.id} />
        </div>

        <Card
          title="成绩"
          className={css.span4}
          extra={<Button size="sm" kind="accent" onClick={() => nav(`/employee/students/${s.id}/scores`)}>查看成绩 →</Button>}
        >
          {scores.isPending && <Skeleton h={80} />}
          {scores.isError && <p className={css.placeholder}>{errMsg(scores.error, "成绩暂时取不到")}</p>}
          {scores.data && (
            <div className={css.stats}>
              <div><small>课程数</small><b>{scores.data.total}</b></div>
              <div><small>不及格</small><b>{scores.data.items.filter((r) => r.score < 60).length}</b></div>
            </div>
          )}
        </Card>

        <Card
          title="请假"
          className={css.span4}
          extra={<Button size="sm" kind="accent" onClick={() => nav(`/employee/students/${s.id}/leaves`)}>查看记录 →</Button>}
        >
          {leaves.isPending && <Skeleton h={80} />}
          {leaves.isError && <p className={css.placeholder}>{errMsg(leaves.error, "请假记录暂时取不到")}</p>}
          {leaves.data && leaves.data.items.length === 0 && <p className={css.placeholder}>还没有请假记录。</p>}
          {leaves.data && leaves.data.items.length > 0 && (
            <div className={css.list}>
              {leaves.data.items.map((r) => (
                <div key={r.id} className={css.item}>
                  <div className={css.itemMain}>
                    <b>{r.reason || "请假申请"}</b>
                    <small>{r.start_time ? dayjs(r.start_time).format("M月D日 HH:mm") : "—"} 至 {r.end_time ? dayjs(r.end_time).format("M月D日 HH:mm") : "—"}</small>
                  </div>
                  <Chip tone={LEAVE_STATUS[r.status].tone}>{LEAVE_STATUS[r.status].zh}</Chip>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="反馈"
          className={css.span4}
          extra={<Button size="sm" kind="accent" onClick={() => nav(`/employee/students/${s.id}/feedback`)}>查看记录 →</Button>}
        >
          {tickets.isPending && <Skeleton h={80} />}
          {tickets.isError && <p className={css.placeholder}>{errMsg(tickets.error, "反馈记录暂时取不到")}</p>}
          {tickets.data && tickets.data.items.length === 0 && <p className={css.placeholder}>还没有反馈记录。</p>}
          {tickets.data && tickets.data.items.length > 0 && (
            <div className={css.list}>
              {tickets.data.items.map((r) => (
                <div key={r.id} className={css.item}>
                  <div className={css.itemMain}>
                    <b>{r.title || (r.content ?? "").slice(0, 30)}</b>
                    <small>{dayjs(r.create_time).format("M月D日")}</small>
                  </div>
                  <Chip tone={TICKET_STATUS[r.status].tone}>{TICKET_STATUS[r.status].zh}</Chip>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {editing && <EditProfile open profile={s} onClose={() => setEditing(false)} />}
      {transferring && <TransferStudent profile={s} actorId={me.id} onClose={() => setTransferring(false)} />}
    </div>
  );
}

/* ---------------- 编辑学籍 ---------------- */

function EditProfile({ open, profile, onClose }: {
  open: boolean;
  profile: Profile;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [f, setF] = useState(() => ({
    student_no: profile.student_no ?? "",
    school: profile.school ?? "",
    major: profile.major ?? "",
    grade: profile.grade ?? "",
    abroad_country: profile.abroad_country ?? "",
    enroll_date: profile.enroll_date ?? "",
    status: profile.status as StudentStatus,
  }));
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));

  const errs: Partial<Record<keyof typeof f, string>> = {};
  if (f.student_no.length > 32) errs.student_no = "学号不超过 32 个字";
  if (f.school.length > 128) errs.school = "院校不超过 128 个字";
  if (f.major.length > 128) errs.major = "专业不超过 128 个字";
  if (f.grade.length > 32) errs.grade = "年级不超过 32 个字";
  if (f.abroad_country.length > 64) errs.abroad_country = "国家不超过 64 个字";
  const show = (k: keyof typeof f) => (tried ? errs[k] : undefined);

  const m = useMutation({
    mutationFn: async () => {
      const data: Record<string, string | number> = {
        student_no: f.student_no.trim(),
        school: f.school.trim(),
        major: f.major.trim(),
        grade: f.grade.trim(),
        abroad_country: f.abroad_country.trim(),
        status: f.status,
      };
      if (f.enroll_date) data.enroll_date = f.enroll_date;
      return (await request<Profile>("updateStudentProfile", {
        path: { student_id: profile.id },
        data,
      })).data;
    },
    onSuccess: () => {
      toast("学籍已更新");
      qc.invalidateQueries({ queryKey: ["student", profile.id] });
      qc.invalidateQueries({ queryKey: ["students", "roster"] });
      close();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const close = () => {
    onClose();
    setTimeout(() => {
      setTried(false);
      m.reset();
    }, 250);
  };
  const submit = () => {
    setTried(true);
    if (Object.keys(errs).length === 0) m.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={close}
      title="编辑学籍"
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button kind="primary" type="submit" form="student-profile-edit" disabled={m.isPending}>
            {m.isPending ? "保存中…" : "保存"}
          </Button>
        </>
      }
    >
      <form id="student-profile-edit" noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="学号">
            <input className={inputCls} maxLength={32} value={f.student_no} onChange={(e) => set({ student_no: e.target.value })} />
            {show("student_no") && <small className={p.small}>{show("student_no")}</small>}
          </Field>
          <Field label="学籍状态">
            <Select value={f.status} onChange={(e) => set({ status: e.target.value as StudentStatus })}>
              {(Object.keys(STUDENT_STATUS) as StudentStatus[]).map((v) => (
                <option key={v} value={v}>{STUDENT_STATUS[v].zh}</option>
              ))}
            </Select>
          </Field>
          <Field label="院校">
            <input className={inputCls} maxLength={128} value={f.school} onChange={(e) => set({ school: e.target.value })} />
          </Field>
          <Field label="专业">
            <input className={inputCls} maxLength={128} value={f.major} onChange={(e) => set({ major: e.target.value })} />
          </Field>
          <Field label="年级">
            <input className={inputCls} maxLength={32} value={f.grade} onChange={(e) => set({ grade: e.target.value })} />
          </Field>
          <Field label="留学国家">
            <input className={inputCls} maxLength={64} value={f.abroad_country} onChange={(e) => set({ abroad_country: e.target.value })} />
          </Field>
          <Field label="入学日期">
            <input className={inputCls} type="date" value={f.enroll_date} onChange={(e) => set({ enroll_date: e.target.value })} />
          </Field>
        </FormGrid>
      </form>
    </Modal>
  );
}

function TransferStudent({ profile, actorId, onClose }: {
  profile: Profile;
  actorId: number;
  onClose: () => void;
}) {
  const [target, setTarget] = useState("");
  const { list } = useStaffNames();
  const qc = useQueryClient();
  const transfer = useMutation({
    mutationFn: () => request("transferStudent", {
      path: { student_id: profile.id },
      data: { class_teacher_id: Number(target) },
    }),
    onSuccess: () => {
      toast("学生已转交");
      qc.invalidateQueries({ queryKey: ["student", profile.id] });
      qc.invalidateQueries({ queryKey: ["students", "roster"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });
  return (
    <Modal open title="转交班主任" onClose={onClose} footer={
      <Button kind="primary" disabled={!target || transfer.isPending} onClick={() => transfer.mutate()}>确认转交</Button>
    }>
      <Field label="新班主任" hint="未处理的关联事项会随学生转交。">
        <Select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">请选择</option>
          {list.filter((u) => u.id !== profile.class_teacher_id && u.id !== actorId).map((u) =>
            <option key={u.id} value={u.id}>{u.name}</option>
          )}
        </Select>
      </Field>
    </Modal>
  );
}
