import { type Mission, rows, mins, clock } from "./model";

/** 拍摄和回忆。每个策略只派生待办，不写入归档。 */
export const studio:Mission[]=[
  // 按推荐机位生成环境、人物、细节三种镜头，附上原有时间和摆姿建议。
  {title:"跟拍分镜", action:"拍好这一张", purpose:"按推荐机位生成环境、人物、细节三种镜头，附上原有时间和摆姿建议。",
    fields:[],
    plan:(c)=>{
      return c.photos.flatMap(p=>[p.spot_name+" · 环境｜"+p.best_time+"，先拍一张带地标的远景",p.spot_name+" · 人物｜"+p.pose_idea,p.spot_name+" · 细节｜选一个能认出这个地方的纹理"]);
    }},
  // 按机位轮流指定拍摄者和主角，下一站自动轮换。
  {title:"摄影师交接", action:"已换手", purpose:"按机位轮流指定拍摄者和主角，下一站自动轮换。",
    fields:[{"label": "同行昵称，每行一项", "kind": "lines", "example": "小树\n阿南\n果果", "min": 2}],
    plan:(c,[a])=>{
      const members=rows(a);
      if(new Set(members).size!==members.length)return "请区分同名成员";
      return c.photos.map((p,i)=>p.spot_name+" · "+members[i%members.length]+" 拍 "+members[(i+1)%members.length]+"，"+p.best_time);
    }},
  // 用现场可用分钟、片长和帧率倒算拍摄间隔，首尾各保留一帧。
  {title:"延时摄影参数", action:"已核对参数", purpose:"用现场可用分钟、片长和帧率倒算拍摄间隔，首尾各保留一帧。",
    fields:[{"label": "现场分钟", "kind": "count", "example": "例如 10", "min": 1, "max": 1440}, {"label": "成片秒数", "kind": "count", "example": "例如 5", "min": 1, "max": 1440}, {"label": "帧率", "kind": "count", "example": "例如 24", "min": 1, "max": 240}],
    plan:(c,[a,b,d])=>{
      const frames=+b*+d;
      if(frames<2)return "至少要两帧";
      const interval=+a*60/(frames-1);
      return ["拍 "+frames+" 帧，间隔约 "+interval.toFixed(3)+" 秒","检查相机最短间隔和实际曝光时长，固定机位"];
    }},
  // 先扣除预计视频占用，再换算剩余能拍多少张照片。使用十进制 MB。
  {title:"存储卡余量", action:"已查容量", purpose:"先扣除预计视频占用，再换算剩余能拍多少张照片。使用十进制 MB。",
    fields:[{"label": "剩余 MB", "kind": "count", "example": "例如 8000", "min": 1, "max": 999999}, {"label": "视频每秒兆比特", "kind": "count", "example": "例如 80", "min": 1, "max": 10000}, {"label": "计划录制秒数", "kind": "count", "example": "例如 180", "min": 0, "max": 86400}, {"label": "单张 MB", "kind": "count", "example": "例如 25", "min": 1, "max": 1440}],
    plan:(c,[a,b,d,e])=>{
      const left=+a-(+b*+d/8);
      return [left<0?"视频还缺 "+(-left)+" MB，请清出空间":"先留视频空间后约可拍 "+Math.floor(left/+e)+" 张，实际以相机显示为准"];
    }},
  // 根据配乐时长和转场重叠，为每个镜头生成起止时间。
  {title:"相册剪辑节奏", action:"已排好镜头", purpose:"根据配乐时长和转场重叠，为每个镜头生成起止时间。",
    fields:[{"label": "配乐秒数", "kind": "count", "example": "例如 30", "min": 1, "max": 3600}, {"label": "镜头数量", "kind": "count", "example": "例如 4", "min": 2, "max": 100}, {"label": "转场重叠秒数", "kind": "count", "example": "例如 2", "min": 0, "max": 30}],
    plan:(c,[a,b,d])=>{
      if(+a<=+d)return "配乐时长需大于转场时长";
      const step=(+a-(+d))/+b;
      if(step<+d)return "重叠太长会同时出现三个镜头，请缩短";
      return Array.from({length:+b},(_,i)=>"镜头 "+(i+1)+" · "+(i*step).toFixed(2)+"–"+((i+1)*step+(+d)).toFixed(2)+" 秒");
    }},
  // 对照导入后的数字编号找出缺失区间，识别重复编号。
  {title:"照片编号查漏", action:"已核对原片", purpose:"对照导入后的数字编号找出缺失区间，识别重复编号。",
    fields:[{"label": "相片编号，每行一项", "kind": "lines", "example": "0001\n0004\n0004\n0005", "min": 2}],
    plan:(c,[a])=>{
      const ids=rows(a);
      if(ids.some(v=>!/^\d{1,8}$/.test(v)))return "只填同一相机同一序列的数字部分";
      const sorted=ids.map(Number).sort((x,y)=>x-y);
      const gaps=sorted.slice(1).flatMap((v,i)=>v===sorted[i]?["重复 "+v]:v>sorted[i]+1?["缺 "+(sorted[i]+1)+" 至 "+(v-1)+"，回看原卡"]:[]);
      return gaps.length?gaps:["首尾编号之间连续且无重复"];
    }},
  // 以同一瞬间的手机和相机时间为基准，批量修正照片时间，标明跨日。
  {title:"相机校时", action:"已校时", purpose:"以同一瞬间的手机和相机时间为基准，批量修正照片时间，标明跨日。",
    fields:[{"label": "手机时间", "kind": "time", "example": "如 08:30"}, {"label": "相机时间", "kind": "time", "example": "如 08:30"}, {"label": "照片时间，每行一项", "kind": "lines", "example": "23:55\n07:00", "min": 1}],
    plan:(c,[a,b,d])=>{
      const times=rows(d);
      if(times.some(t=>!/^([01]\d|2[0-3]):[0-5]\d$/.test(t)))return "请填写 24 小时时刻，如 09:10";
      const shift=mins(a)-mins(b);
      return times.map(t=>t+" → "+clock(mins(t)+(shift>720?shift-1440:shift< -720?shift+1440:shift))+"（按最近的时差）");
    }},
  // 把自己写的见闻、目的地和署名排成一张可复制的文字明信片。
  {title:"一句话明信片", action:"已读明信片", purpose:"把自己写的见闻、目的地和署名排成一张可复制的文字明信片。",
    fields:[{"label": "收件人昵称", "kind": "text", "example": "例如 小羊"}, {"label": "亲眼看到的事", "kind": "text", "example": "例如 竹林里有一束光"}, {"label": "落款", "kind": "text", "example": "例如 阿树"}],
    plan:(c,[a,b,d])=>{
      return [a+"，见字如面！\n从"+c.destination+"寄来一句话："+b+"\n——"+d];
    }},
  // 从多句日记中找出反复出现的关键词，按提及次数整理成回忆标签。
  {title:"旅行词频", action:"已选照片", purpose:"从多句日记中找出反复出现的关键词，按提及次数整理成回忆标签。",
    fields:[{"label": "关键词，每行一项", "kind": "lines", "example": "竹林\n夕阳", "min": 1}, {"label": "日记，每行一项", "kind": "lines", "example": "穿过竹林\n竹林里看夕阳", "min": 1}],
    plan:(c,[a,b])=>{
      const items=Array.from(new Set(rows(a))).map(word=>({word,count:b.split(word).length-1})).filter(t=>t.count);
      return items.length?items.sort((x,y)=>y.count-x.count).map(t=>t.word+" · "+t.count+" 次，选一张对应照片"):"没有命中这些关键词";
    }},
  // 给旅伴分配不重复的问题和采访对象，轮换记录这趟旅行的声音。
  {title:"同行口述史", action:"已完成采访", purpose:"给旅伴分配不重复的问题和采访对象，轮换记录这趟旅行的声音。",
    fields:[{"label": "采访名单，每行一项", "kind": "lines", "example": "星星\n月亮", "min": 2}, {"label": "想问的问题，每行一项", "kind": "lines", "example": "最意外的风景？\n想带走的声音？", "min": 2}],
    plan:(c,[a,b])=>{
      const names=rows(a),questions=[...new Set(rows(b))];
      if(new Set(names).size!==names.length)return "请使用不同昵称";
      if(questions.length<names.length)return "每人至少需要一个不同问题";
      return names.map((name,i)=>name+" 采访 "+names[(i+1)%names.length]+" · "+questions[i]+"，录音前先征得同意");
    }},
];
