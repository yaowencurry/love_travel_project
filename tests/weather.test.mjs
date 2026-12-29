/** 预览必须区分真实零降水与未知；损坏的响应不能让整个预览白屏。 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { previewWeather } from "../web/src/basis/weather.ts";

const period = {period:"上午",condition:"多云",low:1,high:7,risks:[]};
const sample = value => ({
  destination:"杭州", summary:"天气", family_advice:"建议", source:"open_meteo", missing_dates:[],
  days:[{day:"2026-12-24",advice:"建议",windows:[{...period,rain_percent:value}]}],
});
test("零降水不能被当作缺数",()=>{
  assert.equal(previewWeather(sample(0)).days[0].windows[0].rain_percent,0);
  assert.equal(previewWeather(sample(null)).days[0].windows[0].rain_percent,null);
});
test("异常降水概率和无效日期列表不渲染",()=>{
  assert.equal(previewWeather(sample(101)),undefined);
  assert.equal(previewWeather({...sample(20),missing_dates:[null]}),undefined);
});
