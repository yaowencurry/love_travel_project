import * as kit from "./kit";

/** 每项推演声明独立的输入、解释、示例与纯函数。私有输入只保留在当前组件。 */
export type Scenario={
  title:string;
  goal:string;
  labels:string[];
  examples:string[];
  solve:(input:string[], helpers:typeof kit)=>string;
};
export function evaluate(tool:Scenario, fields:string[]) {
  if(fields.length!==tool.labels.length || fields.some(v=>!v.trim()))return {issue:"请补全输入"};
  try {
    const result=tool.solve(fields.map(v=>v.trim()),kit);
    if(!result || /\b(NaN|undefined|Infinity)\b/.test(result))return {issue:"请核对输入范围"};
    return {result};
  }catch(error){
    return {issue:error instanceof Error?error.message:"请核对填写格式"};
  }
}
