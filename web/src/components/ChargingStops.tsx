import { useState } from "react";
import { Button, InputNumber, Radio, Space } from "antd";
import type { ChargingStop, MapPoint } from "../types";
import { chargingCost, chargingDwell, chargingTime, energyGap } from "../selectors/chargingTime";
import { chargingTolls } from "../selectors/chargingTolls";

/** 选站前和已保存路线共用同一口径。旧归档没有任何估价时不展示空提示。 */
export function ChargingTolls({stop}: {stop: ChargingStop}) {
  const estimate = chargingTolls(stop);
  return estimate ? <span className="meta-line">路桥费估算 · {estimate}</span> : null;
}

/** 直接使用当前路线的电量草稿，无需知道充电功率，也不向账本写入估价。 */
function ChargingPrice({energy}: {energy: string}) {
  const [price, setPrice] = useState("");
  const [service, setService] = useState("");
  const cost = chargingCost(energy, price, service);
  return <details>
    <summary>试算充电费用</summary>
    <div className="meta-line">按同一时段单价估算，不含停车费。电价已含服务费时，服务费填 0。</div>
    <div><label>每度电价（元） <input size={6} inputMode="decimal" value={price} onChange={event => setPrice(event.target.value)}/></label></div>
    <div><label>每度服务费（元） <input size={6} inputMode="decimal" value={service} onChange={event => setService(event.target.value)}/></label></div>
    <div role="status">{cost ? `预计充电支出 ${cost} 元` : "请核对补电量及两项非负单价，单价最多两位小数。"}</div>
  </details>;
}

/** 按可用容量与目标电量差估计电池端需求，统一向上取到十分之一度，不将标称容量当可用容量。 */
function BatteryFill({apply}:{apply:(value:string)=>void}) {
  const [capacity,setCapacity] = useState("");
  const [start,setStart] = useState("");
  const [end,setEnd] = useState("");
  const valid = /^\d{1,4}(\.\d)?$/.test(capacity) && Number(capacity)>0 && [start,end].every(value=>/^\d{1,3}$/.test(value))
    && Number(end)<=100 && Number(end)>Number(start);
  const amount = valid ? (Math.ceil(Math.round(Number(capacity)*10)*(Number(end)-Number(start))/100)/10).toFixed(1) : "";
  return <details>
    <summary>按电量百分比补电</summary>
    <div><label>可用容量（度）<input size={6} inputMode="decimal" value={capacity} onChange={event=>setCapacity(event.target.value)}/></label></div>
    <div><label>到站百分比 <input size={5} inputMode="numeric" value={start} onChange={event=>setStart(event.target.value)}/>%</label></div>
    <div><label>目标百分比 <input size={5} inputMode="numeric" value={end} onChange={event=>setEnd(event.target.value)}/>%</label></div>
    <div role="status">{amount ? `约需 ${amount} 度，未计充电损耗。` : "容量最多一位小数，百分比填 0 到 100 的整数，目标须高于到站值。"}</div>
    <Button size="small" disabled={!amount} onClick={()=>apply(amount)}>采用所需电量</Button>
  </details>;
}

/** 仅使用用户估计的平均功率。先展示计算结果，确认后才替换停留分钟。 */
function DwellCalculator({stop, apply}: {stop: ChargingStop; apply: (minutes: number) => void}) {
  const [energy, setEnergy] = useState("");
  const [power, setPower] = useState("");
  const [queue, setQueue] = useState("");
  const result = chargingDwell(energy, power, queue);
  const [start, setStart] = useState("");
  const [rate, setRate] = useState("");
  const [reserve, setReserve] = useState("");
  const gap = energyGap(stop, start, rate, reserve);
  return <details>
    <summary>按补电量估算停留</summary>
    <BatteryFill apply={setEnergy}/>
    <details>
      <summary>按路线估算补电缺口</summary>
      <div className="meta-line">按两段里程与恒定电耗估算，未计天气及损耗。请核对车辆续航与电池容量。</div>
      <div><label>出发剩余电量（度） <input size={6} inputMode="decimal" value={start} onChange={event => setStart(event.target.value)}/></label></div>
      <div><label>百公里电耗（度） <input size={6} inputMode="decimal" value={rate} onChange={event => setRate(event.target.value)}/></label></div>
      <div><label>终点预留电量（度） <input size={6} inputMode="decimal" value={reserve} onChange={event => setReserve(event.target.value)}/></label></div>
      <div role="status">{!gap ? "请填写三项，最多一位小数。" : gap.short
        ? "出发电量不足或到站无余量，请考虑更近的站点。" : gap.energy ? `预计需补 ${gap.energy} 度` : "预计无需补电。"}</div>
      {gap?.energy && <Button size="small" onClick={() => setEnergy(gap.energy)}>填入补电量</Button>}
    </details>
    <div className="meta-line">按平均功率估算，不使用充电桩峰值。电量和功率须大于零，最多一位小数。</div>
    <div><label>预计补电量（度） <input size={7} inputMode="decimal" value={energy}
      onChange={event => setEnergy(event.target.value)}/></label></div>
    <ChargingPrice energy={energy}/>
    <div><label>平均充电功率（kW） <input size={7} inputMode="decimal" value={power}
      onChange={event => setPower(event.target.value)}/></label></div>
    <div><label>预计排队分钟 <input size={7} inputMode="numeric" value={queue}
      onChange={event => setQueue(event.target.value)}/></label></div>
    <div role="status">{result ? `充电约 ${result.charging} 分钟，合计停留 ${result.total} 分钟`
      : "请核对电量、功率和排队分钟数，无需排队填 0。"}</div>
    <Button size="small" disabled={!result} onClick={() => result && apply(result.total)}>采用停留时间</Button>
  </details>;
}

