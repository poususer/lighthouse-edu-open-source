import { Navigate } from "react-router-dom";

/** 旧地址跳转到 AI 助手独立页。 */
export function Component() {
  return <Navigate to="/employee/assistant" replace />;
}
