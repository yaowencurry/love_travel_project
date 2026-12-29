/** 用户明确写了起点、拒绝定位或指定了本次旅行起点时，不附加另一个城市供模型猜测。 */
export function allowDefaultCity(text: string, instructions: string[] = []) {
  if (instructions.some(value => value.startsWith("起点："))) return false;
  if (/(?:不要|别|不用|禁止|不允许|不使用|不)(?:获取|使用|查询|用)?(?:我的|当前|自动|IP|网络|浏览器|通过IP)?(?:位置|定位)/i.test(text)) return false;
  // “明天出发”只给了时间。先剔除常用时间词，再识别“上海出发”“从上海到…”等路线。
  const route=text.replace(/(?:明天|后天|今天|上午|下午|晚上|早上|中午|周末|早晨|今晚|次日|周[一二三四五六日天]|星期[一二三四五六日天]|\d+[日号点])+\s*出发/g,"，");
  return !/出发地|起点[为是：:]|从[^，。！？\n]{1,18}(?:出发|启程|到|去|飞|前往)|[\p{L}]{2,10}\s*(?:→|->|出发)/u.test(route);
}

/** 参考点只能用于近距离匹配。误差超过 3 公里、多个候选重叠或远离已知城市都留空。 */
export function nearbyCity(coords: Pick<GeolocationCoordinates,"latitude"|"longitude"|"accuracy">, points: unknown) {
  const {latitude,longitude,accuracy}=coords;
  if (!points || typeof points!=="object" || !Number.isFinite(accuracy) || accuracy>3000 || accuracy<0) return;
  const matches:string[]=[];
  for (const [city,point] of Object.entries(points)) {
    if (!Array.isArray(point) || point.length!==2 || !point.every(Number.isFinite)) continue;
    // 仅计算小范围近似距离，纬度越高，经度方向一度对应的距离越短。
    const km=111.2*Math.hypot(latitude-point[0], (longitude-point[1])*Math.cos(latitude*Math.PI/180));
    if (km+accuracy/1000<=18) matches.push(city);
  }
  if (matches.length===1) return matches[0];
}

/** 一次性定位，不监听位置变化，不向网络或本地存储写入坐标。 */
export async function locateCity() {
  if (!navigator.geolocation) throw new Error("当前浏览器不支持定位，请手填城市");
  const point=await new Promise<GeolocationPosition>((resolve,reject) =>
    navigator.geolocation.getCurrentPosition(resolve,err=>reject(new Error(err.code===1 ?
      "未授权定位，请手填城市" : "暂时无法定位，请手填城市")), {maximumAge:300000, timeout:5000, enableHighAccuracy:false}));
  const response=await fetch("/api/map/origin-cities",{signal:AbortSignal.timeout(4000)});
  const city=response.ok && nearbyCity(point.coords,await response.json());
  if (!city) throw new Error("无法确定所在城市，请手填城市");
  return city;
}

/** IP 只是网络出口的近似城市。来源用于解释默认值，规划接口不接收 IP 或坐标。 */
export type OriginChoice={city:string; source:"manual"|"profile"|"browser"|"ip"|"none"};
export const noOrigin:OriginChoice={city:"",source:"none"};

/** 通过同源服务读取城市。请求不携带定位坐标、档案、密钥或用户消息。 */
async function networkCity() {
  const reply=await fetch("/api/map/ip-city",{
    credentials:"omit", cache:"no-store", redirect:"error", signal:AbortSignal.timeout(3000),
  });
  if(!reply.ok)return;
  const data:unknown=await reply.json();
  if(data && typeof data==="object" && "city" in data && typeof data.city==="string" &&
      /^[\p{L}· -]{2,24}$/u.test(data.city)) return data.city.trim();
}

/** 浏览器决定是否显示授权框。页面首次进入时只申请一次，拒绝后输入变化不重复打扰。
 * 有些内置浏览器不支持 Permissions API 或一直等待授权，设置总等待上限以免阻塞发送。
 */
export function locationRequest(locate=locateCity,limit=5500){
  let first:Promise<string>|undefined;
  return ()=>{
    if(!first){
      first=new Promise<string>((resolve,reject)=>{
        const timer=setTimeout(()=>reject(Error("定位超时")),limit);
        locate().then(resolve,reject).finally(()=>clearTimeout(timer));
      });
    }
    return first;
  };
}
const initialLocation=locationRequest();
export async function mayLocate(){
  if(!navigator.geolocation)return false;
  try{return !navigator.permissions || (await navigator.permissions.query({name:"geolocation"})).state!=="denied";}
  catch{return true;}
}

/** 首次进入按需申请权限。已准确识别时不再查询 IP，手填、关闭定位或切换档案立即使旧请求失效。 */
export async function defaultOrigin(profileCity:string,auto:boolean,active:()=>boolean,
  permission=mayLocate,browser=initialLocation,network=networkCity):Promise<OriginChoice>{
  if(profileCity)return {city:profileCity,source:"profile"};
  if(!auto||!active())return noOrigin;
  try{
    if(await permission() && active()){
      const city=await browser();
      if(city && active())return {city,source:"browser"};
    }
  }catch{/* 浏览器定位超时、精度不足或超出城市覆盖范围，才使用网络城市。 */}
  if(!active())return noOrigin;
  try{
    const city=await network();
    if(city && active())return {city,source:"ip"};
  }catch{/* 断网或服务未部署时保持空白，允许继续手填。 */}
  return noOrigin;
}
