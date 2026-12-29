import { useEffect, useRef, useState } from "react";
import type { InputRef } from "antd";
import { expenseSum } from "../selectors/expenseSum";

/** 只用递出的现金核对差额，实际入账仍为消费金额。退出编辑或保存成功后清空本次现金草稿。 */
function CashChange({cents}:{cents:number}) {
  const [paid,setPaid] = useState("");
  const {amount,error} = expenseSum(paid);
  const difference = amount===undefined ? null : Math.round(amount*100)-cents;
  return <details>
    <summary>核对现金找零</summary>
    <label>递出现金 <input aria-invalid={!!error} size={10} inputMode="decimal" value={paid} onChange={event=>setPaid(event.target.value)}/> 元</label>
    {/* 已填写但无法计算时区分格式和金额上限，不再提示用户重复填写。 */}
    <div role="status">{error ? "递出现金最多两位小数，请填 0 至 1 亿元之间的金额。" :
      difference===null || !cents ? "请填写实付金额和递出的人民币金额。" : difference===0 ? "正好，无需找零。" :
      `${difference>0 ? "应找" : "还差"} ${(Math.abs(difference)/100).toFixed(2)} 元`}</div>
  </details>;
}
import { Button, Input, Popconfirm, Space } from "antd";
import type { ActualExpense, AgentSession } from "../types";
import { ExpenseComparison } from "./ExpenseComparison";
import { ExpenseSplit } from "./ExpenseSplit";
import { ExpenseExchange } from "./ExpenseExchange";
import { ExpenseReview } from "./ExpenseReview";
import { ExpenseImport } from "./ExpenseImport";
import { ExpenseReport } from "./ExpenseReport";
import { MealReceipt } from "./MealReceipt";
import { MealTip } from "./MealTip";
import { TravelCost } from "./TravelCost";
import { expenseCsv } from "../expenseCsv";
import { downloadText } from "../downloadText";
import { emptyView, ledgerView } from "../selectors/ledgerView";
import { LedgerTools } from "./LedgerTools";

/** 复制后按金额降序，避免改变编辑和删除使用的原始序号。并列按原账本顺序取前三笔。 */
function LargestExpenses({entries,total}:{entries:ActualExpense[];total:number}) {
  if (entries.length<2 || total<=0) return null;
  const largest = [...entries].sort((left,right)=>right.cents-left.cents).slice(0,3);
  const sum = largest.reduce((amount,item)=>amount+item.cents,0);
  return <details>
    <summary>查看大额支出</summary>
    <div>最大 {largest.length} 笔共 {(sum/100).toFixed(2)} 元，占全部实付 {(sum*100/total).toFixed(1)}%</div>
    <ol>{largest.map((item,index)=><li key={index} style={{overflowWrap:"anywhere"}}>{item.label} · {(item.cents/100).toFixed(2)} 元</li>)}</ol>
  </details>;
}

/** 日历日期按原字符串排序，不做时区转换；未填写的记录单列。 */
function ExpenseDays({entries}: {entries: ActualExpense[]}) {
  const totals = new Map<string,number>();
  for (const item of entries) {
    const date = item.spent_on ?? "未填日期";
    totals.set(date, (totals.get(date) ?? 0) + item.cents);
  }
  if (!entries.some(item => item.spent_on)) return null;
  return <details>
    <summary>按消费日期核账</summary>
    {Array.from(totals.keys()).sort().map(day =>
      <div key={day}>{day} · {((totals.get(day) ?? 0) / 100).toFixed(2)} 元</div>)}
  </details>;
}

