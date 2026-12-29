import type { Scenario } from "./model";

/** 打包补给。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "行李称重调配",
    goal: "按每人行李余量分配不可拆分的物品，先安置重物并标注未装下的项。",
    labels: ["每行：箱名 剩余公斤", "每行：物品 公斤"],
    examples: ["红箱 5\n蓝箱 3", "脚架 2\n帐篷 4\n外套 1"],
    // 按每人行李余量分配不可拆分的物品，先安置重物并标注未装下的项。
    solve([a, b], {num, round, table, first}) {
      const bags=table(a,2).map(([name,m])=>({name,left:Math.round(num(m)*1000)}));
      const items=table(b,2).map(([name,m])=>({name,g:Math.round(num(m,0.001)*1000)}));
      return items.sort((x,y)=>y.g-x.g).map(t=>{
        const bag=first(bags,x=>-x.left);
        if(bag.left<t.g)return t.name+" 需重新分配";
        bag.left-=t.g;return t.name+"放"+bag.name;
      }).join("；");
    },
  },
  {
    title: "共用装备去重",
    goal: "合并各人愿意共享的物品，分配给首位携带者，标出重复携带者。",
    labels: ["每行：昵称 可共享物品列表"],
    examples: ["小山 雨伞 桌布\n小溪 桌布 音箱"],
    // 合并各人愿意共享的物品，分配给首位携带者，标出重复携带者。
    solve([a], {lines, words, unique, check}) {
      const owners=new Map<string,string[]>();
      for(const row of lines(a,2)){
        const [name,...gear]=words(row);
        check(gear.length,"每人至少填一件可共用物品");
        for(const item of unique(gear))owners.set(item,unique([...(owners.get(item)??[]),name]));
      }
      return [...owners].map(([item,[leader,...rest]])=>item+"由"+leader+"带"+(rest.length?"，"+rest.join("、")+"无需重复带":"")).join("；");
    },
  },
  {
    title: "背包容量预检",
    goal: "按长宽高估算每类物品占用和背包剩余空间，提醒不规则物品留余量。",
    labels: ["背包升数", "预留百分数", "每行：物品 长厘米 宽厘米 高厘米 件数"],
    examples: ["25", "20", "相机 20 10 10 1\n收纳袋 30 20 10 2"],
    // 按长宽高估算每类物品占用和背包剩余空间，提醒不规则物品留余量。
    solve([a, b, c], {num, int, sum, round, table}) {
      const used=sum(table(c,5).map(([,l,w,h,k])=>num(l,0.1,500)*num(w,0.1,500)*num(h,0.1,500)*int(k)/1000));
      const margin=num(a)*(100-num(b,0,100))/100-used;
      return "按长方体估占 "+round(used)+" 升，"+(margin>=0?"余 ":"超出 ")+round(Math.abs(margin))+" 升；另核开口与长边。";
    },
  },
  {
    title: "分层打包",
    goal: "按用户设定的穿衣温区，把各日早晚温度转成分层备衣清单。",
    labels: ["外套阈值℃", "保暖层阈值℃", "每行：日期 低温 高温"],
    examples: ["20", "8", "周六 6 22\n周日 13 18"],
    // 按用户设定的穿衣温区，把各日早晚温度转成分层备衣清单。
    solve([a, b, c], {num, table, check}) {
      const temp=(s:string)=>s.startsWith("-")?-num(s.slice(1),0,80):num(s,0,60);
      const mild=temp(a),cold=temp(b);
      check(cold<mild,"保暖阈值应低于外套阈值");
      return table(c,3).map(([d,x,y])=>{
        const low=temp(x),high=temp(y);
        check(low<=high,"请检查当天高低温");
        return d+" "+[low<=cold?"保暖层":"",low<=mild?"外套":"",high>mild?"轻装":""].filter(Boolean).join("、");
      }).join("；");
    },
  },
  {
    title: "露营食谱换算",
    goal: "从原配方人数换算全团原料，扣除已有存量，按整包装采购。",
    labels: ["原配方人数", "出游人数", "每行：原料 用量克 存量克 每包克"],
    examples: ["2", "5", "意面 200 50 250\n酱料 60 180 100"],
    // 从原配方人数换算全团原料，扣除已有存量，按整包装采购。
    solve([a, b, c], {num, int, table}) {
      const factor=int(b)/int(a);
      return table(c,4).map(([name,base,have,pack])=>{
        const grams=Math.max(0,Math.ceil(num(base)*factor-num(have)));
        return name+"买 "+Math.ceil(grams/num(pack,0.1))+" 包（缺 "+grams+" 克）";
      }).join("；");
    },
  },
  {
    title: "跨餐食材合并",
    goal: "多道菜用到同一种原料时按名称和单位合并，避免克数与件数混算。",
    labels: ["每行：菜名 原料 数量 单位"],
    examples: ["炒饭 鸡蛋 2 枚\n汤 鸡蛋 1 枚\n沙拉 生菜 150 克"],
    // 多道菜用到同一种原料时按名称和单位合并，避免克数与件数混算。
    solve([a], {num, round, table}) {
      const order=new Map<string,number>();
      for(const [,name,n,u] of table(a,4)){
        const key=name+" "+u;
        order.set(key,(order.get(key)??0)+num(n));
      }
      return [...order].map(([key,q])=>{const [name,unit]=key.split(" ");return name+" "+round(q)+" "+unit;}).join("、");
    },
  },
  {
    title: "到期优先排餐",
    goal: "按食材到期日安排每天有限的烹饪名额，列出到期前安排不下的菜。",
    labels: ["开伙首日", "天数", "每天菜数", "每行：菜名 最晚使用日期"],
    examples: ["2027-05-01", "2", "1", "面 2027-05-03\n豆腐 2027-05-01\n菌菇 2027-05-02"],
    // 按食材到期日安排每天有限的烹饪名额，列出到期前安排不下的菜。
    solve([a, b, c, d], {int, table, day, date}) {
      const start=day(a),end=start+int(b)-1,limit=int(c);
      let used=0;
      return table(d,2).sort((x,y)=>day(x[1])-day(y[1])).map(([name,expiry])=>{
        const slot=start+Math.floor(used/limit);
        if(slot>end||slot>day(expiry))return name+"需另处理";
        used++;return date(slot)+" "+name;
      }).join("；")+"。另核储存条件。";
    },
  },
  {
    title: "野餐菜单覆盖",
    goal: "根据同行人明确能吃的菜，逐次挑选能覆盖最多未照顾成员的菜品。",
    labels: ["每行：昵称 能吃的菜（空格分隔）"],
    examples: ["甲 饭团 沙拉\n乙 沙拉 面\n丙 面"],
    // 根据同行人明确能吃的菜，逐次挑选能覆盖最多未照顾成员的菜品。
    solve([a], {lines, words, unique, first, check}) {
      let people=lines(a,2).map(row=>{const [name,...choices]=words(row);check(choices.length,"每人至少一项");return {name,choices};});
      const menu:string[]=[];
      while(people.length){
        const dishes=unique(people.flatMap(p=>p.choices));
        const dish=first(dishes,s=>-people.filter(p=>p.choices.includes(s)).length);
        menu.push(dish+"覆盖"+people.filter(p=>p.choices.includes(dish)).map(p=>p.name).join("、"));
        people=people.filter(p=>!p.choices.includes(dish));
      }
      return menu.join("；")+"，过敏原需另行确认。";
    },
  },
  {
    title: "随身应急包",
    goal: "按重量上限先装必备物品，余量按用户指定顺序选配。",
    labels: ["最大克数", "每行：物品 克数 必带或可选"],
    examples: ["600", "围巾 300 可选\n证件包 120 必带\n水 400 必带\n纸巾 40 可选"],
    // 按重量上限先装必备物品，余量按用户指定顺序选配。
    solve([a, b], {int, table, check}) {
      let left=int(a,1,100000);
      const items=table(b,3);
      check(items.every(x=>["必带","可选"].includes(x[2])),"请标注必带或可选");
      const take:string[]=[];
      for(const kind of ["必带","可选"])for(const [name,m,t] of items.filter(x=>x[2]===kind)){
        const w=int(m,1,100000);
        if(w<=left||t==="必带"){take.push(name);left-=w;}
      }
      return left<0?"必带物品已超出 "+(-left)+" 克，请增配容量。":take.length?"带 "+take.join("、")+"，余 "+left+" 克。":"可选物品都太重。";
    },
  },
  {
    title: "出发采购分店",
    goal: "把采购清单分配给有货的店铺，每次优先覆盖最多剩余商品，标出仍缺商品。",
    labels: ["要买的物品", "每行：店名 有货物品"],
    examples: ["水 地图 面包 雨伞", "早市 水 面包\n便利店 水 地图"],
    // 把采购清单分配给有货的店铺，每次优先覆盖最多剩余商品，标出仍缺商品。
    solve([a, b], {lines, words, unique, first}) {
      let need=unique(words(a));
      const shops=lines(b).map(s=>{const [name,...goods]=words(s);return {name,goods};});
      const stops:string[]=[];
      while(need.length){
        const count=(s:typeof shops[number])=>need.filter(x=>s.goods.includes(x));
        const shop=first(shops,x=>-count(x).length);
        if(!count(shop).length)break;
        stops.push(shop.name+"买"+count(shop).join("、"));
        need=need.filter(x=>!shop.goods.includes(x));
      }
      return stops.join("；")+(need.length?" 未找到："+need.join("、"):"");
    },
  },
];
