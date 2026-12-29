import { offlineCardStyle, parsePreference } from "../theme/appearance";
import { useState } from "react";
import { Button, Popconfirm } from "antd";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { giftRows, giftTotals, type Gift } from "../selectors/gifts";
import { mealPrice, money } from "../selectors/meals";
import { downloadText } from "../downloadText";

const empty={who:"",name:"",count:"1",price:""};
const giftKey=(item:Gift)=>JSON.stringify([item.who,item.name]);

/** 祝福仅临时输入。通过文本节点构造可打印小卡，不携带价格、其他人或远程资源。 */
function GiftCard({item}:{item:Gift}) {
  const [wish,type]=useState("");
  function download() {
    const card=document.createElement("main");
    for (const text of [`致 ${item.who}`,item.name,wish]) {
      const line=document.createElement("p");
      line.textContent=text;
      card.append(line);
    }
    downloadText("旅行礼物卡.html",`<!doctype html><html lang="zh"><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>旅行礼物卡</title>
      <style>main{margin:10vh auto;max-width:26rem;padding:2rem;border:2px solid #386858;color:#23493d;background:#fffdf4;
      white-space:pre-wrap;overflow-wrap:anywhere}p:nth-child(2){font:2rem serif}${offlineCardStyle(parsePreference(document.documentElement.dataset.preference))}</style>${card.outerHTML}</html>`,"text/html");
  }
  return <div>
    <input placeholder="临时祝福，选填" aria-label={`${item.who}的${item.name}祝福`} maxLength={180} value={wish} onChange={event=>type(event.target.value)}/>
    <Button size="small" onClick={download}>下载礼物卡</Button>
  </div>;
}

/** 送出必须先购买。编辑重命名时两键一起写，避免把同一份礼物算两次。 */
export function GiftTools({plan}:{plan:string}) {
  const {values,change,changeMany,failed}=useLocalPairs(`travel:gifts:${plan}`);
  const [draft,edit]=useState(empty);
  const [original,select]=useState<Gift>();
  const [pending,filter]=useState(false);
  const [limit,setLimit]=useState(values.get("budget")||"");
  const gifts=giftRows(values);
  const {total,bought,need}=giftTotals(gifts);
  const remaining=mealPrice(values.get("budget")||"")-total;
  const item:Gift={who:draft.who.trim(),name:draft.name.trim(),count:+draft.count,price:mealPrice(draft.price),
    bought:original?.bought??false,sent:original?.sent??false};
  const key=giftKey(item);
  const duplicate=values.has(key) && (!original || giftKey(original)!==key);
  const valid=item.who && item.name && /^[1-9]\d{0,2}$/.test(draft.count) && draft.price.trim() && item.price<=1e8 && !duplicate;
  function start(gift?:Gift) {
    select(gift);
    edit(gift?{who:gift.who,name:gift.name,count:String(gift.count),price:money(gift.price)}:empty);
  }
  function save() {
    const entries:[string,string][]=[];
    if (original) entries.push([giftKey(original),""]);
    entries.push([key,JSON.stringify(item)]);
    changeMany(entries);
    start();filter(false);
  }
  return <details className="gift-tools">
    <summary>伴手礼计划</summary>
    <p>仅在本机保存，按人记录，采购合并同名礼物。每份填 0 至 100 万元，最多两位小数。</p>
    {failed && <p role="alert">本机存储异常，离开后可能丢失更改。</p>}
    <div className="guide-form">
      {Object.entries({who:"收礼人",name:"礼物名称",count:"礼物份数",price:"每份金额"}).map(([key,label])=>
        <label key={key}>{label}<input maxLength={40} value={draft[key as keyof typeof draft]} onChange={event=>edit({...draft,[key]:event.target.value})}/></label>)}
      <Button disabled={!valid} onClick={save}>{original?"保存修改":"添加礼物"}</Button>
      {original && <Button onClick={()=>start()}>取消修改</Button>}
      {duplicate && <small>已有这份礼物，请直接修改份数</small>}
    </div>
    <label>礼物总预算<input inputMode="decimal" placeholder="元，留空清除" value={limit} onChange={event=>setLimit(event.target.value)}/></label>
    <Button disabled={!Number.isFinite(mealPrice(limit))} onClick={()=>change("budget",limit.trim())}>保存额度</Button>
    <p>计划 {money(total)} 元，已购 {money(bought)} 元{values.has("budget") && `，${remaining<0?"超出":"剩余"} ${money(Math.abs(remaining))} 元`}</p>
    <p>待购 · {[...need].map(([name,count])=>`${name}共 ${count} 份`).join("、")||"无"}</p>
    <label><input type="checkbox" checked={pending} onChange={event=>filter(event.target.checked)}/>只看未送</label>
    {gifts.filter(gift=>!pending||!gift.sent).map(gift=>{
      const id=giftKey(gift);
      const update=(patch:Partial<Gift>)=>change(id,JSON.stringify({...gift,...patch}));
      return <article key={id}>
        <strong>{gift.who} · {gift.name} × {gift.count}</strong> {money(gift.count*gift.price)} 元
        <div>{(["bought","sent"] as const).map(status=>{
          const label=status==="bought"?"已购":"已送";
          return <label key={status}><input type="checkbox" checked={gift[status]} aria-label={`${gift.who}的${gift.name}${label}`}
            disabled={!!original || (status==="bought"?gift.sent:!gift.bought)} onChange={event=>update({[status]:event.target.checked})}/>{label}</label>;
        })}</div>
        <Button size="small" disabled={!!original} onClick={()=>start(gift)}>修改礼物</Button>
        <Popconfirm title={`删除送给${gift.who}的${gift.name}？`} onConfirm={()=>change(id,"")}>
          <Button size="small" disabled={!!original}>删除礼物</Button>
        </Popconfirm>
        <GiftCard item={gift}/>
      </article>;
    })}
  </details>;
}
