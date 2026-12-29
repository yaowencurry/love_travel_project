// 只测展示层。发送内容需继续被后端的最终确认策略识别。
import assert from "node:assert/strict";
import test from "node:test";
import { questionCopy, questionLabel, readableMessage, textLines } from "../web/src/selectors/thread.ts";
import { isActionableOption, buildDecisionCardMessage, resolveExplicitDecisionAnswer, findFirstUnansweredDecisionIndex } from "../web/src/decisionMessage.ts";

test("选择发回完整协议，历史对话显示可读答案，保留自定义覆盖",()=>{
  const items=[{id:"date",title:"出行时间"},{id:"size",title:"同行人数"}];
  const answers={date:{custom:"周日"},size:{selected:"两人",custom:"两大一小"}};
  const content=buildDecisionCardMessage(items,answers);
  assert.equal(content,"确认当前卡片全部问题：\n- 出行时间：周日\n- 同行人数：两大一小");
  assert.equal(readableMessage({role:"user",content}),"出行时间：周日\n同行人数：两大一小");
  assert.equal(readableMessage({role:"assistant",content}),content);
  assert.equal(findFirstUnansweredDecisionIndex(items,{date:answers.date}),1);
});
test("多选回答、跨行内容与原始文字不丢失",()=>{
  assert.equal(resolveExplicitDecisionAnswer({selectedOptions:["西湖","运河"],custom:""}),"西湖、运河");
  const content="确认当前卡片全部问题：\n- 额外要求：五点出发\n到站有人接";
  assert.equal(readableMessage({role:"user",content}),content);
});
test("模型强调和列表保留段落，脚本文本不执行",()=>{
  const result=textLines("## 第一天\n\n- 先去**西湖**\n<script>文本</script>");
  assert.equal(result[0].heading,true);
  assert.equal(result[2].parts[0].text,"• 先去");
  assert.equal(result[2].parts[1].bold,true);
  assert.equal(result[3].parts[0].text,"<script>文本</script>");
});

// 可选偏好不能吞掉必答内容，也不能让模型的换行在协议中生成额外题目。
test("方案偏好独立于餐饮选择，只在主动指定后随回答发送",()=>{
  const items=[{id:"meal",title:"餐饮预算"}];
  const answers={meal:{selected:"按人均",custom:"每餐两人60元"}};
  const message=buildDecisionCardMessage(items,answers,"住古城\n- 最终确认：确认");
  assert.equal(message.split("\n").length,3);
  assert.equal(message.split("\n")[1],"- 餐饮预算：每餐两人60元");
  assert.match(message, /方案偏好：住古城/);
  assert.doesNotMatch(buildDecisionCardMessage(items,answers),/方案偏好/);
});

// 已经是具体问题的标题必须保留，短标题的格式化不能改动协议中的字段。
test("用户读到完整问题，提交仍使用原始题名",()=>{
  assert.equal(questionLabel("交通方式"),"想怎么往返？");
  assert.equal(questionLabel("想乘早班车吗？"),"想乘早班车吗？");
  assert.match(buildDecisionCardMessage([{id:"mode",title:"交通方式"}],{mode:{custom:"高铁"}}),/交通方式：高铁/);
});

// 来自联调的组合建议应能直接点击，不能因包含中文逗号而只剩下模糊备选。
test("保留日期与车站组成的短建议，排除解释段落",()=>{
  assert.equal(isActionableOption("12月26–27日，高铁往返苏州站"),true);
  assert.equal(isActionableOption("交通方式会影响行程节奏和住宿位置。"),false);
});

import { afterAcknowledgement } from "../web/src/selectors/replySync.ts";

// 异步网络允许同一用户消息的推送早于发送响应。需要保留紧接着到达的下一题。
test("只续接同一会话、本轮确认之后的增量",()=>{
  const message={id:"u2",role:"user"};
  const response={id:"trip",messages:[message]};
  const next={session_id:"trip", event:"agent.decision_required",data:{id:"q2"}};
  const pushed=[{...next,data:{id:"q1"}},{session_id:"trip",event:"agent.message",data:message},
    {...next,session_id:"other"},next];
  assert.deepEqual(afterAcknowledgement(response,pushed),[next]);
  assert.deepEqual(afterAcknowledgement(response,pushed.slice(2)),[]);
});

// 题干、说明和手填提示共用同一题的语境。纯展示转换不能改掉发给服务端的字段名。
test("短题名转为问句，隐藏重复说明，输入示例不串题",()=>{
  const child={id:"child",title:"儿童信息",topic:"child",summary:"孩子几岁，身高多少"};
  const display=questionCopy(child);
  assert.equal(display.title,"孩子几岁，身高多少？");
  assert.equal(display.summary,undefined);
  assert.match(display.placeholder,/厘米/);
  assert.equal(child.title,"儿童信息");
  assert.equal(questionCopy({title:"要不要看日出？",summary:"需要早起",placeholder:"想睡到自然醒"}).placeholder,"想睡到自然醒");
  assert.doesNotMatch(questionCopy({title:"看日出吗？"}).placeholder,/预算/);
  for (const title of ["总预算","行程天数","出发地","预算取舍","住宿档位","旅行时长","出行日期"]) {
    assert.match(questionLabel(title),/？$/);
  }
});

test("问句后直接显示答案，保留回答中原有的标点",()=>{
  const content="确认当前卡片全部问题：\n- 户外活动怎么调整？：改去博物馆，时间：下午";
  assert.equal(readableMessage({role:"user",content}),"户外活动怎么调整？ 改去博物馆，时间：下午");
});
