import { type Mission, rows, mins, clock, share } from "./model";

/** 动态排程。每个策略只派生待办，不写入归档。 */
export const timing:Mission[]=[
  // 从每天第一项预订开始，逐项扣掉提前量、路程和洗漱时间。
  {title:"倒排起床闹钟", action:"已设闹钟", purpose:"从每天第一项预订开始，逐项扣掉提前量、路程和洗漱时间。",
    fields:[{"label": "路程分钟", "kind": "count", "example": "例如 40", "min": 1, "max": 1440}, {"label": "准备分钟", "kind": "count", "example": "例如 30", "min": 1, "max": 1440}],
    plan:(c,[a,b])=>{
      const first=new Map<string,typeof c.bookings[number]>();
      for(const item of c.bookings){
        const old=first.get(item.date);
        if(!old||mins(item.deadline)-item.buffer_minutes<mins(old.deadline)-old.buffer_minutes) first.set(item.date,item);
      }
      return [...first.values()].map(item=>{
        const start=mins(item.deadline)-item.buffer_minutes-(+a);
        return item.date+" · "+clock(start-(+b))+" 起床，"+clock(start)+" 出门赶 "+item.name;
      });
    }},
  // 在同日两项预订之间留足转场时间，找能安排休息的间隙。
  {title:"找能插入的空档", action:"已核实空档", purpose:"在同日两项预订之间留足转场时间，找能安排休息的间隙。",
    fields:[{"label": "前项占用及转场分钟", "kind": "count", "example": "例如 120", "min": 1, "max": 1440}, {"label": "至少空闲分钟", "kind": "count", "example": "例如 30", "min": 1, "max": 1440}],
    plan:(c,[a,b])=>{
      const gaps=c.bookings.slice(1).flatMap((next,i)=>{
        const last=c.bookings[i],start=mins(last.deadline)+(+a),end=mins(next.deadline)-next.buffer_minutes;
        return last.date===next.date&&end-start>=+b?[next.date+" "+clock(start)+" 至 "+clock(end)+"，可用 "+(end-start)+" 分钟。先核实 "+last.name+" 实际结束时间。"]:[];
      });
      return gaps.length?gaps:"没有满足条件的预订间隙";
    }},
  // 假设所有预订前都要转场，检查统一延误后哪些抵达目标受影响。
  {title:"延误波及范围", action:"已处理延误", purpose:"假设所有预订前都要转场，检查统一延误后哪些抵达目标受影响。",
    fields:[{"label": "前项原占用分钟", "kind": "count", "example": "例如 270", "min": 1, "max": 1440}, {"label": "新增延误分钟", "kind": "count", "example": "例如 60", "min": 1, "max": 1440}],
    plan:(c,[a,b])=>{
      const risks=c.bookings.slice(1).flatMap((next,i)=>{
        const prev=c.bookings[i];
        const gap=(Date.parse(next.date)-Date.parse(prev.date))/60000+mins(next.deadline)-next.buffer_minutes-mins(prev.deadline)-(+a);
        return gap<+b?[prev.name+" → "+next.name+" 需追回 "+(+b-gap)+" 分钟，尽早联系下一站。"]:[];
      });
      return risks.length?risks:"在给定占用时间内，后续抵达目标仍有余量";
    }},
  // 按输入顺序均分游玩时间，先扣除每次转场，尾数按分钟分给前几站。
  {title:"多站限时游", action:"已逛完这站", purpose:"按输入顺序均分游玩时间，先扣除每次转场，尾数按分钟分给前几站。",
    fields:[{"label": "地点，每行一项", "kind": "lines", "example": "茶园\n邮局\n竹林", "min": 2}, {"label": "开始", "kind": "time", "example": "如 08:30"}, {"label": "结束", "kind": "time", "example": "如 08:30"}, {"label": "站间分钟", "kind": "count", "example": "例如 15", "min": 0, "max": 1440}],
    plan:(c,[a,b,d,e])=>{
      const stops=rows(a),available=mins(d)-mins(b)-(stops.length-1)*+e;
      if(available<stops.length)return "请延后结束时间或减少转场";
      let cursor=mins(b);
      return stops.map((name,i)=>{
       const start=cursor;
       cursor+=share(available,stops.length,i);
       const end=cursor;
       cursor+=+e;
       return name+" "+clock(start)+"–"+clock(end);
      });
    }},
  // 考虑步行和进站，判断现在还能否赶上末班，给出最晚离开时刻。
  {title:"赶末班车", action:"已查末班", purpose:"考虑步行和进站，判断现在还能否赶上末班，给出最晚离开时刻。",
    fields:[{"label": "现在", "kind": "time", "example": "如 08:30"}, {"label": "末班", "kind": "time", "example": "如 08:30"}, {"label": "步行分钟", "kind": "count", "example": "例如 18", "min": 1, "max": 1440}, {"label": "进站分钟", "kind": "count", "example": "例如 8", "min": 1, "max": 1440}],
    plan:(c,[a,b,d,e])=>{
      const leave=mins(b)-(+d)-(+e),delta=leave-mins(a);
      return ["同日最迟 "+clock(leave)+" 离开，"+(delta<0?"已晚 "+(-delta)+" 分钟，请查备用交通":"还有 "+delta+" 分钟，确认站台方向")];
    }},
  // 将归档绕行两段与充电时间合并，分别给出到桩、离桩、到终点的时刻。
  {title:"充电到达计划", action:"已完成本段", purpose:"将归档绕行两段与充电时间合并，分别给出到桩、离桩、到终点的时刻。",
    fields:[{"label": "出发", "kind": "time", "example": "如 08:30"}, {"label": "充电及等候分钟", "kind": "count", "example": "例如 40", "min": 1, "max": 1440}],
    plan:(c,[a,b])=>{
      return (c.session.charging_stops??[]).flatMap(s=>{
        const arrive=mins(a)+Math.ceil(s.arrival.minutes),leave=arrive+(+b);
        return [clock(arrive)+" 到桩 · "+s.arrival.end.name,clock(leave)+" 离桩，预计 "+clock(leave+Math.ceil(s.onward.minutes))+" 到 "+s.onward.end.name];
      });
    }},
  // 用孩子的午睡区间核对每天预订的提前到场窗口，列出重叠分钟。
  {title:"午睡避让", action:"已确认午睡", purpose:"用孩子的午睡区间核对每天预订的提前到场窗口，列出重叠分钟。",
    fields:[{"label": "午睡开始", "kind": "time", "example": "如 08:30"}, {"label": "午睡结束", "kind": "time", "example": "如 08:30"}],
    plan:(c,[a,b])=>{
      if(mins(a)>=mins(b))return "午睡结束需晚于开始";
      const conflicts=c.bookings.flatMap(r=>{
       const end=mins(r.deadline),overlap=Math.min(end,mins(b))-Math.max(end-r.buffer_minutes,mins(a));
       return overlap>0?[r.date+" "+r.name+" 与午睡重叠 "+overlap+" 分钟，考虑提前午休。"]:[];
      });
      return conflicts.length?conflicts:"午睡未占用已知提前窗口，另核对交通";
    }},
  // 等车期间按姓名分配连续值守时段，余下分钟依次补齐。
  {title:"轮流看行李", action:"已交接", purpose:"等车期间按姓名分配连续值守时段，余下分钟依次补齐。",
    fields:[{"label": "值守人，每行一项", "kind": "lines", "example": "甲\n乙", "min": 2}, {"label": "开始值守", "kind": "time", "example": "如 08:30"}, {"label": "候车分钟", "kind": "count", "example": "例如 45", "min": 1, "max": 1440}],
    plan:(c,[a,b,d])=>{
      const people=rows(a);
      if(+d<people.length)return "值守时间不足每人一分钟";
      let start=mins(b);
      return people.map((person,i)=>{
        const from=start;
        start+=share(+d,people.length,i);
        return person+" "+clock(from)+"–"+clock(start)+"，交接时点清件数";
      });
    }},
  // 按批次容量和发车间隔估计能否在截止前轮到全组，默认同行不拆分。
  {title:"排队止损", action:"已决定是否排队", purpose:"按批次容量和发车间隔估计能否在截止前轮到全组，默认同行不拆分。",
    fields:[{"label": "前方人数", "kind": "count", "example": "例如 19", "min": 0, "max": 5000}, {"label": "每批容量", "kind": "count", "example": "例如 10", "min": 1, "max": 1440}, {"label": "每批间隔分钟", "kind": "count", "example": "例如 15", "min": 1, "max": 1440}, {"label": "还能等分钟", "kind": "count", "example": "例如 25", "min": 1, "max": 1440}],
    plan:(c,[a,b,d,e])=>{
      const people=c.req?.travelers??1;
      if(people>+b)return "同行人数超过单批容量，请分组";
      const batch=Math.ceil((+a+people)/+b),wait=(batch-1)*+d;
      return ["若首批现在出发，全组第 "+batch+" 批，约等 "+wait+" 分钟。"+(wait>+e?"超时，改选备用活动":"可以候场，留意现场通知")];
    }},
  // 跨日比较前一晚最后一项与次日第一项，扣去夜间收尾和晨间准备。
  {title:"睡眠窗口", action:"已核对休息时间", purpose:"跨日比较前一晚最后一项与次日第一项，扣去夜间收尾和晨间准备。",
    fields:[{"label": "收尾及准备分钟", "kind": "count", "example": "例如 90", "min": 1, "max": 1440}, {"label": "希望睡满小时", "kind": "count", "example": "例如 8", "min": 1, "max": 24}],
    plan:(c,[a,b])=>{
      const pairs=c.bookings.slice(1).flatMap((r,i)=>{
       const last=c.bookings[i];
       if(Date.parse(r.date)-Date.parse(last.date)!==86400000)return [];
       const gap=1440-mins(last.deadline)+mins(r.deadline)-r.buffer_minutes-(+a);
       return [last.date+" 按预订上限推算可休息 "+Math.max(0,gap)+" 分钟，"+(gap<+b*60?"建议减掉夜间安排":"另核对路程与实际结束时间")];
      });
      return pairs.length?pairs:"需要连续两天的预订";
    }},
];
