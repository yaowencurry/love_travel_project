/** 仅记录当日墙上时刻，精度为分钟。跨午夜需分日补记。 */
export const minuteOfDay=(value:string)=>/^([01]\d|2[0-3]):[0-5]\d$/.test(value)?Number(value.slice(0,2))*60+Number(value.slice(3)):NaN;
export function localTime(now:Date) {
  const pad=(value:number)=>String(value).padStart(2,"0");
  return {day:`${now.getFullYear()}-${pad(now.getMonth()+1)}-${pad(now.getDate())}`,time:`${pad(now.getHours())}:${pad(now.getMinutes())}`};
}

/** 时间段按开始时间排序，合并交叉、完全包含和首尾相接的记录，不计空档。 */
export function visitSummary(raw:string[]) {
  const spans=raw.map(value=>value.split("~").map(minuteOfDay)).filter(([start,end])=>end>start).sort((left,right)=>left[0]-right[0]);
  let last=0,minutes=0,sum=0;
  for (const [start,end] of spans) {
    sum+=end-start;
    minutes+=Math.max(0,end-Math.max(last,start));
    last=Math.max(last,end);
  }
  return `已记录 ${spans.length} 项，不重复用时 ${minutes} 分钟，重叠 ${sum-minutes} 分钟`;
}
