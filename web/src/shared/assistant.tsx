import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ChatFrame } from "./chat";
import { getChatMode, setChatMode, type ChatMode } from "./chat-mode";
import { Button, Drawer } from "./ui/kit";
import css from "./assistant.module.css";

/** 设置点击右下角气泡时的默认打开方式，尺寸与对话头按钮一致。 */
export function ChatModeSwitch() {
  const [mode, setMode] = useState<ChatMode>(() => getChatMode());
  const change = (next: ChatMode) => {
    setMode(next);
    setChatMode(next);
  };
  return (
    <div className={css.modeSwitch} role="group" aria-label="点击气泡时的打开方式">
      <Button size="sm" kind={mode === "bubble" ? "primary" : "ghost"} onClick={() => change("bubble")}>
        气泡
      </Button>
      <Button size="sm" kind={mode === "page" ? "primary" : "ghost"} onClick={() => change("page")}>
        全屏
      </Button>
    </div>
  );
}

/** AI 独立页：对话工作台铺满可用视口，右侧信息在窄屏收进抽屉。 */
export function AssistantLayout({ channel, title, sub, side }: {
  channel: "student" | "employee";
  title: string;
  sub: string;
  side: ReactNode;
}) {
  const nav = useNavigate();
  const rootRef = useRef<HTMLDivElement>(null);
  const [notesOpen, setNotesOpen] = useState(false);
  const [pageHeight, setPageHeight] = useState<number>();

  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const update = () => {
      const main = root.closest("main");
      const bottom = main ? parseFloat(getComputedStyle(main).paddingBottom) || 0 : 0;
      const top = root.getBoundingClientRect().top;
      setPageHeight(Math.max(0, window.innerHeight - top - bottom));
    };
    update();
    window.addEventListener("resize", update);
    const raf = requestAnimationFrame(update);
    return () => {
      window.removeEventListener("resize", update);
      cancelAnimationFrame(raf);
    };
  }, []);

  return (
    <div ref={rootRef} className={css.page} style={pageHeight == null ? undefined : { height: pageHeight }}>
      <div className={css.grid}>
        <section className={css.chat}>
          <header className={css.chatHead}>
            <div className={css.chatIntro}>
              <b>{title}</b>
              <small>{sub}</small>
            </div>
            <div className={css.chatTools}>
              <ChatModeSwitch />
              <Button size="sm" onClick={() => nav(-1)}>返回</Button>
              <span className={css.notesButton}>
                <Button size="sm" onClick={() => setNotesOpen(true)}>须知</Button>
              </span>
              <span className={css.live}><i aria-hidden />在线</span>
            </div>
          </header>
          <div className={css.chatBody}>
            <ChatFrame channel={channel} active className={css.frame} />
          </div>
        </section>
        <aside className={css.side}>{side}</aside>
      </div>
      <Drawer open={notesOpen} onClose={() => setNotesOpen(false)} title="使用说明">
        {side}
      </Drawer>
    </div>
  );
}