/** 更正和新增共用表单，保留未提交的新增内容。更正期间禁用删除以固定目标序号。 */
export function ExpenseLedger({session, categories, busy, save, onDirty}: {
  onDirty:(dirty:boolean)=>void;
  session: AgentSession;
  categories: Record<string,string>;
  busy: boolean;
  save: (patch: object) => Promise<boolean>;
}) {
  const [category, setCategory] = useState("transport");
  const [label, setLabel] = useState("");
  const purpose = useRef<InputRef>(null);
  const [price, setPrice] = useState("");
  const [date, setDate] = useState("");
  const [editing, setEditing] = useState<{index:number; label:string; category:string; price:string; date:string}>();
  // CSV 只允许填入空草稿。记录原类别和填入值，手动修改或保存后立即撤销回退资格。
  const [imported, setImported] = useState<{previous:string; category:string; label:string; price:string; date:string}>();
  useEffect(() => {
    if (imported && (editing || imported.category !== category || imported.label !== label ||
      imported.price !== price || imported.date !== date)) setImported(undefined);
  }, [imported, category, label, price, date, editing]);
  // 新增和更正使用同一抽屉。未改动的旧记录可直接关闭，但进入更正前的新增草稿仍要保护。
  const original = editing && session.actual_expenses?.[editing.index];
  // 更正按钮可能在长账本底部，填好旧值后将编辑焦点带回表单。
  useEffect(() => {
    if (editing) purpose.current?.focus({cursor:"end"});
  }, [editing]);
  const dirty = original && editing
    ? !!(editing.label || editing.price || editing.date) || label !== original.label ||
      price !== (original.cents/100).toFixed(2) || date !== (original.spent_on ?? "") || category !== original.category
    : !!(label || price || date);
  useEffect(() => {
    onDirty(dirty);
    return () => onDirty(false);
  }, [dirty,onDirty]);
  // 禁止科学计数和多于两位的小数，不在失焦时自动改变用户输入的金额。
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(price.trim());
  const cents = match ? Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2,"0")) : 0;
  const valid = cents > 0 && cents <= 10000000000;
  const entries = session.actual_expenses ?? [];
  // 更正按最终提交值判断，金额末尾零的差异无需再写一次归档。
  const unchanged = original && label.trim() === original.label && category === original.category &&
    date === (original.spent_on ?? "") && cents === original.cents;
  // 检索仅影响明细和显式匹配导出，分摊、对账及原有全量导出不受影响。
  const [view,setView] = useState(emptyView);
  const result = ledgerView(entries,categories,view);
  const total = entries.reduce((sum, item) => sum + item.cents, 0);
  function restoreDraft() {
    if (editing) {
      setCategory(editing.category);
      setLabel(editing.label);
      setPrice(editing.price);
      setDate(editing.date);
      setEditing(undefined);
    } else {
      setLabel("");
      setPrice("");
      setDate("");
    }
  }
  async function submit() {
    const patch = {actual_expense:{category, label:label.trim(), cents, spent_on:date || null}, replace_expense_index:editing?.index};
    if (await save(patch)) restoreDraft();
  }
  return <Space direction="vertical" style={{width:"100%"}}>
    <strong>实际支出 {(total / 100).toFixed(2)} 元</strong>
    {entries.length > 0 && <Button type="link" size="small" disabled={busy}
      onClick={() => downloadText("旅行实付账本.csv", expenseCsv(entries, categories), "text/csv")}>导出账本 CSV</Button>}
    {entries.length > 0 && <ExpenseComparison session={session} categories={categories}/>}
    <ExpenseDays entries={entries}/>
    <LargestExpenses entries={entries} total={total}/>
    {entries.length > 0 && <ExpenseReport key={JSON.stringify(entries)} entries={entries} categories={categories}/>}
    {entries.length > 0 && <ExpenseSplit key={session.updated_at} entries={entries} travelers={session.trip_request?.travelers}/>}
    <div className="meta-line">只记已付款项，预算不变。复制行程和导出行程单时不含账本。</div>
    {!editing && <ExpenseImport categories={categories} occupied={busy || !!(label || price || date)}
      apply={row => {
        setImported({...row, previous:category});
        setCategory(row.category);
        setLabel(row.label);
        setDate(row.date);
        setPrice(row.price);
      }}/>}
    {imported && !editing && <Button disabled={busy} onClick={() => {
      setCategory(imported.previous);
      restoreDraft();
    }}>撤回本次填入</Button>}
    <label>支出类别 <select disabled={busy} value={category} onChange={event => setCategory(event.target.value)}>
      {Object.entries(categories).map(([key,name]) => <option key={key} value={key}>{name}</option>)}
    </select></label>
    <label>消费日期（可选） <input type="date" value={date} disabled={busy} onChange={event => setDate(event.target.value)}/></label>
    <Input ref={purpose} aria-label="支出用途" placeholder="用途，例如车站午餐" disabled={busy} maxLength={80}
      value={label} onChange={event => setLabel(event.target.value)}/>
    <Input aria-label="实付金额" placeholder="实付金额（元）" inputMode="decimal" disabled={busy}
      value={price} onChange={event => setPrice(event.target.value)}/>
    {/* 同级工具不能复用同一键。临时切换支出类别只隐藏小费工具，保留已采用的未含费基数。 */}
    <div hidden={category !== "meal"} key={`tip-${session.updated_at}-${editing?.index ?? "new"}`}>
      <MealTip cents={valid ? cents : 0} busy={busy} apply={setPrice}/>
    </div>
    {category === "meal" && !!session.meal_budget_lines?.length &&
      <MealReceipt key={`receipt-${session.updated_at}-${editing?.index ?? "new"}`} lines={session.meal_budget_lines}
        cents={valid ? cents : null} occupied={busy || !!label} fill={setLabel}/>}
    <ExpenseExchange key={`exchange-${session.updated_at}-${editing?.index ?? "new"}`} price={price} busy={busy} apply={setPrice}/>
    <CashChange key={`cash-${session.updated_at}-${editing?.index ?? "new"}`} cents={valid ? cents : 0}/>
    <TravelCost key={`cost-${session.updated_at}-${editing?.index ?? "new"}`} occupied={busy || !!price} apply={setPrice}/>
    {price && !valid && <div role="alert">金额须大于零且不超过一亿元，最多两位小数。</div>}
    <ExpenseReview entries={entries} category={category} date={date} label={label}
      cents={cents} editing={editing?.index}/>
    <Button type="primary" loading={busy} disabled={!valid || !label.trim() || unchanged} onClick={submit}>
      {editing ? "保存修改" : "保存支出"}
    </Button>
    {editing && <Button type="link" disabled={busy} onClick={restoreDraft}>取消修改</Button>}
    {!!entries.length && <Input allowClear aria-label="查找支出" placeholder="按用途、类别、日期或金额查找"
      value={view.query} onChange={event => setView({...view,query:event.target.value})}/>}
    {!!entries.length && <LedgerTools view={view} change={setView} entries={entries} categories={categories} result={result} id={session.id}/>}
    {result.active && <div role="status">{result.matches.length
      ? `匹配 ${result.matches.length} 笔 · ${(result.cents / 100).toFixed(2)} 元` : "没有匹配的支出"}。账本 CSV 导出仍含全部支出。</div>}
    {result.active && !!result.matches.length && <Button size="small" disabled={busy}
      onClick={()=>downloadText("匹配支出.csv",expenseCsv(result.matches.map(({item})=>item),categories),"text/csv")}>导出匹配支出</Button>}
    {result.matches.map(({item,index}) => <div key={index}>
      {item.spent_on && <div className="meta-line">{item.spent_on}</div>}
      {categories[item.category]} · {item.label} · {(item.cents / 100).toFixed(2)} 元
      {/* 只复用类别、用途和金额。旧日期不带入新交易，已有草稿和正在更正的记录不可覆盖。 */}
      <Button type="link" size="small" aria-label={`再记一笔${item.label}`} disabled={busy || !!editing || !!label || !!price || !!date}
        onClick={()=>{
          setCategory(item.category);
          setLabel(item.label);
          setPrice((item.cents/100).toFixed(2));
        }}>再记一笔</Button>
      <Button type="link" size="small" disabled={busy || !!editing} aria-label={`修改${item.label}`}
        onClick={() => {
          setEditing({index, category, label, price, date});
          setDate(item.spent_on ?? "");
          setCategory(item.category);
          setLabel(item.label);
          setPrice((item.cents / 100).toFixed(2));
        }}>修改</Button>
      <Popconfirm title={`删除这笔${item.label}？`} description={`第 ${index+1} 笔 · ${item.spent_on || "未填日期"} · ${(item.cents/100).toFixed(2)} 元`} okText="确认删除" cancelText="保留"
        onConfirm={() => save({remove_expense_index:index})}>
        <Button type="link" size="small" disabled={busy || !!editing} aria-label={`删除${item.label}`}>删除</Button>
      </Popconfirm>
    </div>)}
  </Space>;
}
