import type { Scenario } from "./model";

type Group = {label:string;items:Scenario[]};

/** 分类、字段和说明都可检索。词间取交集，忽略英文大小写和全半角差异。 */
function normalize(text:string){
  return text.normalize("NFKC").toLowerCase();
}
export function searchScenarios(groups:Group[], section:string, query:string){
  const keys=normalize(query).trim().split(/\s+/);
  return groups.filter(group=>!section||group.label===section).flatMap(group=>
    group.items.filter(item=>{
      const content=normalize([group.label,item.title,item.goal,...item.labels].join(" "));
      return keys.every(key=>content.includes(key));
    })
  );
}

/** 草稿只在本地匹配标题中的连续词组。仅作为可选捷径，不改变已打开的任务或填写内容。 */
const generalTerms=new Set(["出发","旅行","同行","时间","计划","行程","一天","几天","游玩","安排"]);
export function suggestScenarios(groups:Group[], draft:string){
  const note=normalize(draft.split("【")[0].slice(0,1200));
  if(note.trim().length<2)return [];
  const choices=groups.flatMap(group=>group.items).map(item=>{
    const title=normalize(item.title);
    let score=0;
    for(let i=1;i<title.length;i++){
      const term=title.slice(i-1,i+1);
      if(!generalTerms.has(term)&&note.includes(term))score++;
    }
    // 名称命中是前提，同分时结合用途选出更贴合的场景，避免无关的第二项占位。
    const goal=normalize(item.goal);
    let supporting=0;
    if(score)for(let i=1;i<goal.length;i++){
      const term=goal.slice(i-1,i+1);
      if(!generalTerms.has(term)&&note.includes(term))supporting++;
    }
    return {item,score:score*10+Math.min(supporting,9)};
  }).filter(x=>x.score).sort((a,b)=>b.score-a.score);
  return choices.filter(x=>x.score===choices[0].score).slice(0,2).map(x=>x.item.title);
}

/** 仅替换本次抽屉操作写入且仍完全匹配的独立段落，保留用户手改和其他任务的文字。 */
export function planWrite(text:string,line:string,previous?:string){
  const content="\n"+text+"\n";
  const added=!!line&&content.includes("\n"+line+"\n");
  const prior=previous?"\n"+previous+"\n":"";
  const start=prior?content.indexOf(prior):-1;
  const update=start>=0&&content.lastIndexOf(prior)===start&&!added;
  const after=update?text.slice(0,start)+line+text.slice(start+prior.length-2):[text,line].filter(Boolean).join("\n");
  return {added,update,after:added||!line?text:after};
}
