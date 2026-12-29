/** 合成存储与模拟 fetch，不读取用户浏览器。检查凭据只出现在允许的请求头。 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { configureKey, keyState, modelPost, temporaryKey, persistTemporaryKey } from "../web/src/modelAccess.ts";

test("同一轮固定凭据，下一轮可替换或恢复平台", async () => {
  const map = new Map();
  const key = "sk-test-only-aaa";
  const next = "sk-test-only-bbb";
  const original = globalThis.fetch;
  let old = null;
  globalThis.window = { isSecureContext: true,
    sessionStorage: { getItem:()=>old,removeItem:()=>{old=null;} }, localStorage: {
    getItem: k => map.get(k) ?? null, setItem: (k,v) => map.set(k,v), removeItem: k => map.delete(k)
  }};
  globalThis.fetch = async (url, init) => ({url, ...init});
  try {
    assert.equal(keyState(), "platform");
    old=key;
    assert.equal(temporaryKey(),true);
    assert.equal(map.size,0);
    persistTemporaryKey();
    assert.equal(temporaryKey(),false);
    assert.equal(old,null);
    assert.ok([...map.values()].includes(key));
    configureKey("  "+key+" ");
    assert.equal(keyState(), "personal");
    assert.throws(() => configureKey(""));
    const send = modelPost();
    configureKey(next);
    for (const path of ["/api/agent/sessions", "/api/agent/sessions/agent_test/messages",
      "/api/plans/a/slot-suggestion", "/api/plans/a/note-import/preview", "/api/planning/guide"]) {
      const r = await send(path, {message:"杭州"});
      assert.equal(r.headers.Authorization, "Bearer "+key);
      assert.equal(r.url, path+"?personal=1");
      assert.equal(r.body.includes(key), false);
      assert.equal(r.redirect, "error");
      assert.equal(r.mode, "same-origin");
    }
    for (const url of ["https://example.com","/api/planning/deals","/api/agent/sessions/a/events","/api/plans/a/adjustments"])
      assert.throws(() => send(url, {}));
    assert.equal((await modelPost()("/api/agent/sessions", {})).headers.Authorization, "Bearer "+next);
    configureKey(null);
    assert.ok(![...map.values()].some(v=>v.startsWith("sk-")));
    old=key; // 另一个旧标签页仍留有旧值时，不能恢复已清除的凭据。
    assert.equal(keyState(),"platform");
    const plain = await modelPost()("/api/agent/sessions", {});
    assert.equal(plain.headers.Authorization, undefined);
    assert.equal(plain.url, "/api/agent/sessions");
    window.localStorage.getItem = () => { throw Error("blocked") };
    assert.equal(keyState(), "unavailable");
    assert.throws(() => modelPost(), /本地存储/);
  } finally {
    delete globalThis.window;
    globalThis.fetch = original;
  }
});
