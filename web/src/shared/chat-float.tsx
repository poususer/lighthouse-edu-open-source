import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ChatFrame, isChatConfigured } from "./chat";
import { getChatMode } from "./chat-mode";
import css from "./chat-float.module.css";

type Props = {
  channel: "site" | "student" | "employee";
  title: string;
  sub: string;
  /** 收起时按钮上的字 */
  label: string;
  /** 首次渲染即展开（例如从旧的 AI 助手页面跳过来） */
  defaultOpen?: boolean;
  /** 手机端底部有 Tab 栏时，气泡与面板整体上移 */
  aboveTabs?: boolean;
  /** 独立 AI 页地址；提供后气泡可切换全屏，并在该页隐藏自身 */
  pagePath?: string;
};

type Pos = { left: number; top: number };

const POS_KEY = "lh.chat.fab.pos";
const MIN_GAP = 8;

function readPos(): Pos | null {
  try {
    const raw = localStorage.getItem(POS_KEY);
    if (!raw) return null;
    const pos = JSON.parse(raw) as Pos;
    return Number.isFinite(pos.left) && Number.isFinite(pos.top) ? pos : null;
  } catch {
    return null;
  }
}

/** 右下角的 AI 助手气泡。首次打开后保持挂载，关闭再打开不丢对话。 */
export function ChatFloat({ channel, title, sub, label, defaultOpen = false, aboveTabs = false, pagePath }: Props) {
  const [open, setOpen] = useState(defaultOpen);
  const [mounted, setMounted] = useState(defaultOpen);
  const [pos, setPos] = useState<Pos | null>(readPos);
  const [dragging, setDragging] = useState(false);
  const fabRef = useRef<HTMLButtonElement>(null);
  const dragRef = useRef<{ id: number; x: number; y: number; left: number; top: number; moved: boolean } | null>(null);
  const suppressClickRef = useRef(false);
  const loc = useLocation();
  const nav = useNavigate();

  useEffect(() => {
    if (!defaultOpen) return;
    setMounted(true);
    setOpen(true);
  }, [defaultOpen]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const clampPos = (next: Pos): Pos => {
    const el = fabRef.current;
    const width = el?.offsetWidth ?? 60;
    const height = el?.offsetHeight ?? 60;
    return {
      left: Math.min(Math.max(MIN_GAP, next.left), Math.max(MIN_GAP, window.innerWidth - width - MIN_GAP)),
      top: Math.min(Math.max(MIN_GAP, next.top), Math.max(MIN_GAP, window.innerHeight - height - MIN_GAP)),
    };
  };

  useLayoutEffect(() => {
    setPos((current) => (current ? clampPos(current) : current));
    const onResize = () => setPos((current) => (current ? clampPos(current) : current));
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const onPage = !!pagePath && loc.pathname === pagePath;
  if (onPage) return null;
  if (!isChatConfigured(channel)) return null;

  const fullPage = () => {
    setOpen(false);
    if (pagePath) nav(pagePath);
  };

  const startDrag = (e: ReactPointerEvent<HTMLButtonElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    dragRef.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      left: rect.left,
      top: rect.top,
      moved: false,
    };
    suppressClickRef.current = false;
    e.currentTarget.setPointerCapture(e.pointerId);
    e.preventDefault();
  };

  const moveDrag = (e: ReactPointerEvent<HTMLButtonElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.id !== e.pointerId) return;
    const dx = e.clientX - drag.x;
    const dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true;
    setDragging(true);
    setPos(clampPos({ left: drag.left + dx, top: drag.top + dy }));
  };

  const endDrag = (e: ReactPointerEvent<HTMLButtonElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.id !== e.pointerId) return;
    dragRef.current = null;
    setDragging(false);
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    if (!drag.moved) return;
    suppressClickRef.current = true;
    const final = clampPos({
      left: drag.left + e.clientX - drag.x,
      top: drag.top + e.clientY - drag.y,
    });
    setPos(final);
    localStorage.setItem(POS_KEY, JSON.stringify(final));
  };

  return (
    <>
      {mounted && (
        <section className={css.panel} hidden={!open} role="dialog" aria-label={title} data-above-tabs={aboveTabs || undefined}>
          <header className={css.head}>
            <div className={css.brand}>
              <span className={css.avatar} aria-hidden>AI</span>
              <span className={css.headText}>
                <span className={css.titleRow}>
                  <b>{title}</b>
                  <i className={css.online} aria-hidden />
                  <span className={css.onlineText}>在线</span>
                </span>
                <small>{sub}</small>
              </span>
            </div>
            <span className={css.headActions}>
              {pagePath && (
                <button className={css.iconBtn} onClick={fullPage} aria-label="全屏打开" title="全屏打开">⛶</button>
              )}
              <button className={`${css.iconBtn} ${css.close}`} onClick={() => setOpen(false)} aria-label="关闭">×</button>
            </span>
          </header>
          <ChatFrame channel={channel} active={open} className={css.frame} />
        </section>
      )}
      {!open && (
        <button
          ref={fabRef}
          className={css.fab}
          data-dragging={dragging || undefined}
          data-above-tabs={aboveTabs || undefined}
          style={pos ? { left: pos.left, top: pos.top, right: "auto", bottom: "auto" } : undefined}
          aria-label={`打开${title}`}
          title="点击打开，按住可拖动"
          onPointerDown={startDrag}
          onPointerMove={moveDrag}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          onClick={() => {
            if (suppressClickRef.current) {
              suppressClickRef.current = false;
              return;
            }
            if (pagePath && getChatMode() === "page") {
              nav(pagePath);
              return;
            }
            setMounted(true);
            setOpen(true);
          }}
        >
          {label}
        </button>
      )}
    </>
  );
}
