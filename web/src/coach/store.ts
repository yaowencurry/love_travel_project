import type { LocalProfile, Results, Tool } from "./context";
import { modelPost } from "../modelAccess";
/** 档案只存在同源浏览器内。当前档案与资料一起持久保存。跨页签切换后，旧页面不能把草稿写入新档案。 */
export type Memory = {
  key: string;
  text: string;
  scope: string;
  reason: string;
  source: string;
  weight: number;
  enabled: boolean;
  confirmed: boolean;
  count: number;
  updated: string;
  until: string | null;
};
export type Pick = {
  id: string;
  task: string;
  name: string;
  tags: string[];
  verdict: string;
  reason: string;
};
export type Ticket = {
  place: string;
  state: string;
  day: string;
  slot: string;
  source: string;
  checked: string;
};
export type Profile = {
  name: string;
  entries: Memory[];
  learn: boolean;
  enabled: boolean;
  seen: string[];
  notes: string[];
};
export type Trip = {
  ignore: boolean;
  task: string;
  picks: Pick[];
  tickets: Ticket[];
  strategies: string[];
  constraints: string[];
  events: string[];
  options: { name: string }[];
};
export type Guide = {
  key: string;
  title: string;
  area: string;
  sample: string;
  goal: string;
};
export type Hints = {
  user_context?:Results;
  preferences: string[];
  instructions: string[];
  avoid: string[];
  alternatives: string[];
  feedback: string[];
};
type Reply = {
  message: string;
  profile: Profile;
  trip: Trip;
  action: "save" | "read" | "create" | "delete" | "rename" | "switch" | "close";
  hints: Hints;
};
type RecordLine = LocalProfile;
type Store = { rows: RecordLine[]; rev: number };
const dataKey = "travel:coach:v1",
  tabKey = "travel:active-profile:v1";
export const changed = "travel-profile-change";
export function readShelf() {
  const raw = localStorage.getItem(dataKey);
  const shelf: Store = raw ? JSON.parse(raw) : { rows: [], rev: 0 };
  if (!Array.isArray(shelf.rows) || !Number.isInteger(shelf.rev))
    throw Error("本机档案损坏，已停止写入。");
  // 空字符串代表用户明确退出，不恢复其他标签中的旧版档案。
  const active = localStorage.getItem(tabKey) ?? sessionStorage.getItem(tabKey);
  const current = shelf.rows.find(r => r.profile.name === active);
  return { shelf, current, names: shelf.rows.map((r) => r.profile.name) };
}

// 纯本机管理不读取个人密钥。模型预处理与主请求复用发起时的凭据。
function modelPostForTurn(op:string) {return (op==="turn"||op==="extract")?modelPost():undefined;}

