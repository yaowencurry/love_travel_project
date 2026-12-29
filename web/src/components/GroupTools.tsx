import { useState } from "react";
import { Button, Checkbox, Input, Popconfirm } from "antd";
import { divideTeams, dutyRows, readChoices, tally } from "../selectors/groupTools";
import { downloadText } from "../downloadText";
import { Hunt, Scoreboard, Dice, Charades, Pairs } from "./RoadGames";
import { MealTools } from "./MealTools";

type Group = {names:string[]};
type CalendarGroup = Group & {days:number[]};

/** 从尚未抽到的成员里等概率选一人，抽完后需主动重开。 */
function Draw({names}:Group) {
  const [drawn,setDrawn] = useState<string[]>([]);
  const remaining = names.filter(name=>!drawn.includes(name));
  return <>
    <p>谁来选餐厅？每人只抽中一次，还剩 {remaining.length} 人。</p>
    <Button disabled={!remaining.length} onClick={()=>setDrawn([...drawn,remaining[Math.floor(Math.random()*remaining.length)]])}>抽一位</Button>
    {drawn.length>0 && <Button type="link" onClick={()=>setDrawn([])}>重新开抽</Button>}
    <ol aria-live="polite">{drawn.map(name=><li key={name}>{name}</li>)}</ol>
  </>;
}

/** 调整队数时清掉过期的队伍，避免两队结果配上三队标题。 */
function Teams({names}:Group) {
  const [count,setCount] = useState(2);
  const [teams,setTeams] = useState<string[][]>([]);
  return <>
    <label>分成几队 <select aria-label="分成几队" value={count} onChange={event=>{
      setCount(Number(event.target.value));
      setTeams([]);
    }}>{names.slice(1).map((name,index)=><option key={name} value={index+2}>{index+2}</option>)}</select></label>
    <Button onClick={()=>setTeams(divideTeams(names,count))}>开始分队</Button>
    <ul aria-live="polite">{teams.map((team,index)=><li key={team[0]}>第 {index+1} 队：{team.join("、")}</li>)}</ul>
  </>;
}

/** 同机传递投票。按名单顺序一人一票，结束前不展示票数。 */
function Poll({names}:Group) {
  const [raw,setRaw] = useState("");
  const [started,setStarted] = useState(false);
  const [votes,setVotes] = useState<string[]>([]);
  const {values,error} = readChoices(raw,10);
  if (!started) return <>
    <Input.TextArea aria-label="投票选项" rows={3} maxLength={500} value={raw} placeholder="想去哪儿？每行一项或用逗号隔开"
      onChange={event=>setRaw(event.target.value)}/>
    {error && <small>{error}</small>}
    <Button disabled={!!error} onClick={()=>setStarted(true)}>开始投票</Button>
  </>;
  const {scores,result} = tally(values,votes);
  return <>
    {votes.length<names.length ? <>
      <p aria-live="polite">请把设备交给 {names[votes.length]} · 单选一项（{votes.length+1}/{names.length}）</p>
      {/* 保留选项原名，避免双字按钮自动插入空格后读屏名称发生变化。 */}
      {values.map(value=><Button key={value} aria-label={value} onClick={()=>setVotes([...votes,value])}>{value}</Button>)}
    </> : <>
      <output>{result}</output>
      {scores.map(item=><div key={item.name}>{item.name} · {item.count} 票</div>)}
    </>}
    {!!votes.length && <Button type="link" onClick={()=>setVotes(votes.slice(0,-1))}>撤回上一票</Button>}
    <Popconfirm title="清空本次投票并重新设置选项？" onConfirm={()=>{setStarted(false);setVotes([]);}}>
      <Button type="link">重设投票</Button>
    </Popconfirm>
  </>;
}

