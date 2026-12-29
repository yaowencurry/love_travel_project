import assert from "node:assert/strict";
import test from "node:test";
import { previousTrip } from "../web/src/previousTrip.ts";

test("R04 改排、暂停和失败期间只显示最近一次真实交付", () => {
  const saved = { stage: "completed", itinerary: [{ morning: "天一阁" }] };
  const draft = { stage: "plan_draft", itinerary: [{ morning: "修改中" }] };
  assert.equal(previousTrip([draft]), undefined);
  assert.equal(previousTrip([saved, draft, { stage: "error" }]), saved);
  assert.equal(previousTrip([saved, draft, { ...draft, stage: "completed" }]).itinerary[0].morning, "修改中");
});