/** 请求只带活动档案和当前行程，不发送其他档案的偏好。切换/删除在响应成功后原子更新本机存储。 */
export async function prepare(
  op: string,
  value: string,
  id: string,
  reply = "",
  replyId = "",
  suggestions?: import("../types").ChatMessage["suggestions"],
  remember=false, post=modelPostForTurn(op),
) {
  const { shelf, current, names } = readShelf();
  // 游客只保留当前标签页内的行程信息，绝不建立长期档案。
  const guestKey = "travel:temporary:" + id;
  const guest =
    !current && op === "turn"
      ? JSON.parse(sessionStorage.getItem(guestKey) || "null")
      : null;
  // 暂停记忆时，服务端只收到本次行程。不能用响应里的空档案覆盖原有内容。
  const suppress =
    op === "turn" &&
    current &&
    (!current.profile.enabled || current.trips[id]?.ignore);
  // 反馈识别及主动提取偏好会调用模型。查看、切换、编辑档案等普通操作不附带密钥。
  const data = {
    op, remember_request:remember,
    value,
    names: ["create", "switch", "activate", "clone", "rename"].includes(op)
      ? names
      : [],
    profile: suppress ? undefined : current?.profile,
    trip: current?.trips[id] ?? guest ?? undefined,
    reply,
    reply_id: replyId,
    suggestions,
  };
  const response = op === "turn" || op === "extract"
    ? await post!("/api/planning/guide", data)
    : await fetch("/api/planning/guide", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
      });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw Error(
      typeof problem?.detail === "string"
        ? problem.detail
        : "暂时不能处理，请检查输入后重试。",
    );
  }
  const outcome: Reply = await response.json();
  const { action, profile, trip } = outcome;
  if (
    !profile ||
    !Array.isArray(profile.entries) ||
    !Array.isArray(trip?.picks) ||
    typeof outcome.message !== "string"
  )
    throw Error("结果不完整，请重试。");
  function commit(target = id, used:Tool[] = []) {
    if (action === "read") return;
    const latest = readShelf();
    if (
      latest.shelf.rev !== shelf.rev ||
      latest.current?.profile.name !== current?.profile.name
    )
      throw Error("其他页面刚刚修改了档案，请重新确认。");
    if (!current && op === "turn") {
      sessionStorage.setItem(
        "travel:temporary:" + target,
        JSON.stringify(trip),
      );
      if (target !== id) sessionStorage.removeItem(guestKey);
      return;
    }
    if (action === "create") shelf.rows.push({ profile, trips: {} });
    else if (action === "delete")
      shelf.rows = shelf.rows.filter((r) => r !== current);
    else if (current && action !== "switch" && action !== "close") {
      if (!suppress) current.profile = profile;
      // “清空记忆”同时清除扩展资料、足迹与使用记录；切换、改名不丢失本人资料。
      if(op==="wipe"){delete current.details;delete current.pendingHistory;delete current.used;}
      if(op==="turn" && !suppress){
        current.used??={};
        current.used[target]=used;
        // 只有开启历史记录时由本人新建的任务才有资格登记，查看、接手共享行程均不登记。
        if(id==="draft" && current.details?.history){
          current.pendingHistory=[target,...(current.pendingHistory??[])].slice(0,40);
        }
      }
      current.trips[target] = trip;
      if (target !== id) delete current.trips[id];
    }
    if (action !== "close" && action !== "switch") {
      shelf.rev++;
      localStorage.setItem(dataKey, JSON.stringify(shelf));
    }
    if (action === "delete" || action === "close")
      localStorage.setItem(tabKey, "");
    else if (action !== "save") localStorage.setItem(tabKey, profile.name);
    window.dispatchEvent(new Event(changed));
  }
  return { outcome, commit };
}

/** 变更只作用于打开的那份档案。跨标签页修订冲突要重新读取，不能覆盖新内容。 */
export function editLocal(revision:number,name:string,mutate:(row:LocalProfile)=>void) {
  const {shelf,current}=readShelf();
  if(!current || shelf.rev!==revision || current.profile.name!==name) throw Error("档案已变更，请重新打开。");
  localStorage.setItem(tabKey,name);
  mutate(current);
  shelf.rev++;
  localStorage.setItem(dataKey,JSON.stringify(shelf));
  window.dispatchEvent(new Event(changed));
}

/** 首次填写直接在本机建立档案，不需要创建账号或将资料交给服务器。 */
export function createLocal(revision:number, row:LocalProfile) {
  const {shelf,current}=readShelf();
  if(current || shelf.rev!==revision || shelf.rows.length>=20 || shelf.rows.some(r=>r.profile.name===row.profile.name))
    throw Error("档案已变更或重名，请重新选择。");
  shelf.rows.push(row);
  shelf.rev++;
  localStorage.setItem(dataKey,JSON.stringify(shelf));
  localStorage.setItem(tabKey,row.profile.name);
  window.dispatchEvent(new Event(changed));
}

/** 在个人中心选择已有档案时不发送任一档案的内容。 */
export function chooseLocal(name:string) {
  const {names}=readShelf();
  if(name && !names.includes(name)) throw Error("找不到本机档案。");
  localStorage.setItem(tabKey,name);
  window.dispatchEvent(new Event(changed));
}
