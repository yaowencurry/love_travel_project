import { useEffect, useState } from "react";
import { Alert, Button, Drawer, Input, List } from "antd";
import type { RecentPlan } from "../types";
import { ComparePlans } from "./ComparePlans";
import { ArchiveCalendar } from "./ArchiveCalendar";
import { PlanGroupEditor, usePlanGroups } from "./PlanGroups";
import dayjs from "dayjs";

/** 合并当前筛选中的重叠区间。用 UTC 日历日计算，避免夏令时和同日多份备选重复计数。 */
function PlannedDays({plans}:{plans:RecentPlan[]}) {
  const spans = plans.flatMap(({date_range:dates})=>{
    if (!dates) return [];
    const start = Date.parse(dates.start+"T00:00:00Z")/86400000;
    const end = Date.parse(dates.end+"T00:00:00Z")/86400000;
    return start<=end ? [{start,end}] : [];
  }).sort((left,right)=>left.start-right.start);
  let last = -Infinity, count = 0, total = 0;
  for (const {start,end} of spans) {
    total += end-start+1;
    count += Math.max(0,end-Math.max(start,last+1)+1);
    last = Math.max(last,end);
  }
  return <details>
    <summary>统计计划天数</summary>
    <div>当前筛选覆盖 {count} 天 · 重复安排 {total-count} 天次</div>
    <div className="meta-line">{spans.length} 份有日期，另有 {plans.length-spans.length} 份未计入。按计划日期统计，不代表实际出行。</div>
  </details>;
}

/** 以设备今天的日历日对照计划日期，首尾均算旅途中。与模型的规划状态相互独立。 */
function tripPhase(plan: RecentPlan, today: string) {
  const dates = plan.date_range;
  if (!dates) return "日期待定";
  if (dates.start > today) return "待出发";
  if (dates.end < today) return "已结束";
  return "旅途中";
}

/** 只在当前浏览器记住行程编号，保留服务端原有的最近修改顺序。 */
function pinKey(id: string) {
  return `travel:pin:${id}`;
}