/** 每条经停路线单独试算，未填停留时间时不假定为零，也不回写行程。 */
export function ChargingEstimate({stop}: {stop: ChargingStop}) {
  const [departure, setDeparture] = useState("");
  const [dwell, setDwell] = useState<number | null>(null);
  const estimate = chargingTime(stop, departure, dwell);
  return <details>
    <summary>估算到达时间</summary>
    <Space direction="vertical">
      <label>路段出发时间 <input type="time" value={departure}
        onChange={event => setDeparture(event.target.value)}/></label>
      <label>排队和充电（分钟） <InputNumber aria-label="排队和充电分钟" min={0}
        precision={0} value={dwell} onChange={setDwell}/></label>
      <DwellCalculator stop={stop} apply={setDwell}/>
      <div role="status">{estimate
        ? `${estimate.station} 到站，${estimate.destination} 抵达终点，共 ${estimate.total} 分钟。`
        : "请填写出发时间和预计停留分钟数。"}</div>
      <span className="meta-line">按选站时的车程估算，不含实时路况。试算不会修改行程。</span>
    </Space>
  </details>;
}

// 差额以同次查询的直达路线为基准；分段算路可能选到更短的道路，保留负差额。
export function detour(stop: ChargingStop) {
  const km = Math.round((stop.arrival.km + stop.onward.km - stop.direct.km) * 10) / 10;
  const minutes = stop.arrival.minutes + stop.onward.minutes - stop.direct.minutes;
  const change = (n: number, unit: string) => n === 0 ? unit + "相同" : (n > 0 ? "多 " : "少 ") + Math.abs(n) + " " + unit;
  return change(km, "公里") + "，" + change(minutes, "分钟");
}

export function ChargingStops({ start, end, save, busy }: {
  start: MapPoint; end: MapPoint; save: (fields: object) => Promise<void>; busy: boolean;
}) {
  const [options, setOptions] = useState<ChargingStop[]>([]);
  const [selected, setSelected] = useState<number>();
  const [loading, setLoading] = useState(false);
  const [hint, setHint] = useState("");
  // 调用方以起终点为 key，改选地点后旧查询的结果不会出现在新路段。
  async function search() {
    setLoading(true); setHint(""); setOptions([]); setSelected(undefined);
    try {
      const res = await fetch("/api/map/charging", {method:"POST", headers:{"Content-Type":"application/json"},body:JSON.stringify({start,end})});
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "查询失败，请重试。");
      setOptions(data);
      if (!data.length) setHint("本次沿途采样范围内没有找到充电站。");
    } catch (e) { setHint((e as Error).message); }
    finally { setLoading(false); }
  }
  return <Space direction="vertical" style={{width:"100%"}}>
    <Button onClick={search} disabled={busy} loading={loading}>沿途找充电站</Button>
    {loading && <div role="status">正在核算各站的绕行距离和车程…</div>}
    {hint && <div role="status">{hint}</div>}
    {!!options.length && <>
      <strong>和直达相比</strong>
      <Radio.Group aria-label="沿途充电站" value={selected} onChange={e=>setSelected(e.target.value)}>
        <Space direction="vertical">{options.map((s,i)=><Radio key={s.arrival.end.poi_id} value={i}>
          {s.arrival.end.name.split(" · ")[0]}<br/>{detour(s)}
          <br/><ChargingTolls stop={s}/>
        </Radio>)}</Space>
      </Radio.Group>
      <small>高德驾车估算，未计充电和排队时间。空闲枪位以到站为准。</small>
      <Button type="primary" disabled={selected === undefined} loading={busy}
        onClick={()=>selected !== undefined && save({charging_stop:options[selected]})}>保存到这段路线</Button>
    </>}
  </Space>;
}
