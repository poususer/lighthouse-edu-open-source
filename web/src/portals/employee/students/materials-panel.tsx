import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { request } from "../../../shared/api-client";
import { MATERIAL_STATUS } from "../../../shared/labels";
import type { S } from "../../../shared/types";
import {
  Button, Card, Checkbox, Chip, ConfirmDialog, errMsg, Field, inputCls, Modal, toast,
} from "../../../shared/ui/kit";
import p from "../../../shared/ui/page.module.css";
import { Skeleton } from "../../../shared/ui/state";
import css from "./materials.module.css";

type Material = S["StudentMaterial"];

const DOWNLOAD_ERROR = "下载失败，请稍后再试";

async function downloadFile(material: Material) {
  const res = await request<Blob>("downloadMaterialFile", {
    path: { material_id: material.id },
    responseType: "blob",
  });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = material.file_name || material.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

/** 员工端学生详情里的申请材料：列清单、审核、作废与下载。 */
export function MaterialsPanel({ studentId }: { studentId: number }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [editing, setEditing] = useState<Material | "new" | null>(null);
  const [returning, setReturning] = useState<Material | null>(null);
  const [confirming, setConfirming] = useState<{ kind: "void" | "delete"; material: Material } | null>(null);
  const [downloading, setDownloading] = useState<number | null>(null);

  const key = ["student", studentId, "materials"];
  const q = useQuery({
    queryKey: key,
    queryFn: async () => (await request<S["StudentMaterialList"]>("listStudentMaterials", {
      path: { student_id: studentId },
    })).data,
  });
  const canManage = q.data?.can_manage ?? false;

  const refresh = () => qc.invalidateQueries({ queryKey: key });

  const reviewReceived = useMutation({
    mutationFn: async (id: number) => (await request<Material>("reviewMaterial", {
      path: { material_id: id }, data: { decision: "received" },
    })).data,
    onSuccess: () => {
      toast("已标记为已收");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const voidOne = useMutation({
    mutationFn: async (id: number) => (await request<Material>("voidMaterial", {
      path: { material_id: id },
    })).data,
    onSuccess: () => {
      toast("材料已作废");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const removeOne = useMutation({
    mutationFn: async (id: number) => {
      await request("deleteMaterial", { path: { material_id: id } });
    },
    onSuccess: () => {
      toast("材料项已删除");
      refresh();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const download = async (m: Material) => {
    setDownloading(m.id);
    try {
      await downloadFile(m);
    } catch (e) {
      toast(errMsg(e, DOWNLOAD_ERROR), "err");
    } finally {
      setDownloading(null);
    }
  };

  // 无材料权限的员工（如经理）只看到空态，不渲染任何写操作入口。
  const status = (q.error as { response?: { status?: number } } | null)?.response?.status;
  if (q.isError && status === 403) {
    return (
      <Card title="申请材料">
        <p className={css.empty}>无权查看该学生的材料。</p>
      </Card>
    );
  }

  return (
    <Card
      title="申请材料"
      extra={canManage && (
        <div className={css.actions}>
          <Button size="sm" onClick={() => setEditing("new")}>新增材料</Button>
          <Button
            size="sm"
            kind="accent"
            onClick={() => nav(`/employee/material-templates?student_id=${studentId}`)}
          >
            使用模板
          </Button>
        </div>
      )}
    >
      {q.isPending && <Skeleton h={80} />}
      {q.isError && <p className={css.empty}>{errMsg(q.error, "材料暂时取不到")}</p>}
      {q.data && q.data.items.length === 0 && <p className={css.empty}>还没有材料项，先为学生列出需要提交的材料。</p>}
      {q.data && q.data.items.length > 0 && (
        <div className={css.list}>
          {q.data.items.map((m) => (
            <div key={m.id} className={css.item}>
              <div className={css.main}>
                <div className={css.titleRow}>
                  <b>{m.name}</b>
                  {m.required && <Chip tone="orange">必需</Chip>}
                  <Chip tone={MATERIAL_STATUS[m.status].tone}>{MATERIAL_STATUS[m.status].zh}</Chip>
                </div>
                {m.description && <small>{m.description}</small>}
                {m.file_name && <small>文件：{m.file_name}</small>}
                {m.review_comment && <small className={css.comment}>审核备注：{m.review_comment}</small>}
                {m.status === "returned" && <small className={css.returnHint}>等待学生重新上传。</small>}
              </div>
              <div className={css.actions}>
                {m.file_name && (
                  <Button size="sm" onClick={() => download(m)} disabled={downloading === m.id}>
                    {downloading === m.id ? "下载中…" : "下载"}
                  </Button>
                )}
                {canManage && m.status === "uploaded" && (
                  <>
                    <Button size="sm" kind="primary" disabled={reviewReceived.isPending}
                      onClick={() => reviewReceived.mutate(m.id)}>已收</Button>
                    <Button size="sm" kind="accent" onClick={() => setReturning(m)}>需补交</Button>
                  </>
                )}
                {canManage && m.status !== "void" && (
                  <>
                    <Button size="sm" onClick={() => setEditing(m)}>编辑</Button>
                    <Button size="sm" kind="danger" disabled={voidOne.isPending}
                      onClick={() => setConfirming({ kind: "void", material: m })}>
                      作废
                    </Button>
                  </>
                )}
                {canManage && m.status === "pending" && (
                  <Button size="sm" kind="danger" disabled={removeOne.isPending}
                    onClick={() => setConfirming({ kind: "delete", material: m })}>
                    删除
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {editing && (
        <MaterialForm
          key={editing === "new" ? "new" : editing.id}
          studentId={studentId}
          material={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
      {returning && (
        <ReturnForm
          key={returning.id}
          material={returning}
          onClose={() => setReturning(null)}
          onDone={refresh}
        />
      )}
      {confirming && (
        <ConfirmDialog
          open
          title={confirming.kind === "delete" ? "删除材料项" : "作废材料项"}
          confirmText={confirming.kind === "delete" ? "确认删除" : "确认作废"}
          onClose={() => setConfirming(null)}
          onConfirm={() => {
            if (confirming.kind === "delete") removeOne.mutate(confirming.material.id);
            else voidOne.mutate(confirming.material.id);
            setConfirming(null);
          }}
        >
          <div className={p.note}>
            {confirming.kind === "delete" ? (
              <>
                <b>确认删除「{confirming.material.name}」？</b>
                <br />
                删除后该材料项会从学生清单中移除，无法恢复。
              </>
            ) : (
              <>
                <b>确认作废「{confirming.material.name}」？</b>
                <br />
                学生端将不再显示为待办，已上传文件与审核记录会保留。
              </>
            )}
          </div>
        </ConfirmDialog>
      )}
    </Card>
  );
}

function MaterialForm({ studentId, material, onClose }: {
  studentId: number;
  material: Material | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState(material?.name ?? "");
  const [description, setDescription] = useState(material?.description ?? "");
  const [required, setRequired] = useState(material?.required ?? true);
  const [tried, setTried] = useState(false);
  const nameError = !name.trim() ? "请填写材料名称" : name.trim().length > 255 ? "名称不超过 255 个字" : null;

  const m = useMutation({
    mutationFn: async () => {
      const data = { name: name.trim(), description: description.trim(), required };
      if (material) {
        return (await request<Material>("updateMaterial", {
          path: { material_id: material.id }, data,
        })).data;
      }
      return (await request<Material>("createStudentMaterial", {
        path: { student_id: studentId }, data,
      })).data;
    },
    onSuccess: () => {
      toast(material ? "材料已更新" : "材料项已新增");
      qc.invalidateQueries({ queryKey: ["student", studentId, "materials"] });
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTried(true);
    if (!nameError) m.mutate();
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={material ? "编辑材料" : "新增材料"}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="material-form" disabled={m.isPending}>
            {m.isPending ? "保存中…" : "保存"}
          </Button>
        </>
      }
    >
      <form id="material-form" className={css.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <Field label="名称">
          <input className={inputCls} maxLength={255} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        {tried && nameError && <small className={css.error}>{nameError}</small>}
        <Field label="说明" hint="可写格式、份数等要求">
          <textarea className={inputCls} rows={3} maxLength={1000} value={description}
            onChange={(e) => setDescription(e.target.value)} />
        </Field>
        <label className={css.check}>
          <Checkbox checked={required} onChange={(e) => setRequired(e.target.checked)} />
          必需材料
        </label>
      </form>
    </Modal>
  );
}

function ReturnForm({ material, onClose, onDone }: {
  material: Material;
  onClose: () => void;
  onDone: () => void;
}) {
  const [comment, setComment] = useState("");
  const [tried, setTried] = useState(false);
  const commentError = comment.trim() ? null : "请填写需要补充的内容";

  const m = useMutation({
    mutationFn: async () => (await request<Material>("reviewMaterial", {
      path: { material_id: material.id },
      data: { decision: "returned", comment: comment.trim() },
    })).data,
    onSuccess: () => {
      toast("已标记为需补交");
      onDone();
      onClose();
    },
    onError: (e) => toast(errMsg(e), "err"),
  });

  const submit = () => {
    setTried(true);
    if (!commentError) m.mutate();
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={`需补交：${material.name}`}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button kind="primary" type="submit" form="material-return-form" disabled={m.isPending}>
            {m.isPending ? "提交中…" : "标记需补交"}
          </Button>
        </>
      }
    >
      <form id="material-return-form" className={css.form} noValidate onSubmit={(e) => (e.preventDefault(), submit())}>
        <Field label="备注" hint="学生端会看到这段说明">
          <textarea className={inputCls} rows={3} maxLength={512} value={comment}
            onChange={(e) => setComment(e.target.value)} />
        </Field>
        {tried && commentError && <small className={css.error}>{commentError}</small>}
      </form>
    </Modal>
  );
}
