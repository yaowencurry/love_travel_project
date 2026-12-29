import type { Scenario } from "./model";

/** 路线取舍。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "限时挑景点",
    goal: "时间不够逛完时，在总分钟数内选出偏好总分最高的组合。",
    labels: ["分钟上限", "每行：景点 分钟 喜爱分"],
    examples: ["120", "老街 70 7\n茶馆 50 6\n山顶 100 10"],
    // 时间不够逛完时，在总分钟数内选出偏好总分最高的组合。
    solve([a, b], {num, int, round, table}) {
      const limit=int(a,1,1440);
      const slots=Array.from({length:limit+1},()=>({score:0,places:[] as string[]}));
      // 逆序更新，每处最多选一次；并列时保留靠前的候选。
      for(const [name,duration,value] of table(b,3)){
        const cost=int(duration), gain=num(value,0.01);
        for(let j=limit;j>=cost;j--){
          const prev=slots[j-cost];
          if(prev.score+gain>slots[j].score) slots[j]={score:prev.score+gain,places:[...prev.places,name]};
        }
      }
      const best=slots[limit];
      return best.score?best.places.join("、")+"，"+limit+" 分钟内合计 "+round(best.score)+" 分；请另留交通时间。":"没有单项能放入时限，建议放宽时间。";
    },
  },
  {
    title: "闭馆前排顺序",
    goal: "多个地点都有最晚离开时间，先排截止早的，定位第一处超时。",
    labels: ["首次抵达时刻", "站间分钟", "每行：地点 游览分钟 闭馆时刻"],
    examples: ["13:00", "15", "公园 60 18:00\n展馆 50 14:30"],
    // 多个地点都有最晚离开时间，先排截止早的，定位第一处超时。
    solve([a, b, c], {int, table, time, clock}) {
      let t=time(a);
      const stops=table(c,3).map(([name,m,end])=>({name,m:int(m),end:time(end)})).sort((x,y)=>x.end-y.end);
      return stops.map(({name,m,end},i)=>{
        if(i)t+=int(b,0);
        const start=t;
        t+=m;
        return name+" "+clock(start)+"–"+clock(t)+(t>end?"，超时 "+(t-end)+" 分，需缩短":"");
      }).join("；");
    },
  },
  {
    title: "分天不折返",
    goal: "沿既定路线切成两天，在不改变顺序的前提下让两天时长尽量均衡。",
    labels: ["每行：地点 含交通分钟"],
    examples: ["古镇 90\n桥 40\n书店 110"],
    // 沿既定路线切成两天，在不改变顺序的前提下让两天时长尽量均衡。
    solve([a], {int, sum, table, first}) {
      const r=table(a,2,2), total=sum(r.map(x=>int(x[1])));
      let left=0;
      const cuts=r.slice(0,-1).map((x,i)=>({i:i+1,used:left+=int(x[1])}));
      const best=first(cuts,x=>Math.abs(2*x.used-total));
      const names=(v:string[][])=>v.map(x=>x[0]).join("、");
      return "首日 "+names(r.slice(0,best.i))+" "+best.used+" 分；次日 "+names(r.slice(best.i))+" "+(total-best.used)+" 分。";
    },
  },
  {
    title: "等候空档配活动",
    goal: "按空档匹配能来回且不耽误集合的活动，优先可玩时间最长的一项。",
    labels: ["现在", "集合时刻", "预留分钟", "每行：项目 单程分钟 游玩分钟"],
    examples: ["09:10", "10:30", "10", "逛街 15 30\n展厅 10 45\n喝茶 5 70"],
    // 按空档匹配能来回且不耽误集合的活动，优先可玩时间最长的一项。
    solve([a, b, c, d], {int, table, time, clock, first, check}) {
      const limit=time(b)-time(a)-int(c,0);
      check(limit>0,"集合前没有可用的同日空档");
      const rows=table(d,3).map(([name,t,m])=>({name,m:int(m),total:2*int(t,0)+int(m)})).filter(x=>x.total<=limit);
      const best=first(rows,x=>-x.m);
      return "选"+best.name+"，可玩 "+best.m+" 分，预计 "+clock(time(a)+best.total)+" 回到集合点。";
    },
  },
  {
    title: "就近串游",
    goal: "已有平面地图坐标时，从起点逐站挑最近的一站，估算步行里程。",
    labels: ["每行：地点 东向米 北向米（首行为起点）"],
    examples: ["车站 0 0\n茶园 600 800\n湖边 300 400"],
    // 已有平面地图坐标时，从起点逐站挑最近的一站，估算步行里程。
    solve([a], {num, round, table, first}) {
      const pts=table(a,3,2).map(([name,x,y])=>({name,x:num(x),y:num(y)}));
      let here=pts.shift()!,length=0;
      const route=[here.name];
      while(pts.length){
        const dist=(p:typeof here)=>Math.hypot(here.x-p.x,here.y-p.y);
        const near=first(pts,dist);
        length+=dist(near);
        pts.splice(pts.indexOf(near),1);
        here=near;route.push(here.name);
      }
      return route.join(" → ")+"；直线累计 "+round(length/1000)+" 公里，非道路导航。";
    },
  },
  {
    title: "跨夜开放窗口",
    goal: "夜市或展演跨过午夜时，计算到场后还能停留多久。",
    labels: ["开门时刻", "关门时刻", "预计抵达"],
    examples: ["18:30", "01:00", "23:40"],
    // 夜市或展演跨过午夜时，计算到场后还能停留多久。
    solve([a, b, c], {time, check}) {
      const start=time(a);
      let end=time(b),arrival=time(c);
      check(start!==end,"请核实开关门时间");
      if(end<start){end+=1440;if(arrival<end-1440)arrival+=1440;}
      if(arrival>=end)return "到达时已结束，请改期。";
      return "等候 "+Math.max(0,start-arrival)+" 分，可停留 "+(end-Math.max(start,arrival))+" 分钟。";
    },
  },
  {
    title: "雨天替补",
    goal: "为每个受雨影响的户外项目分配一项不重复且不超时的室内替补。",
    labels: ["每行：户外项目 可用分钟", "每行：室内项目 所需分钟"],
    examples: ["登塔 90\n游船 40", "书店 30\n博物馆 80"],
    // 为每个受雨影响的户外项目分配一项不重复且不超时的室内替补。
    solve([a, b], {int, table, first}) {
      const pool=table(b,2).map(([name,m])=>({name,m:int(m)}));
      return table(a,2).sort((x,y)=>int(x[1])-int(y[1])).map(([place,m])=>{
        const limit=int(m), valid=pool.filter(x=>x.m<=limit);
        if(!valid.length)return place+" 暂无合适替补";
        const pick=first(valid,x=>-x.m);
        pool.splice(pool.indexOf(pick),1);
        return place+" → "+pick.name+"，余 "+(limit-pick.m)+" 分";
      }).join("；");
    },
  },
  {
    title: "周休排雷",
    goal: "对照各景点的固定休息日，列出旅程内可参观的具体日期。",
    labels: ["首日", "旅行天数", "每行：场馆 休息星期（周一为1，周日为7）"],
    examples: ["2027-01-04", "3", "美术馆 1\n书店 2"],
    // 对照各景点的固定休息日，列出旅程内可参观的具体日期。
    solve([a, b, c], {int, table, day, date}) {
      const start=day(a),count=int(b,1,14);
      return table(c,2).map(([name,rest])=>{
        const off=int(rest,1,7);
        const days=Array.from({length:count},(_,i)=>start+i).filter(d=>(d+3)%7+1!==off);
        return name+"："+(days.map(date).join("、")||"行程内均休息");
      }).join("；")+"，临时调整另核。";
    },
  },
  {
    title: "连游节奏",
    goal: "按体力上限给连续活动插入休息，并指出需要拆分的长项目。",
    labels: ["连续上限分钟", "单次休息分钟", "每行：项目 分钟"],
    examples: ["90", "15", "展厅 55\n古道 60\n街巷 25"],
    // 按体力上限给连续活动插入休息，并指出需要拆分的长项目。
    solve([a, b, c], {int, table}) {
      const limit=int(a),pause=int(b);
      let used=0;
      const out:string[]=[];
      for(const [name,m] of table(c,2)){
        const cost=int(m);
        if(cost>limit){out.push(name+"需拆分成至少 "+Math.ceil(cost/limit)+" 段");used=limit;continue;}
        if(used+cost>limit){out.push(name+"前休息 "+pause+" 分");used=0;}
        used+=cost;
      }
      return out.join("；")||"当前活动合计未超过连续上限。";
    },
  },
  {
    title: "主题平衡",
    goal: "在每类只留一个点的前提下按评分选出不同体验，避免全程同类打卡。",
    labels: ["最多项目数", "每行：地点 类别 得分"],
    examples: ["2", "博物馆 文化 9\n书店 文化 8\n湖畔 自然 7"],
    // 在每类只留一个点的前提下按评分选出不同体验，避免全程同类打卡。
    solve([a, b], {num, int, table}) {
      const entries=table(b,3).map(([name,type,s])=>({name,type,s:num(s)})).sort((x,y)=>y.s-x.s);
      const seen=new Set<string>();
      return entries.filter(x=>!seen.has(x.type)&&seen.add(x.type)).slice(0,int(a)).map(x=>x.type+"·"+x.name).join("、");
    },
  },
];
