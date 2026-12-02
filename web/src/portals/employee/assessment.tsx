import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ChangeEvent } from "react";
import { request } from "../../shared/api-client";
import { dayjs } from "../../shared/format";
import { FOLLOW_TYPE, GENDER } from "../../shared/labels";
import type { S } from "../../shared/types";
import { Button, Chip, Drawer, errMsg, Facts, Field, fileInputCls, inputCls, Segmented, toast, type Tone } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";
import css from "./employee.module.css";

type Profile = S["Profile"];

const RESULT: Record<Profile["match_result"], { zh: string; tone: Tone }> = {
  matched: { zh: "匹配", tone: "green" },
  partial: { zh: "部分匹配", tone: "orange" },
  not_matched: { zh: "不匹配", tone: "muted" },
};

const BACKGROUND_LABELS: Record<string, string> = {
  gender: "性别", age: "年龄", education_level: "学历", intended_country: "意向国家",
  intended_major: "意向专业", language_score: "语言成绩", budget: "预算", remark: "备注",
};

const FILE_LIMIT = 10 * 1024 * 1024;
const TEXT_LIMIT = 65000;

const scoreText = (v?: number | null) => (v == null ? "—" : v.toFixed(1));
const timeText = (v?: string) => (v ? dayjs(v).format("M月D日 HH:mm") : "—");
const sizeText = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.ceil(n / 1024))} KB`);

export function judgeError(e: unknown) {
  const status = (e as { response?: { status?: number } })?.response?.status;
  if (status === 415) return "只支持 PDF / Word / Excel";
  if (status === 413) return "文件超过 10MB";
  if (status === 422) return "文件无法解析，建议换一份含文字的 PDF 或粘贴文本";
  if (status === 503) return "研判服务暂不可用，请稍后重试";
  return errMsg(e);
}

export function leadPrefill(lead: S["LeadDetail"]): string {
  const lines = [
    `姓名：${lead.customer_name}`,
    `联系方式：${lead.contact_info ?? ""}`,
    `性别：${lead.gender ? GENDER[lead.gender] : ""}`,
    `年龄：${lead.age ?? ""}`,
    `学历：${lead.education_level ?? ""}`,
    `意向国家：${lead.intended_country ?? ""}`,
    `意向专业：${lead.intended_major ?? ""}`,
    `背景档案：${lead.background_info ?? ""}`,
  ];
  if (lead.profile_summary) {
    lines.push(`已有研判：${lead.profile_summary.match_reason ?? ""}（匹配产品：${lead.profile_summary.matched_product ?? "未知"}）`);
  }
  const followUps = (lead.follow_ups ?? []).slice(0, 5);
  lines.push("最近跟进记录（仅作研判参考）：");
  if (followUps.length === 0) lines.push("- 暂无");
  for (const item of followUps) {
    const kind = item.follow_type ? FOLLOW_TYPE[item.follow_type] : "跟进";
    const when = item.create_time ? dayjs(item.create_time).format("M月D日") : "";
    lines.push(`- ${when} ${kind}：${item.content}${item.next_plan ? `（下一步：${item.next_plan}）` : ""}`);
  }
  return lines.join("\n");
}

/** 线索详情里的完整研判结果。 */
export function AssessmentDetails({ profile }: { profile: Profile }) {
  const rules = profile.matched_rules ?? [];
  const programs = profile.recommended_programs ?? [];
  const evidence = profile.evidence ?? [];
  const risks = profile.risks ?? [];
  const decisionSource =
    profile.decision_source === "hybrid" ? "规则 + AI"
      : profile.decision_source === "rule_fallback" ? "规则保底" : "—";
  const background = Object.entries(profile.background_info ?? {}).filter(
    ([k, v]) => k !== "customer_name" && k !== "contact_info" && v != null && v !== "",
  );

  return (
    <div className={p.stack}>
      <div className={p.spread}>
        <span className={p.row}>
          <Chip tone={RESULT[profile.match_result].tone}>{RESULT[profile.match_result].zh}</Chip>
          <b>{profile.matched_product || "—"}</b>
          {profile.requires_human_review && <Chip tone="orange">需人工复核</Chip>}
        </span>
        <span className={p.small}>最终分 {scoreText(profile.match_score)}</span>
      </div>

      <Facts items={[
        { k: "规则分", v: scoreText(profile.rule_score) },
        { k: "AI 分", v: scoreText(profile.llm_score) },
        { k: "决策来源", v: decisionSource },
        { k: "研判时间", v: timeText(profile.create_time) },
      ]} />

      <div className={p.stack}>
        <span className={p.muted}>匹配结论</span>
        <div className={p.note}>{profile.match_reason || "—"}</div>
      </div>

      {!!rules.length && (
        <div className={p.stack}>
          <span className={p.muted}>命中规则</span>
          <ul className={css.bullets}>{rules.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}

      {!!evidence.length && (
        <div className={p.stack}>
          <span className={p.muted}>AI 采用的客户证据</span>
          <ul className={css.bullets}>{evidence.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}

      {!!risks.length && (
        <div className={p.stack}>
          <span className={p.muted}>风险与待确认项</span>
          <ul className={css.bullets}>{risks.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}

      {!!programs.length && (
        <div className={p.stack}>
          <span className={p.muted}>推荐专业</span>
          <ul className={css.bullets}>{programs.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}

      {!!background.length && (
        <div className={p.stack}>
          <span className={p.muted}>客户背景</span>
          <Facts items={background.map(([k, v]) => ({ k: BACKGROUND_LABELS[k] ?? k, v: String(v) }))} />
        </div>
      )}
    </div>
  );
}

/** 从线索详情重新发起研判；结果回写当前线索。 */
export function AssessDrawer({ open, onClose, lead, onDone }: {
  open: boolean;
  onClose: () => void;
  lead: S["LeadDetail"];
  onDone: (profile: Profile) => void;
}) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"text" | "file">("text");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [stage, setStage] = useState<"idle" | "upload" | "evaluate">("idle");

  useEffect(() => {
    if (!open) return;
    setMode("text");
    setText(leadPrefill(lead));
    setFile(null);
  }, [open, lead.id]);

  const m = useMutation({
    mutationFn: async () => {
      let body: S["ProfileEvaluateRequest"];
      if (mode === "file") {
        if (!file) throw new Error("请先选择文件");
        setStage("upload");
        const form = new FormData();
        form.append("file", file);
        const uploaded = (await request<S["FileRef"]>("uploadFile", { data: form })).data;
        setStage("evaluate");
        body = { source_type: "file", file_id: uploaded.file_id, lead_id: lead.id };
      } else {
        setStage("evaluate");
        body = { source_type: "text", content: text.trim(), lead_id: lead.id };
      }
      return (await request<Profile>("evaluateProfile", { data: body })).data;
    },
    onSuccess: (profile) => {
      toast("研判完成，结果已回写到线索");
      qc.invalidateQueries({ queryKey: ["lead"] });
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead-profile"] });
      qc.invalidateQueries({ queryKey: ["profiles"] });
      onDone(profile);
      onClose();
    },
    onError: (e) => toast(judgeError(e), "err"),
    onSettled: () => setStage("idle"),
  });

  const pick = (e: ChangeEvent<HTMLInputElement>) => {
    const chosen = e.target.files?.[0] ?? null;
    e.target.value = "";
    if (!chosen) {
      setFile(null);
      return;
    }
    if (!/\.(pdf|docx|xlsx)$/i.test(chosen.name)) {
      setFile(null);
      toast("只支持 PDF / Word / Excel", "err");
      return;
    }
    if (chosen.size > FILE_LIMIT) {
      setFile(null);
      toast("文件超过 10MB", "err");
      return;
    }
    setFile(chosen);
  };

  const overLimit = text.length > TEXT_LIMIT;
  const cannotSubmit = m.isPending || (mode === "text" ? !text.trim() || overLimit : !file);
  const submitText = stage === "upload" ? "上传中…" : stage === "evaluate" ? "研判中…" : "开始研判";

  return (
    <Drawer
      open={open}
      onClose={() => !m.isPending && onClose()}
      title={`研判 · ${lead.customer_name}`}
      sub="结果会回写到这条线索；新线索会推进到已研判，其他阶段保持不变。"
      footer={
        <>
          <Button onClick={onClose} disabled={m.isPending}>取消</Button>
          <Button kind="primary" disabled={cannotSubmit} onClick={() => m.mutate()}>{submitText}</Button>
        </>
      }
    >
      <Segmented<"text" | "file">
        value={mode}
        onChange={setMode}
        options={[{ value: "text", label: "粘贴文本" }, { value: "file", label: "上传文件" }]}
      />
      {mode === "text" ? (
        <Field label="客户资料" hint="已按线索信息预填，可直接修改；最多 65000 字。">
          <textarea className={inputCls} rows={12} value={text} onChange={(e) => setText(e.target.value)} />
          <span className={p.small} style={{ color: overLimit ? "var(--red)" : undefined }}>
            {text.length} / {TEXT_LIMIT}
          </span>
        </Field>
      ) : (
        <Field label="简历或客户资料" hint="支持 PDF / Word / Excel，单个文件不超过 10MB。">
          <input className={`${inputCls} ${fileInputCls}`} type="file" accept=".pdf,.docx,.xlsx" onChange={pick} />
          {file && <span className={p.small}>{file.name} · {sizeText(file.size)}</span>}
        </Field>
      )}
    </Drawer>
  );
}
