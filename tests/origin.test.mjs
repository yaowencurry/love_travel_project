import assert from "node:assert/strict";
import test from "node:test";
import { nearbyCity, allowDefaultCity, defaultOrigin, locationRequest } from "../web/src/origin.ts";
import { normalizeDecisionItems,normalizeItemOptions,findFirstUnansweredDecisionIndex } from "../web/src/decisionMessage.ts";

test("仅采用唯一、精度可靠且靠近中心的城市",()=>{
  const point={latitude:30.25,longitude:120.15,accuracy:200};
  const map={杭州:[30.25,120.15],上海:[31.23,121.47]};
  assert.equal(nearbyCity(point,map),"杭州");
  assert.equal(nearbyCity({...point,accuracy:50000},map),undefined);
  assert.equal(nearbyCity({...point,latitude:30.95},map),undefined);
  assert.equal(nearbyCity(point,{...map,另一城市:[30.24,120.16]}),undefined);
});

test("时间不能误判成城市，指定起点或拒绝定位时不附加默认值",()=>{
  assert.ok(allowDefaultCity("明天出发去西安，两大一小，玩7天，预算100000"));
  assert.ok(allowDefaultCity("周五下午出发去西安"));
  assert.ok(allowDefaultCity("我们准备明天出发去西安"));
  for (const message of ["上海出发去西安","上海 → 西安","从宁波去西安","不用定位，先聊西安"]) {
    assert.equal(allowDefaultCity(message),false);
  }
  assert.equal(allowDefaultCity("去西安",["起点：宁波"]),false);
});

test("历史题目不恢复无依据的推荐城市，日期和交通选项仍然可用",()=>{
  const raw={id:"1",title:"从哪座城市出发",recommended_option:"北京",options:["北京","上海","其他城市请填写"]};
  const [origin,transport]=normalizeDecisionItems({decision_items:[raw,{...raw,title:"交通方式",options:["火车"],recommended_option:"火车"}]});
  assert.deepEqual(normalizeItemOptions(origin),[]);
  assert.equal(origin.recommended_option,"");
  assert.equal(findFirstUnansweredDecisionIndex([origin],{}),0);
  assert.equal(findFirstUnansweredDecisionIndex([origin],{"1":{custom:"宁波"}}),-1);
  assert.equal(transport.recommended_option,"火车");
  assert.equal(raw.options.length,3);
  assert.equal(normalizeDecisionItems({title:"从哪里出发",recommended_action:"北京",options:["北京"]})[0].recommended_option,"");
});

test("优先使用常用出发地，只有授权浏览器定位不可用时才查 IP",async()=>{
  const calls=[];
  const granted=async()=>{calls.push("permission");return true;};
  const browser=async()=>{calls.push("browser");return "杭州";};
  const ip=async()=>{calls.push("ip");return "上海";};
  const valid=()=>true;
  assert.deepEqual(await defaultOrigin("宁波",true,valid,granted,browser,ip),{city:"宁波",source:"profile"});
  assert.equal((await defaultOrigin("",false,valid,granted,browser,ip)).source,"none");
  assert.deepEqual(calls,[]);
  assert.equal((await defaultOrigin("",true,valid,granted,browser,ip)).city,"杭州");
  assert.deepEqual(calls.splice(0),["permission","browser"]);
  assert.equal((await defaultOrigin("",true,valid,async()=>false,browser,ip)).source,"ip");
  assert.deepEqual(calls.splice(0),["ip"]);
  assert.equal((await defaultOrigin("",true,valid,granted,async()=>{throw Error();},ip)).city,"上海");
  assert.deepEqual(calls,["permission","ip"]);
});

test("无定位时不填随机起点，手动输入使在途结果失效",async()=>{
  let active=true;
  const guess=network=>defaultOrigin("",true,()=>active,async()=>false,async()=>"北京",network);
  assert.equal((await guess(async()=>{throw Error();})).city,"");
  assert.equal((await guess(async()=>{active=false;return "杭州";})).city,"");
  assert.equal(allowDefaultCity("不要用IP定位，去西安"),false);
});

test("首页只申请一次授权，拒绝或一直未响应时降级且不重弹",async()=>{
  let count=0;
  const request=locationRequest(async()=>{count++;throw Error("denied");});
  const run=(locate)=>defaultOrigin("",true,()=>true,async()=>true,locate,async()=>"西安");
  assert.equal((await run(request)).source,"ip");
  assert.equal((await run(request)).source,"ip");
  assert.equal(count,1);
  assert.equal((await run(locationRequest(()=>new Promise(()=>{}),3))).source,"ip");
});
