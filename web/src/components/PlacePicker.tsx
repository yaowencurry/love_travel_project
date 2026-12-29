import { useState } from "react";
import { Space,Input,Button,Select } from "antd";
import type { MapPoint as Place } from "../types";
import { KmlPicker } from "./KmlPicker";
import { mapLinkPoints } from "../selectors/mapLink";

export function PlacePicker({ label, value, onChange, initial = "", savedPlaces = [], onPending }: {
  label: string; value?: Place; onChange: (place?: Place) => void; initial?: string;
  onPending?: (pending:boolean) => void;
  savedPlaces?: { value: string; label: string; point: Place }[];
}) {
  const [query, setQuery] = useState(value?.name ?? initial);
  const [hits, setHits] = useState<Place[]>([]);
  const [loading, setLoading] = useState(false);
  const [hint, setHint] = useState("");
  // 只在用户主动搜索时访问地名服务，由用户确认同名地点。
  async function search() {
    setLoading(true); setHint(""); setHits([]);
    try {
      const linked = mapLinkPoints(query);
      if (linked) {
        setHits(linked);
        setHint(linked.length ? "只列出链接中有明确坐标的地点，请选择并核对。"
          : "请粘贴含坐标的 Google 地图搜索或路线完整链接，也可直接输入坐标。");
        return;
      }
      const reply = await fetch("/api/map/places?q=" + encodeURIComponent(query.trim()));
      // 仅向用户显示本服务校验后的坐标提示；网络故障仍使用通用重试说明。
      if (reply.status === 422) {
        const problem = await reply.json();
        throw new Error(typeof problem.detail === "string" ? problem.detail : "请核对地点或坐标格式。");
      }
      if (!reply.ok) throw new Error("地图地点查询暂不可用，请重试。");
      const matches: Place[] = await reply.json();
      setHits(matches);
      if (!matches.length) setHint("没有找到地点，可尝试城市或附近地标。");
    } catch (e) { setHint((e as Error).message); }
    finally { setLoading(false); }
  }
  // 复用归档或文件中的地点，清掉之前的地名搜索结果。
  function choose(point: Place) {
    onPending?.(false);
    setHits([]);
    setHint("");
    setQuery(point.name);
    onChange({...point});
  }
  return <div><label>{label}</label><Space.Compact block>
    <Input placeholder="地名、经度,纬度、geo: 或度分秒" aria-label={label} value={query} disabled={loading} onChange={event => {
      // 非空且未选中的查询不等于清空地点。让时段编辑器等待用户处理搜索结果。
      setQuery(event.target.value);
      setHits([]);
      setHint("");
      onPending?.(Boolean(event.target.value.trim()));
      onChange(undefined);
    }} title="也可粘贴含坐标的 Google 地图搜索或路线链接" />
    <Button onClick={search} disabled={!query.trim()} loading={loading}>搜索地点</Button>
  </Space.Compact>
    {/* 复用操作只填入地点，不替代搜索框的选中状态。禁用请求期间的选择，防止旧结果覆盖。 */}
    {savedPlaces.length > 0 && <Select<string> aria-label="复用行程地点" placeholder="复用行程地点"
      style={{width:"100%"}} disabled={loading} value={null} options={savedPlaces}
      showSearch={{optionFilterProp:"label"}} onChange={key => {
        const match = savedPlaces.find(item => item.value === key);
        if (match) choose(match.point);
      }}/>}
    <KmlPicker disabled={loading} value={value} choose={choose}/>
    {hits.length > 0 && <Select aria-label={label + "候选"} placeholder="选择地图上的地点" style={{ width: "100%" }}
      value={value ? hits.indexOf(value) : undefined}
      options={hits.map((p, i) => ({ value: i, label: p.name }))}
      onChange={i => { onPending?.(false); onChange(hits[i]); setQuery(hits[i].name); }} />}
    {hint && <div role="status">{hint}</div>}
  </div>;
}

