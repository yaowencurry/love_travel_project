import { useState } from "react";
import { Button } from "antd";
import { emptyView, ledgerAmount, ledgerView, orders, validView } from "../selectors/ledgerView";
import type { LedgerView } from "../selectors/ledgerView";
import type { ActualExpense } from "../types";

type Options = {view:LedgerView;change:(value:LedgerView)=>void};

/** 常用筛选需主动恢复，不在下一次打开时悄悄隐藏其他行。 */
function FavoriteView({view,change,storageKey,disabled}:Options & {storageKey:string;disabled:boolean}) {
  const [saved,setSaved] = useState(()=>{
    try {
      const value:unknown = JSON.parse(localStorage.getItem(storageKey) ?? "null");
      return validView(value) ? value : null;
    } catch {return null;}
  });
  const [failed,setFailed] = useState(false);
  function remember(next:LedgerView|null) {
    try {
      if (next) localStorage.setItem(storageKey,JSON.stringify(next));
      else localStorage.removeItem(storageKey);
      setSaved(next);
      setFailed(false);
    } catch {setFailed(true);}
  }
  return <>
    <div className="meta-line">每趟行程在本机保留一组条件，含搜索词。再次记住会替换原条件。</div>
    <Button size="small" disabled={disabled} onClick={()=>remember(view)}>记住当前筛选</Button>
    {saved && <>
      <Button size="small" onClick={()=>change(saved)}>恢复常用筛选</Button>
      <Button type="link" size="small" onClick={()=>remember(null)}>忘记常用筛选</Button>
    </>}
    {failed && <div role="alert">本机筛选未能更新，请检查浏览器存储权限。</div>}
  </>;
}

/** 逐笔勾选只存在当前抽屉，按原账本序号对账，不因展示顺序改变而错配。 */
function Reconcile({entries}:{entries:ActualExpense[]}) {
  const [raw,setRaw] = useState("");
  const [checked,setChecked] = useState(new Set<number>());
  const total = entries.reduce((sum,row,index)=>sum+(checked.has(index)?row.cents:0),0);
  const difference = total-ledgerAmount(raw);
  return <details>
    <summary>逐笔对账</summary>
    <p className="meta-line">对照整本账，勾选在账单上找到的交易。账本变化或关闭后需重选。</p>
    <label>账单总额（元）<input inputMode="decimal" value={raw} onChange={event=>setRaw(event.target.value)}/></label>
    {entries.map((row,index)=><div key={index}><label>
      <input type="checkbox" aria-label={`已核第 ${index+1} 笔`} checked={checked.has(index)} onChange={event=>{
        const next = new Set(checked);
        if (event.target.checked) next.add(index);
        else next.delete(index);
        setChecked(next);
      }}/> 第 {index+1} 笔 · {row.spent_on || "未填日期"} · {row.label} · {(row.cents/100).toFixed(2)} 元
    </label></div>)}
    <output>已核 {checked.size}/{entries.length} 笔 · {(total/100).toFixed(2)} 元 · {!raw.trim() ? "请填账单总额" :
      !Number.isFinite(difference) ? "总额须在 0 至 1 亿元之间，最多两位小数" : !difference ? "金额相符" :
      `${difference>0?"多出":"还差"} ${(Math.abs(difference)/100).toFixed(2)} 元`}</output>
    <Button size="small" type="link" onClick={()=>setChecked(new Set())}>清空核对勾选</Button>
  </details>;
}

export function LedgerTools({view,change,entries,categories,result,id}:Options & {
  entries:ActualExpense[];categories:Record<string,string>;result:ReturnType<typeof ledgerView>;id:string;
}) {
  const fields = [
    ["start","消费起日","date"],["end","消费止日","date"],
    ["minimum","最低金额","text"],["maximum","最高金额","text"],
  ] as const;
  return <details className="ledger-tools">
    <summary>筛选与核账{result.active?" · 已筛选":""}</summary>
    <div className="cost-fields">
      {fields.map(([key,name,type])=><label key={key}>{name}
        <input type={type} inputMode={type==="text"?"decimal":undefined} value={view[key]} onChange={event=>change({...view,[key]:event.target.value})}/>
      </label>)}
      <label>筛选类别<select aria-label="筛选类别" value={view.category} onChange={event=>change({...view,category:event.target.value})}>
        <option value="">全部类别</option>
        {Object.entries(categories).map(([key,label])=><option key={key} value={key}>{label}</option>)}
      </select></label>
      <label>明细顺序<select aria-label="明细顺序" value={view.order} onChange={event=>change({...view,order:event.target.value})}>
        {orders.map(order=><option key={order}>{order}</option>)}
      </select></label>
    </div>
    <div className="meta-line">含首尾两日和金额边界。限定日期时排除未填日期的支出。</div>
    {result.error && <div role="alert">{result.error}</div>}
    <Button size="small" onClick={()=>change(emptyView)}>重置筛选</Button>
    <FavoriteView key={id} storageKey={`travel:expense-view:${id}`} view={view} change={change} disabled={!result.active || !!result.error}/>
    <details>
      <summary>查看分类占比</summary>
      <div className="meta-line">按当前匹配金额统计。{!result.matches.length && "暂无可统计的支出。"}</div>
      {result.breakdown.map(({key,amount,share})=><div key={key}>
        {categories[key]} · {(amount/100).toFixed(2)} 元 · {share}%
        <Button size="small" type="link" onClick={()=>change({...view,category:key})}>只看{categories[key]}</Button>
      </div>)}
    </details>
    <Reconcile key={JSON.stringify(entries)} entries={entries}/>
  </details>;
}
