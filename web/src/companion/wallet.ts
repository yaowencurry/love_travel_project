import { type Mission, rows, cents, yuan, share } from "./model";

/** 旅行钱包。每个策略只派生待办，不写入归档。 */
export const wallet:Mission[]=[
  // 从行程预算扣去已记账金额和应急金，再按剩余天数分配可花额度。
  {title:"应急金封存", action:"已分配今日额度", purpose:"从行程预算扣去已记账金额和应急金，再按剩余天数分配可花额度。",
    fields:[{"label": "应急比例 %", "kind": "count", "example": "例如 10", "min": 0, "max": 100}, {"label": "还剩几天", "kind": "count", "example": "例如 3", "min": 1, "max": 365}],
    plan:(c,[a,b])=>{
      if(c.req?.budget_cny == null)return "缺少原预算";
      const budget=cents(c.req.budget_cny),reserve=Math.round(budget*+a/100),left=budget-c.spent-reserve;
      if(left<0)return "预留后缺 "+yuan(-left)+"，请调低应急比例或压缩开支";
      return Array.from({length:+b},(_,i)=>"从现在起第 "+(i+1)+" 天可花 "+yuan(share(left,+b,i))+"，保留 "+yuan(reserve)+" 应急。");
    }},
  // 用实付合计对照同行人交来的公共款，按人数均分应退或应补金额。
  {title:"公共钱包补款", action:"已核对公款", purpose:"用实付合计对照同行人交来的公共款，按人数均分应退或应补金额。",
    fields:[{"label": "已交金额（元），每行一项", "kind": "lines", "example": "20\n30", "min": 2}],
    plan:(c,[a])=>{
      const parts=rows(a);
      if(parts.some(x=>!/^\d{1,7}(\.\d{1,2})?$/.test(x)))return "请输入每人交款金额，最多两位小数";
      const gap=c.spent-parts.reduce((s,x)=>s+cents(x),0);
      if(!gap)return ["公共款刚好用完，核对票据"];
      const diff=Math.abs(gap);
      return [diff%parts.length===0?"每人"+(gap>0?"补 ":"退 ")+yuan(diff/parts.length):"按交款顺序分配零头，共 "+yuan(diff),...parts.map((_,i)=>"第 "+(i+1)+" 人"+(gap>0?"补 ":"退 ")+yuan(share(diff,parts.length,i)))];
    }},
  // 按已选景点单价累计，标出套票从哪一站开始划算。
  {title:"套票回本", action:"已核对套票", purpose:"按已选景点单价累计，标出套票从哪一站开始划算。",
    fields:[{"label": "套票价（元）", "kind": "money", "example": "如 25.50", "min": 1}, {"label": "单买票价（元），每行一项", "kind": "lines", "example": "50\n50\n35", "min": 2}],
    plan:(c,[a,b])=>{
      const prices=rows(b);
      if(prices.some(x=>!/^\d{1,6}(\.\d{1,2})?$/.test(x)))return "请逐行输入非负票价，最多两位小数";
      let sum=0;
      const idx=prices.findIndex(x=>(sum+=cents(x))>=cents(a));
      const total=prices.reduce((s,x)=>s+cents(x),0);
      return [idx<0?"单买省 "+yuan(cents(a)-total):"第 "+(idx+1)+" 站回本，全去可省 "+yuan(total-cents(a)),"核实套票覆盖场馆、可用日期及预约条件"];
    }},
  // 对比优惠券门槛和封顶折扣，给出本次消费应选哪张。
  {title:"满减还是折扣", action:"已选券", purpose:"对比优惠券门槛和封顶折扣，给出本次消费应选哪张。",
    fields:[{"label": "原价（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "满减门槛（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "减免（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "折扣减免 %", "kind": "count", "example": "例如 20", "min": 1, "max": 100}, {"label": "折扣最高减免（元）", "kind": "money", "example": "如 25.50", "min": 0}],
    plan:(c,[a,b,d,e,f])=>{
      const base=cents(a),fixed=base>=cents(b)?Math.min(cents(d),base):0,rate=Math.min(Math.round(base*+e/100),cents(f));
      return [(fixed===rate?"两券相同，":fixed>rate?"满减券":"折扣券")+"省 "+yuan(Math.max(fixed,rate))+"，实付 "+yuan(base-Math.max(fixed,rate))];
    }},
  // 用取消概率和不可退损失，比较灵活价与预付价的期望成本。
  {title:"提前订房取舍", action:"已比价", purpose:"用取消概率和不可退损失，比较灵活价与预付价的期望成本。",
    fields:[{"label": "可免费取消房价（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "不可退房价（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "取消概率 %", "kind": "count", "example": "例如 25", "min": 0, "max": 100}],
    plan:(c,[a,b,d])=>{
      const cost=cents(a)*(100-+d)/100;
      return ["灵活价期望 "+yuan(cost)+"，预付固定 "+yuan(cents(b))+"。"+(cost<=cents(b)?"优先灵活价":"预付期望更低，注意取消损失"),"按整笔免费取消且不改期估算，核对截止日期"];
    }},
  // 在新增一笔消费前，先保障所有同行人的返程票款。
  {title:"返程资金红线", action:"已预留返程", purpose:"在新增一笔消费前，先保障所有同行人的返程票款。",
    fields:[{"label": "每人返程票价（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "准备花费（元）", "kind": "money", "example": "如 25.50", "min": 0}],
    plan:(c,[a,b])=>{
      if(c.req?.budget_cny == null)return "需要人数和总预算";
      const left=cents(c.req.budget_cny)-c.spent-cents(a)*c.req.travelers-cents(b);
      return [left<0?"购买后返程资金还差 "+yuan(-left)+"，先暂停消费":"预留返程后可余 "+yuan(left),"只计尚未记账的返程票"];
    }},
  // 按当前缺口和距离出发的发薪次数，分配每月存款。
  {title:"定投旅行基金", action:"已存本月款", purpose:"按当前缺口和距离出发的发薪次数，分配每月存款。",
    fields:[{"label": "已存（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "剩余发薪次数", "kind": "count", "example": "例如 4", "min": 1, "max": 120}],
    plan:(c,[a,b])=>{
      if(c.req?.budget_cny == null)return "没有目标预算";
      const gap=cents(c.req.budget_cny)-cents(a);
      return gap<=0?["已达到旅行预算，核实最新报价"]:Array.from({length:+b},(_,i)=>"第 "+(i+1)+" 次存 "+yuan(share(gap,+b,i)));
    }},
  // 按实付日期合并记录，找出花费最高的日子及相对日均的差额。
  {title:"每日消费峰值", action:"已核对支出", purpose:"按实付日期合并记录，找出花费最高的日子及相对日均的差额。",
    fields:[],
    plan:(c)=>{
      const daily=new Map<string,number>();
      for(const x of c.expenses) if(x.spent_on)daily.set(x.spent_on,(daily.get(x.spent_on)??0)+x.cents);
      if(!daily.size)return "尚无标明日期的支出";
      const peak=Math.max(...daily.values()),mean=[...daily.values()].reduce((s,v)=>s+v,0)/daily.size;
      return [...daily].filter(([,value])=>value===peak).sort().map(([date])=>date+" · "+yuan(peak)+"，比有记录日均多 "+yuan(peak-mean)+"。核对大额明细。");
    }},
  // 把停车、租车等冻结款从信用额度扣除，检查后续酒店预授权能否通过。
  {title:"租车押金占额", action:"已查可用额度", purpose:"把停车、租车等冻结款从信用额度扣除，检查后续酒店预授权能否通过。",
    fields:[{"label": "当前可用额度（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "准备冻结（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "酒店预授权（元）", "kind": "money", "example": "如 25.50", "min": 0}],
    plan:(c,[a,b,d])=>{
      const left=cents(a)-cents(b)-cents(d);
      return [left<0?"额度缺口 "+yuan(-left)+"，准备其他担保方式":"冻结后可用 "+yuan(left),"退房后查看解冻记录，冻结不重复计入实付"];
    }},
  // 按原订单和分批到账金额，对账仍未退回的部分。
  {title:"退款追踪", action:"已核对到账", purpose:"按原订单和分批到账金额，对账仍未退回的部分。",
    fields:[{"label": "应退款（元）", "kind": "money", "example": "如 25.50", "min": 0}, {"label": "到账金额（元），每行一项", "kind": "lines", "example": "120\n150.50", "min": 1}],
    plan:(c,[a,b])=>{
      const refunds=rows(b);
      if(refunds.some(x=>!/^\d{1,7}(\.\d{1,2})?$/.test(x)))return "金额请逐行填写，最多两位小数";
      const diff=cents(a)-refunds.reduce((s,x)=>s+cents(x),0);
      return [diff===0?"已退齐，可归档凭证":diff>0?"待退 "+yuan(diff)+"，与商家核对进度":"多收 "+yuan(-diff)+"，核实是否重复登记"];
    }},
];
