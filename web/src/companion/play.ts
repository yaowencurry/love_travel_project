import { type Mission, rows, cents, yuan } from "./model";

/** 同行挑战。每个策略只派生待办，不写入归档。 */
export const play:Mission[]=[
  // 从拍照地点自动出题，一人读路线提示，其他人先猜再揭晓。
  {title:"地点猜谜", action:"下一张", challenge:true, purpose:"从拍照地点自动出题，一人读路线提示，其他人先猜再揭晓。",
    fields:[],
    plan:(c)=>{
      return c.photos.flatMap((p,i)=>["第 "+(i+1)+" 题 · "+(p.route_hint||p.pose_idea).replaceAll(p.spot_name,"这里")+"（"+Array.from(p.spot_name).length+" 个字）","答案 · "+p.spot_name+"，猜对得一分"]);
    }},
  // 按行李清单逐轮增加一件，下一位背出前面所有物品，翻页核对。
  {title:"行李记忆赛", action:"翻一张", challenge:true, purpose:"按行李清单逐轮增加一件，下一位背出前面所有物品，翻页核对。",
    fields:[],
    plan:(c)=>{
      const bag=c.bag.slice(0,15);
      return bag.flatMap((item,i)=>[(i?"再加一件 ":"先记住 ")+item+"，遮住屏幕按顺序背出","第 "+(i+1)+" 轮核对 · "+bag.slice(0,i+1).join(" → ")]);
    }},
  // 检查地名首尾同字和重复使用，指出第一处断链。
  {title:"地名接龙裁判", action:"本轮结束", challenge:true, purpose:"检查地名首尾同字和重复使用，指出第一处断链。",
    fields:[{"label": "地名，每行一项", "kind": "lines", "example": "杭州\n州桥\n桥西\n西湖\n杭州", "min": 2}],
    plan:(c,[a])=>{
      const words=rows(a);
      for(const [i,w] of words.entries()){
       if(words.indexOf(w)!==i)return ["第 "+(i+1)+" 个重复 · "+w+"，从上一词接着来"];
       if(i&&Array.from(words[i-1]).at(-1)!==Array.from(w)[0])return ["第 "+(i+1)+" 个接不上，请用「"+Array.from(words[i-1]).at(-1)+"」开头"];
      }
      return ["接龙成功，共 "+words.length+" 站，再从「"+Array.from(words.at(-1)??"").at(-1)+"」出发"];
    }},
  // 每人暗中为下一位准备小惊喜。传手机前先切到交接页，最后一人照顾第一人。
  {title:"秘密搭档", action:"传递或揭晓", challenge:true, purpose:"每人暗中为下一位准备小惊喜。传手机前先切到交接页，最后一人照顾第一人。",
    fields:[{"label": "玩家昵称，每行一项", "kind": "lines", "example": "松鼠\n小鹿\n海獭", "min": 3}],
    plan:(c,[a])=>{
      const names=rows(a);
      if(new Set(names).size!==names.length)return "请区分重名玩家";
      return names.flatMap((name,i)=>["把手机交给 "+name+"，独自翻开下一步","你的守护对象是 "+names[(i+1)%names.length]+"，为对方找到一样喜欢的风景，记好后翻页"]);
    }},
  // 把当前地点串成观察路线，轮换声音、颜色、气味、触感和味道，最后拼成一句话。
  {title:"五感采集", action:"已采集", challenge:true, purpose:"把当前地点串成观察路线，轮换声音、颜色、气味、触感和味道，最后拼成一句话。",
    fields:[],
    plan:(c)=>{
      const places=c.slots.flatMap(s=>s.place?[s.place.name.split(" · ")[0]]:[]);
      const prompts=["停在安全处听十秒，记住一种声音","找一对反差色","描述空气里的味道","摸摸自己的衣角，形容触感","回忆路上的一道菜"];
      return [...prompts.map((q,i)=>(places[i%places.length]||c.destination)+" · "+q),"用五个发现拼成一句旅行短诗"];
    }},
  // 大家先报出猜测的总额，再按实际记账差额排名，保留并列。
  {title:"盲猜账单", action:"揭晓下一项", challenge:true, purpose:"大家先报出猜测的总额，再按实际记账差额排名，保留并列。",
    fields:[{"label": "昵称和猜价，每行一项", "kind": "lines", "example": "甲 55\n乙 65\n丙 100", "min": 2}],
    plan:(c,[a])=>{
      if(!c.expenses.length)return "先记一笔实付再开局";
      const guesses:{name:string;gap:number}[]=[];
      for(const line of rows(a)){
       const m=/^(.+)\s+(\d{1,7}(?:\.\d{1,2})?)$/.exec(line);
       if(!m)return "每行写昵称、空格和猜价";
       guesses.push({name:m[1],gap:Math.abs(cents(m[2])-c.spent)});
      }
      const min=Math.min(...guesses.map(x=>x.gap)),best=guesses.filter(x=>x.gap===min);
      return [best.map(x=>x.name).join("、")+(best.length>1?" 并列":"")+" 最接近，差 "+yuan(min),"实付共 "+yuan(c.spent)];
    }},
  // 按玩家轮流分配旅行关键词，上一句末尾必须接上下一站。
  {title:"故事接力", action:"交给下一位", challenge:true, purpose:"按玩家轮流分配旅行关键词，上一句末尾必须接上下一站。",
    fields:[{"label": "讲述者，每行一项", "kind": "lines", "example": "小明\n小雨", "min": 2}, {"label": "关键词，每行一项", "kind": "lines", "example": "山路\n竹笋\n邮筒", "min": 2}],
    plan:(c,[a,b])=>{
      const names=rows(a),words=rows(b);
      return words.map((word,i)=>names[i%names.length]+(i?" 接着讲 ":" 先说 ")+word+(words[i+1]?"，结尾引出 "+words[i+1]:"，把故事带回 "+c.destination));
    }},
  // 生成每两位玩家只碰面一次的比赛顺序，奇数玩家轮流休息。
  {title:"循环对战表", action:"本轮结束", challenge:true, purpose:"生成每两位玩家只碰面一次的比赛顺序，奇数玩家轮流休息。",
    fields:[{"label": "参赛人，每行一项", "kind": "lines", "example": "小鱼\n小熊\n小鸟", "min": 2}],
    plan:(c,[a])=>{
      const players=rows(a);
      if(players.length>16||new Set(players).size!==players.length)return "最多 16 人，请使用不同昵称";
      if(players.length%2)players.push("");
      return Array.from({length:players.length-1},(_,i)=>{
       const games=players.slice(0,players.length/2).map((name,j)=>{
         const other=players[players.length-1-j];
         return name&&other?name+" 对 "+other:(name||other)+" 休息";
       });
       players.splice(1,0,...players.splice(-1));
       return "第 "+(i+1)+" 轮 · "+games.join("，");
      });
    }},
  // 把同行人名字变成寻字清单，在招牌里依次找字，重复字只收集一次。
  {title:"寻找字母", action:"找到了", challenge:true, purpose:"把同行人名字变成寻字清单，在招牌里依次找字，重复字只收集一次。",
    fields:[{"label": "名字或暗号", "kind": "text", "example": "例如 安吉安"}],
    plan:(c,[a])=>{
      const letters=[...new Set(Array.from(a.replace(/\s/g,"")))];
      return letters.map((x,i)=>"寻找「"+x+"」 · 第 "+(i+1)+" / "+letters.length+" 个，在安全步行区找含这个字的招牌");
    }},
  // 用约好的数字偏移藏起一串数字，逐位给出反向解题提示。只作游戏。
  {title:"目的地密码", action:"翻开下一张", challenge:true, purpose:"用约好的数字偏移藏起一串数字，逐位给出反向解题提示。只作游戏。",
    fields:[{"label": "数字谜底", "kind": "text", "example": "例如 0129"}, {"label": "每位向前挪", "kind": "count", "example": "例如 3", "min": 1, "max": 9}],
    plan:(c,[a,b])=>{
      if(!/^\d{2,10}$/.test(a))return "请输入 2 至 10 位游戏数字，不要填写真实密码";
      return ["谜面 "+Array.from(a,x=>(+x+(+b))%10).join("")+"，每位减 "+b+"，小于零就加十",...Array.from(a,(x,i)=>"第 "+(i+1)+" 位是 "+x),"谜底 "+a];
    }},
];
