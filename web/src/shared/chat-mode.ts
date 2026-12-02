export type ChatMode = "bubble" | "page";

const KEY = "lh.chat.enter";

/** 点击气泡时的默认打开方式，记在该浏览器上。 */
export function getChatMode(): ChatMode {
  return localStorage.getItem(KEY) === "page" ? "page" : "bubble";
}

export function setChatMode(mode: ChatMode) {
  localStorage.setItem(KEY, mode);
}
