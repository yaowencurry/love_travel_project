/** 昵称与选项使用相同的分隔规则，拒绝重名，避免票数、分队和轮值混淆。 */
export function readChoices(raw:string,limit:number) {
  const values = raw.split(/[\n,，、]/).map(value=>value.trim()).filter(Boolean);
  if (values.length<2 || values.length>limit) return {values,error:`请填写 2 至 ${limit} 项`};
  if (values.some(value=>value.length>24)) return {values,error:"每项最多 24 字"};
  return {values,error:new Set(values).size===values.length ? "" : "请区分重复项"};
}

/** 在副本上洗牌再轮流发到各队，不修改原名单，最大人数差为一。 */
export function divideTeams(names:string[],count:number) {
  const pool = [...names];
  for (let last=pool.length-1;last>0;last--) {
    const pick = Math.floor(Math.random()*(last+1));
    [pool[last],pool[pick]] = [pool[pick],pool[last]];
  }
  const teams = Array.from({length:count},():string[]=>[]);
  pool.forEach((name,index)=>teams[index%count].push(name));
  return teams;
}

/** 完成投票才展示赢家；平票时保留全部并列项，不擅自选第一项。 */
export function tally(options:string[],votes:string[]) {
  const scores = options.map(name=>({name,count:votes.filter(value=>name===value).length}));
  const highest = Math.max(...scores.map(item=>item.count));
  const leaders = scores.filter(item=>item.count===highest);
  const result = `${leaders.length>1?"并列":"胜出"} · ${leaders.map(item=>item.name).join("、")}（${highest} 票）`;
  return {scores,result};
}

/** 按行程顺序轮换，展示和下载共用同一份文本。 */
export function dutyRows(days:number[],names:string[],first:number,task:string) {
  return days.map((day,index)=>`第 ${day} 天 · ${task.trim()} · ${names[(first+index)%names.length]}`);
}
/** 九宫格共八条线，重复点击取消标记后重新计算，交叉点可以同时贡献多条线。 */
export function foundLines(found:number[]) {
  const lines=[[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];
  return lines.filter(line=>line.every(position=>found.includes(position))).length;
}

/** 舍掉不能均分为六份的四个字节值，避免直接取余导致小点数偏多。 */
export function throwDie() {
  const bytes=new Uint8Array(1);
  do {crypto.getRandomValues(bytes)} while (bytes[0]>=252);
  return 1+bytes[0]%6;
}
