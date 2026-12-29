import type { Scenario } from "./model";

/** 同行游戏。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "旅行宾果",
    goal: "把沿途发现排成九宫格，记录已找到的目标，自动判断横竖斜连线。",
    labels: ["九个目标，以空格分隔", "已发现的目标（还没有可填无）"],
    examples: ["桥 塔 花 猫 茶 船 云 树 鸟", "桥 茶 鸟"],
    // 把沿途发现排成九宫格，记录已找到的目标，自动判断横竖斜连线。
    solve([a, b], {words, unique, check}) {
      const grid=unique(words(a)), seen=b==="无"?[]:words(b);
      check(grid.length===9&&seen.every(x=>grid.includes(x)),"请给出九个不同目标，并检查已发现的名称");
      const routes=[[0,1,2],[3,4,5],[6,7,8],[0,3,6],[1,4,7],[2,5,8],[0,4,8],[2,4,6]];
      const done=routes.filter(r=>r.every(i=>seen.includes(grid[i])));
      return [0,3,6].map(start=>grid.slice(start,start+3).map(x=>(seen.includes(x)?"✓":"□")+x).join("　")).join("\n")+"\n已连成 "+done.length+" 条。";
    },
  },
  {
    title: "旅行抢答赛",
    goal: "按标准答案判定每题最快的正确回答，平手同得分，重复提交只采纳首次。",
    labels: ["各题答案，用空格分隔", "每行：题号 昵称 答案 用时秒"],
    examples: ["苏州 西湖", "1 小溪 杭州 2\n1 阿金 苏州 5\n2 小溪 西湖 6\n2 阿金 西湖 4"],
    // 按标准答案判定每题最快的正确回答，平手同得分，重复提交只采纳首次。
    solve([a, b], {num, int, round, table, words}) {
      const key=words(a);
      const rows=table(b,4).map(([id,name,value,t])=>({id:int(id,1,key.length)-1,name,value,t:num(t)})).sort((x,y)=>x.t-y.t);
      const score=new Map(rows.map(r=>[r.name,Number(0)]));
      key.forEach((ans,i)=>{
        const round=rows.filter(x=>x.id===i);
        const ok=round.filter((x,j)=>round.findIndex(y=>x.name===y.name)===j&&x.value===ans);
        for(const x of ok.filter(x=>x.t===ok[0].t))score.set(x.name,(score.get(x.name)??0)+1);
      });
      return [...score].sort((x,y)=>y[1]-x[1]).map(([name,n])=>name+" "+n+" 分").join("、");
    },
  },
  {
    title: "下一站抽签",
    goal: "按大家约定的签号打乱可选地点，避开去过的地方，同签号可复现。",
    labels: ["候选地点", "去过的地点（没有填无）", "签号（任意正整数，最多六位）"],
    examples: ["公园 书店 古桥", "公园", "318"],
    // 按大家约定的签号打乱可选地点，避开去过的地方，同签号可复现。
    solve([a, b, c], {int, words, unique, check}) {
      const used=b==="无"?[]:words(b), options=unique(words(a)).filter(x=>!used.includes(x));
      check(options.length>0,"没有新地点，补充候选试试");
      let seed=int(c,1,999999);
      // 使用可复现的休闲抽签，同一输入在预览和写入时保持一致。
      for(let i=options.length-1;i>0;i--){
        seed=seed*16807%2147483647;
        const j=seed%(i+1);
        [options[i],options[j]]=[options[j],options[i]];
      }
      return "抽到："+options[0]+"；备选："+(options.slice(1).join("、")||"无");
    },
  },
  {
    title: "寻宝解锁链",
    goal: "输入任务和前置线索，依次解锁当前可做的任务，提前找出循环依赖。",
    labels: ["每行：任务 前置任务（可多个，无则填无）", "已完成任务（未开始填无）"],
    examples: ["拍桥 无\n找船 拍桥\n画船 找船 拍桥", "拍桥"],
    // 输入任务和前置线索，依次解锁当前可做的任务，提前找出循环依赖。
    solve([a, b], {lines, words, unique, check}) {
      const tasks=lines(a).map(row=>words(row)), names=tasks.map(r=>r[0]);
      const solved=new Set(b==="无"?[]:words(b));
      check(unique(names).length===names.length&&!names.includes("无")&&[...solved].every(n=>names.includes(n)),"请核对任务名及已完成项");
      check(tasks.every(([, ...deps])=>deps.length&&((deps.length===1&&deps[0]==="无")||deps.every(n=>names.includes(n)))),"前置列请填已有任务或无");
      const out:string[]=[];
      while(solved.size<tasks.length){
        const next=tasks.filter(([name,...deps])=>!solved.has(name)&&deps.every(n=>n==="无"||solved.has(n)));
        if(!next.length){out.push("循环或受阻："+names.filter(x=>!solved.has(x)).join("、"));break;}
        out.push((out.length?"之后解锁：":"现在可玩：")+next.map(x=>x[0]).join("、"));
        next.forEach(x=>solved.add(x[0]));
      }
      return out.join("\n")||"已经全部通关！";
    },
  },
  {
    title: "颜色猎人",
    goal: "每站找一种沿途颜色，计算每人收集的不同色数和还差哪些颜色。",
    labels: ["目标色", "每行：昵称 发现的颜色（可多个）"],
    examples: ["红 蓝 黄", "阿金 蓝 蓝\n小溪 黄 红 蓝"],
    // 每站找一种沿途颜色，计算每人收集的不同色数和还差哪些颜色。
    solve([a, b], {lines, words, unique, check}) {
      const colors=unique(words(a)), bags=new Map<string,Set<string>>();
      for(const row of lines(b)){
        const [name,...items]=words(row);
        check(items.length&&items.every(x=>colors.includes(x)),"请填写昵称和目标范围内的颜色");
        const bag=bags.get(name)??new Set<string>();
        items.forEach(x=>bag.add(x));bags.set(name,bag);
      }
      return [...bags].sort((x,y)=>y[1].size-x[1].size).map(([name,bag])=>{
        const missing=colors.filter(x=>!bag.has(x));
        return name+" "+bag.size+" 色，"+(missing.length?"还差 "+missing.join("、"):"集齐");
      }).join("\n");
    },
  },
  {
    title: "美食盲评",
    goal: "同伴分别给匿名小吃打分，揭晓中位分最高的小吃和意见分歧最大的一道。",
    labels: ["每行：小吃代号 至少三位评委评分（0–10）"],
    examples: ["甲 8 9 8\n乙 10 2 6"],
    // 同伴分别给匿名小吃打分，揭晓中位分最高的小吃和意见分歧最大的一道。
    solve([a], {num, round, lines, words, unique, check}) {
      const votes=lines(a,2).map(row=>words(row));
      check(votes.every(x=>x.length===votes[0].length&&x.length>=4)&&unique(votes.map(x=>x[0])).length===votes.length,"需不同代号且评委人数一致，至少三位评委");
      const food=votes.map(([name,...scores])=>{
        const s=scores.map(x=>num(x,0,10)).sort((x,y)=>x-y);
        return {name,median:(s[Math.floor(s.length/2)]+s[Math.floor((s.length-1)/2)])/2,spread:s[s.length-1]-s[0]};
      });
      return "口碑优胜："+food.filter(x=>x.median===Math.max(...food.map(y=>y.median))).map(x=>x.name+"（中位 "+round(x.median)+"）").join("、")+"\n最大分差："+food.filter(x=>x.spread===Math.max(...food.map(y=>y.spread))).map(x=>x.name+" "+round(x.spread)+" 分").join("、");
    },
  },
  {
    title: "搭档默契度",
    goal: "两人独立写下沿途选择，揭晓相同答案和最值得聊的分歧。",
    labels: ["每行：题目 甲的选择 乙的选择"],
    examples: ["早餐 面 面\n下一站 博物馆 公园"],
    // 两人独立写下沿途选择，揭晓相同答案和最值得聊的分歧。
    solve([a], {round, table}) {
      const questions=table(a,3), different=questions.filter(([,x,y])=>x!==y);
      return "默契度 "+round(100*(questions.length-different.length)/questions.length)+"%\n"+(different.map(([q,x,y])=>q+"："+x+" / "+y+"，各说一个理由吧").join("\n")||"全部一致，交换角色再玩一轮。");
    },
  },
  {
    title: "转盘公平检查",
    goal: "玩任务转盘前核对各人扇区权重，计算多次转动后每人至少被选一次的机会。",
    labels: ["独立转动次数", "每行：昵称 权重"],
    examples: ["2", "阿金 1\n小溪 3"],
    // 玩任务转盘前核对各人扇区权重，计算多次转动后每人至少被选一次的机会。
    solve([a, b], {num, int, sum, round, table, unique, check}) {
      const turns=int(a);
      const people=table(b,2,2).map(([name,w])=>({name,w:num(w,0.01)}));
      check(unique(people.map(x=>x.name)).length===people.length,"请先合并同名扇区");
      const total=sum(people.map(x=>x.w));
      return "每人至少中一次的个人概率：\n"+people.map(x=>x.name+" "+round(100*(1-(1-x.w/total)**turns))+"%").join("\n")+(people.every(x=>x.w===people[0].w)?"\n机会相同。":"\n机会不同，想公平可设相同权重。");
    },
  },
  {
    title: "旅行禁词裁判",
    goal: "对照约定的禁词核对各人描述，按触发的发言次数给出罚分和复盘。",
    labels: ["禁词列表，以空格分隔", "每行：昵称 一段描述"],
    examples: ["好吃 很美", "青 这个真好吃\n云 山色像水墨"],
    // 对照约定的禁词核对各人描述，按触发的发言次数给出罚分和复盘。
    solve([a, b], {lines, words, unique, check}) {
      const banned=unique(words(a)), tally=new Map<string,string[]>();
      lines(b).forEach((row,i)=>{
        const [name,...pieces]=row.split(/\s+/);
        check(pieces.length,"请在昵称后写下描述");
        const hits=banned.filter(x=>pieces.join("").includes(x));
        const log=tally.get(name)??[];
        if(hits.length)log.push("第 "+(i+1)+" 句含 "+hits.join("、"));
        tally.set(name,log);
      });
      return [...tally].map(([name,log])=>name+" 扣 "+log.length+" 分 "+log.join("；")).join("\n");
    },
  },
  {
    title: "协作闯关进度",
    goal: "累计全队完成的不同挑战分数，从未完成任务中提示最少几项能达标。",
    labels: ["目标分", "每行：挑战 分值", "完成的挑战名称（无则填无）"],
    examples: ["30", "看海 10\n听浪 20\n拾色 5", "看海"],
    // 累计全队完成的不同挑战分数，从未完成任务中提示最少几项能达标。
    solve([a, b, c], {int, sum, table, words, unique, check}) {
      const target=int(a,1,1000000);
      const pool=table(b,2).map(([name,p])=>({name,p:int(p)}));
      const done=c==="无"?[]:unique(words(c));
      check(unique(pool.map(x=>x.name)).length===pool.length&&done.every(n=>pool.some(x=>x.name===n)),"请检查重复或不存在的挑战");
      const now=sum(pool.filter(x=>done.includes(x.name)).map(x=>x.p));
      let left=target-now;
      const next:string[]=[];
      for(const row of pool.filter(x=>!done.includes(x.name)).sort((x,y)=>y.p-x.p)){
        if(left<=0)break;
        left-=row.p;next.push(row.name);
      }
      return "全队 "+now+" 分。"+(now>=target?"已通关！":left>0?"做完全部还差 "+left+" 分。":"再完成："+next.join("、"));
    },
  },
];
