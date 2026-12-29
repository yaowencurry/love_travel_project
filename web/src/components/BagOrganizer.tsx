import { useState } from "react";
import { Button, Input } from "antd";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { downloadText } from "../downloadText";

type List = {items:string[];packed:string[]};
type Notes = ReturnType<typeof useLocalPairs>;

/** 筛选只改变可见行，勾选时保留被隐藏物品的打包记录。 */
export function PackingChecks({items,packed,busy,onPacked}:List & {busy:boolean;onPacked:(items:string[])=>Promise<void>}) {
  const [query,setQuery] = useState("");
  const [remaining,setRemaining] = useState(false);
  const normalize = (value:string)=>value.normalize("NFKC").trim().toLowerCase();
  const shown = items.filter(item=>(!remaining || !packed.includes(item)) && normalize(item).includes(normalize(query)));
  return <>
    <Input allowClear aria-label="查找行李" placeholder="查找行李" size="small" style={{maxWidth:220}}
      value={query} onChange={event=>setQuery(event.target.value)}/>
    <label><input type="checkbox" checked={remaining} onChange={event=>setRemaining(event.target.checked)}/>仅看未打包</label>
    <div className="packing-checks">
      {!shown.length && <span role="status">没有符合条件的物品</span>}
      {shown.map(item=><div key={item}><label>
        <input type="checkbox" checked={packed.includes(item)} disabled={busy} onChange={event=>{
          const next = new Set(packed);
          if (event.target.checked) next.add(item);
          else next.delete(item);
          void onPacked([...next]);
        }}/> {item}
      </label></div>)}
    </div>
  </>;
}

/** 在查找结果中锁定位置，避免改第一个字时当前行就被过滤掉。 */
function Locations({items,values,change}:List & Notes) {
  const [filter,setFilter] = useState("");
  const names = new Set(items.map(item=>values.get(item)?.trim()).filter(Boolean));
  const active = names.has(filter) ? filter : "";
  return <>
    <label>按包查看 <select aria-label="按包查看" value={active} onChange={event=>setFilter(event.target.value)}>
      <option value="">全部行李</option>
      {[...names].map(name=><option key={name}>{name}</option>)}
    </select></label>
    {items.filter(item=>!active || values.get(item)?.trim()===active).map(item=>
      <div key={item}><label>{item} <input aria-label={`${item}放在哪`} size={14} maxLength={32} placeholder="包名或口袋"
        readOnly={!!active} value={values.get(item) ?? ""} onChange={event=>change(item,event.target.value)}/></label></div>)}
    {active && <small>切回全部行李可修改包名。</small>}
  </>;
}

/** 必带标记只是提醒，完成状态始终来自出发清单。 */
function Essentials({items,packed,values,change}:List & Notes) {
  const needed = items.filter(item=>values.has(item));
  const missing = needed.filter(item=>!packed.includes(item));
  return <>
    {items.map(item=><div key={item}><label>
      <input type="checkbox" aria-label={`必带${item}`} checked={values.has(item)}
        onChange={event=>change(item,event.target.checked?"yes":"")}/> {item}{packed.includes(item)?" · 已装包":""}
    </label></div>)}
    <output>{!needed.length?"勾选出发前一定要带的物品":missing.length?`必带还缺 ${missing.length} 项 · ${missing.join("、")}`:"必带物品已装齐"}</output>
  </>;
}

/** 采购和装包分开操作，导出只含还没买的物品。 */
function Shopping({items,values,change}:List & Notes) {
  const wanted = items.filter(item=>values.get(item)==="wanted");
  return <>
    {items.map(item=><div key={item}>
      <label><input type="checkbox" aria-label={`需购买${item}`} checked={values.has(item)}
        onChange={event=>change(item,event.target.checked?"wanted":"")}/> 需购买 · {item} </label>
      {values.has(item) && <label><input type="checkbox" aria-label={`已买${item}`} checked={values.get(item)==="bought"}
        onChange={event=>change(item,event.target.checked?"bought":"wanted")}/> 已买</label>}
    </div>)}
    <Button size="small" disabled={!wanted.length} onClick={()=>downloadText("待采购.txt",wanted.join("\n"))}>下载待采购清单</Button>
  </>;
}

