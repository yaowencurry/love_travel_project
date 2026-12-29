import type { Scenario } from "./model";

/** 户外探索。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "爬升耗时",
    goal: "在平路配速基础上加入爬升耗时和休息，给出徒步预计结束时间。",
    labels: ["起步时刻", "公里", "平路分钟每公里", "累计上升米", "每百米额外分钟", "休息分钟"],
    examples: ["07:45", "8", "14", "500", "8", "18"],
    // 在平路配速基础上加入爬升耗时和休息，给出徒步预计结束时间。
    solve([a, b, c, d, e, f], {num, int, time, clock}) {
      const m=Math.ceil(num(b,0.1)*num(c,0.1)+num(d)/100*num(e)+int(f,0));
      return "预计用时 "+m+" 分，"+clock(time(a)+m)+" 结束。仅按个人参数估算，不含路况变化。";
    },
  },
  {
    title: "最迟折返点",
    goal: "按去返不同配速、日落时间和个人余量求最远折返距离。",
    labels: ["起步时刻", "同日日落时刻", "去程分钟每公里", "返程分钟每公里", "预留分钟"],
    examples: ["13:00", "18:00", "25", "15", "60"],
    // 按去返不同配速、日落时间和个人余量求最远折返距离。
    solve([a, b, c, d, e], {num, int, time, clock, check}) {
      const total=time(b)-time(a)-int(e,0);
      check(total>0,"日落前余量不足");
      const distance=Math.floor(total/(num(c,0.1)+num(d,0.1))*100)/100;
      return "最远 "+distance+" 公里，建议不晚于 "+clock(time(a)+Math.floor(distance*num(c)))+" 折返；请按现场条件提前返回。";
    },
  },
  {
    title: "分段坡度排查",
    goal: "从里程和海拔记录找出爬升最陡的一段及累计上升量。",
    labels: ["每行：路标 累计水平米 海拔米"],
    examples: ["起点 0 100\n山门 800 180\n亭子 1100 240"],
    // 从里程和海拔记录找出爬升最陡的一段及累计上升量。
    solve([a], {num, sum, round, table, first, check}) {
      const pts=table(a,3,2).map(([name,d,h])=>({name,d:num(d),h:num(h)}));
      const legs=pts.slice(1).map((p,i)=>{
        const prev=pts[i],run=p.d-prev.d;
        check(run>0,"里程需逐行递增");
        return {label:prev.name+"至"+p.name,grade:(p.h-prev.h)/run,rise:Math.max(0,p.h-prev.h)};
      });
      const max=first(legs,x=>-x.grade);
      return max.grade<=0?"没有上坡段":"最大平均上坡 "+max.label+" "+round(100*max.grade)+"%；累计爬升 "+round(sum(legs.map(x=>x.rise)))+" 米。";
    },
  },
  {
    title: "日照重合窗口",
    goal: "将开放时段与日出日落求交，判断完整游览需要提前多久进场。",
    labels: ["日出", "日落", "开门", "闭园", "计划游览分钟"],
    examples: ["05:50", "17:20", "08:00", "18:00", "100"],
    // 将开放时段与日出日落求交，判断完整游览需要提前多久进场。
    solve([a, b, c, d, e], {int, time, clock}) {
      const s=Math.max(time(a),time(c)),end=Math.min(time(b),time(d)),m=int(e);
      return end-s<m?"同日可用日照不足，需缩短 "+(m-Math.max(0,end-s))+" 分钟。":"建议 "+clock(s)+" 起至 "+clock(end-m)+" 前入场，按日落和闭园较早者离开。";
    },
  },
  {
    title: "避雨出游段",
    goal: "按自己提供的逐小时降雨概率，找满足游玩时长且峰值风险最低的窗口。",
    labels: ["首个小时起点", "连续小时数", "逐小时降雨概率百分数"],
    examples: ["08:00", "3", "80 40 25 20 10 60"],
    // 按自己提供的逐小时降雨概率，找满足游玩时长且峰值风险最低的窗口。
    solve([a, b, c], {num, int, words, time, clock, first}) {
      const rain=words(c).map(x=>num(x,0,100)),n=int(b,1,rain.length);
      const choices=rain.slice(0,rain.length-n+1).map((_,i)=>({i,peak:Math.max(...rain.slice(i,i+n))}));
      const best=first(choices,x=>x.peak),s=time(a)+best.i*60;
      return "按输入预报，"+clock(s)+" 至 "+clock(s+n*60)+"，单小时最高概率 "+best.peak+"%，仍需备雨具。";
    },
  },
  {
    title: "高温时段调序",
    goal: "将无遮阴活动移出用户指定的高温时间段，给出新的开场时刻。",
    labels: ["开始时刻", "避开时段开始", "避开时段结束", "每行：项目 分钟 室内或室外"],
    examples: ["10:00", "11:00", "15:00", "看海 90 室外\n展馆 60 室内"],
    // 将无遮阴活动移出用户指定的高温时间段，给出新的开场时刻。
    solve([a, b, c, d], {int, table, time, clock, check}) {
      let cursor=time(a);
      const hot=time(b),cool=time(c),tasks=table(d,3);
      check(cool>hot&&tasks.every(t=>["室内","室外"].includes(t[2])),"请核对同日时间及室内外类型");
      const plan:string[]=[];
      while(tasks.length){
        let i=0;
        if(cursor<cool&&tasks[0][2]==="室外"&&cursor+int(tasks[0][1])>hot){
          i=tasks.findIndex(t=>t[2]==="室内");
          if(i<0){i=0;cursor=cool;}
        }
        const [name,m]=tasks.splice(i,1)[0];
        plan.push(clock(cursor)+" "+name);cursor+=int(m);
      }
      return plan.join("；")+"，未计转场。";
    },
  },
  {
    title: "步数换路程",
    goal: "用个人步幅换算每日步行额度，把超出部分转换为建议接驳里程。",
    labels: ["个人步幅厘米", "每日目标步数", "已走步数", "余下各段公里"],
    examples: ["70", "12000", "7000", "2 1 3"],
    // 用个人步幅换算每日步行额度，把超出部分转换为建议接驳里程。
    solve([a, b, c, d], {num, int, sum, round, words}) {
      const remaining=Math.max(0,int(b,1,100000)-int(c,0,200000))*num(a,1,200)/100000;
      const total=sum(words(d).map(x=>num(x)));
      return "余下可步行 "+round(remaining)+" 公里，建议至少接驳 "+Math.ceil(Math.max(0,total-remaining)*100)/100+" 公里。";
    },
  },
  {
    title: "最近补给点",
    goal: "从当前位置与候选经纬度挑选球面直线距离最近的补给点。",
    labels: ["当前纬度 经度", "每行：店名 纬度 经度"],
    examples: ["31 121", "桥头 31.01 121\n山口 31.1 121"],
    // 从当前位置与候选经纬度挑选球面直线距离最近的补给点。
    solve([a, b], {round, table, first, check}) {
      const coord=(s:string,max:number)=>{
        const v=Number(s);
        check(/^[+-]?\d+(?:\.\d+)?$/.test(s)&&Math.abs(v)<=max,"经纬度不合法");
        return v*Math.PI/180;
      };
      const [x,y]=table(a,2)[0],lat=coord(x,90),lon=coord(y,180);
      const points=table(b,3).map(([name,l,g])=>{
        const p=coord(l,90),q=coord(g,180);
        const hav=Math.sin((p-lat)/2)**2+Math.cos(p)*Math.cos(lat)*Math.sin((q-lon)/2)**2;
        return {name,d:12742*Math.asin(Math.sqrt(Math.min(1,hav)))};
      });
      const best=first(points,x=>x.d);
      return best.name+"约 "+round(best.d)+" 公里（直线，不能代替步行导航）。";
    },
  },
  {
    title: "骑行分段到达",
    goal: "按每段的独立里程、骑行速度与停靠时间预报各站到达。",
    labels: ["出发时刻", "每行：站名 公里 时速 停靠分钟"],
    examples: ["08:30", "码头 12 18 10\n花海 8 16 20"],
    // 按每段的独立里程、骑行速度与停靠时间预报各站到达。
    solve([a, b], {num, int, table, time, clock}) {
      let t=time(a);
      return table(b,4).map(([name,km,v,rest])=>{
        t+=60*num(km)/num(v,0.1);
        const result=name+" "+clock(Math.ceil(t));
        t+=int(rest,0);
        return result;
      }).join("；")+"。每站到达后再计休息。";
    },
  },
  {
    title: "风雨备选地点",
    goal: "按个人风速和降雨容忍值筛选户外候选，超出则切换对应室内备用点。",
    labels: ["风速上限（米每秒）", "降雨概率上限百分数", "每行：地点 风速 雨概率 室内备用"],
    examples: ["8", "45", "海边 11 15 水族馆\n古城 3 20 书店"],
    // 按个人风速和降雨容忍值筛选户外候选，超出则切换对应室内备用点。
    solve([a, b, c], {num, table}) {
      const maxWind=num(a),maxRain=num(b,0,100);
      return table(c,4).map(([name,w,r,backup])=>{
        const wind=num(w),rain=num(r,0,100);
        return wind>maxWind||rain>maxRain?name+"改为"+backup+"（"+(wind>maxWind?"风速":"降雨概率")+"超限）":"保留"+name;
      }).join("；")+"，出行前复核当地预警。";
    },
  },
];
