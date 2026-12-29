import test from "node:test";
import assert from "node:assert/strict";
import {buildDraft} from "../web/src/harness/draft.ts";
test("核对步骤只生成文本，未完成的数字不能提交",()=>{
  const field={label:"分钟",initial:"45",template:"预留□分钟"};
  assert.equal(buildDraft(field,"15"),"预留15分钟");
  for(const value of ["","-1","0","abc","2.5"])assert.equal(buildDraft(field,value),"");
  assert.equal(buildDraft({...field,initial:"地铁"},"$&"),"预留$&分钟");
});

import {checkSummary} from "../web/src/harness/summary.ts";

// CHECK-UI-01 页面回归：在 1280、390、320 宽的对话页展开下列单项。
// 收起时与复制按钮并排。用 Enter 和空格展开、收起，确认说明只出现一次。
const notice={key:"merchant_evidence_refused",title:"商户依据不足",detail:"未发布无法核实的吃住建议。",level:"notice"};
test("CHECK-UI-01 单项在折叠时给出核对主题，不重复计数",()=>{
  assert.deepEqual(checkSummary([notice],true),{text:"核对记录 · 商户依据不足",corrected:false});
});

// CHECK-UI-02 多项时核对修正提示，展开后编辑并取消，确认不自动发送。
test("CHECK-UI-02 修正标题优先，多项保留数量，只读历史不提示可调整",()=>{
  const corrected={...notice,level:"corrected",title:"核对成人数量",key:"party_size"};
  const action={...notice,level:"action",key:"time",intervention:{template:"预留□分钟",label:"分钟",initial:"45"}};
  const items=[notice,corrected,action];
  assert.deepEqual(checkSummary(items,true),{text:"已修正 · 核对成人数量 · 3 项 · 可调整",corrected:true});
  assert.equal(checkSummary([notice,action],false).text,"核对记录 · 2 项");
});
