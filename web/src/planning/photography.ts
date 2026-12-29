import type { Scenario } from "./model";

/** 旅拍创作。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "影长构图",
    goal: "按太阳高度角和主体高度估算平地影长，判断前景能否容纳完整影子。",
    labels: ["主体高度米", "太阳高度角（度）", "前景纵深米"],
    examples: ["2", "45", "1.6"],
    // 按太阳高度角和主体高度估算平地影长，判断前景能否容纳完整影子。
    solve([a, b, c], {num, round}) {
      const length=round(num(a,0.01)/Math.tan(num(b,0.1,90)*Math.PI/180));
      const room=num(c);
      return "影长约 "+length+" 米，"+(room>=length?"可完整入画。":"前景还缺 "+round(length-room)+" 米。");
    },
  },
  {
    title: "逆光机位筛选",
    goal: "给定同一时间的太阳方位与各机位镜头朝向，按偏角推荐逆光机位。",
    labels: ["太阳方位角", "每行：机位 朝向角度（正北为零，顺时针）"],
    examples: ["358", "桥头 5\n西门 280"],
    // 给定同一时间的太阳方位与各机位镜头朝向，按偏角推荐逆光机位。
    solve([a, b], {num, round, table}) {
      const sun=num(a,0,360);
      return table(b,2).map(([name,angle])=>{
        const gap=Math.abs(num(angle,0,360)-sun);
        return {name,angle:round(Math.min(gap,360-gap))};
      }).sort((x,y)=>x.angle-y.angle).map(x=>x.name+" 偏离 "+x.angle+"°").join("\n")+"\n按逆光接近度排列，请避免直视太阳。";
    },
  },
  {
    title: "接片转角表",
    goal: "按镜头水平视角和最低重叠率排出覆盖一段天际线的最少机位角度。",
    labels: ["目标视野角度", "单张水平视角", "重叠百分比"],
    examples: ["120", "60", "30"],
    // 按镜头水平视角和最低重叠率排出覆盖一段天际线的最少机位角度。
    solve([a, b, c], {num, round, check}) {
      const arc=num(a,1,360), view=num(b,1,180), step=view*(1-num(c,1,90)/100);
      const count=arc===360?Math.ceil(360/step):1+Math.ceil(Math.max(0,arc-view)/step);
      check(count<=80,"所需超过 80 张，请加大单张视角");
      const delta=arc===360?360/count:Math.max(0,arc-view)/Math.max(1,count-1);
      return count+" 张，从第一张中心起依次旋转至 "+Array.from({length:count},(_,i)=>round(i*delta)+"°").join("、");
    },
  },
  {
    title: "封面安全裁切",
    goal: "根据发布比例和原图像素检查居中裁剪会不会切掉人物。",
    labels: ["原图宽像素", "原图高像素", "目标宽高比（如 4 5）", "人物中心坐标 x y（左上为原点）"],
    examples: ["4000", "3000", "4 5", "500 1200"],
    // 根据发布比例和原图像素检查居中裁剪会不会切掉人物。
    solve([a, b, c, d], {int, table, check}) {
      const w=int(a,1,100000), h=int(b,1,100000);
      const [rw,rh]=table(c,2)[0].map(v=>int(v));
      const [x,y]=table(d,2)[0].map(v=>int(v,0,100000));
      check(x<w&&y<h,"坐标须在原图范围内");
      const width=Math.floor(Math.min(w,h*rw/rh)),height=Math.floor(Math.min(h,w*rh/rw));
      check(width>0&&height>0,"目标比例太极端");
      const left=Math.floor((w-width)/2),top=Math.floor((h-height)/2);
      return "保留 "+width+" × "+height+" 像素，"+(x>=left&&x<left+width&&y>=top&&y<top+height?"可保留主体中心，请复查边缘。":"主体中心会被裁掉，建议平移画面。");
    },
  },
  {
    title: "旅拍备份排期",
    goal: "按上传速度与夜间联网时长，安排每天备份哪些完整素材包。",
    labels: ["上行 Mbps", "每晚可用分钟", "每行：素材包 大小MB（十进制）"],
    examples: ["10", "10", "湖边 500\n老街 400\n车站 180"],
    // 按上传速度与夜间联网时长，安排每天备份哪些完整素材包。
    solve([a, b, c], {num, int, table}) {
      const limit=num(a,0.01)*60*int(b,1,1440)/8;
      const slots:{left:number;names:string[]}[]=[];
      const big:string[]=[];
      for(const [name,size] of table(c,2).sort((x,y)=>+y[1]- +x[1])){
        const mb=num(size,0.01);
        if(mb>limit){big.push(name);continue;}
        let slot=slots.find(s=>s.left>=mb);
        if(!slot){slot={left:limit,names:[]};slots.push(slot);}
        slot.left-=mb;slot.names.push(name);
      }
      return [...slots.map((s,i)=>"第 "+(i+1)+" 晚："+s.names.join("、")),big.length?"需拆包："+big.join("、"):""].join("\n").trim()+"\n未计网络损耗，请核实备份成功后再清理。";
    },
  },
  {
    title: "合照缺席提醒",
    goal: "对照成员与已有照片名单，找出从未一起入镜的搭档。只用昵称。",
    labels: ["成员昵称，以空格分隔", "每行一张照片，填入镜昵称"],
    examples: ["青 云 海", "青 云\n海 云"],
    // 对照成员与已有照片名单，找出从未一起入镜的搭档。只用昵称。
    solve([a, b], {lines, words, unique, check}) {
      const team=unique(words(a)), photos=lines(b).map(words);
      check(team.length>=2&&team.length<=12&&photos.flat().every(n=>team.includes(n)),"请填入 2 至 12 人，入镜昵称须来自名单");
      const missing=team.flatMap((name,i)=>team.slice(i+1).filter(other=>!photos.some(list=>list.includes(name)&&list.includes(other))).map(other=>name+"与"+other));
      return missing.length?"可以补拍："+missing.join("、"):"所有搭档都已一起入镜。";
    },
  },
  {
    title: "连拍择优",
    goal: "按相邻拍摄间隔聚类，每组保留评分最高的一张作为候选，列出备选。",
    labels: ["连拍间隔上限秒", "每行：编号 当日累计秒 评分"],
    examples: ["3", "A 100 6\nB 102 8\nC 120 9"],
    // 按相邻拍摄间隔聚类，每组保留评分最高的一张作为候选，列出备选。
    solve([a, b], {num, int, table, unique, check}) {
      const gap=int(a,0,60);
      const rows=table(b,3).map(([id,t,r])=>({id,t:int(t,0,86399),r:num(r,0,10)})).sort((x,y)=>x.t-y.t);
      check(unique(rows.map(x=>x.id)).length===rows.length,"照片编号不能重复");
      const sets:(typeof rows)[]=[];
      rows.forEach((row,i)=>{
        if(!i||row.t-rows[i-1].t>gap)sets.push([]);
        sets[sets.length-1].push(row);
      });
      return sets.map(set=>{
        const [best,...rest]=set.sort((x,y)=>y.r-x.r);
        return "首选 "+best.id+(rest.length?"，备选 "+rest.map(x=>x.id).join("、"):"");
      }).join("\n");
    },
  },
  {
    title: "冲印尺寸上限",
    goal: "按像素密度要求估计原片能印多大，逐张检查是否满足相框尺寸。",
    labels: ["最低 PPI", "相框长边厘米", "相框短边厘米", "每行：照片 宽像素 高像素"],
    examples: ["300", "15", "10", "海 3000 2000\n花 900 600"],
    // 按像素密度要求估计原片能印多大，逐张检查是否满足相框尺寸。
    solve([a, b, c, d], {num, int, round, table}) {
      const ppi=int(a),long=num(b,0.1),short=num(c,0.1,long);
      return table(d,3).map(([id,w,h])=>{
        const [x,y]=[w,h].map(n=>int(n,1,100000)*2.54/ppi).sort((u,v)=>v-u);
        return id+"："+(x>=long&&y>=short?"可裁切适配":"不足")+"，上限约 "+round(x)+" × "+round(y)+" cm";
      }).join("\n");
    },
  },
  {
    title: "蓝调赶场",
    goal: "从日落后的自定光线窗口倒排跨机位拍摄，找出错过窗口的镜头。",
    labels: ["日落时间", "日落后可拍分钟", "每行：机位 转场分钟 拍摄分钟"],
    examples: ["18:00", "30", "城楼 0 12\n渡口 15 8"],
    // 从日落后的自定光线窗口倒排跨机位拍摄，找出错过窗口的镜头。
    solve([a, b, c], {int, table, time, clock}) {
      let cursor=time(a);
      const end=cursor+int(b,1,180);
      return table(c,3).map(([name,move,shoot])=>{
        const start=cursor+int(move,0,1440);
        cursor=start+int(shoot,1,1440);
        return name+" "+(cursor>end?"超时 "+(cursor-end)+" 分钟，":"")+clock(start)+"–"+clock(cursor);
      }).join("\n");
    },
  },
  {
    title: "主题相册策展",
    goal: "用尽量少的照片覆盖指定主题，自动给出跨主题候选和缺失的镜头。",
    labels: ["主题词，用空格分隔", "每行：照片编号及主题词"],
    examples: ["海 街景 夜色 美食", "A 海\nB 海 夜色\nC 街景"],
    // 用尽量少的照片覆盖指定主题，自动给出跨主题候选和缺失的镜头。
    solve([a, b], {lines, words, unique, first, check}) {
      let need=unique(words(a));
      const shots=lines(b).map(row=>words(row));
      check(shots.every(s=>s.length>1)&&unique(shots.map(s=>s[0])).length===shots.length,"每张照片需有唯一编号和至少一个主题");
      const picks:string[]=[];
      // 每次选择能覆盖最多剩余主题的照片，同分按输入顺序处理。
      while(need.length){
        const best=first(shots,x=>-need.filter(tag=>x.slice(1).includes(tag)).length);
        const hits=need.filter(tag=>best.slice(1).includes(tag));
        if(!hits.length)break;
        picks.push(best[0]+"（"+hits.join("、")+"）");
        need=need.filter(tag=>!hits.includes(tag));
      }
      return "推荐："+(picks.join("、")||"暂无")+(need.length?"\n缺少："+need.join("、"):"");
    },
  },
];
