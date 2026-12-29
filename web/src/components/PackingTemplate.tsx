import { useState } from "react";
import { Button } from "antd";
import { appendPackingFile, tidyPackingList } from "../selectors/packingList";

const scenes = [
  {name:"城市漫步",items:["舒适步行鞋","充电线","水杯","雨伞","纸巾","购物袋"]},
  {name:"露营",items:["帐篷","防潮垫","头灯","睡袋","营地灯","垃圾袋","折叠椅"]},
  {name:"海边",items:["泳衣","泳镜","速干毛巾","防水袋","凉鞋","遮阳帽"]},
  {name:"带娃出行",items:["替换衣物","湿巾","围兜","儿童餐具","安抚玩具","绘本"]},
  {name:"摄影",items:["相机","备用电池","存储卡","镜头布","三脚架","读卡器"]},
];

/** 预览时识别列表标记，追加时保留原文。撤回只在用户尚未继续编辑时开放。 */
export function PackingTemplate({draft,append,disabled}:{draft:string;append:(text:string)=>void;disabled:boolean}) {
  const [scene,setScene] = useState(0);
  const [ignored,setIgnored] = useState<string[]>([]);
  const [undo,setUndo] = useState<{before:string;after:string}>();
  const [error,setError] = useState("");
  const existing = new Set(tidyPackingList(draft).split("\n"));
  const candidates = scenes[scene].items.filter(item=>!existing.has(item));
  const selected = candidates.filter(item=>!ignored.includes(item));
  function add() {
    try {
      const after = appendPackingFile(draft,selected.join("\n"));
      setUndo({before:draft,after});
      append(after);
      setError("");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "请检查清单长度。");
    }
  }
  return <details>
    <summary>按活动补充物品</summary>
    <select aria-label="活动场景" value={scene} onChange={event=>{
      setScene(Number(event.target.value));setIgnored([]);setError("");
    }}>{scenes.map((item,index)=><option key={item.name} value={index}>{item.name}</option>)}</select>
    <p className="meta-line">{candidates.length?"已排除同名物品，追加后请核对并保存。":"此场景物品均在清单中。"}</p>
    {candidates.map(item=><label key={item}><input type="checkbox" aria-label={`追加${item}`} checked={!ignored.includes(item)}
      onChange={event=>setIgnored(event.target.checked ? ignored.filter(name=>name!==item) : [...ignored,item])}/>{item} </label>)}
    <div><Button size="small" disabled={disabled || !selected.length} onClick={add}>补到清单草稿</Button>
      {undo && undo.after===draft && <Button type="link" disabled={disabled} onClick={()=>{append(undo.before);setUndo(undefined);}}>撤回模板追加</Button>}
    </div>
    {error && <div role="alert">{error}</div>}
  </details>;
}
