import test from "node:test";
import assert from "node:assert/strict";
import {dayStamp,dayForecast,currentTools,toolHint,artifactItems,shopLink,reviewLabel} from "../web/src/selectors/tripArtifacts.ts";

// 日期用目的地日历。第一天缺报时不能把次日苏州天气当成杭州预报。
test("跨年和跨城缺报不串天",()=>{
  const day=dayStamp("2026-12-31",2);
  assert.equal(day,"2027-01-01");
  const weather={source:"open_meteo",days:[{day,city:"苏州"}]};
  assert.equal(dayForecast(weather,"2026-12-31"),undefined);
  assert.equal(dayForecast(weather,day).city,"苏州");
  assert.equal(dayStamp(undefined,1),"");
});
test("会话内工具更新，不能把未登录说成没有笔记",()=>{
  const tool=(tool,data,session_id="a")=>({event:"agent.tool",session_id,data:{tool,...data}});
  const t=currentTools([tool("xhs_cli_search",{outcome:"empty"}),tool("xhs_cli_search",{outcome:"not_authenticated"}),
    tool("xhs_cli_search",{outcome:"found"},"b"),tool("agent_reach_search",{status:"degraded",output_summary:"SECRET"})],"a");
  assert.match(toolHint(t.notes),/未登录/);
  assert.doesNotMatch(toolHint(t.web),/SECRET/);
  const items=artifactItems({stage:"completed",messages:[]},null,t);
  assert.deepEqual(items.map(x=>x.tab),["sources","notes","bookings"]);
  assert.equal(items.at(-1).hint,"暂无订单");
});
test("预订登记和模拟订单分开计数",()=>{
  const items=artifactItems({messages:[],reservations:[{}]},{itinerary:[],bookings:[{}],hotel_options:[],
    transport_options:[],attraction_options:[],selected_quote_ids:[],meal_recommendations:[],photo_spots:[],candidate_plans:[]},{});
  assert.match(items[0].hint,/1 条已订记录.*1 条模拟记录/);
});

test("点评按会话和本轮消息隔离，未生成行程也能打开候选或查看登录提示", ()=>{
  for (const raw of ["123 条评价","123条","123"]) assert.equal(reviewLabel(raw),"123 条评价");
  const event=(id,state)=>({session_id:id,event:"agent.tool",data:{tool:"dianping_search",
    dianping:{state,shops:[{}],query:{city:"成都"}}}});
  const found=event("a","found"), expired=event("a","login_required");
  const tools=currentTools([found,event("b","login_required")],"a");
  assert.equal(artifactItems({messages:[]},null,tools)[0].tab,"meals");
  assert.match(toolHint(tools.dining),/成都.*1 家/);
  assert.match(toolHint(currentTools([found,expired],"a").dining),/登录已失效/);
  assert.equal(currentTools([found,{session_id:"a",event:"agent.message",data:{role:"user"}}],"a").dining,undefined);
  assert.ok(shopLink("https://www.dianping.com/shop/a123"));
  assert.equal(shopLink("https://www.dianping.com.evil/shop/a123"),undefined);
});
