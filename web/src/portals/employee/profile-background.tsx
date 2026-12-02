import { Facts } from "../../shared/ui/kit";
import p from "../../shared/ui/page.module.css";

const FIELDS = [
  { key: "gender", label: "性别" },
  { key: "age", label: "年龄" },
  { key: "education_level", label: "学历" },
  { key: "intended_country", label: "意向国家" },
  { key: "intended_major", label: "意向专业" },
  { key: "language_score", label: "语言成绩" },
  { key: "budget", label: "预算" },
] as const;

function text(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) return value.map(text).filter(Boolean).join("、");
  if (value && typeof value === "object") return JSON.stringify(value, null, 2);
  return "";
}

function background(value: unknown): Record<string, unknown> | string | null {
  if (typeof value === "string") {
    const raw = value.trim();
    if (!raw) return null;
    try {
      const parsed: unknown = JSON.parse(raw);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return raw;
    }
    return raw;
  }
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return null;
}

export function ProfileBackground({ value, title = "客户背景" }: { value: unknown; title?: string }) {
  const data = background(value);
  if (!data) return null;

  if (typeof data === "string") {
    return (
      <div className={p.stack}>
        <span className={p.muted}>{title}</span>
        <div className={p.note}>{data}</div>
      </div>
    );
  }

  const items: { k: string; v: string; span?: 2 }[] = FIELDS.flatMap(({ key, label }) => {
    const v = text(data[key]);
    return v ? [{ k: label, v }] : [];
  });
  const remark = text(data.remark);
  if (remark) items.push({ k: "背景备注", v: remark, span: 2 });
  if (!items.length) return null;

  return (
    <div className={p.stack}>
      <span className={p.muted}>{title}</span>
      <Facts items={items} />
    </div>
  );
}
