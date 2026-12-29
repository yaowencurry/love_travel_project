import test from "node:test";
import assert from "node:assert/strict";
import {allowed,resolveTools,companionFact,emptyDetails} from "../web/src/coach/context.ts";

const row={profile:{enabled:true,entries:[],seen:[]},trips:{},details:{...emptyDetails,home:"苏州",style:"慢游",spending:"高档酒店",
  family:true,companions:[{role:"孩子",birthday:"2020-02-03",height:"118"}],history:true,
  past:[{id:"a",destination:"北京",days:3},{id:"b",destination:"杭州",days:2}]}};
const hints={preferences:["室内活动"]};
test("关闭或跳过时不提供能力，消息语义由模型判断，未选工具不能读取",()=>{
  assert.deepEqual(allowed(undefined,"a","去西安","杭州"),[]);
  assert.deepEqual(allowed({...row,profile:{enabled:false}},"a","去西安","杭州"),[]);
  assert.deepEqual(allowed({...row,trips:{a:{ignore:true}}},"a","去西安","杭州"),[]);
  const available=allowed(row,"a","不要用记忆","杭州");
  assert.deepEqual(resolveTools({tools:[],keyword:""},available,row.details,hints,"a","不要用记忆","杭州"),{});
  assert.deepEqual(available,allowed(row,"a","如果我一个人去呢","杭州"));
});
test("生日只在本机算周岁，模型选择不能越过授权或覆盖单次预算",()=>{
  const p=row.details.companions[0];
  assert.equal(companionFact(p,new Date(2026,1,2)),"孩子，目前5岁，118厘米");
  const plan={tools:["get_user_profile","get_travel_companions","get_travel_preferences"],keyword:""};
  const result=resolveTools(plan,["get_travel_preferences","get_travel_companions"],row.details,hints,"a","预算5000","");
  assert.deepEqual(result.get_travel_preferences,["旅行喜好：慢游","室内活动"]);
  assert.doesNotMatch(JSON.stringify(result),/2020|苏州|118厘米.*生日|高档/);
  assert.equal(result.get_travel_companions.length,1);
});
test("历史只返回本档案匹配到的方案，排除当前行程",()=>{
  const tool="search_travel_history";
  const run=keyword=>resolveTools({tools:[tool],keyword},[tool],row.details,hints,"a","查看杭州和北京","")[tool];
  assert.deepEqual(run("杭州"),["杭州，2天（曾规划）"]);
  assert.deepEqual(run("北京"),[]);
  assert.equal(run("其他"),undefined);
});