function Duties({names,days}:CalendarGroup) {
  const [task,setTask] = useState("带路");
  const [first,setFirst] = useState(0);
  const rows = dutyRows(days,names,first,task);
  return <>
    <label>轮值任务 <Input aria-label="轮值任务" maxLength={32} value={task} onChange={event=>setTask(event.target.value)}/></label>
    <label>首日负责人 <select aria-label="首日负责人" value={first} onChange={event=>setFirst(Number(event.target.value))}>
      {names.map((name,index)=><option key={name} value={index}>{name}</option>)}
    </select></label>
    {task.trim() && rows.map(row=><div key={row}>{row}</div>)}
    <Button disabled={!task.trim() || !days.length} onClick={()=>downloadText("轮值表.txt",rows.join("\n"))}>下载轮值表</Button>
  </>;
}

/** 只统计明确勾选的日期。按实际日号求交集，未填者不默认为全天可用。 */
function Availability({names,days}:CalendarGroup) {
  const [free,setFree] = useState(new Set<string>());
  const shared = days.filter(day=>names.every((_,index)=>free.has(`${index}/${day}`)));
  const missing = names.filter((_,index)=>!days.some(day=>free.has(`${index}/${day}`)));
  return <>
    <p>各自勾选有空的行程日，找一天一起行动。</p>
    {names.map((name,index)=><div key={name}><strong>{name}</strong> {days.map(day=>{
      const key = `${index}/${day}`;
      return <Checkbox key={day} aria-label={`${name} 第 ${day} 天`} checked={free.has(key)} onChange={event=>{
        const next = new Set(free);
        if (event.target.checked) next.add(key);
        else next.delete(key);
        setFree(next);
      }}>第 {day} 天</Checkbox>;
    })}</div>)}
    <output>{missing.length ? `尚未选择 · ${missing.join("、")}` : shared.length
      ? `大家都有空 · ${shared.map(day=>`第 ${day} 天`).join("、")}` : "没有共同空闲日"}</output>
  </>;
}

/** 确认名单后挂载工具，切换时保留输入，换名单时整体清空。 */
export function GroupTools({days}:{days:number[]}) {
  const [raw,setRaw] = useState("");
  const [names,setNames] = useState<string[]>([]);
  const [mode,setMode] = useState("不重复抽签");
  const {values,error} = readChoices(raw,30);
  const tools = [
    {name:"不重复抽签",body:<Draw names={names}/>},
    {name:"随机分队",body:<Teams names={names}/>},
    {name:"现场投票",body:<Poll names={names}/>},
    {name:"聚餐点单",body:<MealTools names={names}/>},
    ...days.length ? [
      {name:"轮值安排",body:<Duties names={names} days={days}/>},
      {name:"找共同空闲日",body:<Availability names={names} days={days}/>},
    ] : [],
    {name:"沿路寻宝",body:<Hunt/>},
    {name:"同行计分",body:<Scoreboard names={names}/>},
    {name:"掷骰比点",body:<Dice names={names}/>},
    {name:"旅行比划猜",body:<Charades names={names}/>},
    {name:"记忆翻牌",body:<Pairs/>},
  ];
  return <details className="group-tools">
    <summary>同行小工具</summary>
    <p className="meta-line">抽签、投票、排班和旅途游戏。共用这台设备，刷新或离开行程后清空，不随分享导出。</p>
    {!names.length ? <>
      <Input.TextArea aria-label="同行昵称" placeholder="同行昵称，用逗号或换行隔开" rows={2} maxLength={1000}
        value={raw} onChange={event=>setRaw(event.target.value)}/>
      {error && <small>{error}</small>}
      <Button disabled={!!error} onClick={()=>setNames(values)}>使用名单</Button>
    </> : <>
      <div>{names.join("、")} <Popconfirm title="更换名单会清空所有玩法结果，继续吗？" onConfirm={()=>setNames([])}>
        <Button type="link" size="small">更换名单</Button>
      </Popconfirm></div>
      <select aria-label="选择同行玩法" value={mode} onChange={event=>setMode(event.target.value)}>
        {tools.map(tool=><option key={tool.name}>{tool.name}</option>)}
      </select>
      {tools.map(tool=><div key={tool.name} hidden={mode!==tool.name}>{tool.body}</div>)}
    </>}
  </details>;
}
