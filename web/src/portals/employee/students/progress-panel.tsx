import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useOutletContext } from "react-router-dom";
import { request } from "../../../shared/api-client";
import type { Me } from "../../../shared/auth";
import { dayjs } from "../../../shared/format";
import { STAGES, stageIndex } from "../../../shared/labels";
import type { S } from "../../../shared/types";
import {
  Button, Card, Chip, errMsg, Field, FormGrid, inputCls, Modal, Select, toast,
} from "../../../shared/ui/kit";
import { Skeleton } from "../../../shared/ui/state";
import p from "../../../shared/ui/page.module.css";
import css from "./students.module.css";

type Progress = S["ApplicationProgress"];
type Stage = Progress["stage"];

/** 员工端学生详情的申请进度：新建、推进阶段、改下一步 / 截止日 / 说明。 */
export function ProgressPanel({ studentId }: { studentId: number }) {
  const me = useOutletContext<Me>();
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Progress | null>(null);

  const q = useQuery({
    queryKey: ["student", studentId, "progress"],
    queryFn: async () => (await request<Progress[]>("listStudentProgress", {
      path: { student_id: studentId },
    })).data,
  });

  const canCreate = me.role_code !== "manager" && me.role_code !== "student";
  const canEdit = (a: Progress) =>
    me.role_code === "admin" ||
    me.role_code === "team_leader" ||
    (me.role_code === "employee" && a.handler_id === me.id);

  return (
    <Card
      title="申请进度"
      extra={canCreate && (
        <div className={css.headerActions}>
          <Button size="sm" kind="accent" onClick={() => setCreating(true)}>新建申请</Button>
        </div>
      )}
    >
      {q.isPending && <Skeleton h={80} />}
      {q.isError && <p className={css.placeholder}>{errMsg(q.error, "申请进度暂时取不到")}</p>}
      {q.data && q.data.length === 0 && (
        <p className={css.placeholder}>还没有申请记录。顾问建立申请后会显示在这里。</p>
      )}
      {q.data && q.data.length > 0 && (
        <div className={css.list}>
          {q.data.map((a) => (
            <div key={a.id} className={css.item}>
              <div className={css.itemMain}>
                <b>{a.target_school}{a.target_major ? ` · ${a.target_major}` : ""}</b>
                <small>
                  {STAGES[stageIndex(a.stage)]?.zh}
                  {" · "}下一步 {a.next_action || "暂无"}
                  {" · "}截止 {a.deadline ? dayjs(a.deadline).format("M月D日") : "未设定"}
                </small>
                <small>负责顾问 {a.handler_name || "待分配"}</small>
              </div>
              <div className={css.itemActions}>
                <Chip tone={a.acknowledged ? "green" : "orange"}>
                  {a.acknowledged ? "已知悉" : "待确认"}
                </Chip>
                {canEdit(a) && (
                  <Button size="sm" onClick={() => setEditing(a)}>编辑</Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {(creating || editing) && (
        <ProgressForm
          key={editing?.id ?? "new"}
          studentId={studentId}
          progress={editing}
          open
          onClose={() => {
            setCreating(false);
            setEditing(null);
          }}
        />
      )}
    </Card>
  );
}

function ProgressForm({ studentId, progress, open, onClose }: {
  studentId: number;
  progress: Progress | null;
  open: boolean;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [f, setF] = useState(() => ({
    target_school: progress?.target_school ?? "",
    target_major: progress?.target_major ?? "",
    stage: (progress?.stage ?? "document_prep") as Stage,
    next_action: progress?.next_action ?? "",
    deadline: progress?.deadline ? dayjs(progress.deadline).format("YYYY-MM-DD") : "",
    progress_detail: progress?.progress_detail ?? "",
  }));
  const [tried, setTried] = useState(false);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));

  const m = useMutation({
    mutationFn: async () => {
      const data: Record<string, unknown> = {
        target_school: f.target_school.trim(),
        target_major: f.target_major.trim() || null,
        stage: f.stage,
        next_action: f.next_action.trim() || null,
        deadline: f.deadline || null,
        progress_detail: f.progress_detail.trim() || null,
      };
      if (progress) {
        return (await request<Progress>("updateStudentProgress", {
          path: { progress_id: progress.id }, data,
        })).data;
      }
      return (await request<Progress>("createStudentProgress", {
        path: { student_id: studentId }, data,
      })).data;
    },
    onSuccess: () => {
      toast(progress ? "申请进度已更新" : "申请已建立");
      qc.invalidateQueries({ queryKey: ["student", studentId, "progress"] });
      qc.invalidateQueries({ queryKey: ["student", "progress"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTried(true);
    if (f.target_school.trim()) m.mutate();
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={progress ? "编辑申请进度" : "新建申请"}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="student-progress-form" disabled={m.isPending}>
            {m.isPending ? "保存中…" : "保存"}
          </Button>
        </>
      }
    >
      <form id="student-progress-form" noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <FormGrid>
          <Field label="目标院校">
            <input className={inputCls} maxLength={128} value={f.target_school}
                   onChange={(e) => set({ target_school: e.target.value })} />
            {tried && !f.target_school.trim() && <small className={p.small}>请填写目标院校</small>}
          </Field>
          <Field label="目标专业（选填）">
            <input className={inputCls} maxLength={128} value={f.target_major}
                   onChange={(e) => set({ target_major: e.target.value })} />
          </Field>
          <Field label="阶段">
            <Select value={f.stage}
                    onChange={(e) => set({ stage: e.target.value as Stage })}>
              {STAGES.map((s) => <option key={s.key} value={s.key}>{s.zh}</option>)}
            </Select>
          </Field>
          <Field label="截止日期（选填）">
            <input className={inputCls} type="date" value={f.deadline}
                   onChange={(e) => set({ deadline: e.target.value })} />
          </Field>
          <Field label="下一步（选填）" span={2}>
            <input className={inputCls} maxLength={255} value={f.next_action}
                   onChange={(e) => set({ next_action: e.target.value })} />
          </Field>
          <Field label="进度说明（选填）" span={2}>
            <textarea className={inputCls} rows={3} value={f.progress_detail}
                      onChange={(e) => set({ progress_detail: e.target.value })} />
          </Field>
        </FormGrid>
      </form>
    </Modal>
  );
}
