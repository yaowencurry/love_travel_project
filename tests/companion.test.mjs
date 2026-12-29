// 使用 Node 的原生 TypeScript 加载。边界输入在纯函数层复验，真实控件由独立浏览器覆盖。
import test from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

// 浏览器由 Vite 补全扩展名。Node 原生执行测试时只为本目录的 model 补全，测试结束即注销。
const hooks=registerHooks({
  resolve(key,ctx,next){
    return next(key==="./model"&&ctx.parentURL?.includes("/web/src/companion/")?"./model.ts":key,ctx);
  }
});
const { context, validate, clock, share }=await import("../web/src/companion/model.ts");
const { review }=await import("../web/src/companion/review.ts");
const { timing }=await import("../web/src/companion/timing.ts");
const { field }=await import("../web/src/companion/field.ts");
const { studio }=await import("../web/src/companion/studio.ts");
const { wallet }=await import("../web/src/companion/wallet.ts");
const { play }=await import("../web/src/companion/play.ts");

hooks.deregister();
const ctx=context({snapshots:[]});
const all=[...review,...timing,...wallet,...field,...play,...studio];
test("旧行程缺资料时不抛错，也不出现未定义的展示值",()=>{
  assert.equal(new Set(all.map(m=>m.title)).size,all.length);
  for(const task of all){
    const values=task.fields.map(f=>f.example.replace(/^例如 |^如 /,""));
    const result=task.plan(ctx,values);
    assert.doesNotMatch(JSON.stringify(result),/NaN|undefined|Infinity/,task.title);
    assert.ok(task.action);
  }
});
test("跨日边界与余数守恒",()=>{
  assert.equal(clock(-1),"提前1天 23:59");
  assert.equal(clock(1440),"顺延1天 00:00");
  for(let size=1;size<=50;size++)
    assert.equal(Array.from({length:size},(_,i)=>share(997,size,i)).reduce((s,v)=>s+v),997);
});
test("金额拒绝多位小数，24 点用次日零点表示",()=>{
  assert.ok(validate({kind:"money",label:"金额"},"10.001"));
  assert.ok(validate({kind:"time",label:"时间"},"24:00"));
  assert.equal(validate({kind:"time",label:"时间"},"00:00"),"");
});
test("先扣转场再分配时间，时间过短不能给出倒序安排",()=>{
  const route=timing.find(m=>m.title==="多站限时游");
  assert.deepEqual(route.plan(ctx,["甲\n乙","10:00","10:40","5"]),["甲 10:00–10:18","乙 10:23–10:40"]);
  assert.equal(typeof route.plan(ctx,["甲\n乙","10:00","10:03","5"]),"string");
});
test("三人比赛不重复对手，时钟校准处理跨午夜",()=>{
  const rounds=play.find(m=>m.title==="循环对战表").plan(ctx,["甲\n乙\n丙"]);
  assert.equal(rounds.length,3);
  assert.equal(rounds.filter(r=>r.includes("甲 休息")).length,1);
  assert.match(studio.find(m=>m.title==="相机校时").plan(ctx,["00:02","23:59","23:58"])[0],/顺延1天 00:01/);
});
