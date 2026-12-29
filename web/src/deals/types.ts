/** 供应商原始数据只在后端处理。界面与预算均消费以分计价的核实结果。 */
export type Kind = "hotel" | "train" | "flight";
export type Point = { lat: number; lng: number; system: string };
export type Search = {
  kind: Kind;
  start: string;
  end?: string | null;
  adults: number;
  ages?: number[];
  destination: string;
  origin?: string;
  center?: Point | null;
  /** 地标查询的直线半径只跟随原地点，换地点时清空。 */
  radius_km?: number | null;
  rooms?: number;
  page?: number;
  nonstop?: boolean;
  cabin?: string;
};
export type Offer = {
  kind: Kind;
  id: string;
  title: string;
  total: number | null;
  location?: Point | null;
  score?: number | null;
  address?: string;
  link: string;
  basis: string;
  availability: string;
  departure?: string;
  arrival?: string;
  leave?: string;
  reach?: string;
  mismatch: boolean;
  transfers?: number | null;
  labels: string[];
};
/** 外站查询没有价格与库存，不能当成商品传给比价或规划。 */
export type FlightAlternative = {
  status: "external_search";
  message: string;
  links: { day: string; url: string }[];
};
export type Results = {
  // 兼容未记录来源的旧版 Trip.com 报价。
  source?: "Trip.com" | "12306" | "RouteAnyDay";
  query: Search;
  checked: string;
  offers: Offer[];
  notices: string[];
  count?: number | null;
  cached: boolean;
};
export function yuan(value: number | null) {
  return value == null
    ? "价格待核实"
    : "¥" + (value / 100).toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}
export function trusted(link: string) {
  try {
    const url = new URL(link);
    return (
      url.protocol === "https:" &&
      !url.username &&
      !url.password &&
      !url.port &&
      (/(^|\.)trip\.com$/.test(url.hostname) ||
        link === "https://kyfw.12306.cn/otn/leftTicket/init" ||
        /^https:\/\/routeanyday\.com\/go\/[A-Za-z0-9_-]+(?:\?ch=[A-Za-z0-9_-]+)?$/.test(link))
    );
  } catch {
    return false;
  }
}
export async function post<T>(
  endpoint: string,
  data: object,
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch("/api/planning/" + endpoint, {
    method: "POST",
    body: JSON.stringify(data),
    headers: { "Content-Type": "application/json" },
    signal,
  });
  const body = await res.json().catch(() => null);
  if (!res.ok || !body)
    throw Error(
      typeof body?.detail === "string"
        ? body.detail
        : res.status === 429
          ? "查询频繁，请稍后重试。"
          : "无法获取报价，请检查输入后重试。",
    );
  return body;
}
