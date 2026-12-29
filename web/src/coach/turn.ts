import { message } from "antd";
import type { ChatMessage } from "../types";
import { allowed, emptyDetails, resolveTools, type Plan, type Tool } from "./context";
import type {modelPost} from "../modelAccess";
import { prepare, readShelf } from "./store";

/** 仅在存在档案、推荐或票务反馈时预处理。旧浏览器关掉存储仍可使用原始对话。 */
export async function prepareTurn(
  id: string,
  text: string,
  post:ReturnType<typeof modelPost>, city="", previous?: ChatMessage,
) {
  try {
    if (
      !readShelf().current &&
      !previous?.suggestions?.length &&
      !sessionStorage.getItem("travel:temporary:" + id)
    )
      return;
  } catch {
    return;
  }
  // 预选只发送工具名和当前需求。选完再读取，等待期间换档或撤销授权则放弃本轮读取。
  const start=readShelf();
  const available=allowed(start.current,id,text,city);
  const same=()=>{
    const latest=readShelf();
    return latest.shelf.rev===start.shelf.rev && latest.current?.profile.name===start.current?.profile.name;
  };
  async function select():Promise<Plan>{
    if(!available.length) return {tools:[],keyword:""};
    try{
      const response=await post("/api/agent/sessions/context",{message:text,available});
      if(!response.ok) throw Error();
      const plan:Plan=await response.json();
      if(!Array.isArray(plan.tools)||typeof plan.keyword!=="string") throw Error();
      return {tools:available.filter(t=>plan.tools.includes(t)),keyword:plan.keyword,include_spending:plan.include_spending===true};
    }catch{
      message.warning("暂时无法读取旅行资料，本次按输入规划。");
      return {tools:[],keyword:""};
    }
  }
  async function execute(plan:Plan) {
    if(!same()) throw Error();
    return prepare(
    "turn",
    text,
    id,
    previous?.content.slice(0, 12000),
    previous?.id,
    previous?.suggestions,plan.tools.includes("update_user_memory"),post,
    );
  }
  const timer = setTimeout(
    () =>
      message.loading({
        content: "正在核对旅行偏好和本次反馈…",
        key: "travel-guide",
        duration: 0,
      }),
    450,
  );
  try {
    const plan=await select();
    const { outcome, commit } = await execute(plan);
    if(!same()) throw Error();
    const result=resolveTools(plan,available,start.current?.details??emptyDetails,outcome.hints,id,text,city);
    // 旧推荐器仅负责筛除过期、禁用和范围不匹配的偏好，不再把全部偏好主动塞入主模型。
    outcome.hints.preferences=[];
    const used:Tool[]=plan.tools.filter(t=>t==="update_user_memory"
      ? outcome.message.includes("待确认偏好") : !!result[t]?.length);
    if(Object.keys(result).length) outcome.hints.user_context=result;
    return {
      hints: outcome.hints,
      finish(target: string) {
        // 主对话已成功，不因存储失败重发用户消息。
        try {
          commit(target,used);
          if (outcome.message) message.info(outcome.message);
        } catch {
          message.warning("消息已发出，本机资料有变化，本次反馈未保存。");
        }
      },
    };
  } catch {
    // 服务暂不可用、数据超限时，仅发送当前文字；不能把问题都阻断在预处理步骤。
    message.warning("未能核对本机资料。本次仅发送当前消息，偏好和反馈未更新。");
    return;
  } finally {
    clearTimeout(timer);
    message.destroy("travel-guide");
  }
}