/** 只统计填过计划件数的物品。非法输入时不展示可能误导的部分缺口。 */
function Counts({items,values,change}:List & Notes) {
  const count = (item:string,key:string)=>values.get(`${key}/${item}`) ?? "";
  const invalid = items.some(item=>["need","ready"].some(key=>!/^\d{0,3}$/.test(count(item,key))));
  const missing = items.flatMap(item=>{
    const left = Number(count(item,"need"))-Number(count(item,"ready"));
    return left>0 ? [`${item} × ${left}`] : [];
  });
  return <>
    <small>仅核对填过计划件数的物品，备齐后仍需手动勾选装包。</small>
    {items.map(item=><div key={item}>{item} {["need","ready"].map(key=>{
      const name = key==="need"?"计划件数":"已备件数";
      return <label key={key}>{name}<input aria-label={item+name} size={4} inputMode="numeric" value={count(item,key)}
        onChange={event=>change(`${key}/${item}`,event.target.value)}/></label>;
    })}</div>)}
    {invalid?<div role="alert">件数须为 0 至 999 的整数</div>:<output>{missing.length?`还需准备 · ${missing.join("、")}`:
      items.some(item=>Number(count(item,"need"))>0)?"计划件数已备齐":"请先填写计划件数"}</output>}
  </>;
}

const tools = [
  {name:"按包找物",key:"bags",panel:Locations},
  {name:"必带检查",key:"essentials",panel:Essentials},
  {name:"出发前采购",key:"shopping",panel:Shopping},
  {name:"核对件数",key:"counts",panel:Counts},
];

/** 每项工具有独立存储键，切换模式时保留其它面板的内存记录。 */
export function BagOrganizer({plan,...list}:List & {plan:string}) {
  const [mode,setMode] = useState(0);
  const notes = [useLocalPairs(`travel:bags:${plan}`),useLocalPairs(`travel:essentials:${plan}`),
    useLocalPairs(`travel:shopping:${plan}`),useLocalPairs(`travel:counts:${plan}`)];
  const Panel = tools[mode].panel;
  return <details className="bag-organizer">
    <summary>整理行李</summary>
    <p className="meta-line">按行程和物品名保存在本机，改名后需重新填写，恢复同名会沿用记录。</p>
    <select aria-label="整理方式" value={mode} onChange={event=>setMode(Number(event.target.value))}>
      {tools.map((tool,index)=><option key={tool.key} value={index}>{tool.name}</option>)}
    </select>
    <Panel {...list} {...notes[mode]}/>
    {notes[mode].failed && <div role="alert">无法存取本机记录，离开页面可能丢失更改。</div>}
  </details>;
}

/** 返程新增物品不要求先修改出发清单，购买信息也不写回归档。 */
export function Souvenirs({plan}:{plan:string}) {
  const {values,change,failed} = useLocalPairs(`travel:souvenirs:${plan}`);
  const [raw,setRaw] = useState("");
  const [undo,setUndo] = useState<[string,string]>();
  const name = raw.trim();
  return <details>
    <summary>途中添置</summary>
    <GiftTools plan={plan}/>
    <div className="meta-line">本机记录旅行中多出的物品，返程时单独核对。</div>
    <Input aria-label="途中新增物品" maxLength={80} placeholder="例如伴手礼" value={raw} onChange={event=>setRaw(event.target.value)}/>
    <Button size="small" disabled={!name || values.has(name)} onClick={()=>{change(name,"new");setRaw("");setUndo(undefined);}}>加入返程清单</Button>
    {values.has(name) && <small>该物品已经在清单中。</small>}
    {[...values].map(([item,state])=><div key={item}>
      <label><input type="checkbox" aria-label={`带回${item}`} checked={state==="done"}
        onChange={event=>change(item,event.target.checked?"done":"new")}/> {item}</label>
      <Button type="link" size="small" aria-label={`移除${item}`} onClick={()=>{setUndo([item,state]);change(item,"");}}>移除</Button>
    </div>)}
    {undo && <Button size="small" onClick={()=>{change(...undo);setUndo(undefined);}}>撤回移除</Button>}
    {failed && <div role="alert">无法存取本机记录，离开页面可能丢失更改。</div>}
  </details>;
}
import { GiftTools } from "./GiftTools";
