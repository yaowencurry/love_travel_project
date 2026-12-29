import { useState } from "react";
import { Button, Checkbox, Input } from "antd";

const missions = [
  "找一扇特别的窗，拍下它框住的风景。",
  "找三样同色的小物，给今天取个颜色名。",
  "停一分钟，记下最远和最近的两种声音。",
  "从当地招牌里找一个有意思的字。",
  "收集三种形状的影子，拼成一组照片。",
  "找到一处地图上没标注的小风景，给它起名。",
];
const questions = [
  "今天哪一刻让你忘了看手机？",
  "如果只能带走一种味道，你会选什么？",
  "今天遇到的哪个小意外值得再来一次？",
  "给明年来这里的自己留一句什么话？",
  "今天听到的哪句话最想转述给朋友？",
  "如果今天是一部电影，最后一个镜头是什么？",
];

/** 排除当前项再抽取，连续换题不会原地不动。 */
function draw(pool:string[], current:string) {
  const options = pool.filter(item => item !== current);
  return options[Math.floor(Math.random()*options.length)];
}

/** 存储题目原文，后续调整题库顺序也不会改变已完成的挑战。 */
export function TravelMission({storageKey}:{storageKey:string}) {
  const [mission,setMission] = useState(() => {
    try {
      const saved = localStorage.getItem(storageKey) ?? "";
      return {title:saved.slice(1),done:saved.startsWith("1"),failed:false};
    } catch {
      return {title:"",done:false,failed:true};
    }
  });
  function save(title:string,done:boolean) {
    try {
      if (title) localStorage.setItem(storageKey,(done?"1":"0")+title);
      else localStorage.removeItem(storageKey);
      setMission({title,done,failed:false});
    } catch {
      setMission({title,done,failed:true});
    }
  }
  return <div className="travel-mission">
    {mission.title && <>
      <strong>{mission.title}</strong>
      <Checkbox checked={mission.done} onChange={event=>save(mission.title,event.target.checked)}>挑战完成</Checkbox>
    </>}
    {!mission.done && <Button size="small" onClick={()=>save(draw(missions,mission.title),false)}>
      {mission.title?"换个挑战":"抽一个旅途挑战"}
    </Button>}
    {mission.title && !mission.done && <Button type="link" size="small" onClick={()=>save("",false)}>放下挑战</Button>}
    {mission.failed && <span role="alert">无法存取本机挑战，切换日期可能丢失。</span>}
  </div>;
}

/** 先预览再写入，复用日记的撤回记录，不截断用户正文。 */
export function DiaryInspire({text,append}:{text:string;append:(value:string)=>void}) {
  const [hint,setHint] = useState("");
  const next = [text,hint].filter(Boolean).join("\n")+"\n";
  return <div className="diary-inspire">
    {hint && <strong>{hint}</strong>}
    <Button size="small" onClick={()=>setHint(draw(questions,hint))}>{hint?"换个问题":"给我写作灵感"}</Button>
    {hint && <>
      <Button size="small" disabled={next.length>4000} onClick={()=>append(next)}>写下这个问题</Button>
      {next.length>4000 && <span role="status">加上问题后超过 4000 字。</span>}
      <Button type="link" size="small" onClick={()=>setHint("")}>收起灵感</Button>
    </>}
  </div>;
}

/** 搜索只访问当前行程的正文，编辑后立即重算，跳转时保留查询方便逐条查看。 */
export function DiarySearch({notes,select}:{notes:Map<number,string>;select:(day:number)=>void}) {
  const [query,setQuery] = useState("");
  const keyword = query.trim().toLowerCase();
  const matches = keyword ? Array.from(notes).flatMap(([day,text])=>{
    const index = text.toLowerCase().indexOf(keyword);
    if (index<0) return [];
    const start = Math.max(0,index-10);
    return [<Button key={day} size="small" type="link" onClick={()=>select(day)}>
      第 {day} 天 · {start?"…":""}{text.slice(start,start+24)}{text.length>start+24?"…":""}
    </Button>];
  }) : [];
  return <div className="diary-search">
    <Input size="small" allowClear aria-label="搜索整趟日记" placeholder="搜索整趟日记" value={query} onChange={event=>setQuery(event.target.value)}/>
    {keyword && (matches.length ? matches : <span role="status">没有匹配的日记</span>)}
  </div>;
}
