import { useState } from "react";
import { Button, Popconfirm } from "antd";
import { divideTeams, foundLines, throwDie } from "../selectors/groupTools";

/** 沿用同行分队的洗牌，一队即整副牌。题库只含本地文案，不带订单和个人资料。 */
const shuffle=(cards:string[])=>divideTeams(cards,1)[0];
const sights=["红色雨伞","石桥","小狗","骑行者","旧招牌","倒影","飞鸟","风车","花店","钟楼","落叶","圆窗","邮筒","行李箱","路边长椅"];
const words=["拉行李箱","撑伞","晕船","搭帐篷","过安检","骑单车","吃拉面","拍合照","错过末班车","放风筝","泡温泉","划船"];
type Players={names:string[]};

export function Hunt() {
  const deal=()=>shuffle(sights).slice(0,9);
  const [tasks,setTasks]=useState(deal);
  const [found,setFound]=useState<number[]>([]);
  return <>
    <p>乘客一起找，看到就点亮。横、竖或斜线连成三格得一条。</p>
    <div className="play-grid">{tasks.map((task,index)=><button key={task} type="button"
      aria-pressed={found.includes(index)} onClick={()=>setFound(found.includes(index)?found.filter(item=>item!==index):[...found,index])}>
      {found.includes(index)?"✓ ":""}{task}</button>)}</div>
    <output>发现 {found.length} 项，连成 {foundLines(found)} 条</output>
    <Popconfirm title="清空发现记录并换题？" onConfirm={()=>{setFound([]);setTasks(deal())}}><Button>换一盘</Button></Popconfirm>
  </>;
}

/** 记录每次加分的下标。撤回最后一步时同步重算并列名次。 */
export function Scoreboard({names}:Players) {
  const [history,record]=useState<number[]>([]);
  const scores=names.map(()=>0);
  for (const index of history) scores[index]++;
  const best=Math.max(...scores);
  const leaders=names.filter((_,index)=>scores[index]===best);
  return <>
    {names.map((name,index)=><div key={name}><Button onClick={()=>record([...history,index])}>{name} +1</Button>{scores[index]} 分</div>)}
    <output>{best?`${leaders.join("、")}${leaders.length>1?"并列":""}领先 · ${best} 分`:"等第一分"}</output>
    <Button disabled={!history.length} onClick={()=>record(history.slice(0,-1))}>撤销上一步</Button>
    <Popconfirm title="所有人重新计分？" onConfirm={()=>record([])}><Button disabled={!best}>清空比分</Button></Popconfirm>
  </>;
}

/** 每人只掷一次。全员完成后揭晓最高点和全部并列者。 */
export function Dice({names}:Players) {
  const [rolls,setRolls]=useState<number[]>([]);
  const highest=Math.max(...rolls);
  const done=rolls.length===names.length;
  return <>
    <ol>{rolls.map((value,index)=><li key={names[index]}>{names[index]} · {value} 点</li>)}</ol>
    <output>{done?`最高 ${highest} 点 · ${names.filter((_,index)=>rolls[index]===highest).join("、")}`:"每人掷一次六面骰"}</output>
    {done?<Button onClick={()=>setRolls([])}>再比一次</Button>:<Button onClick={()=>setRolls([...rolls,throwDie()])}>{names[rolls.length]}掷骰</Button>}
  </>;
}

/** 交接手机时词面默认隐藏。看词后可以先盖住再比划，计分后才换人。 */
export function Charades({names}:Players) {
  const [deck,setDeck]=useState(()=>shuffle(words));
  const [turn,next]=useState(0);
  const [score,setScore]=useState(0);
  const [state,reveal]=useState<"ready"|"open"|"covered">("ready");
  function finish(points:number) {
    setScore(score+points);
    next(turn+1);
    reveal("ready");
  }
  return <>
    <p>看词的人用动作表演，其他人来猜。</p>
    <output>已玩 {turn} 题，猜对 {score} 题</output>
    {turn===deck.length?<Button onClick={()=>{next(0);setScore(0);setDeck(shuffle(words))}}>再玩一局</Button>:
      state==="ready"?<Button onClick={()=>reveal("open")}>{names[turn%names.length]}看词</Button>:<>
        {state==="open" && <strong>{deck[turn]}</strong>}
        <Button onClick={()=>reveal(state==="open"?"covered":"open")}>{state==="open"?"盖住题目":"再看题目"}</Button>
        <Button onClick={()=>finish(1)}>猜对了</Button>
        <Button onClick={()=>finish(0)}>跳过此词</Button>
      </>}
  </>;
}

/** 两张不同时停下等待用户确认，没有计时器，切换玩法回来后仍能看清。 */
export function Pairs() {
  const deal=()=>{const pack=shuffle(sights).slice(0,4);return shuffle([...pack,...pack])};
  const [deck,setDeck]=useState(deal);
  const [matched,save]=useState<number[]>([]);
  const [open,show]=useState<number[]>([]);
  const [moves,count]=useState(0);
  function flip(index:number) {
    if (!open.length) return show([index]);
    count(moves+1);
    if (deck[index]===deck[open[0]]) {
      save([...matched,...open,index]);
      show([]);
    } else show([...open,index]);
  }
  return <>
    <p>每次翻两张，找到四对相同的旅行物件。</p>
    <div className="play-grid">{deck.map((face,index)=>{
      const visible=matched.includes(index)||open.includes(index);
      return <button type="button" key={index} disabled={visible||open.length===2} aria-pressed={matched.includes(index)}
        onClick={()=>flip(index)}>{visible?face:`第 ${index+1} 张`}</button>;
    })}</div>
    <output>{matched.length===deck.length?"全部配对":`已配 ${matched.length/2} 对`} · 尝试 {moves} 次</output>
    {open.length===2 && <Button onClick={()=>show([])}>继续翻牌</Button>}
    {matched.length===deck.length && <Button onClick={()=>{setDeck(deal());save([]);count(0)}}>再玩一局</Button>}
  </>;
}
