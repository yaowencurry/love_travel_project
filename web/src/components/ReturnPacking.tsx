import { useEffect, useState } from "react";
import { Button, Popconfirm } from "antd";

/** 返程只核对出发时勾选过的物品。按行程隔离本机清点结果，绝不回写出发清单。 */
export function ReturnPacking({plan, items}: {plan: string; items: string[]}) {
  const storage = `travel:return-packing:${plan}`;
  const [saved, setSaved] = useState(true);
  const [checked, setChecked] = useState(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem(storage) ?? "[]");
      return new Set<string>(Array.isArray(stored) ? stored.filter(item => typeof item === "string") : []);
    } catch {
      return new Set<string>();
    }
  });
  // 隐私模式或磁盘空间不足时仍允许本次清点，明确提示用户刷新会丢失进度。
  function update(next: Set<string>) {
    setChecked(next);
    try {
      if (next.size) localStorage.setItem(storage, JSON.stringify([...next]));
      else localStorage.removeItem(storage);
      setSaved(true);
    } catch {
      setSaved(false);
    }
  }
  // 取消打包后同步移除对应的返程记录，重新打包时必须重新核对，避免过期勾选误报已带回。
  useEffect(() => {
    const valid = new Set(items.filter(item => checked.has(item)));
    if (valid.size !== checked.size) update(valid);
  }, [items, checked]);
  if (!items.length) return null;
  return <details>
    <summary>返程清点 · {checked.size} / {items.length}</summary>
    <div className="meta-line">仅核对已打包物品，返程进度只保存在当前浏览器。</div>
    {items.map(item => <div key={item}><label>
      <input type="checkbox" aria-label={`已带回${item}`} checked={checked.has(item)}
        onChange={event => {
          const next = new Set(checked);
          if (event.target.checked) next.add(item);
          else next.delete(item);
          update(next);
        }}/> 已带回 · {item}
    </label></div>)}
    {/* 整批清空前允许取消，只影响返程勾选，出发清单不变。 */}
    {checked.size === items.length && <Popconfirm title={`清空 ${items.length} 项返程清点记录？`}
      okText="确认重置" cancelText="保留清点" onConfirm={()=>update(new Set())}>
      <Button size="small">重新清点</Button>
    </Popconfirm>}
    {!saved && <div role="alert">本机保存失败，刷新后请重新核对。</div>}
  </details>;
}
