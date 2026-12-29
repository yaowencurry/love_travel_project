import type { Scenario } from "./model";

/** 结伴出行。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "多数可出发日",
    goal: "全员无法同日出发时，找覆盖人数最多的日期并列出缺席成员。",
    labels: ["每行：昵称 可出发首日 末日"],
    examples: ["甲 2027-03-01 2027-03-03\n乙 2027-03-03 2027-03-05\n丙 2027-03-06 2027-03-07"],
    // 全员无法同日出发时，找覆盖人数最多的日期并列出缺席成员。
    solve([a], {table, day, date, first, check}) {
      const people=table(a,3,2).map(([name,s,e])=>({name,s:day(s),e:day(e)}));
      check(people.every(x=>x.e>=x.s),"起始日需早于或等于末日");
      const slots=people.map(p=>({d:p.s,away:people.filter(x=>x.s>p.s||x.e<p.s)})).sort((x,y)=>x.d-y.d);
      const best=first(slots,x=>x.away.length);
      return date(best.d)+" 可到 "+(people.length-best.away.length)+" 人；缺席："+(best.away.map(x=>x.name).join("、")||"无");
    },
  },
  {
    title: "同城碰头窗口",
    goal: "比较各人的最早抵达与最晚离开时间，求共同可用时长及瓶颈。",
    labels: ["每行：昵称 抵达 离开"],
    examples: ["阿北 10:00 16:30\n小南 11:40 18:00"],
    // 比较各人的最早抵达与最晚离开时间，求共同可用时长及瓶颈。
    solve([a], {table, time, clock, first, check}) {
      const team=table(a,3,2).map(([name,s,e])=>({name,s:time(s),e:time(e)}));
      check(team.every(x=>x.e>x.s),"请填写同日有效窗口");
      const last=first(team,x=>-x.s),early=first(team,x=>x.e);
      return early.e>last.s?clock(last.s)+" 至 "+clock(early.e)+" 共 "+(early.e-last.s)+" 分；"+early.name+" 先离开。":last.name+" 抵达前"+early.name+" 已需离开，建议拆分。";
    },
  },
  {
    title: "公平集合站",
    goal: "每个候选站给出全员路程，优先让最远的人少走，并列时比较总耗时。",
    labels: ["每行：站名 各人分钟数"],
    examples: ["中心 20 50 35\n东口 40 42 38"],
    // 每个候选站给出全员路程，优先让最远的人少走，并列时比较总耗时。
    solve([a], {int, sum, lines, words, first, check}) {
      const stops=lines(a,2).map(row=>{
        const [name,...v]=words(row);
        const costs=v.map(x=>int(x,0));
        return {name,costs,max:Math.max(...costs)};
      });
      check(stops.every(x=>x.costs.length>=2&&x.costs.length===stops[0].costs.length),"每站按同一顺序给出全员路程");
      const best=first(stops.sort((x,y)=>sum(x.costs)-sum(y.costs)),x=>x.max);
      return best.name+"，最长 "+best.max+" 分，全员 "+sum(best.costs)+" 分。";
    },
  },
  {
    title: "偏好共识排名",
    goal: "合并多人的有序愿望单，用排名积分选出共识最高的地点。",
    labels: ["每人一行：按偏好排列相同的一组地点"],
    examples: ["湖畔 茶园 古城\n古城 茶园 湖畔\n茶园 古城 湖畔"],
    // 合并多人的有序愿望单，用排名积分选出共识最高的地点。
    solve([a], {sum, lines, words, unique, check}) {
      const ballots=lines(a,2).map(words);
      const options=unique(ballots[0]);
      check(ballots.every(v=>v.length===options.length&&options.every(x=>v.includes(x))),"每人需填写完全相同的候选，各写一次");
      const result=options.map(name=>({name,score:sum(ballots.map(v=>v.length-v.indexOf(name)))}));
      return result.sort((x,y)=>y.score-x.score).map(x=>x.name+" "+x.score+" 分").join("，");
    },
  },
  {
    title: "出游分车",
    goal: "先按大团优先，把不能拆开的家庭安排到能坐下且剩余座位最少的车。",
    labels: ["每行：车名 可用座位", "每行：家庭名 人数"],
    examples: ["甲车 4\n乙车 6", "小王家 3\n小何家 5"],
    // 先按大团优先，把不能拆开的家庭安排到能坐下且剩余座位最少的车。
    solve([a, b], {int, table, first}) {
      const cars=table(a,2).map(([name,n])=>({name,left:int(n)}));
      const groups=table(b,2).map(([name,n])=>({name,n:int(n)})).sort((x,y)=>y.n-x.n);
      return groups.map(g=>{
        const fits=cars.filter(x=>x.left>=g.n);
        if(!fits.length)return g.name+" 暂未排下，需调车";
        const car=first(fits,x=>x.left);
        car.left-=g.n;return g.name+"坐"+car.name;
      }).join("；");
    },
  },
  {
    title: "轮值分工",
    goal: "把待办分给当前负担最轻的人，优先安排高耗时事项。",
    labels: ["成员昵称", "每行：任务 预计分钟"],
    examples: ["甲 乙", "查票 30\n订餐 20\n带伞 5"],
    // 把待办分给当前负担最轻的人，优先安排高耗时事项。
    solve([a, b], {int, table, words, unique, first}) {
      const crew=unique(words(a)).map(name=>({name,jobs:[] as string[],load:0}));
      const jobs=table(b,2).map(([task,m])=>({task,m:int(m)})).sort((x,y)=>y.m-x.m);
      for(const job of jobs){
        const who=first(crew,x=>x.load);
        who.load+=job.m;who.jobs.push(job.task);
      }
      return crew.map(x=>x.name+"："+(x.jobs.join("、")||"待命")+" "+x.load+" 分").join("；");
    },
  },
  {
    title: "同行预算交集",
    goal: "按每人的最低舒适开销和最高承受额度，算出统一人均标准或分歧金额。",
    labels: ["每行：昵称 下限元 上限元"],
    examples: ["甲 400 700\n乙 500 800"],
    // 按每人的最低舒适开销和最高承受额度，算出统一人均标准或分歧金额。
    solve([a], {price, cash, table, first, check}) {
      const team=table(a,3,2).map(([name,l,h])=>({name,l:price(l),h:price(h)}));
      check(team.every(x=>x.l<=x.h),"最低开销不能超过上限");
      const low=first(team,x=>-x.l),high=first(team,x=>x.h);
      return low.l<=high.h?"人均 "+cash(low.l)+"至 "+cash(high.h):low.name+" 与 "+high.name+" 差 "+cash(low.l-high.h)+"，建议自选升级。";
    },
  },
  {
    title: "同行兴趣分组",
    goal: "按共同兴趣数优先配对，剩下单人时安排第三人同行。",
    labels: ["每行：昵称 兴趣词列表"],
    examples: ["甲 摄影 咖啡\n乙 博物馆\n丙 摄影 骑行"],
    // 按共同兴趣数优先配对，剩下单人时安排第三人同行。
    solve([a], {lines, words, unique, first, check}) {
      const team=lines(a,2).map(row=>{const [name,...tags]=words(row);check(tags.length,"每人至少一项兴趣");return {name,tags:unique(tags)};});
      const pairs:string[]=[];
      while(team.length>=2){
        const p=team.shift()!,shared=(q:typeof p)=>p.tags.filter(x=>q.tags.includes(x));
        const q=first(team,x=>-shared(x).length);
        team.splice(team.indexOf(q),1);
        pairs.push(p.name+"与"+q.name+"："+(shared(q).join("、")||"尝试新活动"));
      }
      if(team.length)pairs[0]+="，邀请"+team[0].name+"同行";
      return pairs.join("；");
    },
  },
  {
    title: "多人到达批次",
    goal: "限定首位旅伴最长等待时间，将不同到站时刻合并为尽可能少的接车批次。",
    labels: ["最长等候分钟", "每行：昵称 抵达时间"],
    examples: ["25", "甲 09:00\n乙 09:18\n丙 09:33"],
    // 限定首位旅伴最长等待时间，将不同到站时刻合并为尽可能少的接车批次。
    solve([a, b], {int, table, time, clock}) {
      const arrivals=table(b,2).map(([name,t])=>({name,t:time(t)})).sort((x,y)=>x.t-y.t);
      const trips:string[]=[];
      while(arrivals.length){
        const until=arrivals[0].t+int(a,0);
        const batch=arrivals.splice(0,arrivals.filter(x=>x.t<=until).length);
        trips.push(clock(batch[batch.length-1].t)+" 接"+batch.map(x=>x.name).join("、"));
      }
      return trips.join("；")+"，未计车辆周转时间。";
    },
  },
  {
    title: "出发依赖倒排",
    goal: "根据任务依赖链倒推出最晚启动时间，发现循环依赖时停止排程。",
    labels: ["出发时间", "每行：任务 分钟 前置任务（无填减号）"],
    examples: ["09:30", "取车 30 -\n装车 15 取车\n早餐 20 -"],
    // 根据任务依赖链倒推出最晚启动时间，发现循环依赖时停止排程。
    solve([a, b], {int, table, unique, time, clock, check}) {
      const jobs=table(b,3).map(([name,t,prev])=>({name,m:int(t),prev}));
      check(unique(jobs.map(x=>x.name)).length===jobs.length,"任务不可重名");
      check(jobs.every(x=>x.prev==="-"||jobs.some(y=>y.name===x.prev)),"存在找不到的前置任务");
      function length(job:(typeof jobs)[number],path:string[]):number{
        if(path.includes(job.name))throw new Error("有循环依赖，请调整 "+job.name);
        const next=jobs.filter(x=>x.prev===job.name);
        return job.m+Math.max(0,...next.map(x=>length(x,[...path,job.name])));
      }
      return jobs.map(x=>({name:x.name,start:time(a)-length(x,[])})).sort((x,y)=>x.start-y.start).map(x=>clock(x.start)+" "+x.name).join("；");
    },
  },
];
