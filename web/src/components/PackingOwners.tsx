import { useState } from "react";
import { Button } from "antd";
import { downloadText } from "../downloadText";

/** 以物品名称分派，不依赖数组位置。只下载所选成员负责的物品，昵称不进入文件或行程。 */
export function PackingOwners({items}:{items:string[]}) {
  const [owners,setOwners] = useState(new Map<string,string>());
  const groups = new Map<string,string[]>();
  // 下载直接取本次未指派的物品，避免暴露成员昵称或混入已分派物品。
  const remaining: string[] = [];
  for (const item of items) {
    const owner = owners.get(item)?.trim();
    if (!owner) {
      remaining.push(item);
      continue;
    }
    groups.set(owner,[...(groups.get(owner) ?? []),item]);
  }
  return <details>
    <summary>分配行李</summary>
    <div className="meta-line">同名合并，关闭行程前请下载个人清单。分工不保存。</div>
    {items.map(item=><div key={item}><label>{item} <input size={8} aria-label={`谁带${item}`}
      placeholder="谁来带" maxLength={16} value={owners.get(item) ?? ""}
      onChange={event=>setOwners(new Map(owners).set(item,event.target.value))}/></label></div>)}
    <div role="status">{remaining.length} 件未分配</div>
    {!!remaining.length && <Button size="small" onClick={() =>
      downloadText("未分配行李.txt",remaining.join("\n"))}>下载未分配清单</Button>}
    {Array.from(groups,([owner,list])=><div key={owner}>
      <Button size="small" onClick={()=>downloadText("个人行李.txt",list.join("\n"))}>下载{owner}的清单</Button> {list.length} 件
    </div>)}
  </details>;
}
