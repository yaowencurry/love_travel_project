/** 个人密钥只存在本站独立的 localStorage 键中，绝不合并到档案、草稿或 URL。 */
const storageKey = "travel:deepseek:personal-key";
const invalid = "请填写以 sk- 开头的完整 DeepSeek API Key。";
const blocked = "浏览器无法访问本地存储，请允许存储后重试。";

function validate(value: string) {
  if (!/^sk-[A-Za-z0-9_-]{8,253}$/.test(value)) throw Error(invalid);
  if (!window.isSecureContext) throw Error("请在 HTTPS 页面使用个人密钥。");
  return value;
}

/** 读取异常不能被当成用户已清除密钥，否则一次存储故障就会切回平台付费。 */
function readKey() {
  try {
    const stored = window.localStorage.getItem(storageKey);
    // 旧版密钥原本只授权本标签页使用。要求主动保存才延长保留期，跨标签清除后不复活。
    if (stored !== null) return stored;
    if (window.localStorage.getItem(storageKey + ":configured")) return null;
    return window.sessionStorage.getItem(storageKey);
  } catch {
    throw Error(blocked);
  }
}

export function keyState(): "personal" | "platform" | "unavailable" {
  try {
    const key = readKey();
    if (key === null) return "platform";
    validate(key);
    return "personal";
  } catch {
    return "unavailable";
  }
}

/** 仅返回旧版临时凭据的存在状态。页面不读取或回显密钥。 */
export function temporaryKey() {
  return keyState() === "personal" && window.localStorage.getItem(storageKey) === null;
}

export function persistTemporaryKey() {
  if (!temporaryKey()) throw Error("当前密钥已变更，请重新打开个人中心。");
  configureKey(readKey());
}

export function configureKey(value: string | null) {
  // 空字符串是输入错误。只有明确点击恢复平台密钥才移除当前设置。
  const key = value === null ? null : validate(value.trim());
  try {
    if (key === null) {
      window.localStorage.setItem(storageKey + ":configured", "1");
      window.localStorage.removeItem(storageKey);
    } else {
      window.localStorage.setItem(storageKey, key);
    }
    window.sessionStorage.removeItem(storageKey);
    if (readKey() !== key) throw Error(blocked);
  } catch {
    throw Error(blocked);
  }
}

/** 在用户发起操作时固定本轮凭据。只允许同源模型接口，避免重定向和通用 fetch 泄露密钥。 */
export function modelPost() {
  const value = readKey();
  const key = value === null ? null : validate(value);
  return (path: string, data: object, signal?:AbortSignal) => {
    if (!/^\/api\/(?:agent\/sessions(?:\/context|\/[\w-]+\/messages)?|plans\/[\w-]+\/(?:slot-suggestion|note-import\/preview)|planning\/(?:guide|preview))$/.test(path))
      throw Error("不支持向此地址发送模型请求。");
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (key !== null) headers.Authorization = "Bearer " + key;
    // URL 中只放无敏感数据的模式标记。网关若移除了凭据，服务端必须拒绝本次请求。
    return fetch(path + (key === null ? "" : "?personal=1"), {
      method: "POST", mode: "same-origin", redirect: "error", headers,
      body: JSON.stringify(data), signal,
    });
  };
}
