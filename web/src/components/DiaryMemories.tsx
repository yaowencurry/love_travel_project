import { offlineCardStyle, parsePreference } from "../theme/appearance";
import { useState } from "react";
import { Button, Input } from "antd";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { downloadText } from "../downloadText";

const blank = {to:"",body:"",from:""};
const moods = ["惊喜","放松","兴奋","平静","想家","疲惫","失落"];

/** 导出文件不加载脚本或外部资源。只写明信片表单文本，不读取日记、预订和地点。 */
function postcard(day:number,card:typeof blank) {
  const main = document.createElement("main");
  const lines = [`旅行手记 · 第 ${day} 天`,card.to.trim()?`致 ${card.to.trim()}`:"",card.body.trim(),card.from.trim()];
  lines.forEach((line,index)=>{
    if (!line) return;
    const block = document.createElement("div");
    block.className = ["stamp","recipient","letter","signature"][index];
    block.textContent = line;
    main.append(block);
  });
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
    <title>旅行手记 · 明信片</title>
    <style>
    body{margin:0;min-height:100vh;display:grid;place-items:center;background:#dce8df;color:#183f39;font:18px/1.85 Georgia,"Songti SC",serif}
    main{width:min(580px,90vw);box-sizing:border-box;padding:clamp(22px,6vw,52px);background:#fffaf0;border-top:7px solid #256755;box-shadow:0 12px 32px #16362920;white-space:pre-wrap;overflow-wrap:anywhere}
    .stamp{font:600 13px system-ui;letter-spacing:2px;color:#9b492b;border-bottom:1px solid #bcac87;padding-bottom:18px;margin-bottom:30px}
    .letter{margin:18px 0;min-height:155px}.signature{text-align:right;font-style:italic}
    ${offlineCardStyle(parsePreference(document.documentElement.dataset.preference))}</style>${main.outerHTML}</html>`;
}

/** 按日暂存独立草稿。用户切换日期时不串内容，关闭日记后不永久保留收件人。 */
function PostcardEditor({day}:{day:number}) {
  const [cards,setCards] = useState(new Map<number,typeof blank>());
  const card = cards.get(day) ?? blank;
  function update(key:keyof typeof blank,value:string) {
    setCards(new Map(cards).set(day,{...card,[key]:value}));
  }
  return <details>
    <summary>制作文字明信片</summary>
    <p className="meta-line">仅导出第 {day} 天的日号和下方文字，离开行程前请下载。不会自动发送。</p>
    <Input aria-label="写给谁" placeholder="写给谁（选填）" maxLength={40} value={card.to} onChange={event=>update("to",event.target.value)}/>
    <Input.TextArea aria-label="明信片留言" placeholder="写一句想分享的见闻" rows={4} maxLength={500} showCount
      value={card.body} onChange={event=>update("body",event.target.value)}/>
    <Input aria-label="明信片落款" placeholder="落款（选填）" maxLength={40} value={card.from} onChange={event=>update("from",event.target.value)}/>
    <Button size="small" disabled={!card.body.trim()} onClick={()=>
      downloadText(`第${day}天明信片.html`,postcard(day,card),"text/html")}>下载明信片</Button>
  </details>;
}

export function DiaryMemories({plan,notes,day,select}:{
  plan:string;notes:Map<number,string>;day:number;select:(day:number)=>void;
}) {
  const {values,change,failed} = useLocalPairs(`travel:mood:${plan}`);
  const days = [...notes.keys()];
  // 只在写过正文的其他日期中抽取，不将仅有心情、导入预览或空白的日期当作日记。
  const candidates = days.filter(number=>number!==day && notes.get(number)?.trim());
  return <details className="diary-memories">
    <summary>回忆与明信片</summary>
    <label>当天心情 <select aria-label="当天心情" value={values.get(String(day)) ?? ""} onChange={event=>change(String(day),event.target.value)}>
      <option value="">不记录</option>
      {moods.map(mood=><option key={mood}>{mood}</option>)}
    </select></label>
    <div className="meta-line">心情单独保存在本机，选择“不记录”可清除。</div>
    {failed && <div role="alert">心情无法存取，离开页面可能丢失更改。</div>}
    <div className="mood-line">{days.filter(number=>values.has(String(number))).map(number=>
      <div key={number}><Button type="link" size="small" onClick={()=>select(number)}>第 {number} 天 · {values.get(String(number))}</Button></div>)}</div>
    <Button size="small" disabled={!candidates.length} onClick={()=>select(candidates[Math.floor(Math.random()*candidates.length)])}>随机翻一篇</Button>
    {!candidates.length && <small> 暂无其他写过日记的日期</small>}
    <PostcardEditor day={day}/>
  </details>;
}