/** 点击全部行程时才读摘要；关闭抽屉会中止请求，再打开重新加载当前归档。 */
export function ArchiveBrowser({onOpenPlan}: {onOpenPlan: (id: string) => void}) {
  const [open, setOpen] = useState(false);
  const [plans, setPlans] = useState<RecentPlan[]>([]);
  const grouping = usePlanGroups(plans);
  const existingGroups = Array.from(new Set(grouping.groups.values()));
  const [query, setQuery] = useState("");
  const [deep, setDeep] = useState(false);
  const [matches, setMatches] = useState<{term:string; ids:Set<string> | null}>();
  const [status, setStatus] = useState("all");
  const [phase, setPhase] = useState("");
  const [duration, setDuration] = useState("");
  const [date, setDate] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [pins, setPins] = useState(new Set<string>());
  const [pinError, setPinError] = useState(false);
  const [retry, setRetry] = useState(0);
  // 打开全部行程时恢复默认搜索范围，避免下次输入关键词时意外查询预订内容。
  function resetFilters() {
    setQuery("");
    setDeep(false);
    setStatus("all");
    setDate("");
    setPhase("");
    setDuration("");
    grouping.setFilter("");
  }
  // 另一个标签修改本机置顶时，仅更新对应编号，不刷新列表或打断本页编辑。
  useEffect(() => {
    if (!open) return;
    function syncPin(event: StorageEvent) {
      if (event.storageArea !== localStorage) return;
      if (!event.key) return setPins(new Set());
      if (!event.key.startsWith(pinKey(""))) return;
      const id = event.key.slice(pinKey("").length);
      setPins(current => {
        const next = new Set(current);
        if (event.newValue === "1") next.add(id);
        else next.delete(id);
        return next;
      });
    }
    window.addEventListener("storage", syncPin);
    return () => window.removeEventListener("storage", syncPin);
  }, [open]);
  function togglePin(id: string) {
    const next = new Set(pins);
    try {
      if (next.delete(id)) localStorage.removeItem(pinKey(id));
      else {
        localStorage.setItem(pinKey(id), "1");
        next.add(id);
      }
      setPins(next);
      setPinError(false);
    } catch {
      setPinError(true);
    }
  }
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setPlans([]);
    fetch("/api/plans", {signal: controller.signal})
      .then(async response => {
        if (!response.ok) throw new Error("读取归档失败，请重试。");
        const summaries: RecentPlan[] = await response.json();
        if (controller.signal.aborted) return;
        setPlans(summaries);
        // 本机存储受限时仍然可以打开归档，不能把偏好读取失败当成请求失败。
        try {
          setPins(new Set(summaries.filter(plan => localStorage.getItem(pinKey(plan.id)) === "1").map(plan => plan.id)));
          setPinError(false);
        } catch {
          setPinError(true);
        }
      })
      .catch(reason => { if (!controller.signal.aborted) setError(String(reason.message)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [open, retry]);

  // 日期按当地日历比较，含起止日。清空时恢复未排期任务及原有更新时间顺序。
  const term = query.trim().toLocaleLowerCase();
  // 普通筛选仍在前端完成。深度查找只在主动勾选后发起，丢弃已关闭或旧关键词的请求。
  useEffect(() => {
    setMatches(undefined);
    if (!open || !deep || !term) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch("/api/plans/search", {method:"POST", signal:controller.signal,
          headers:{"Content-Type":"application/json"}, body:JSON.stringify({query:term})});
        if (!response.ok) throw new Error();
        const ids: string[] = await response.json();
        if (!controller.signal.aborted) setMatches({term, ids:new Set(ids)});
      } catch {
        if (!controller.signal.aborted) setMatches({term, ids:null});
      }
    }, 300);
    return () => {window.clearTimeout(timer); controller.abort();};
  }, [open,deep,term]);
  const today = dayjs().format("YYYY-MM-DD");
  // 输入不完整或天数不合法时保留其余筛选结果，避免把格式错误误报为没有行程。
  const invalidDuration = duration !== "" && (!Number.isSafeInteger(Number(duration)) || Number(duration) < 1);
  const filtered = plans.filter(plan => {
    if (grouping.filter && grouping.groups.get(plan.id) !== grouping.filter) return false;
    if (phase && tripPhase(plan, today) !== phase) return false;
    // 仅按计划日历日筛选，首尾都计入。没有日期的草稿不推断行程长度。
    const range = plan.date_range;
    if (duration && !invalidDuration && (!range || dayjs(range.end).diff(dayjs(range.start),"day")+1 !== Number(duration))) return false;
    if (date && (!range || date < range.start || date > range.end)) return false;
    // 等待用户确认和后台生成都属于规划中，错误归档单独列出以便找回。
    const group = plan.stage === "completed" || plan.stage === "error" ? plan.stage : "planning";
    const matched = deep && matches?.term === term && matches.ids?.has(plan.id);
    return (status === "all" || status === group) &&
      (matched || [plan.title, plan.summary].some(field => field.toLocaleLowerCase().includes(term)));
  }).sort((left, right) => Number(pins.has(right.id)) - Number(pins.has(left.id)));
  return <>
    <Button type="link" size="small" onClick={() => {resetFilters(); setOpen(true);}}>全部行程</Button>
    <Drawer title="全部行程" open={open} onClose={() => setOpen(false)} width="min(420px, 100vw)">
      <Input aria-label="查找归档行程" placeholder="按目的地或行程摘要查找" allowClear maxLength={120}
        value={query} onChange={event => setQuery(event.target.value)}/>
      <div><label><input type="checkbox" checked={deep} onChange={event=>setDeep(event.target.checked)}/>
        同时查活动、地点和预订</label></div>
      {deep && term && matches?.ids === null && <div role="alert">日程查找失败，仅显示摘要匹配项。</div>}
      <label>行程状态 <select aria-label="筛选行程状态" value={status} onChange={event => setStatus(event.target.value)}>
        <option value="all">全部状态</option><option value="planning">规划中</option>
        <option value="completed">已完成</option><option value="error">出错</option>
      </select></label>
      <div><label>出行阶段 <select value={phase} onChange={event => setPhase(event.target.value)}>
        <option value="">全部阶段</option>
        {["待出发","旅途中","已结束","日期待定"].map(label => <option key={label}>{label}</option>)}
      </select></label>{phase && <span className="meta-line"> 按本机 {today} 计算</span>}</div>
      <div><label>行程天数 <input type="number" min={1} step={1} style={{width:90}} placeholder="不限" value={duration}
        aria-invalid={invalidDuration} aria-describedby={invalidDuration ? "duration-error" : undefined}
        onChange={event=>setDuration(event.target.value)}/></label>
        {invalidDuration && <span id="duration-error" role="alert">请输入正整数天数</span>}</div>
      <div><label>出行日期 <input type="date" value={date} onChange={event => setDate(event.target.value)}/></label>
        {date && <Button type="link" size="small" onClick={() => setDate("")}>清空日期</Button>}
      </div>
      {(query || deep || date || phase || duration || grouping.filter || status !== "all") &&
        <Button size="small" onClick={resetFilters}>重置筛选</Button>}
      {open && <ComparePlans plans={plans}/>}
      {open && !loading && <PlannedDays plans={filtered}/>}
      {open && !loading && !error && <ArchiveCalendar plans={filtered} open={id=>{setOpen(false);onOpenPlan(id)}}/>}
      {grouping.groups.size > 0 && <label>按分组查看 <select value={grouping.filter}
        style={{maxWidth:"70%"}} onChange={event => grouping.setFilter(event.target.value)}>
        <option value="">全部分组</option>
        {[...new Set(grouping.groups.values())].map(name => <option key={name}>{name}</option>)}
      </select></label>}
      {grouping.failed && <div role="alert">本机分组读写失败，行程仍可查看。</div>}
      {pinError && <div role="status">浏览器无法读写置顶记录，仍可查看行程。</div>}
      {error ? <Alert type="error" message={error} action={
        <Button size="small" onClick={() => setRetry(value => value + 1)}>重新加载归档</Button>}/> :
        <List rowKey="id" loading={loading || Boolean(deep && term && matches?.term !== term)} dataSource={filtered}
          locale={{emptyText: date || duration || term || phase || status !== "all" ? "没有匹配的行程" : "暂无归档行程"}}
          renderItem={plan => <List.Item><div><Button type="link" style={{height:"auto", whiteSpace:"normal", textAlign:"left"}} onClick={() => {
            setOpen(false); onOpenPlan(plan.id);
          }}>{plan.title}</Button>
            <div className="meta-line">{plan.date_range ? `${plan.date_range.start} 至 ${plan.date_range.end}` : "日期待定"}</div>
            <PlanGroupEditor key={grouping.groups.get(plan.id) ?? ""} name={grouping.groups.get(plan.id) ?? ""} choices={existingGroups}
              save={name => grouping.save(plan.id, name)}/>
          </div>
          <Button size="small" type="link" title="仅当前浏览器" aria-pressed={pins.has(plan.id)}
            onClick={() => togglePin(plan.id)}>{pins.has(plan.id) ? "取消置顶" : "置顶"}</Button>
          </List.Item>}/>}
    </Drawer>
  </>;
}
