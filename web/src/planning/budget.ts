import type { Scenario } from "./model";

/** 预算决策。输入来自用户编辑区，示例只用于主动试算。 */
export const tasks: Scenario[] = [
  {
    title: "换汇渠道比价",
    goal: "同样的外币到手金额，比较各渠道汇率和固定手续费后的实际付款。",
    labels: ["目标外币金额", "每行：渠道 每百外币人民币价 手续费元"],
    examples: ["500", "银行 90 15\n机场 93 8"],
    // 同样的外币到手金额，比较各渠道汇率和固定手续费后的实际付款。
    solve([a, b], {num, price, cash, table, first}) {
      const best=first(table(b,3).map(([name,r,f])=>({name,total:Math.round(num(a,0.01)*num(r,0.01))+price(f)})),x=>x.total);
      return "按提供的报价，成本最低为"+best.name+" "+cash(best.total);
    },
  },
  {
    title: "境外取现次数",
    goal: "按单笔上限和手续费下限拆分现金需求，估算总扣款。",
    labels: ["所需现金", "单笔上限", "费率百分数", "每笔最低费用"],
    examples: ["2500", "1000", "1", "8"],
    // 按单笔上限和手续费下限拆分现金需求，估算总扣款。
    solve([a, b, c, d], {num, round}) {
      const need=num(a,1),limit=num(b,1),count=Math.ceil(need/limit);
      const fee=(x:number)=>Math.max(num(d),x*num(c,0,100)/100);
      const extra=fee(limit)*(count-1)+fee(need-(count-1)*limit);
      return "按先取满再取余款，共 "+count+" 次，手续费 "+round(extra)+"，总扣款 "+round(need+extra)+"（同币种）。";
    },
  },
  {
    title: "行程超支削减",
    goal: "保护不能取消的项目，按个人取舍顺序删去可选消费，直至回到预算。",
    labels: ["预算上限元", "必须支出元", "每行：可选项 金额（先放弃的在前）"],
    examples: ["2000", "1600", "夜游 120\n茶席 100\n演出 270"],
    // 保护不能取消的项目，按个人取舍顺序删去可选消费，直至回到预算。
    solve([a, b, c], {price, cash, sum, table}) {
      const rows=table(c,2);
      let used=price(b)+sum(rows.map(x=>price(x[1])));
      const cut:string[]=[];
      for(const [name,p] of rows){
        if(used<=price(a))break;
        used-=price(p);cut.push(name);
      }
      return (cut.length?"取消 "+cut.join("、"):"无需削减")+"，剩余支出 "+cash(used)+(used>price(a)?"，必需项仍超支 "+cash(used-price(a)):"");
    },
  },
  {
    title: "多日现金缺口",
    goal: "按日期先后计算哪一天会首次出现现金不足，并给出补取金额。",
    labels: ["现有现金元", "每行：日期 现金支出元 当天可先补入元"],
    examples: ["300", "2027-02-01 260 0\n2027-02-02 180 50"],
    // 按日期先后计算哪一天会首次出现现金不足，并给出补取金额。
    solve([a, b], {price, cash, table, day}) {
      let balance=price(a);
      const notes:string[]=[];
      for(const [d,spent,income] of table(b,3).sort((x,y)=>day(x[0])-day(y[0]))){
        day(d);balance+=price(income)-price(spent);
        if(balance<0){notes.push(d+" 前补足 "+cash(-balance));balance=0;}
      }
      return (notes.join("；")||"全程现金够用")+"，预计结余 "+cash(balance);
    },
  },
  {
    title: "景点卡激活日",
    goal: "从指定游览日期找出连续有效期内可抵扣门票最多的激活窗口。",
    labels: ["有效天数", "卡价元", "每行：游览日期 可抵扣票价元"],
    examples: ["2", "150", "2027-06-01 50\n2027-06-04 120\n2027-06-05 110"],
    // 从指定游览日期找出连续有效期内可抵扣门票最多的激活窗口。
    solve([a, b, c], {int, price, cash, sum, table, day, date, first}) {
      const entries=table(c,2).map(([d,p])=>({d:day(d),p:price(p)}));
      const windows=entries.map(x=>({d:x.d,total:sum(entries.filter(y=>y.d>=x.d&&y.d<x.d+int(a)).map(y=>y.p))}));
      const best=first(windows,x=>-x.total);
      return best.total>price(b)?date(best.d)+" 激活，预计省 "+cash(best.total-price(b)):"按当前日期单买更合适或同价。";
    },
  },
  {
    title: "汇率波动余量",
    goal: "给固定人民币费用和待付外币费用设定汇率上浮情景，求预算安全边界。",
    labels: ["总预算元", "已锁定费用元", "待付外币", "当前单价元", "假设涨幅百分数"],
    examples: ["6000", "2200", "500", "7", "10"],
    // 给固定人民币费用和待付外币费用设定汇率上浮情景，求预算安全边界。
    solve([a, b, c, d, e], {num, price, cash, round}) {
      const limit=price(a)-price(b),foreign=num(c,0.01);
      const diff=limit-Math.round(foreign*num(d,0.0001)*100*(1+num(e)/100));
      return "情景下"+(diff<0?"超额 ":"余量 ")+cash(Math.abs(diff))+"；"+(limit>0?"每单位外币最多可承受 "+Math.floor(limit/foreign)/100+" 元。":"已无可用预算。");
    },
  },
  {
    title: "退税净收益",
    goal: "扣除服务费和专程绕路成本，判断为购物退税是否值得。",
    labels: ["含税金额", "含税率百分数", "服务费", "取款绕路成本"],
    examples: ["1100", "10", "15", "20"],
    // 扣除服务费和专程绕路成本，判断为购物退税是否值得。
    solve([a, b, c, d], {num, round}) {
      const embedded=num(a)*num(b)/(100+num(b));
      const gain=embedded-num(c)-num(d);
      return "按含税价反算，税额 "+round(embedded)+"，净收益 "+round(gain)+"（同币种）。需另核资格及可退比例。";
    },
  },
  {
    title: "按在住夜数分账",
    goal: "每晚房费只分给当天在住的人，处理分批加入与提前离开。",
    labels: ["每晚房费元", "每行：昵称 首晚序号 末晚序号"],
    examples: ["300", "阿明 1 2\n小白 1 1"],
    // 每晚房费只分给当天在住的人，处理分批加入与提前离开。
    solve([a, b], {int, price, cash, table, check}) {
      const group=table(b,3).map(([name,x,y])=>({name,l:int(x,1,90),r:int(y,1,90),due:0}));
      check(group.every(p=>p.l<=p.r),"请核对首末晚");
      const cost=price(a);
      for(let i=1;i<=Math.max(...group.map(x=>x.r));i++){
        const people=group.filter(x=>i>=x.l&&i<=x.r);
        check(people.length,"第 "+i+" 晚没有入住者");
        people.forEach((x,j)=>x.due+=Math.floor(cost/people.length)+Number(j<cost%people.length));
      }
      return group.map(x=>x.name+" "+cash(x.due)).join("；");
    },
  },
  {
    title: "多方转账抵消",
    goal: "将多人实付与应付差额合并，给出一组可执行的结清转账。",
    labels: ["每行：昵称 已付元 应付元"],
    examples: ["小江 260 100\n阿川 0 100\n小青 40 100"],
    // 将多人实付与应付差额合并，给出一组可执行的结清转账。
    solve([a], {price, cash, sum, table, unique, check}) {
      const people=table(a,3,2).map(([name,x,y])=>({name,net:price(x)-price(y)}));
      check(unique(people.map(x=>x.name)).length===people.length,"昵称不能重名");
      check(sum(people.map(x=>x.net))===0,"总实付与总应付不一致");
      const out:string[]=[];
      for(const p of people.filter(x=>x.net<0))for(const q of people.filter(x=>x.net>0)){
        const transfer=Math.min(-p.net,q.net);
        if(transfer>0){out.push(p.name+" → "+q.name+" "+cash(transfer));p.net+=transfer;q.net-=transfer;}
      }
      return out.join("；")||"已结清，无需转账。";
    },
  },
  {
    title: "分期付款预警",
    goal: "逐笔核对到期日应付总额与当期可用余额，计算每期需要提前准备的资金。",
    labels: ["首期可用元", "每月新增元", "每行：到期日 金额元"],
    examples: ["1000", "500", "2027-01-10 800\n2027-02-10 950"],
    // 逐笔核对到期日应付总额与当期可用余额，计算每期需要提前准备的资金。
    solve([a, b, c], {price, cash, table, day}) {
      const items=table(c,2).sort((x,y)=>day(x[0])-day(y[0]));
      let balance=price(a),prev=0;
      const result:string[]=[];
      for(const [d,p] of items){
        day(d);
        const month=Number(d.slice(0,4))*12+Number(d.slice(5,7));
        if(prev)balance+=(month-prev)*price(b);
        balance-=price(p);prev=month;
        if(balance<0){result.push(d+" 前另备 "+cash(-balance));balance=0;}
      }
      return result.join("；")||"按首笔所在月起算，每月月初到账，余额足够。";
    },
  },
];
