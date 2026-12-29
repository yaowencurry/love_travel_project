/** 推演只依赖用户输入。时间按当地钟表分钟计算，跨日显式标注，不猜时区或实时路况。 */
export function check(condition: unknown, message: string): void {
  if (!condition) throw new Error(message);
}
export function num(value: string, low = 0, high = 1e7) {
  const text = String(value).trim();
  check(/^\d+(?:\.\d{1,4})?$/.test(text) && +text >= low && +text <= high,
    "请输入 "+low+" 到 "+high+" 之间的数字，最多四位小数");
  return +text;
}
export function int(value: string, low = 1, high = 10000) {
  const n = num(value,low,high);
  check(Number.isInteger(n),"数量需要是整数");
  return n;
}
/** 金额最多四位小数，先转换为万分之一元，再按半分进位，避免 1.005 × 100 得到 100.499…。 */
export function price(value:string){
  const units=Math.round(num(value)*10000);
  return Math.floor((units+50)/100);
}
export const cash = (c:number) => (Math.round(c)/100).toFixed(2)+" 元";
export const sum = (v:number[]) => v.reduce((a,b)=>a+b,0);
export const round = (n:number) => Math.round(n*100)/100;
/** 控制列表规模，拒绝残缺行。允许全角空格与逗号，避免错列后继续给出结果。 */
export function lines(text:string, min=1, max=80) {
  const rows=text.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
  check(rows.length>=min&&rows.length<=max,"请填写 "+min+" 至 "+max+" 行");
  return rows;
}
export function table(text:string, width:number, min=1) {
  return lines(text,min).map((row,i)=>{
    const cells=row.split(/[\s,，]+/);
    check(cells.length===width&&cells.every(Boolean),"第 "+(i+1)+" 行需要 "+width+" 项，用空格分隔");
    return cells;
  });
}
export function words(s:string) {
  const out=s.trim().split(/[\s、,，]+/).filter(Boolean);
  check(out.length>0 && out.length<=100,"请提供 1 到 100 项");
  return out;
}
export const unique=(a:string[])=>[...new Set(a)];
export function time(value:string) {
  check(/^([01]?\d|2[0-3]):[0-5]\d$/.test(value),"请输入当地时间，例如 09:30");
  const [h,m]=value.split(":").map(Number);
  return h*60+m;
}
export function clock(minutes:number) {
  const m=Math.round(minutes);
  const offset=Math.floor(m/1440);
  const local=m-offset*1440;
  const pad=(n:number)=>String(n).padStart(2,"0");
  return (offset===0?"":offset<0?"提前"+(-offset)+"天 ":"顺延"+offset+"天 ")+pad(Math.floor(local/60))+":"+pad(local%60);
}
/** 将本地公历日期映射为连续整日，避免夏令时跨日出现小数，拒绝无效日期。 */
export function day(s:string) {
  const t=Date.parse(s+"T00:00:00Z");
  check(/^20\d\d-\d\d-\d\d$/.test(s)&&Number.isFinite(t)&&date(t/86400000)===s,"请按 2027-04-06 输入有效日期");
  return t/86400000;
}
export const date=(ordinal:number)=>new Date(ordinal*86400000).toISOString().slice(0,10);
export function first<T>(entries:T[],score:(entry:T)=>number) {
  check(entries.length>0,"暂无符合条件的选项，请放宽限制");
  return entries.reduce((a,b)=>score(b)<score(a)?b:a);
}
