/** 服务端只提供可读模板，前端只做纯文本替换，不执行表达式或自动发送。 */
export type Intervention={template:string;label:string;initial:string};

export function buildDraft(action: Intervention, raw: string):string {
  const value=raw.trim();
  if(!action.label)return action.template;
  if(!value || value.length>40 || /[\n\r]/.test(value))return "";
  if(/^\d+$/.test(action.initial) && !/^[1-9]\d{0,6}$/.test(value))return "";
  return action.template.replace("□",()=>value);
}
