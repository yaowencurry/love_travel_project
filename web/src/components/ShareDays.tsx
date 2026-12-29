import { useRef, useState } from "react";
import { Button } from "antd";
import { dayText } from "../selectors/dayDownload";
import { downloadText } from "../downloadText";
import type { AgentSession } from "../types";
import { itineraryDate } from "./ScheduleDays";

/** 分享选择只在当前版本有效。按原日程顺序构造白名单文本，预览与文件共用同一份内容。 */
export function ShareDays({ session }: { session: AgentSession }) {
  const [selected, setSelected] = useState<number[]>([]);
  const labels = {morning:"上午",afternoon:"下午",evening:"晚上"};
  const [periods,setPeriods] = useState(()=>new Set(Object.keys(labels)));
  // 标题可能保留改期前的日期。默认仅用当前日期和日号，用户核对后可附上原标题。
  const [includeTitles, setIncludeTitles] = useState(false);
  const [hidePlaces,setHidePlaces] = useState(false);
  const [expanded,setExpanded] = useState(false);
  const [notice,setNotice] = useState("");
  const preview = useRef<HTMLPreElement>(null);
  const snapshot = session.snapshots.at(-1);
  if (!snapshot?.itinerary.length) return null;
  const days = snapshot.itinerary.map(day => ({
    day, date: itineraryDate(snapshot.temporal_context?.date_range, day.day)?.iso,
  }));
  // 分享时仅移除结构化地点，正文可能仍含地址。原行程与其他导出入口保持不变。
  const source = hidePlaces ? {...session, slot_places:{}, imported_stops:{}} : session;
  const chosen = days.filter(({ day }) => periods.size && selected.includes(day.day));
  const content = chosen.map(({ day, date }) =>
    dayText(source, includeTitles ? day : { ...day, title: "" }, date,periods)).join("\n").trimEnd();
  // 文件名按原日序生成，避免拼入私人标题，长行程不逐一列出。
  const suffix = chosen.length > 5 ? `共${chosen.length}天` : chosen.map(({day})=>`第${day.day}天`).join("-");
  async function copy() {
    try {
      await navigator.clipboard.writeText(content);
      if (preview.current?.textContent === content) setNotice("已复制所选日程");
    } catch {
      // 权限被拒时仅选中仍与本次操作一致的正文，避免误复制切换后的日程。
      if (preview.current?.textContent !== content) return;
      const range = document.createRange();
      range.selectNodeContents(preview.current);
      window.getSelection()?.removeAllRanges();
      window.getSelection()?.addRange(range);
      setNotice("请手动复制预览内容");
    }
  }
  return <details className="share-days" onChange={() => setNotice("")}>
    <summary>只分享选定日程</summary>
    <p className="meta-line">分享活动、地点名和离开时间。请核对正文中的价格和个人信息。</p>
    <div style={{ maxHeight: 180, overflowY: "auto" }}>
      {days.map(({ day, date }) => <label key={day.day} style={{ display: "block", paddingBlock: 6 }}>
        <input type="checkbox" checked={selected.includes(day.day)}
          onChange={event => setSelected(event.target.checked
            ? [...selected, day.day] : selected.filter(id => id !== day.day))}/>
        第 {day.day} 天 {date}
      </label>)}
    </div>
    <fieldset><legend>每天分享的时段</legend>
      {Object.entries(labels).map(([key,name])=><label key={key}><input type="checkbox" aria-label={`分享${name}`}
        checked={periods.has(key)} onChange={event=>{
          const next = new Set(periods);
          if (event.target.checked) next.add(key); else next.delete(key);
          setPeriods(next);
        }}/>{name}</label>)}
    </fieldset>
    <label><input type="checkbox" checked={includeTitles}
      onChange={event => setIncludeTitles(event.target.checked)}/>附上当天标题</label>
    <label><input type="checkbox" checked={hidePlaces} onChange={event=>setHidePlaces(event.target.checked)}/>隐藏关联地点（正文地名仍保留）</label>
    {content && <>
      <pre ref={preview} style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: expanded ? "none" : 200, overflowY: "auto" }}>{content}</pre>
      <Button size="small" onClick={()=>setExpanded(!expanded)}>{expanded ? "收起全文" : "展开全文"}</Button>
      <Button onClick={copy}>复制所选日程</Button>
      {notice && <span role="status">{notice}</span>}
    </>}
    {/* 缺日期和缺时段需要不同的操作，避免下载按钮禁用后没有指引。 */}
    {!content && <div role="status">{!selected.length ? "请先选择要分享的日期。" : "请至少选择一个时段。"}</div>}
    <Button disabled={!content} onClick={() => downloadText(`同行日程-${suffix}.txt`, content)}>下载所选日程</Button>
    <Button type="link" onClick={() => {
      setSelected([]);
      setPeriods(new Set(Object.keys(labels)));
      setIncludeTitles(false);
      setHidePlaces(false);
      setExpanded(false);
      setNotice("");
    }}>重置分享</Button>
  </details>;
}
