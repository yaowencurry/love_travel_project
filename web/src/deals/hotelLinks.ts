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
