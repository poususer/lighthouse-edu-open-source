import { useState } from "react";
import { Link } from "react-router-dom";
import { useInView } from "../../shared/format";
import { SplitFlap } from "../../shared/ui/split-flap";
import { ChatFloat } from "../../shared/chat-float";
import { Courses } from "./courses";
import { Events } from "./events";
import { Globe } from "./globe";
import css from "./site.module.css";

/** 首屏的三个方向：文案全部来自《公司问答对》。 */
const ROUTES = [
  { city: "新加坡", line: "定向培养 · 本科 / 本硕连读", note: "第三年公费 0 学费", filter: "新加坡" },
  { city: "德国", line: "双元制 · 企业实训 + 职业学校", note: "考取 IHK/HWK 职业资格证书", filter: "德国" },
  { city: "全球", line: "国际留学 · 数百所合作院校", note: "签证通过率保持 98% 以上", filter: "全球院校" },
];

const FACTS = [
  { v: "98%", k: "连续保持的签证通过率", s: "国际留学全流程服务" },
  { v: "1年", k: "国外名校本科升硕士", s: "国内同等路径需要 2–3 年" },
  { v: "0元", k: "新加坡第三年学费", s: "定向培养项目公费留学" },
  { v: "100%", k: "就业班实习后推荐就业", s: "新加坡酒店 / 航空运营" },
];

export function Component() {
  const [line, setLine] = useState<string | null>(null);

  const go = (filter: string | null) => {
    setLine(filter);
    document.getElementById("courses")?.scrollIntoView({ behavior: "smooth" });
  };

  return (
    <div className={css.site}>
      <header className={css.bar}>
        <a href="#hero" className={css.brand}>
          <span className={css.brandMark}>粤</span>
          <span>
            <b>粤教服务</b>
            <small>广东教育国际交流服务中心旗下</small>
          </span>
        </a>
        <nav className={css.nav}>
          <a href="#hero">定位</a>
          <a href="#courses">课程</a>
          <a href="#events">活动</a>
          <a href="#contact">联系</a>
        </nav>
        <Link to="/login" className={css.login}>登录</Link>
      </header>

      <section id="hero" className={css.hero}>
        <div className={css.heroGrid}>
          <div className={css.heroText}>
            <p className={css.kicker}>国际教育 · 双元制 · 学历提升 · 国际留学 · 国际研学</p>
            <h1 className={css.headline}>
              每一次出发，
              <br />
              都有人<em>替你安排妥当</em>。
            </h1>
            <p className={css.lead}>
              从院校匹配、申请材料到签证和落地，全程有人陪你走完。
            </p>

            <div className={css.routes}>
              {ROUTES.map((r, i) => (
                <button key={r.city} className={css.routeRow} onClick={() => go(r.filter)}>
                  <SplitFlap text={r.city} size="lg" tone={i === 0 ? "accent" : "light"} delay={300 + i * 260} />
                  <span className={css.routeLine}>
                    <b>{r.line}</b>
                    <small>{r.note}</small>
                  </span>
                  <span className={css.routeGo} aria-hidden>→</span>
                </button>
              ))}
            </div>

            <div className={css.ctas}>
              <button className={css.ctaLine} onClick={() => go("新加坡")}>新加坡定向培养</button>
              <button className={css.ctaLine} onClick={() => go("德国")}>德国双元制</button>
              <a href="#events" className={css.ctaMain}>预约咨询</a>
            </div>
          </div>

          <div className={css.globeWrap}>
            <Globe />
            <span className={css.globeTag}>从广州出发 · 可拖动地球</span>
          </div>
        </div>
      </section>

      <Facts />

      <Courses line={line} onLine={setLine} />

      <Events />

      <footer id="contact" className={css.footer}>
        <div className={css.footTop}>
          <div>
            <p className={css.footKicker}>联系我们</p>
            <h2>广东省教育服务有限公司</h2>
            <p className={css.footSub}>
              简称「粤教服务」。2024 年 3 月划转至广东教育国际交流服务中心有限公司（粤教国际）。
              主营国际教育、智慧教育、素质教育和实体教育。
            </p>
          </div>
          <div className={css.footCols}>
            <div>
              <p className={css.footKicker}>事业部</p>
              <ul>
                <li>双元制事业部</li>
                <li>智能装备事业部</li>
                <li>课后服务事业部</li>
                <li>研学服务事业部</li>
                <li>科技赛事事业部</li>
              </ul>
            </div>
            <div>
              <p className={css.footKicker}>国际教育</p>
              <ul>
                <li>双元制教育</li>
                <li>学历提升项目</li>
                <li>国际留学项目</li>
                <li>国际研学项目</li>
              </ul>
            </div>
          </div>
        </div>
        <div className={css.footMarquee} aria-hidden>
          <span>新加坡 · 慕尼黑 · 伦敦 · 悉尼 · 多伦多 · 东京 · 阿姆斯特丹 · </span>
          <span>新加坡 · 慕尼黑 · 伦敦 · 悉尼 · 多伦多 · 东京 · 阿姆斯特丹 · </span>
        </div>
      </footer>
      <ChatFloat channel="site" title="在线咨询" sub="AI 助手为你解答课程、留学与报名问题" label="咨询" />
    </div>
  );
}

function Facts() {
  const [ref, seen] = useInView<HTMLDivElement>();
  return (
    <section className={css.facts} ref={ref} aria-label="关键数字">
      {FACTS.map((f, i) => (
        <div key={f.k} className={css.fact}>
          <SplitFlap text={seen ? f.v : ""} length={f.v.length} size="xl" tone={i === 0 ? "navy" : "light"} delay={i * 180} stagger={60} />
          <b>{f.k}</b>
          <small>{f.s}</small>
        </div>
      ))}
    </section>
  );
}
