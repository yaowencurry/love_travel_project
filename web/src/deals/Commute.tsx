import { useEffect, useRef, useState } from "react";
import type { Offer } from "./types";

/** 只发送用户勾选的酒店和明确选择的地点。无地图时不给出直线距离冒充的车程。 */
export type Place = {
  name: string;
  lat: number;
  lon: number;
  crs: "GCJ02" | "WGS84";
  poi_id?: string;
};
export type Leg = {
  start: Place;
  end: Place;
  provider: "amap" | "osrm";
  minutes: number;
  km: number;
  tolls_cny: number | null;
};
export type Journey = { id: string; legs: Leg[] };
type Props = {
  hotels: Offer[];
  journeys: Journey[];
  update: (v: Journey[]) => void;
};

async function mapRequest<T>(
  path: string,
  signal: AbortSignal,
  body?: { start: Place; end: Place },
): Promise<T> {
  const response = await fetch("/api/map/" + path, {
    signal,
    ...(body
      ? {
          method: "POST",
          body: JSON.stringify(body),
          headers: { "Content-Type": "application/json" },
        }
      : {}),
  });
  if (!response.ok) throw Error("地图未返回可用结果，请稍后重试。");
  return response.json();
}

/** 为控制地图请求数量，按勾选顺序逐段查询，不把不同候选之间的交通当作游玩时间。 */
export function Commute({ hotels, journeys, update }: Props) {
  const [text, type] = useState(""),
    [places, found] = useState<Place[]>([]),
    [stops, change] = useState<Place[]>([]);
  const [state, status] = useState(""),
    [error, fail] = useState("");
  const request = useRef<AbortController | undefined>(undefined);
  const key = hotels.map((o) => o.id).join(",");
  useEffect(() => {
    status("");
    fail("");
    return () => request.current?.abort();
  }, [key]);
  async function load(route: boolean) {
    const job = new AbortController();
    request.current?.abort();
    request.current = job;
    fail("");
    try {
      if (!route) {
        status("正在定位…");
        const results = await mapRequest<Place[]>(
          "places?q=" + encodeURIComponent(text.trim()),
          job.signal,
        );
        if (job.signal.aborted) return;
        found(results);
        if (!results.length) fail("没有匹配地点，请加上城市名。");
        return;
      }
      const output: Journey[] = [];
      for (const hotel of hotels) {
        const point = hotel.location;
        if (!point || !["AMAP", "GCJ02", "WGS84"].includes(point.system))
          throw Error("部分酒店缺少明确的坐标系，请换一个候选。");
        const start: Place = {
          name: hotel.title,
          lat: point.lat,
          lon: point.lng,
          crs: point.system === "WGS84" ? "WGS84" : "GCJ02",
        };
        const legs: Leg[] = [];
        for (const end of stops) {
          status(
            "正在核对 " + hotel.title + " 到 " + end.name.split(" · ")[0] + "…",
          );
          legs.push(await mapRequest<Leg>("drive", job.signal, { start, end }));
          if (job.signal.aborted) return;
        }
        output.push({ id: hotel.id, legs });
      }
      update(output);
    } catch (e) {
      if (!job.signal.aborted)
        fail(e instanceof Error ? e.message : "查询失败，地点已保留。");
    } finally {
      if (!job.signal.aborted) status("");
    }
  }
  function setStops(next: Place[]) {
    change(next);
    update([]);
    fail("");
    found([]);
    type("");
  }
  return (
    <details className="deal-map">
      <summary>比较到景点的车程</summary>
      <small>
        勾选 1 至 3 家酒店，添加最多 4
        个地点。每段都从酒店出发，单程驾车时间仅供参考。
      </small>
      <div className="deal-choices">
        {stops.map((s, i) => (
          <button
            key={i}
            disabled={!!state}
            onClick={() => setStops(stops.filter((x) => x !== s))}
          >
            {s.name.split(" · ")[0]} ×
          </button>
        ))}
      </div>
      {stops.length < 4 && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void load(false);
          }}
        >
          <input
            aria-label="行程地点"
            disabled={!!state}
            placeholder="输入城市和地标"
            value={text}
            onChange={(e) => {
              type(e.target.value);
              found([]);
            }}
          />
          <button type="submit" disabled={!!state || !text.trim()}>
            查找地点
          </button>
        </form>
      )}
      {places.map((s, i) => (
        <button
          key={i}
          onClick={() => setStops([...stops, s])}
          disabled={
            !!state || stops.some((x) => x.lon === s.lon && x.lat === s.lat)
          }
        >
          {s.name}
        </button>
      ))}
      {state ? (
        <p role="status">
          {state}
          <button
            onClick={() => {
              request.current?.abort();
              status("");
            }}
          >
            停止查询
          </button>
        </p>
      ) : (
        <button
          className="deal-main"
          onClick={() => load(true)}
          disabled={!stops.length || !hotels.length || hotels.length > 3}
        >
          计算车程
        </button>
      )}
      {error && <p role="alert">{error}</p>}
      {journeys.map((j) => (
        <p key={j.id} className="deal-leg">
          <b>{j.legs[0].start.name}</b>
          {j.legs.map((leg, i) => (
            <span key={i}>
              {leg.end.name.split(" · ")[0]} · {leg.km} 公里 · {leg.minutes}{" "}
              分钟 · {leg.provider === "amap" ? "高德" : "OSRM"}
            </span>
          ))}
        </p>
      ))}
    </details>
  );
}
