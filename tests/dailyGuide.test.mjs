import test from "node:test";
import assert from "node:assert/strict";
import {dailyMeals, dailyStays} from "../web/src/selectors/dailyGuide.ts";

// 不对数组下标作日期假设。保留同一餐的多个备选和旧档中的加餐。
test("只按所选日展示餐食，排序不改变原列表",()=>{
  const items=["snack","dinner","lunch","breakfast","lunch"].map((meal_type,i)=>({day:2,name:String(i),meal_type}));
  items.push({day:5,name:"苏式面",meal_type:"breakfast"});
  assert.deepEqual(dailyMeals(items,2).map(m=>m.name),["3","2","4","1","0"]);
  assert.equal(items[0].meal_type,"snack");
  assert.deepEqual(dailyMeals(items,3),[]);
});

const date="2026-12-28";
const first={day:1,morning:"出发",afternoon:"抵达后入住钟楼—永宁门一带，稍作休息。下午逛街。",evening:"回酒店休息"};
const last={day:2,morning:"退房",afternoon:"返程",evening:""};
const snap={itinerary:[first,last],hotel_options:[{id:"h",kind:"hotel",name:"酒店甲"}]};

test("旧卡保留当日入住原句，不把整趟候选自动套给每天",()=>{
  assert.equal(dailyStays(snap,first,date,[])[0].name,"抵达后入住钟楼—永宁门一带，稍作休息");
  assert.deepEqual(dailyStays(snap,last,"2026-12-29",[]),[]);
  assert.deepEqual(dailyStays({itinerary:[first]},first,date,[]),[]);
});

test("只有匹配当晚的真实酒店报价才展示酒店名，未登记的仍是建议",()=>{
  const day={...first,overnight:{area:"南门",reason:"步行到城墙",hotel_quote_id:"h"}};
  assert.deepEqual(dailyStays(snap,day,date,[]),[{label:"建议",name:"酒店甲 · 南门",detail:"步行到城墙"}]);
  assert.equal(dailyStays({...snap,hotel_options:[]},day,date,[])[0].name,"南门");
});

test("酒店登记按日期及日序匹配，不串入住日，不把交通票当酒店",()=>{
  const hotel={kind:"hotel",name:"登记酒店",day:1,date,deadline:"19:00:00"};
  const records=[hotel,{...hotel,kind:"flight"},{...hotel,date:"2026-12-29"},{...hotel,day:2}];
  assert.deepEqual(dailyStays(snap,first,date,records),[{label:"已登记",name:hotel.name,detail:"最晚到店 19:00"}]);
  assert.deepEqual(dailyStays(snap,last,"2026-12-29",records),[]);
});
