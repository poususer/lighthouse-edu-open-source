import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import { request } from "../../../shared/api-client";
import type { Me } from "../../../shared/auth";
import { dayjs } from "../../../shared/format";
import { DEADLINE_STATUS, DEADLINE_TYPE } from "../../../shared/labels";
import type { S } from "../../../shared/types";
import {
  Button, Card, Checkbox, Chip, errMsg, Field, FormGrid, inputCls, Modal, Select, toast,
} from "../../../shared/ui/kit";
import { Skeleton } from "../../../shared/ui/state";
import p from "../../../shared/ui/page.module.css";
import css from "./students.module.css";

type Deadline = S["Deadline"];
type DeadlineType = Deadline["deadline_type"];
type CreateKind = "personal" | "general";

const sourceOf = (d: Deadline) => d.source ?? "personal";
/** 员工端学生详情的学业节点：个人节点、通用 DDL、按学生标完成。 */
export function DeadlinePanel({ studentId }: { studentId: number }) {
  const me = useOutletContext<Me>();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [creating, setCreating] = useState<CreateKind | null>(null);
  const [editing, setEditing] = useState<Deadline | null>(null);

  const q = useQuery({
    queryKey: ["student", studentId, "deadlines"],
    queryFn: async () => (await request<Deadline[]>("listStudentDeadlines", {
      path: { student_id: studentId },
    })).data,
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["student", studentId, "deadlines"] });
    qc.invalidateQueries({ queryKey: ["student", "deadlines"] });
  };

  const complete = useMutation({
    mutationFn: async ({ deadline, done }: { deadline: Deadline; done: boolean }) =>
      (await request<Deadline>("completeStudentDeadline", {
        path: { student_id: studentId, deadline_id: deadline.id },
        data: { done },
      })).data,
    onSuccess: (r) => {
      toast(r.status === "done" ? "已标记完成" : "已恢复为未完成");
      invalidate();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const isAdmin = me.role_code === "admin";
  const isTeacher = me.role_code === "team_leader";
  const canManage = isAdmin || isTeacher;
  const canEdit = (d: Deadline) => isAdmin || (isTeacher && sourceOf(d) === "personal");

  return (
    <Card
      title="学业节点"
      extra={canManage && (
        <div className={css.headerActions}>
          <Button size="sm" onClick={() => setCreating("personal")}>新增节点</Button>
          <Button
            size="sm"
            kind="accent"
            onClick={() => nav(`/employee/deadline-templates?student_id=${studentId}`)}
          >
            使用模板
          </Button>
          {isAdmin && <Button size="sm" onClick={() => setCreating("general")}>通用 DDL</Button>}
        </div>
      )}
    >
      {q.isPending && <Skeleton h={80} />}
      {q.isError && <p className={css.placeholder}>{errMsg(q.error, "学业节点暂时取不到")}</p>}
      {q.data && q.data.length === 0 && <p className={css.placeholder}>还没有学业节点。</p>}
      {q.data && q.data.length > 0 && (
        <div className={css.list}>
          {q.data.map((d) => (
            <div key={d.id} className={css.item}>
              <div className={css.itemMain}>
                <b>{d.title}</b>
                <small>
                  {dayjs(d.deadline).format("YYYY年M月D日 HH:mm")}
                  {" · "}{DEADLINE_TYPE[d.deadline_type]}
                  {d.description ? ` · ${d.description}` : ""}
                </small>
                <small className={css.itemMeta}>
                  <Chip tone={sourceOf(d) === "general" ? "neutral" : "navy"}>
                    {sourceOf(d) === "general" ? "通用 DDL" : "个人节点"}
                  </Chip>
                  <Chip tone={DEADLINE_STATUS[d.status].tone}>{DEADLINE_STATUS[d.status].zh}</Chip>
                  {d.done_time && <span>完成于 {dayjs(d.done_time).format("M月D日")}</span>}
                </small>
              </div>
              <div className={css.itemActions}>
                {canEdit(d) && <Button size="sm" onClick={() => setEditing(d)}>编辑</Button>}
                {canManage && (
                  <Button
                    size="sm"
                    kind={d.status === "done" ? "ghost" : "primary"}
                    disabled={complete.isPending}
                    onClick={() => complete.mutate({ deadline: d, done: d.status !== "done" })}
                  >
                    {d.status === "done" ? "取消完成" : "标记完成"}
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {(creating || editing) && (
        <DeadlineForm
          key={editing?.id ?? creating ?? "new"}
          studentId={studentId}
          deadline={editing}
          general={creating === "general"}
          open
          onClose={() => {
            setCreating(null);
            setEditing(null);
          }}
        />
      )}
    </Card>
  );
}

function DeadlineForm({ studentId, deadline, general, open, onClose }: {
  studentId: number;
  deadline: Deadline | null;
  general: boolean;
  open: boolean;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [f, setF] = useState(() => ({
    title: deadline?.title ?? "",
    deadline_type: (deadline?.deadline_type ?? "application") as DeadlineType,
    deadline: deadline
      ? dayjs(deadline.deadline).format("YYYY-MM-DDTHH:mm")
      : dayjs().add(7, "day").format("YYYY-MM-DDTHH:mm"),
    description: deadline?.description ?? "",
    reminder_days: (deadline?.reminder_days ?? [7, 3, 1]).join(","),
    reminder_enabled: deadline?.reminder_enabled ?? true,
  }));
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));

  const parseDays = () => f.reminder_days
    .split(/[,，\s]+/)
    .map((x) => Number(x))
    .filter((x) => Number.isFinite(x) && x > 0);

  const m = useMutation({
    mutationFn: async () => {
      const data: Record<string, unknown> = {
        title: f.title.trim(),
        deadline_type: f.deadline_type,
        deadline: new Date(f.deadline).toISOString(),
        description: f.description.trim() || null,
      };
      if (!deadline) {
        data.reminder_enabled = f.reminder_enabled;
        data.reminder_days = parseDays();
      } else {
        if (f.reminder_enabled !== (deadline.reminder_enabled ?? true)) {
          data.reminder_enabled = f.reminder_enabled;
        }
        const days = parseDays();
        const original = deadline.reminder_days ?? [7, 3, 1];
        if (days.join(",") !== original.join(",")) data.reminder_days = days;
      }
      if (deadline) {
        return (await request<Deadline>("updateStudentDeadline", {
          path: { deadline_id: deadline.id }, data,
        })).data;
      }
      if (general) {
        return (await request<Deadline>("createGeneralDeadline", { data })).data;
      }
      return (await request<Deadline>("createStudentDeadline", {
        path: { student_id: studentId }, data,
      })).data;
    },
    onSuccess: () => {
      toast(deadline ? "节点已更新" : "节点已建立");
      qc.invalidateQueries({ queryKey: ["student", studentId, "deadlines"] });
      qc.invalidateQueries({ queryKey: ["student", "deadlines"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTried(true);
    if (f.title.trim() && f.deadline) m.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={deadline ? "编辑学业节点" : general ? "新建通用 DDL" : "新建个人节点"}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="student-deadline-form" disabled={m.isPending}>
            {m.isPending ? "保存中…" : "保存"}
          </Button>
        </>
      }
    >
      <form id="student-deadline-form" noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="节点名称">
            <input className={inputCls} maxLength={255} value={f.title}
                   onChange={(e) => set({ title: e.target.value })} />
            {tried && !f.title.trim() && <small className={p.small}>请填写节点名称</small>}
          </Field>
          <Field label="类型">
            <Select value={f.deadline_type}
                    onChange={(e) => set({ deadline_type: e.target.value as DeadlineType })}>
              {(Object.keys(DEADLINE_TYPE) as DeadlineType[]).map((k) => (
                <option key={k} value={k}>{DEADLINE_TYPE[k]}</option>
              ))}
            </Select>
          </Field>
          <Field label="截止时间" span={2}>
            <input className={inputCls} type="datetime-local" value={f.deadline}
                   onChange={(e) => set({ deadline: e.target.value })} />
          </Field>
          <Field label="说明（选填）" span={2}>
            <textarea className={inputCls} rows={3} value={f.description}
                      onChange={(e) => set({ description: e.target.value })} />
          </Field>
          <Field label="提前提醒天数（选填）" hint="用逗号分隔，留空表示不提醒。">
            <input className={inputCls} placeholder="7,3,1" value={f.reminder_days}
                   onChange={(e) => set({ reminder_days: e.target.value })} />
          </Field>
          <Field label="站内提醒">
            <span style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <Checkbox checked={f.reminder_enabled}
                     onChange={(e) => set({ reminder_enabled: e.target.checked })} />
              到期前提醒学生
            </span>
          </Field>
        </FormGrid>
      </form>
    </Modal>
  );
}
