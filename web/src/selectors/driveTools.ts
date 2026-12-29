import type { Tool } from "./requestTools";

/** 手工读数允许两位小数，排除负数、空白、指数写法和超长数值。 */
const decimal = (value:string) => /^\d{1,7}(\.\d{1,2})?$/.test(value) ? Number(value) : NaN;
const rows = (text:string) => text.split("\n").map(row=>row.trim()).filter(Boolean);
const issue = {issue:"请填写非负数，最多两位小数，里程和消耗须大于零。"};

/** 两次加满之间以第二次补入的油量作为消耗，起始表读数可为零。 */
const mileage:Tool = {
  name:"实测油耗",fields:["上次加满时里程表（公里）","本次加满时里程表（公里）","本次加满补入（升）"],
  preview(values) {
    const [start,end,litres]=values.map(decimal);
    if (!(end>start && litres>0)) return {issue:"请检查两次加满的读数，后一次里程应更大，补入量应为正数。"};
    return {text:`行驶 ${(end-start).toFixed(2)} 公里，百公里约 ${(litres*100/(end-start)).toFixed(2)} 升。`};
  },
};

/** 轮流分配每一段，末段不补齐，也不在已经抵达后另加休息。 */
const shifts:Tool = {
  name:"轮驾休息",fields:["预计驾驶总分钟","每段最多分钟","段间休息分钟","司机每行一人"],
  preview([duration,limit,pause,names]) {
    const drivers=rows(names);
    if (![duration,limit,pause].every(value=>/^\d{1,4}$/.test(value)) || !+duration || !+limit || !drivers.length)
      return {issue:"请填写司机和整数分钟，驾驶与分段时长须大于零。"};
    const size=Math.ceil(+duration/+limit);
    if (size>100) return {issue:"超过 100 段，请拆分行程。"};
    const turns=Array.from({length:size},(_,index)=>`${index+1}. ${drivers[index%drivers.length]} ${Math.min(+limit,+duration-index*+limit)} 分钟`);
    return {text:`休息 ${size-1} 次，每次 ${pause} 分钟，全程 ${+duration+(size-1)*+pause} 分钟\n${turns.join("\n")}`};
  },
};

/** 不同路段分别用距离除以均速，最后才向上取整。 */
const segments:Tool = {
  name:"分段行车",fields:["每行填公里数和预计均速（公里/小时），例如 100 50"],
  preview([text]) {
    const times=[];
    for (const row of rows(text)) {
      const [distance,speed,...extra]=row.split(/\s+/).map(decimal);
      if (extra.length || !(distance>0 && speed>0)) return {issue:`请核对路段：${row}`};
      times.push(distance*60/speed);
    }
    if (!times.length) return {issue:"请添加路段"};
    const total=times.reduce((sum,time)=>sum+time,0);
    return {text:`纯行车约 ${Math.ceil(+total.toFixed(7))} 分钟，不含停留。\n各段分钟数：${times.map(time=>time.toFixed(1)).join(" → ")}`};
  },
};

/** 统一用百分之一单位做整数乘法，分别舍入两种费用后再比较。 */
const compare:Tool = {
  name:"油电对比",fields:["路程（公里）","百公里油耗（升）","油价（元/升）","百公里电耗（度）","含服务费电价（元/度）"],
  preview(values) {
    const [distance,fuel,gas,power,price]=values.map(value=>Math.round(decimal(value)*100));
    if (!(distance>0 && fuel>0 && power>0 && gas>=0 && price>=0)) return issue;
    const cost=(usage:number,rate:number)=>Math.round(distance*usage*rate/1e6);
    const oil=cost(fuel,gas),electric=cost(power,price);
    if (Math.max(oil,electric)>1e9) return {issue:"金额过大，请核对单位"};
    const difference=oil===electric?"费用相同":`${oil>electric?"用电":"用油"}少花 ${(Math.abs(oil-electric)/100).toFixed(2)} 元`;
    return {text:`油费 ${(oil/100).toFixed(2)} 元，电费 ${(electric/100).toFixed(2)} 元，${difference}。仅比较能源费用。`};
  },
};

/** 仅适用于每日额度可合并的合同。按总里程结算，未用额度不能抵扣日租金。 */
const rental:Tool = {
  name:"租车超里程",fields:["计费天数","每天含公里数（额度可跨天）","总公里数","超出每公里（元）","日租金（元）"],
  preview(values) {
    const [days,quota,distance,rate,rent]=values.map(decimal);
    if (!Number.isInteger(days) || days<1 || ![quota,distance,rate,rent].every(Number.isFinite)) return {issue:"请填写正整数天数和非负费用、里程"};
    const extra=Math.max(0,Math.round(distance*100)-Math.round(quota*100)*days);
    const charge=Math.round(extra*Math.round(rate*100)/100);
    const total=charge+Math.round(rent*100)*days;
    if (total>1e10) return {issue:"费用过高，请核对单位"};
    return {text:`超出 ${extra/100} 公里，加收 ${(charge/100).toFixed(2)} 元，含日租合计 ${(total/100).toFixed(2)} 元。`};
  },
};
export const driveTools=[mileage,shifts,segments,compare,rental];
