import type { Scenario } from "./model";

/** 交通接驳。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "换乘班次筛选",
    goal: "根据到站、换站时间和余量，选最早赶得上的同日班次。",
    labels: ["到站", "换站分钟", "预留分钟", "发车时刻列表"],
    examples: ["10:18", "25", "10", "10:35 11:10 10:55"],
    // 根据到站、换站时间和余量，选最早赶得上的同日班次。
    solve([a, b, c, d], {int, words, time, clock}) {
      const ready=time(a)+int(b,0)+int(c,0);
      const trips=words(d).map(time).filter(x=>x>=ready);
      return trips.length?"最早乘 "+clock(Math.min(...trips))+"，预留后余 "+(Math.min(...trips)-ready)+" 分。":"当日班次都赶不上，请调整前段。";
    },
  },
  {
    title: "通勤票封顶",
    goal: "对比逐次、每日封顶与多日通票，找最低总费用。",
    labels: ["单程元", "每日封顶元", "全程通票元", "每天乘车次数"],
    examples: ["5", "16", "42", "4 2 5"],
    // 对比逐次、每日封顶与多日通票，找最低总费用。
    solve([a, b, c, d], {int, price, cash, sum, words}) {
      const rides=words(d).map(v=>int(v,0));
      const basic=sum(rides)*price(a),cap=sum(rides.map(v=>Math.min(v*price(a),price(b))));
      const pass=price(c);
      return "逐次 "+cash(basic)+"，封顶 "+cash(cap)+"，通票 "+cash(pass)+"；最低 "+cash(Math.min(pass,basic,cap))+"，需核对区域。";
    },
  },
  {
    title: "飞行跨时区",
    goal: "按两地当日 UTC 偏移量和到达日差还原实际飞行时间。",
    labels: ["起飞", "落地", "到达日期差（可为负）", "起点偏移小时", "终点偏移小时"],
    examples: ["23:30", "06:00", "1", "8", "9"],
    // 按两地当日 UTC 偏移量和到达日差还原实际飞行时间。
    solve([a, b, c, d, e], {num, round, time, check}) {
      const signed=(s:string)=>s.startsWith("-")?-num(s.slice(1),0,14):num(s,0,14);
      const diff=signed(c);
      check(Number.isInteger(diff)&&Math.abs(diff)<=3,"日期差用整数天");
      const duration=time(b)-time(a)+diff*1440+60*(signed(d)-signed(e));
      check(duration>0,"请核对偏移方向与落地日期");
      return "实际在途 "+round(duration)+" 分钟，请使用出行日适用的偏移量。";
    },
  },
  {
    title: "机场交通比价",
    goal: "计入往返车费、停放和同行人数，比较机场停车与接送方案。",
    labels: ["人数", "单人往返快线元", "包车单程元", "停车天数", "每日停车元", "自驾往返油路费元"],
    examples: ["3", "60", "95", "4", "30", "40"],
    // 计入往返车费、停放和同行人数，比较机场停车与接送方案。
    solve([a, b, c, d, e, f], {int, price, cash, first}) {
      const modes=[{name:"快线",fee:int(a)*price(b)},{name:"包车",fee:2*price(c)},{name:"自驾",fee:int(d)*price(e)+price(f)}];
      return modes.map(x=>x.name+" "+cash(x.fee)).join("，")+"；能坐下全员时优先"+first(modes,x=>x.fee).name;
    },
  },
  {
    title: "错峰等车",
    goal: "按首班、班距和末班推算抵达站台后需等待多久。",
    labels: ["首班", "固定班距分钟", "末班", "到站台"],
    examples: ["08:10", "12", "20:10", "09:03"],
    // 按首班、班距和末班推算抵达站台后需等待多久。
    solve([a, b, c, d], {int, time, clock, check}) {
      const start=time(a),end=time(c),gap=int(b),arrival=time(d);
      check(end>=start,"只支持同日班次");
      const next=start+Math.max(0,Math.ceil((arrival-start)/gap))*gap;
      return next>end?"已无可乘班次。":"预计 "+clock(next)+" 上车，等候 "+(next-arrival)+" 分钟。";
    },
  },
  {
    title: "少走路换乘",
    goal: "控制换乘次数和步行米数后，找用时最短的公共交通路线。",
    labels: ["最多换乘", "最多步行米", "每行：路线 换乘数 步行米 总分钟"],
    examples: ["1", "600", "地铁 2 200 30\n直达车 0 500 50\n专线 1 400 38"],
    // 控制换乘次数和步行米数后，找用时最短的公共交通路线。
    solve([a, b, c], {int, table, first}) {
      const r=table(c,4).map(([name,t,w,m])=>({name,t:int(t,0),w:int(w,0,100000),m:int(m)}));
      const pick=first(r.filter(x=>x.t<=int(a,0)&&x.w<=int(b,0,100000)),x=>x.m);
      return pick.name+"，"+pick.m+" 分，步行 "+pick.w+" 米，换乘 "+pick.t+" 次。";
    },
  },
  {
    title: "租车超里程",
    goal: "按每天免费公里、超额费和不限里程日租价，选择更省的租车合同。",
    labels: ["租用天数", "总公里", "限里程日租元", "每日含公里", "超额每公里元", "不限日租元"],
    examples: ["3", "720", "180", "150", "2", "260"],
    // 按每天免费公里、超额费和不限里程日租价，选择更省的租车合同。
    solve([a, b, c, d, e, f], {num, int, price, cash, round}) {
      const days=int(a),extra=Math.max(0,num(b)-days*num(d));
      const diff=days*(price(c)-price(f))+Math.round(extra*price(e));
      return "按全程合并额度，超 "+round(extra)+" 公里，"+(diff>0?"不限里程省 ":"限里程省 ")+cash(Math.abs(diff));
    },
  },
  {
    title: "满油续航分段",
    goal: "按油耗与保留油量，沿里程标选最少的补油站或指出断档。",
    labels: ["油箱升", "保留升", "百公里升", "总里程公里", "沿途油站公里标"],
    examples: ["50", "10", "8", "900", "150 360 480 660"],
    // 按油耗与保留油量，沿里程标选最少的补油站或指出断档。
    solve([a, b, c, d, e], {num, round, words, check}) {
      const reach=(num(a)-num(b))*100/num(c,0.1),end=num(d,1);
      check(reach>0,"预留量需低于油箱容量");
      const stations=words(e).map(v=>num(v));
      let pos=0;
      const plan:string[]=[];
      while(pos+reach<end){
        const next=Math.max(pos,...stations.filter(s=>s<=pos+reach));
        if(next===pos)return "从 "+pos+" 公里起有断档，需在 "+round(pos+reach)+" 公里前另找补给。";
        plan.push(next+" 公里加满");pos=next;
      }
      return plan.join("；")||"按满油出发可直达，路况变化需重算。";
    },
  },
  {
    title: "跨城联票风险",
    goal: "分开买票时用误车概率和改签损失比较联票溢价。",
    labels: ["分段票合计元", "联票元", "误车概率百分数", "分段额外损失元"],
    examples: ["400", "450", "15", "500"],
    // 分开买票时用误车概率和改签损失比较联票溢价。
    solve([a, b, c, d], {num, price, cash, round}) {
      const risk=price(a)+Math.round(price(d)*num(c,0,100)/100);
      const diff=risk-price(b);
      return "若联票完全保障换乘，分段期望成本 "+cash(risk)+"，"+(diff>0?"联票低 ":"分段低 ")+cash(Math.abs(diff))+"。请核对保障条款。";
    },
  },
  {
    title: "接机停车时机",
    goal: "结合落地、取行李和免费停车期，推算接机车辆的入场窗口。",
    labels: ["预计落地", "下机取行李分钟", "入场后步行分钟", "免费停留分钟"],
    examples: ["15:10", "40", "8", "20"],
    // 结合落地、取行李和免费停车期，推算接机车辆的入场窗口。
    solve([a, b, c, d], {int, time, clock}) {
      const meet=time(a)+int(b,0),walk=int(c,0),free=int(d,0);
      return free<walk*2?"免费时段不足以覆盖接送往返步行。":"假设会合即返，建议 "+clock(meet+walk-free)+" 至 "+clock(meet-walk)+" 入场，"+clock(meet)+" 会合。";
    },
  },
];
