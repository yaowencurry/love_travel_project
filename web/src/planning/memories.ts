import type { Scenario } from "./model";

/** 手记与复盘。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "补记日历",
    goal: "对照出发和返程日期，找出漏写日及最长连续记录天数。",
    labels: ["出发日期", "返程日期", "已有手记日期，空格分隔"],
    examples: ["2027-05-01", "2027-05-05", "2027-05-01 2027-05-03 2027-05-04"],
    // 对照出发和返程日期，找出漏写日及最长连续记录天数。
    solve([a, b, c], {words, day, date, check}) {
      const start=day(a), end=day(b), seen=new Set(words(c).map(day));
      check(end>=start&&end-start<366,"请选择 1 至 366 天的行程");
      const gaps:string[]=[];
      let streak=0,best=0;
      for(let i=start;i<=end;i++){
        if(seen.has(i)){streak++;best=Math.max(streak,best);}
        else{gaps.push(date(i));streak=0;}
      }
      return "最长连续 "+best+" 天，"+(gaps.length?"待补记："+gaps.join("、"):"全程已记录！");
    },
  },
  {
    title: "旅行书分页",
    goal: "按每页照片上限为每个独立章节编排页码，检查印制页数限制。",
    labels: ["每页照片上限", "全书页数上限（不含封面）", "每行：章节 照片数"],
    examples: ["4", "5", "山城 9\n古镇 10"],
    // 按每页照片上限为每个独立章节编排页码，检查印制页数限制。
    solve([a, b, c], {int, table}) {
      const size=int(a), cap=int(b);
      let last=0;
      const chapters=table(c,2).map(([name,count])=>{
        const firstPage=last+1;
        last+=Math.ceil(int(count)/size);
        return name+" 第 "+firstPage+(firstPage===last?"":"–"+last)+" 页";
      });
      return chapters.join("\n")+"\n共 "+last+" 页，"+(last>cap?"超出 "+(last-cap)+" 页。":"还可增加 "+(cap-last)+" 页。");
    },
  },
  {
    title: "旁白配时",
    goal: "按个人中文语速核对每段素材的旁白长度，提示每段建议删减的字数。",
    labels: ["每分钟可读字数", "每行：可用秒数 中文旁白"],
    examples: ["180", "2 风经过湖面的声音\n4 黄昏抵达山下"],
    // 按个人中文语速核对每段素材的旁白长度，提示每段建议删减的字数。
    solve([a, b], {num, int, round, lines, check}) {
      const rate=int(a,1,1000);
      return lines(b).map((line,i)=>{
        const [sec,...parts]=line.split(/\s+/);
        const count=Array.from(parts.join("").replace(/[\p{P}\p{Z}]/gu,"")).length;
        check(count,"请在时长后写下旁白");
        const diff=count-Math.floor(num(sec,0.01,86400)*rate/60);
        return "第 "+(i+1)+" 段"+(diff>0?"建议删 "+diff+" 字":"还可读 "+(-diff)+" 字")+"，预计 "+round(count*60/rate)+" 秒";
      }).join("\n");
    },
  },
  {
    title: "跨城记忆索引",
    goal: "把不同城市记录按共同标签串联，只挑出能跨城成篇的主题。",
    labels: ["每行：城市 标签（可多个）"],
    examples: ["苏州 水巷 茶\n杭州 茶 骑行\n扬州 水巷 早市"],
    // 把不同城市记录按共同标签串联，只挑出能跨城成篇的主题。
    solve([a], {lines, words, check}) {
      const tags=new Map<string,Set<string>>();
      for(const line of lines(a,2)){
        const [name,...topics]=words(line);
        check(topics.length,"每个城市至少填一个标签");
        for(const topic of topics){
          const cities=tags.get(topic)??new Set<string>();
          cities.add(name);tags.set(topic,cities);
        }
      }
      return [...tags].filter(([,cities])=>cities.size>=2).map(([tag,cities])=>tag+"："+[...cities].join("、")).join("\n")||"还没有跨城主题，可补充各地共同的体验。";
    },
  },
  {
    title: "那年今日",
    goal: "按月日从不同年份的旅途记录中选出下一次值得回看的纪念日。",
    labels: ["从哪天开始", "每行：历史日期 旅行片段"],
    examples: ["2028-02-28", "2024-02-29 在西湖看雨\n2025-03-10 第一次看海"],
    // 按月日从不同年份的旅途记录中选出下一次值得回看的纪念日。
    solve([a, b], {lines, day, date, check}) {
      const today=day(a);
      const marks=lines(b).map(row=>{
        const [dateText,...rest]=row.split(/\s+/);
        const old=day(dateText);
        check(old<today&&rest.length,"请提供起算日前的日期和回忆");
        return {md:dateText.slice(5),row};
      });
      // 按自然日寻找，闰日只在真实的 2 月 29 日匹配，跨世纪最多相隔八年。
      for(let i=0;i<=8*366;i++){
        const next=date(today+i), hits=marks.filter(x=>x.md===next.slice(5));
        if(hits.length)return next+" 回看（"+i+" 天后）\n"+hits.map(x=>x.row).join("\n");
      }
      return "没有找到纪念日";
    },
  },
  {
    title: "足迹里程复盘",
    goal: "用沿途坐标推算各段球面直线距离和累计距离，标出跨度最大的一段。",
    labels: ["按到访顺序每行：地名 纬度 经度（西经南纬用负数）"],
    examples: ["甲 0 179\n乙 0 -179\n丙 0 -178"],
    // 用沿途坐标推算各段球面直线距离和累计距离，标出跨度最大的一段。
    solve([a], {num, sum, round, table, first}) {
      function rad(value:string,limit:number){
        return (value.startsWith("-")?-1:1)*num(value.replace(/^-/,""),0,limit)*Math.PI/180;
      }
      const points=table(a,3,2).map(([name,x,y])=>({name,lat:rad(x,90),lon:rad(y,180)}));
      const steps=points.slice(1).map((q,i)=>{
        const p=points[i];
        const half=Math.sin((q.lat-p.lat)/2)**2+Math.cos(p.lat)*Math.cos(q.lat)*Math.sin((q.lon-p.lon)/2)**2;
        return {name:p.name+"至"+q.name,km:12742*Math.asin(Math.sqrt(Math.min(1,half)))};
      });
      return "球面直线累计 "+round(sum(steps.map(x=>x.km)))+" 公里，最大跨度 "+first(steps,x=>-x.km).name+"。非道路里程。\n"+steps.map(x=>x.name+" "+round(x.km)+" 公里").join("\n");
    },
  },
  {
    title: "行程延误复盘",
    goal: "比较各环节的计划和实耗，定位最大拖延及下次需要预留的峰值时间。",
    labels: ["按先后每行：环节 计划分钟 实际分钟"],
    examples: ["进站 20 35\n候车 15 8\n步行 10 14"],
    // 比较各环节的计划和实耗，定位最大拖延及下次需要预留的峰值时间。
    solve([a], {int, table, first}) {
      let lag=0,peak=0;
      const rows=table(a,3).map(([name,plan,actual])=>{
        const diff=int(actual,0)-int(plan,0);
        lag+=diff;peak=Math.max(peak,lag);
        return {name,diff};
      });
      const worst=first(rows,x=>-x.diff);
      return (worst.diff>0?"最大拖延："+worst.name+" 多用 "+worst.diff+" 分钟。":"各项均未超时。")+"按本次累计偏差，下次起点预留 "+peak+" 分钟。最后"+(lag>=0?"延后 "+lag:"提前 "+(-lag))+" 分钟。";
    },
  },
  {
    title: "花费偏差归因",
    goal: "按类别合并原预算和实付，区分哪些超支被其他节省抵消。",
    labels: ["每行：分类 原预算元 实付元（可重复分类）"],
    examples: ["吃饭 100 140\n交通 80 50\n吃饭 40 45"],
    // 按类别合并原预算和实付，区分哪些超支被其他节省抵消。
    solve([a], {price, cash, sum, table}) {
      const diff=new Map<string,number>();
      for(const [group,budget,actual] of table(a,3))diff.set(group,(diff.get(group)??0)+price(actual)-price(budget));
      const values=[...diff.values()];
      const over=sum(values.filter(v=>v>0)),saved=-sum(values.filter(v=>v<0));
      return [...diff].sort((x,y)=>y[1]-x[1]).map(([name,v])=>name+(v>0?" 超支 ":v<0?" 节省 ":" 持平 ")+cash(Math.abs(v))).join("\n")+"\n相互抵消 "+cash(Math.min(over,saved))+"，"+(over>=saved?"净超支 ":"净节省 ")+cash(Math.abs(over-saved));
    },
  },
  {
    title: "再访优先级",
    goal: "综合个人期待、体验和未探索项目，整理回访清单并提示落差最大的地点。",
    labels: ["每行：地点 期待分 体验分 未探索项数（十分制）"],
    examples: ["山塘 9 5 0\n平江 7 9 3\n园林 8 8 1"],
    // 综合个人期待、体验和未探索项目，整理回访清单并提示落差最大的地点。
    solve([a], {num, int, round, table, first}) {
      const places=table(a,4).map(([name,p,r,t])=>({name,goal:num(p,0,10),rating:num(r,0,10),left:int(t,0)}));
      const miss=first(places,x=>x.rating-x.goal);
      const revisit=places.filter(x=>x.left>0).sort((x,y)=>y.rating-x.rating||y.left-x.left);
      return (revisit.length?"优先再访："+revisit.map(x=>x.name+"（"+x.left+" 项待探索）").join("、")+"。按体验分、未探索数降序。":"没有未探索项目。")+(miss.rating<miss.goal?"\n低于期待最多："+miss.name+"，相差 "+round(miss.goal-miss.rating)+" 分。":"");
    },
  },
  {
    title: "下次旅行节奏建议",
    goal: "结合每天的游玩时长、疲劳和满意度，优先参考舒适的高分日，估算下次行程需要几天。",
    labels: ["每天能接受的最高疲劳分（1–10）", "下次计划游玩总小时", "每行：日期名 游玩小时 疲劳分 满意分（1–10）"],
    examples: ["5", "16", "首日 9 8 6\n次日 6 4 9\n末日 4 3 9"],
    // 结合每天的游玩时长、疲劳和满意度，优先参考舒适的高分日，估算下次行程需要几天。
    solve([a, b, c], {num, int, round, table}) {
      const limit=int(a,1,10),total=num(b,0.01);
      const history=table(c,4).map(([name,hours,fatigue,joy])=>({name,hours:num(hours,0.01,24),fatigue:int(fatigue,1,10),joy:int(joy,1,10)}));
      const comfortable=history.filter(x=>x.fatigue<=limit).sort((x,y)=>y.joy-x.joy||x.fatigue-y.fatigue||x.hours-y.hours);
      if(!comfortable.length)return "记录里每天都超过疲劳上限，建议增加休息日，暂不按过往强度排程。";
      const best=comfortable[0];
      return "参考"+best.name+"（满意 "+best.joy+"，疲劳 "+best.fatigue+"），每天游玩约 "+best.hours+" 小时，建议至少 "+Math.ceil(total*10000/Math.round(best.hours*10000))+" 天，另计长途交通。";
    },
  },
];
