import type { ReactNode } from "react";
import css from "./state.module.css";

/** 空状态 / 错误状态。code 是一行小字提示（如「暂无」「加载失败」）。 */
export function BoardState({ code, title, hint, children }: {
  code?: string;
  title: string;
  hint?: string;
  children?: ReactNode;
}) {
  return (
    <div className={css.state}>
      {code && <span className={css.code}>{code}</span>}
      <strong className={css.title}>{title}</strong>
      {hint && <span className={css.hint}>{hint}</span>}
      {children}
    </div>
  );
}

export function Skeleton({ h = 18, w = "100%" }: { h?: number; w?: number | string }) {
  return <span className={css.skeleton} style={{ height: h, width: w }} />;
}
