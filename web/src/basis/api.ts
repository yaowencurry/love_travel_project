import { modelPost } from "../modelAccess";
import { previewWeather } from "./weather";
/** 只有用户点击预览才将草稿发给当前后端。取消或离开输入区时中止请求。 */
export type BasisSignal={title:string;section:string;detail:string;kind:"constraint"|"warning"|"suggestion"|"source"};
function isSignal(item:unknown):item is BasisSignal {
  return !!item && typeof item==="object" && "title" in item && typeof item.title==="string" &&
    "section" in item && typeof item.section==="string" && "detail" in item && typeof item.detail==="string" &&
    "kind" in item && ["constraint","warning","suggestion","source"].includes(String(item.kind));
}
export type PriorBudget={text:string;evidence:string;limit:{scope:"total"|"per_person";amount:number};travelers?:number};
function isBudget(value:unknown):value is PriorBudget{
 if(!value||typeof value!=="object"||!("text" in value)||typeof value.text!=="string"||
    !("evidence" in value)||typeof value.evidence!=="string"||!("limit" in value))return false;
 const limit=value.limit;
 return !!limit&&typeof limit==="object"&&"scope" in limit&&(limit.scope==="total"||limit.scope==="per_person")&&
   "amount" in limit&&Number.isSafeInteger(limit.amount)&&(!("travelers" in value)||Number.isSafeInteger(value.travelers));
}
export async function loadBasis(text:string,signal:AbortSignal,prior?:PriorBudget){
 const response=await modelPost()("/api/planning/preview",{text,include_weather:true,previous_budget:prior},signal);
 if(!response.ok)throw new Error(response.status===422?"文字过长，请分段查看。":"暂时无法读取规划依据，草稿已保留。");
 const data:unknown=await response.json();
 if(!data||typeof data!=="object"||!("signals" in data)||!Array.isArray(data.signals)||!data.signals.every(isSignal))throw new Error("返回内容不完整，请重试。");
 return { budget:"budget" in data&&isBudget(data.budget)?data.budget:undefined, signals: data.signals, weather: previewWeather("weather" in data ? data.weather : undefined) };
}
