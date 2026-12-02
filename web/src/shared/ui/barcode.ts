/** 由种子生成的条形码条纹（CSS 渐变），用于登机牌装饰；相同 id 永远同一图案。 */
export function barcode(seed: number | string, vertical = false) {
  let h = 2166136261;
  for (const ch of String(seed)) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  const stops: string[] = [];
  let x = 0;
  while (x < 100) {
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    const bar = 0.8 + ((h >>> 0) % 4) * 0.7;
    const gap = 0.6 + ((h >>> 8) % 3) * 0.6;
    stops.push(`var(--navy) ${x}% ${Math.min(100, x + bar)}%`, `transparent ${Math.min(100, x + bar)}% ${Math.min(100, x + bar + gap)}%`);
    x += bar + gap;
  }
  return `linear-gradient(${vertical ? "180deg" : "90deg"}, ${stops.join(", ")})`;
}
