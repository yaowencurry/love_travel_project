import type { Scenario } from "./model";

/** 住宿安排。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "房源落地价",
    goal: "按晚价、一次性清洁费和税率比较同住天数的最终支出。",
    labels: ["入住晚数", "每行：房源 晚价 清洁费 税率百分数"],
    examples: ["2", "公寓 250 90 10\n酒店 310 0 0"],
    // 按晚价、一次性清洁费和税率比较同住天数的最终支出。
    solve([a, b], {num, int, price, cash, round, table, first}) {
      const offers=table(b,4,2).map(([name,p,f,t])=>({name,total:Math.round((price(p)*int(a)+price(f))*(1+num(t,0,100)/100))}));
      return "假设清洁费也计税，最低 "+first(offers,x=>x.total).name+"；"+offers.map(x=>x.name+" "+cash(x.total)).join("，");
    },
  },
  {
    title: "合住配房",
    goal: "按入住人数、每间容量和可订间数，自动拼出开销最低的房型组合。",
    labels: ["人数", "每行：房型 每间人数 每晚元 可订间数"],
    examples: ["5", "双床 2 210 3\n家庭 3 290 1"],
    // 按入住人数、每间容量和可订间数，自动拼出开销最低的房型组合。
    solve([a, b], {int, price, cash, table}) {
      const size=int(a,1,80),dp=Array.from({length:size+1},()=>({cost:Infinity,names:[] as string[]}));
      dp[0].cost=0;
      for(const [name,beds,rent,available] of table(b,4)){
        const cap=int(beds),p=price(rent);
        for(let k=0;k<Math.min(int(available,0),size);k++)for(let j=size;j>0;j--){
          const prev=dp[Math.max(0,j-cap)];
          if(prev.cost+p<dp[j].cost)dp[j]={cost:prev.cost+p,names:[...prev.names,name]};
        }
      }
      return dp[size].names.length?dp[size].names.join("、")+"；每晚合计 "+cash(dp[size].cost):"床位不足，请增加可订房量。";
    },
  },
  {
    title: "寄存柜拼装",
    goal: "不同规格行李只能放入不小于自身的柜子，先满足大件再分配小件。",
    labels: ["大件数", "小件数", "大柜数", "小柜数", "大柜单价", "小柜单价"],
    examples: ["2", "4", "4", "3", "20", "8"],
    // 不同规格行李只能放入不小于自身的柜子，先满足大件再分配小件。
    solve([a, b, c, d, e, f], {int, price, cash}) {
      const big=int(a,0),small=int(b,0),large=int(c,0),tiny=int(d,0);
      const count=price(e)<price(f)?Math.min(big+small,large):big+Math.max(0,small-tiny);
      const rest=big+small-count;
      return big>large||count>large||rest>tiny?"一件一柜时柜量不足，请更换寄存点。":"使用大柜 "+count+" 个、小柜 "+rest+" 个，共 "+cash(count*price(e)+rest*price(f));
    },
  },
  {
    title: "连住还是拆单",
    goal: "比较连续入住优惠与逐晚最低价，计入中途搬家的实际代价。",
    labels: ["每行：当晚原酒店元 另一酒店元", "原酒店连住折扣百分数", "每次换酒店元"],
    examples: ["400 200\n300 500\n400 220", "10", "80"],
    // 比较连续入住优惠与逐晚最低价，计入中途搬家的实际代价。
    solve([a, b, c], {num, price, cash, sum, round, table}) {
      const nights=table(a,2,2);
      let moves=0,prior=-1,total=0;
      for(const row of nights){
        const index=price(row[0])<=price(row[1])?0:1;
        if(prior!==-1&&prior!==index)moves++;
        prior=index;total+=price(row[index]);
      }
      const stay=Math.round(sum(nights.map(r=>price(r[0])))*(1-num(b,0,100)/100));
      total+=moves*price(c);
      return "连住 "+cash(stay)+"；逐晚方案 "+cash(total)+"，搬 "+moves+" 次。"+(stay<=total?"建议连住":"逐晚更低");
    },
  },
  {
    title: "入住缺夜检查",
    goal: "检查整个旅行日期内多段住宿的空缺和重复预订，退房日不占一晚。",
    labels: ["旅行开始", "返程日", "每行：住处 入住日 退房日"],
    examples: ["2027-04-01", "2027-04-05", "甲 2027-04-01 2027-04-02\n乙 2027-04-03 2027-04-05"],
    // 检查整个旅行日期内多段住宿的空缺和重复预订，退房日不占一晚。
    solve([a, b, c], {table, day, date, check}) {
      const start=day(a),end=day(b),out:string[]=[];
      check(end>start&&end-start<=90,"住宿跨度请填 1 至 90 晚");
      const stays=table(c,3).map(([name,x,y])=>{check(day(y)>day(x),"退房日须晚于入住日");return {name,l:day(x),r:day(y)};});
      for(let i=start;i<end;i++){
        const hits=stays.filter(x=>x.l<=i&&i<x.r);
        if(hits.length!==1)out.push(date(i)+(hits.length?" 重复："+hits.map(x=>x.name).join("、"):" 缺住宿"));
      }
      return out.join("；")||"全部夜晚各有一份住宿。";
    },
  },
  {
    title: "房源口碑校正",
    goal: "按评价样本数量向统一参考分回调，避免只看少数满分评价。",
    labels: ["参考分（十分制）", "参考样本数", "每行：房源 均分 评价数"],
    examples: ["8", "20", "甲 10 2\n乙 9 100"],
    // 按评价样本数量向统一参考分回调，避免只看少数满分评价。
    solve([a, b, c], {num, int, round, table}) {
      const weight=int(b);
      const picks=table(c,3,2).map(([name,s,k])=>{
        const votes=int(k,0,1e7);
        return {name,score:(num(s,0,10)*votes+num(a,0,10)*weight)/(weight+votes)};
      });
      return "按参考分加权："+picks.sort((x,y)=>y.score-x.score).map(x=>x.name+" "+round(x.score)).join("，");
    },
  },
  {
    title: "住远省钱吗",
    goal: "把每晚差价和多次往返新增的交通费、时间一起比较。",
    labels: ["住几晚", "近处每晚元", "远处每晚元", "每日往返次数", "每次往返多花元", "每次多用分钟"],
    examples: ["3", "450", "350", "2", "35", "40"],
    // 把每晚差价和多次往返新增的交通费、时间一起比较。
    solve([a, b, c, d, e, f], {int, price, cash}) {
      const nights=int(a),trips=nights*int(d);
      const diff=(price(b)-price(c))*nights-price(e)*trips;
      return "远住"+(diff>=0?"节省 ":"多花 ")+cash(Math.abs(diff))+"，多用 "+trips*int(f,0)+" 分。按每晚对应一天往返估算。";
    },
  },
  {
    title: "退房后取行李",
    goal: "在车站附近与酒店之间比较绕行成本，剔除赶不上发车的寄存方案。",
    labels: ["游览结束", "最迟到站", "每行：寄存点 去取件分钟 排队分钟 到车站分钟 费用元"],
    examples: ["16:30", "17:20", "酒店 30 5 28 0\n车站 25 10 5 26"],
    // 在车站附近与酒店之间比较绕行成本，剔除赶不上发车的寄存方案。
    solve([a, b, c], {int, price, cash, table, time, clock, first}) {
      const ready=time(a),limit=time(b);
      const options=table(c,5).map(([name,x,y,z,p])=>({name,end:ready+int(x,0)+int(y,0)+int(z,0),fee:price(p)}));
      const choice=first(options.filter(t=>t.end<=limit),t=>t.fee);
      return "可行方案中最省："+choice.name+" "+clock(choice.end)+" 到站，费用 "+cash(choice.fee);
    },
  },
  {
    title: "短租长住门槛",
    goal: "比较正常订房与多订几晚触发长住折扣，计入额外服务费。",
    labels: ["实际晚数", "每晚元", "门槛晚数", "达到后优惠百分数", "额外服务费元"],
    examples: ["6", "300", "7", "20", "50"],
    // 比较正常订房与多订几晚触发长住折扣，计入额外服务费。
    solve([a, b, c, d, e], {num, int, price, cash, round, check}) {
      const nights=int(a),qty=int(c);
      check(qty>nights,"已达到门槛，无需多订");
      const diff=price(b)*nights-Math.round(qty*price(b)*(100-num(d,0,100))/100)-price(e);
      return (diff>0?"多订节省 ":"多订增加 ")+cash(Math.abs(diff))+"，请先确认提前离店不会取消优惠。";
    },
  },
  {
    title: "落地补觉可行性",
    goal: "按最早入住、实际抵达和再次出门时间评估可休息窗口。",
    labels: ["抵达酒店", "可入住时刻", "出门时刻", "洗漱准备分钟", "想休息分钟"],
    examples: ["11:40", "14:00", "16:00", "30", "120"],
    // 按最早入住、实际抵达和再次出门时间评估可休息窗口。
    solve([a, b, c, d, e], {int, time, clock}) {
      const start=Math.max(time(a),time(b)),available=Math.max(0,time(c)-start-int(d,0)),delta=available-int(e);
      return "同日最早 "+clock(start)+" 进房，可休息 "+available+" 分，"+(delta<0?"少 "+(-delta)+" 分，建议提前入住或推迟出门":"满足计划。");
    },
  },
];
