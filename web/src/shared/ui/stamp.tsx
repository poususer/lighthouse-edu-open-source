import css from "./stamp.module.css";

type Props = {
  label: string;
  sub?: string;
  tone?: "blue" | "red" | "orange" | "navy";
  /** 只在状态刚变化时传 true，让印章「盖下去」。 */
  animate?: boolean;
  rotate?: number;
  size?: "sm" | "md" | "lg";
  className?: string;
};

export function Stamp({ label, sub, tone = "blue", animate = false, rotate = -8, size = "md", className }: Props) {
  return (
    <span
      className={`${css.stamp} ${className ?? ""}`}
      data-tone={tone}
      data-size={size}
      data-animate={animate || undefined}
      style={{ ["--rot" as string]: `${rotate}deg` }}
    >
      <span className={css.label}>{label}</span>
      {sub && <span className={css.sub}>{sub}</span>}
    </span>
  );
}
