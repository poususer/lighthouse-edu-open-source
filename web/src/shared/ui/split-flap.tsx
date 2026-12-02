import { useEffect, useRef, useState } from "react";
import css from "./split-flap.module.css";

const LATIN = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
const CJK = /[　-鿿＀-￯]/;
const reduced = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

function Cell({ char, delay, pool }: { char: string; delay: number; pool: string }) {
  const [state, setState] = useState({ shown: " ", prev: " ", n: 0 });
  const timer = useRef<number>();

  useEffect(() => {
    if (reduced()) {
      setState((s) => ({ shown: char, prev: char, n: s.n }));
      return;
    }
    const source = CJK.test(char) ? pool : LATIN;
    const steps = 3 + Math.floor(Math.random() * 6);
    let i = 0;
    const tick = () => {
      i += 1;
      const next = i >= steps ? char : source[Math.floor(Math.random() * source.length)];
      setState((s) => ({ shown: next, prev: s.shown, n: s.n + 1 }));
      if (i < steps) timer.current = window.setTimeout(tick, 62);
    };
    timer.current = window.setTimeout(tick, delay);
    return () => window.clearTimeout(timer.current);
  }, [char, delay, pool]);

  const wide = CJK.test(char);
  return (
    <span className={css.cell} data-wide={wide || undefined} aria-hidden>
      <span className={`${css.half} ${css.top}`}><span>{state.shown}</span></span>
      <span className={`${css.half} ${css.bottom}`}><span>{state.prev}</span></span>
      {state.n > 0 && (
        <>
          <span key={`t${state.n}`} className={`${css.half} ${css.top} ${css.flapTop}`}><span>{state.prev}</span></span>
          <span key={`b${state.n}`} className={`${css.half} ${css.bottom} ${css.flapBottom}`}><span>{state.shown}</span></span>
        </>
      )}
    </span>
  );
}

type Props = {
  text: string;
  /** 固定格数，不足补空格，超出截断。 */
  length?: number;
  size?: "sm" | "md" | "lg" | "xl";
  tone?: "light" | "accent" | "navy";
  /** 每格开始翻动的间隔（毫秒）。 */
  stagger?: number;
  delay?: number;
  className?: string;
};

export function SplitFlap({ text, length, size = "md", tone = "light", stagger = 38, delay = 0, className }: Props) {
  const chars = Array.from(length ? text.padEnd(length).slice(0, length) : text);
  const pool = Array.from(new Set([...chars.filter((c) => CJK.test(c)), ..."粤教国际留学课程新德"])).join("");
  return (
    <span className={`${css.flap} ${className ?? ""}`} data-size={size} data-tone={tone} role="text" aria-label={text.trim()}>
      {chars.map((c, i) => (
        <Cell key={i} char={c.toUpperCase()} delay={delay + i * stagger} pool={pool} />
      ))}
    </span>
  );
}
