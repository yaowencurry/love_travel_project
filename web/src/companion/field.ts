import { type Mission, rows, mins, clock, share } from "./model";

/** 途中补给。每个策略只派生待办，不写入归档。 */
export const field:Mission[]=[
  // 先验证是否装得下，再按每袋容量把未打包物品分组，逐袋验收。
  {title:"分包装袋", action:"这袋已装好", purpose:"先验证是否装得下，再按每袋容量把未打包物品分组，逐袋验收。",
    fields:[{"label": "袋子个数", "kind": "count", "example": "例如 2", "min": 1, "max": 50}, {"label": "每袋最多件数", "kind": "count", "example": "例如 2", "min": 1, "max": 100}],
    plan:(c,[a,b])=>{
      if(!c.unpacked.length)return "没有未打包物品";
      if(+a*+b<c.unpacked.length)return "还差 "+(c.unpacked.length-(+a*+b))+" 件空间";
      return Array.from({length:Math.ceil(c.unpacked.length/+b)},(_,i)=>"第 "+(i+1)+" 袋 · "+c.unpacked.slice(i*+b,(i+1)*+b).join("、"));
    }},
  // 对照归档物品和归还记录，按借出顺序追踪仍未还的同名物品。
  {title:"清点借出物品", action:"已取回", purpose:"对照归档物品和归还记录，按借出顺序追踪仍未还的同名物品。",
    fields:[{"label": "借出，每行一项", "kind": "lines", "example": "头灯\n雨伞", "min": 1}, {"label": "归还（无则填无），每行一项", "kind": "lines", "example": "雨伞", "min": 1}],
    plan:(c,[a,b])=>{
      const loan=rows(a);
      for(const item of rows(b)){
       if(item==="无")continue;
       const i=loan.indexOf(item);
       if(i===-1)return "没有对应借出记录："+item;
       loan.splice(i,1);
      }
      return loan.length?loan.map(item=>"待取回 "+item+(c.bag.includes(item)?" · 已在行李清单":" · 清单外物品")):["已全部收回"];
    }},
  // 按出发地自查规则逐瓶核对容器容量，再核对总量，不把瓶内余量当容积。
  {title:"随身液体复核", action:"已核对容量", purpose:"按出发地自查规则逐瓶核对容器容量，再核对总量，不把瓶内余量当容积。",
    fields:[{"label": "单瓶上限毫升", "kind": "count", "example": "例如 100", "min": 1, "max": 1440}, {"label": "总量上限毫升", "kind": "count", "example": "例如 1000", "min": 1, "max": 10000}, {"label": "各瓶容积毫升，每行一项", "kind": "lines", "example": "50\n120\n100", "min": 1}],
    plan:(c,[a,b,d])=>{
      const sizes=rows(d);
      if(sizes.some(x=>!/^\d{1,5}$/.test(x)||+x<=0))return "请逐行填正整数毫升";
      const warnings=sizes.flatMap((x,i)=>+x>+a?["第 "+(i+1)+" 瓶超限 "+(+x-+a)+" 毫升，核实托运规则"]:[]);
      const sum=sizes.reduce((s,v)=>s+(+v),0);
      return [...warnings,"合计 "+sum+" 毫升，"+(sum>+b?"超过总限额":"未超过所填总量")+"。以现场安检为准"];
    }},
  // 根据现有套数和晾干时间推算最晚洗衣日，识别来不及干的情况。
  {title:"换洗日历", action:"已处理换洗", purpose:"根据现有套数和晾干时间推算最晚洗衣日，识别来不及干的情况。",
    fields:[{"label": "可穿套数", "kind": "count", "example": "例如 1", "min": 1, "max": 30}, {"label": "晾干所需整天", "kind": "count", "example": "例如 1", "min": 0, "max": 30}],
    plan:(c,[a,b])=>{
      if(c.days.length<=+a)return ["每天一套足够，回家再洗"];
      if(+a<=+b)return ["至少再带 "+(Math.min(c.days.length,+b+1)-(+a))+" 套，晾干前没有替换"];
      return c.days.slice(0,c.days.length-(+a)).map((d,i)=>"第"+d.day+"天晚上洗当天衣物，第"+c.days[i+(+a)].day+"天复用");
    }},
  // 多个设备共用插口时，优先安排耗时长的设备，再放到最早空闲的插口。
  {title:"设备充电排队", action:"已安排充电", purpose:"多个设备共用插口时，优先安排耗时长的设备，再放到最早空闲的插口。",
    fields:[{"label": "可用插口", "kind": "count", "example": "例如 2", "min": 1, "max": 20}, {"label": "开始充电", "kind": "time", "example": "如 08:30"}, {"label": "设备和所需分钟，每行一项", "kind": "lines", "example": "相机 60\n手表 20\n手机 90", "min": 1}],
    plan:(c,[a,b,d])=>{
      const devices=rows(d).map(x=>/^(.+)\s+(\d{1,3})$/.exec(x));
      if(devices.some(x=>!x||+x[2]===0))return "每行写设备名、空格和正整数分钟";
      const ports=Array<number>(+a).fill(mins(b));
      return devices.flatMap(x=>x?[{name:x[1],time:+x[2]}]:[]).sort((x,y)=>y.time-x.time).map(item=>{
       const free=Math.min(...ports),idx=ports.indexOf(free);
       ports[idx]+=item.time;
       return item.name+" · 插口 "+(idx+1)+" "+clock(free)+"–"+clock(ports[idx]);
      });
    }},
  // 按自己预估的用量检查每段徒步水量，标出需要增加补给点的路段。
  {title:"补水点间距", action:"已核实补水", purpose:"按自己预估的用量检查每段徒步水量，标出需要增加补给点的路段。",
    fields:[{"label": "水壶毫升", "kind": "count", "example": "例如 750", "min": 1, "max": 10000}, {"label": "预计每小时用量毫升", "kind": "count", "example": "例如 500", "min": 1, "max": 1440}, {"label": "各段分钟，每行一项", "kind": "lines", "example": "60\n120", "min": 1}],
    plan:(c,[a,b,d])=>{
      const legs=rows(d);
      if(legs.some(x=>!/^\d{1,4}$/.test(x)||+x<1))return "每段请填正整数分钟";
      const gaps=legs.flatMap((v,i)=>+v*+b>+a*60?["第 "+(i+1)+" 段缺 "+(Math.ceil(+v*+b/60)-(+a))+" 毫升，核实沿途补给点"]:[]);
      return gaps.length?gaps:["每段从满壶出发均够预估用量，另留余量"];
    }},
  // 先为地图保留空间，再按文件顺序选择能装下的影音资料。
  {title:"离线空间分配", action:"已核对空间", purpose:"先为地图保留空间，再按文件顺序选择能装下的影音资料。",
    fields:[{"label": "可用 MB", "kind": "count", "example": "例如 2000", "min": 1, "max": 999999}, {"label": "地图 MB", "kind": "count", "example": "例如 700", "min": 1, "max": 1440}, {"label": "文件名和 MB，每行一项", "kind": "lines", "example": "动画 1500\n故事 300", "min": 1}],
    plan:(c,[a,b,d])=>{
      let free=+a-(+b);
      if(free<0)return "空间不足以保存地图";
      const keep:string[]=[],skip:string[]=[];
      for(const row of rows(d)){
       const m=/^(.+)\s+(\d{1,7})$/.exec(row);
       if(!m||!+m[2])return "请写文件名、空格和正整数 MB";
       if(+m[2]<=free){keep.push(m[1]);free-=+m[2];}else skip.push(m[1]);
      }
      return ["预留地图后可存 "+(keep.join("、")||"0 个文件")+"，剩 "+free+" MB",...skip.map(x=>"暂缓下载 "+x)];
    }},
  // 按自己写的忌口词标出菜单名称里可见的风险，未命中也要向商家确认。
  {title:"挑餐避忌", action:"已确认配料", purpose:"按自己写的忌口词标出菜单名称里可见的风险，未命中也要向商家确认。",
    fields:[{"label": "忌口词，每行一项", "kind": "lines", "example": "面\n花生", "min": 1}],
    plan:(c,[a])=>{
      const list=c.meals.flatMap(m=>{
       const hits=rows(a).filter(x=>m.name.toLowerCase().includes(x.toLowerCase()));
       return hits.length?[m.name+" · 含关键词 "+hits.join("、")+"，确认配料或换餐"]:[];
      });
      return [...list,"名称无法排除过敏原，请询问商家配料和交叉接触风险"];
    }},
  // 按同行人数和行程天数计算整包采购量，扣掉现有份数并预告余量。
  {title:"路餐采购量", action:"已备好路餐", purpose:"按同行人数和行程天数计算整包采购量，扣掉现有份数并预告余量。",
    fields:[{"label": "每人每日份数", "kind": "count", "example": "例如 2", "min": 1, "max": 1440}, {"label": "现有份数", "kind": "count", "example": "例如 1", "min": 0, "max": 1440}, {"label": "每包份数", "kind": "count", "example": "例如 3", "min": 1, "max": 1440}],
    plan:(c,[a,b,d])=>{
      if(!c.req||!c.days.length)return "请先确认人数和日程";
      const gap=c.req.travelers*c.days.length*+a-(+b),packs=Math.max(0,Math.ceil(gap/+d));
      return ["按 "+c.days.length+" 天买 "+packs+" 包，预计余 "+(packs*+d-gap)+" 份","检查保质期和储存条件"];
    }},
  // 人数超过桌容量时按桌均分，避免最后一桌只坐一个人。
  {title:"轮桌分餐", action:"这桌已安排", purpose:"人数超过桌容量时按桌均分，避免最后一桌只坐一个人。",
    fields:[{"label": "用餐人数", "kind": "count", "example": "例如 9", "min": 1, "max": 300}, {"label": "每桌座位", "kind": "count", "example": "例如 4", "min": 1, "max": 100}],
    plan:(c,[a,b])=>{
      const tables=Math.ceil(+a/+b);
      return Array.from({length:tables},(_,i)=>"第 "+(i+1)+" 桌 "+share(+a,tables,i)+" 人，留 "+(+b-share(+a,tables,i))+" 个空位");
    }},
];
