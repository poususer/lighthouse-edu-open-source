import { Link } from "react-router-dom";
import { SplitFlap } from "./ui/split-flap";
import { Stamp } from "./ui/stamp";
import css from "./forbidden.module.css";

/** 无权限：统一渲染 403，不静默跳转。 */
export function Forbidden() {
  return (
    <main className={css.wrap}>
      <SplitFlap text="无权访问" size="lg" tone="navy" />
      <h1 className={css.title}>这个页面不对当前账号开放</h1>
      <p className={css.hint}>当前账号没有访问这个页面的权限。如果你认为这是误会，请联系管理员。</p>
      <Stamp label="403" sub="无访问权限" tone="red" animate size="lg" className={css.stamp} />
      <Link to="/login" className={css.link}>换个账号登录</Link>
    </main>
  );
}

/** 尚未开放的页面（第 3 步补齐）。 */
export function GatePending({ title }: { title: string }) {
  return (
    <div className={css.pending}>
      <SplitFlap text="即将开放" size="md" />
      <h2 className={css.title}>{title}</h2>
      <p className={css.hint}>这个页面会在下一步开放。</p>
    </div>
  );
}
