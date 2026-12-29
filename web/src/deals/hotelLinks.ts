/** 位置和外部详情页的关系由后端按门店核对，前端不信任对话里的任意 URL。 */
export interface HotelPlace {
  name: string;
  address: string;
  meters: number;
  poi_id: string;
  ctrip_id?: string | null;
}

/** 仅给匹配的酒店正文挂入口。外站不附带年龄、行程日期、会话或其他用户信息。 */
export function hotelLinks(places: HotelPlace[] | undefined, line: string) {
  const hotel = places?.find(p => line.startsWith(p.name + "，" + p.address + "，"));
  if (!hotel || !/^B[A-Z0-9]{9}$/.test(hotel.poi_id)) return [];
  const links = [{ label: "高德地图", href: "https://www.amap.com/place/" + hotel.poi_id }];
  if (hotel.ctrip_id && /^[1-9][0-9]{2,11}$/.test(hotel.ctrip_id)) {
    links.push({ label: "去携程查价", href: "https://hotels.ctrip.com/hotels/" + hotel.ctrip_id + ".html" });
  }
  return links.map(link => ({ ...link, name: hotel.name }));
}

/** 后端已经核过门店，前端只接受酒店详情路径，不解析正文中出现的任意网址。 */
export interface HotelReviewLink {
  name: string;
  slug: string;
}

export function hotelEvidenceLink(reviews: HotelReviewLink[] | undefined, line: string) {
  const matched = reviews?.filter(row => line.startsWith(row.name + " · Trip.com 住客评分 "));
  if (matched?.length !== 1) return undefined;
  const { name, slug } = matched[0];
  if (!/^[a-z0-9-]{1,85}-hotel-detail-[1-9][0-9]{1,12}\/[a-z0-9-]{1,185}$/.test(slug)) return undefined;
  return { name, label: "查看住客评价", href: "https://hk.trip.com/hotels/" + slug + "/?locale=zh-HK&curr=CNY" };
}
