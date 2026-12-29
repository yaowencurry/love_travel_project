import test from "node:test";
import assert from "node:assert/strict";
import {buildDraft} from "../web/src/harness/draft.ts";
test("核对步骤只生成文本，未完成的数字不能提交",()=>{
  const field={label:"分钟",initial:"45",template:"预留□分钟"};
  assert.equal(buildDraft(field,"15"),"预留15分钟");
  for(const value of ["","-1","0","abc","2.5"])assert.equal(buildDraft(field,value),"");
  assert.equal(buildDraft({...field,initial:"地铁"},"$&"),"预留$&分钟");
});
