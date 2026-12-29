export type Gift={who:string;name:string;count:number;price:number;bought:boolean;sent:boolean};

/** 预算有单独的键。礼物按收礼人和名称联合标识，同名礼物可分别记录。 */
export function giftRows(values:Map<string,string>) {
  const rows:Gift[]=[];
  for (const [key,value] of values) {
    if (key==="budget") continue;
    try {
      const item=JSON.parse(value);
      if (typeof item?.who==="string" && typeof item.name==="string" && JSON.stringify([item.who,item.name])===key &&
        Number.isInteger(item.count) && item.count>0 && item.count<=999 && Number.isInteger(item.price) && item.price>=0 && item.price<=1e8 &&
        typeof item.bought==="boolean" && typeof item.sent==="boolean") rows.push(item);
    } catch {continue}
  }
  return rows;
}

/** 采购按名称合并，金额保留各自单价。已买待送的礼物不再列入采购。 */
export function giftTotals(gifts:Gift[]) {
  const need=new Map<string,number>();
  let total=0,bought=0;
  for (const item of gifts) {
    total+=item.price*item.count;
    if (item.bought) bought+=item.price*item.count;
    else need.set(item.name,(need.get(item.name)??0)+item.count);
  }
  return {total,bought,need};
}
