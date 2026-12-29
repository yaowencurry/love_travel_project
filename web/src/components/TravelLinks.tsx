import { useState } from "react";
import { Button, Popconfirm } from "antd";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { downloadText } from "../downloadText";
import { guideText, guideUrl, previewLinks, readGuides, type Guide } from "../selectors/travelLinks";

const blank:Guide={url:"",name:"",tag:"",pin:false};

/** 本机书签与引用来源分开。编辑时记录原键，换网址后原链接和新链接一次更新。 */
export function TravelLinks({plan}:{plan:string}) {
  const {values,change,changeMany,failed}=useLocalPairs(`travel-links:${plan}`);
  const [draft,edit]=useState(blank);
  const [original,setOriginal]=useState("");
  const [paste,setPaste]=useState("");
  const [search,find]=useState("");
  const [tag,filter]=useState("");
  const [pinned,onlyPinned]=useState(false);
  const guides=readGuides(values);
  const tags=[...new Set(guides.map(item=>item.tag).filter(Boolean))];
  const matches=guides.filter(item=>(!pinned||item.pin) && (!tag||item.tag===tag)
    && [item.name,item.url,item.tag].some(value=>value.toLowerCase().includes(search.trim().toLowerCase())));
  const url=guideUrl(draft.url);
  const repeated=url!==original && values.has(url);
  const batch=previewLinks(paste,values);
  function reset() {find("");filter("");onlyPinned(false)}
  function start(item:Guide) {edit(item);setOriginal(item.url)}
  function save() {
    if (!url || !draft.name.trim() || repeated) return;
    const update:[string,string][]=[];
    if (original && original!==url) update.push([original,""]);
    update.push([url,JSON.stringify({name:draft.name.trim(),tag:draft.tag.trim(),pin:draft.pin})]);
    changeMany(update);
    start(blank);
    reset();
  }
  return <details className="travel-links">
    <summary>本机攻略收藏</summary>
    <p>仅存此浏览器，不会下载网页。请勿存放私人订单或登录链接。</p>
    {failed && <p role="alert">本机存储异常，当前操作可能仅本页可见。</p>}
    <div className="guide-form">
      <label>攻略名称<input maxLength={100} value={draft.name} onChange={event=>edit({...draft,name:event.target.value})}/></label>
      <label>攻略网址<input type="url" placeholder="https://" value={draft.url} onChange={event=>edit({...draft,url:event.target.value})}/></label>
      <label>攻略标签<input placeholder="选填，如美食" maxLength={24} value={draft.tag} onChange={event=>edit({...draft,tag:event.target.value})}/></label>
      {draft.url && !url && <small>请输入完整的 HTTPS 网址，不含账号密码。</small>}
      {repeated && <small>该链接已收藏</small>}
      <Button disabled={!draft.name.trim() || !url || repeated} onClick={save}>{original?"保存攻略":"收藏攻略"}</Button>
      {original && <Button onClick={()=>start(blank)}>取消编辑</Button>}
    </div>
    <details>
      <summary>批量收藏</summary>
      <textarea aria-label="粘贴网址" placeholder="每行一个 HTTPS 网址" maxLength={30000} rows={3}
        value={paste} onChange={event=>setPaste(event.target.value)}/>
      <output>新增 {batch.links.size} 条，重复 {batch.duplicates} 条，无效 {batch.invalid} 条</output>
      <ul>{[...batch.links.keys()].map(address=><li key={address}>{address}</li>)}</ul>
      <Button disabled={!batch.links.size || !!original} onClick={()=>{changeMany([...batch.links]);setPaste("");reset()}}>确认收藏</Button>
    </details>
    {!!guides.length && <>
      <div className="guide-form">
        <input aria-label="查找攻略" placeholder="搜标题、域名或标签" value={search} onChange={event=>find(event.target.value)}/>
        <select aria-label="按标签筛选" value={tag} onChange={event=>filter(event.target.value)}>
          <option value="">全部标签</option>{tags.map(value=><option key={value}>{value}</option>)}
        </select>
        <label><input type="checkbox" checked={pinned} onChange={event=>onlyPinned(event.target.checked)}/>仅看置顶</label>
        <Button onClick={reset}>清除条件</Button>
      </div>
      {!matches.length && <p>没有符合条件的攻略</p>}
      {matches.map(item=><article key={item.url}>
        <a href={item.url} target="_blank" rel="noopener noreferrer">{item.name}</a> · {new URL(item.url).host} {item.tag}
        <div>
          <Button size="small" disabled={!!original} onClick={()=>change(item.url,JSON.stringify({...item,pin:!item.pin}))}>{item.pin?"取消置顶":"置顶攻略"}</Button>
          <Button size="small" disabled={!!original} onClick={()=>start(item)}>编辑攻略</Button>
          <Popconfirm title={`移除「${item.name}」？`} okText="确认移除" onConfirm={()=>{change(item.url,"");reset()}}>
            <Button size="small" disabled={!!original}>移除攻略</Button>
          </Popconfirm>
        </div>
      </article>)}
      <Button disabled={!matches.length} onClick={()=>downloadText("攻略网址.txt",guideText(matches))}>导出筛选结果</Button>
      <small>仅导出名称和路径，去除参数及片段后部分链接可能失效。分享前请检查内容。</small>
    </>}
  </details>;
}
