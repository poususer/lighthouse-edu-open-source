import createGlobe from "cobe";
import { useEffect, useRef } from "react";

const CAN: [number, number] = [23.13, 113.26];
/** 问答对里提到的主要目的地。 */
const DEST: [number, number][] = [
  [1.35, 103.82], // 新加坡
  [48.14, 11.58], // 慕尼黑
  [51.51, -0.13], // 伦敦
  [-33.87, 151.21], // 悉尼
  [43.65, -79.38], // 多伦多
  [35.68, 139.69], // 东京
  [52.37, 4.9], // 阿姆斯特丹
];

const toPhi = (lon: number) => Math.PI - ((lon * Math.PI) / 180 - Math.PI / 2);

export function Globe({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    let size = canvas.offsetWidth;
    let phi = toPhi(CAN[1]) + 0.35;
    let drag: number | null = null;
    let vel = 0;
    let raf = 0;

    const globe = createGlobe(canvas, {
      devicePixelRatio: dpr,
      width: size * dpr,
      height: size * dpr,
      phi,
      theta: 0.32,
      dark: 0,
      diffuse: 1.15,
      mapSamples: 20000,
      mapBrightness: 2.4,
      mapBaseBrightness: 0,
      baseColor: [0.86, 0.9, 0.97],
      markerColor: [1, 0.42, 0.17],
      glowColor: [0.93, 0.95, 1],
      opacity: 0.96,
      markerElevation: 0.02,
      markers: [{ location: CAN, size: 0.09 }, ...DEST.map((d) => ({ location: d, size: 0.045, color: [0.12, 0.23, 0.48] as [number, number, number] }))],
      arcs: DEST.map((to) => ({ from: CAN, to })),
      arcColor: [1, 0.42, 0.17],
      arcWidth: 0.6,
      arcHeight: 0.32,
    });

    const loop = () => {
      if (drag === null) {
        vel *= 0.94;
        phi += (reduce ? 0 : 0.0016) + vel;
      }
      globe.update({ phi });
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    canvas.style.opacity = "1";

    const down = (e: PointerEvent) => {
      drag = e.clientX;
      canvas.setPointerCapture(e.pointerId);
      canvas.style.cursor = "grabbing";
    };
    const move = (e: PointerEvent) => {
      if (drag === null) return;
      const dx = e.clientX - drag;
      drag = e.clientX;
      phi += dx / 180;
      vel = dx / 900;
    };
    const up = () => {
      drag = null;
      canvas.style.cursor = "grab";
    };
    const resize = () => {
      size = canvas.offsetWidth;
      globe.update({ width: size * dpr, height: size * dpr });
    };
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    window.addEventListener("resize", resize);
    return () => {
      cancelAnimationFrame(raf);
      globe.destroy();
      window.removeEventListener("resize", resize);
    };
  }, []);

  return (
    <canvas
      ref={ref}
      className={className}
      aria-label="从广州出发：新加坡、德国、英国、澳大利亚、加拿大、日本、荷兰"
      style={{ width: "100%", aspectRatio: "1", cursor: "grab", opacity: 0, transition: "opacity 1.2s ease", touchAction: "pan-y" }}
    />
  );
}
