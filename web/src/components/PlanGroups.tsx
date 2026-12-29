import { useEffect, useState } from "react";
import { Button, Input } from "antd";
import type { RecentPlan } from "../types";

/** 每条归档只保存一个本机分组，避免把私人分类写入行程或提交到全文搜索。 */
export function usePlanGroups(plans: RecentPlan[]) {
  const [groups, setGroups] = useState(new Map<string, string>());
  const [filter, setFilter] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const restored = new Map<string, string>();
    try {
      for (const plan of plans) {
        const name = localStorage.getItem(`travel:group:${plan.id}`);
        if (name) restored.set(plan.id, name);
      }
      setFailed(false);
    } catch {
      setFailed(true);
    }
    setGroups(restored);
    setFilter("");
  }, [plans]);
  function save(id: string, name: string) {
    const next = new Map(groups);
    try {
      if (name) {
        localStorage.setItem(`travel:group:${id}`, name);
        next.set(id, name);
      } else {
        localStorage.removeItem(`travel:group:${id}`);
        next.delete(id);
      }
      setGroups(next);
      if (![...next.values()].includes(filter)) setFilter("");
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }
  return { groups, filter, setFilter, failed, save };
}

/** 以分组名和行程编号为组件键，列表筛选或重新排序时不复用另一行的草稿。 */
export function PlanGroupEditor({name, save, choices}: {name: string; save: (name:string) => void; choices:string[]}) {
  const [draft, setDraft] = useState(name);
  return <details>
    <summary>{name ? `分组 · ${name}` : "设置分组"}</summary>
    {/* 只填入当前行草稿，避免相似组名输错。仍需主动保存，不改变列表筛选条件。 */}
    {!!choices.length && <select aria-label="选用已有分组" value={choices.includes(draft) ? draft : ""}
      onChange={event=>setDraft(event.target.value)}>
      <option value="">选用已有分组</option>
      {choices.map(group=><option key={group} value={group}>{group}</option>)}
    </select>}
    <Input aria-label="本机分组名" placeholder="仅本机，例如周末备选" maxLength={20}
      onPressEnter={event => {
        // 中文输入法确认候选词时不保存，空值也不能触发移出分组。
        if (!event.nativeEvent.isComposing && draft.trim() && draft.trim() !== name) save(draft.trim());
      }}
      value={draft} onChange={event => setDraft(event.target.value)}/>
    <Button size="small" disabled={!draft.trim() || draft.trim() === name}
      onClick={() => save(draft.trim())}>保存分组</Button>
    {name && <Button size="small" type="link" onClick={() => save("")}>移出分组</Button>}
  </details>;
}
