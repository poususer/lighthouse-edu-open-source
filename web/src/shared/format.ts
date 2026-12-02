import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import { useEffect, useRef, useState } from "react";

dayjs.locale("zh-cn");

export { dayjs };

export const hhmm = (v: string | Date) => dayjs(v).format("HH:mm");

export const money = (v?: number | null) =>
  v == null ? null : v >= 10000 ? `${(v / 10000).toFixed(v % 10000 ? 1 : 0)} 万` : `${v.toLocaleString("zh-CN")} 元`;

/** 距离现在的天数（向下取整到自然日）。 */
export const daysUntil = (v: string) => dayjs(v).startOf("day").diff(dayjs().startOf("day"), "day");

/** 元素进入视口后变为 true，只触发一次。 */
export function useInView<T extends Element>(margin = "0px 0px -15% 0px") {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setSeen(true), { rootMargin: margin });
    io.observe(el);
    return () => io.disconnect();
  }, [margin, seen]);
  return [ref, seen] as const;
}

/** 实时时钟，每 15 秒刷新。 */
export function useClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(t);
  }, []);
  return now;
}
