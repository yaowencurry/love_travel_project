export type Guide={url:string;name:string;tag:string;pin:boolean};

/** 仅保存完整 HTTPS 地址。存入和恢复时都校验，避免把带凭据的地址作为普通攻略打开。 */
export function guideUrl(raw:string) {
  if (!/^https:\/\/[^\s\\]+$/i.test(raw.trim()) || raw.length>2048) return "";
  try {
    const url=new URL(raw.trim());
    return url.username || url.password ? "" : url.href;
  } catch {return ""}
}

/** 无法识别的旧条目不参与展示，也不因读取失败清空其他条目。 */
export function readGuides(values:Map<string,string>) {
  const guides:Guide[]=[];
  for (const [url,raw] of values) {
    if (guideUrl(url)!==url) continue;
    try {
      const item=JSON.parse(raw);
      if (typeof item?.name==="string" && typeof item.tag==="string")
        guides.push({url,name:item.name,tag:item.tag,pin:item.pin===true});
    } catch {continue}
  }
  return guides.sort((left,right)=>Number(right.pin)-Number(left.pin));
}

/** 在内存里预览，已收藏地址和同批重复都跳过，不访问远程页面获取标题。 */
export function previewLinks(raw:string,existing:Map<string,string>) {
  const links=new Map<string,string>();
  let invalid=0,duplicates=0;
  for (const row of raw.split("\n")) {
    if (!row.trim()) continue;
    const url=guideUrl(row);
    if (!url) invalid++;
    else if (existing.has(url)||links.has(url)) duplicates++;
    else links.set(url,JSON.stringify({name:new URL(url).host,tag:"",pin:false}));
  }
  return {links,invalid,duplicates};
}

/** 下载仅使用筛选结果中的标题和路径。查询参数和片段可能携带登录态或邀请码。 */
export function guideText(guides:Guide[]) {
  return guides.map(({name,url})=>{
    const {origin,pathname}=new URL(url);
    return `${name}\n${origin}${pathname}`;
  }).join("\n\n");
}
