/** 保护天气版的显示、离线导出及缺报提示。 */
import {test} from "node:test";
import assert from "node:assert/strict";
import {departureText,reportTitle,localTime} from "../web/src/departure.ts";
import {previewWeather} from "../web/src/basis/weather.ts";

const sample = {status:"ready",weather:{source:"open_meteo"},revision:{
  itinerary:[{day:1,title:"杭州",morning:"骑行",afternoon:"参观展馆",evening:"回程"}],
  changes:[{day:1,city:"杭州",period:"下午",before:"骑行",after:"参观展馆",reason:"降雨"}],notices:[]}};
test("天气版单独展示时段、来源和调整理由",()=>{
  assert.match(reportTitle(sample),/调整 1 个时段/);
  assert.match(departureText(sample),/杭州[\s\S]*骑行[\s\S]*参观展馆[\s\S]*降雨[\s\S]*预报说明/);
  assert.doesNotMatch(departureText(sample), /预报来源|Open-Meteo/);
  assert.match(localTime("2026-12-24T02:00:00Z"),/10:00/);
});
test("停止和查不到天气时不能显示全部正常",()=>{
  for(const status of ["paused","blocked","unavailable","ended","partial","scheduled"])
    assert.notEqual(reportTitle({...sample,status}),reportTitle(sample));
});
test("跨城预览保留逐日城市，忽略格式不正确的城市对象",()=>{
  const day={day:"2026-12-24",city:"杭州",timezone:"Asia/Shanghai",advice:"雨备",windows:[
    {period:"上午",condition:"阴",low:1,high:2,risks:[]}]};
  const weather={destination:"杭州 → 苏州",summary:"预报",source:"open_meteo",family_advice:"建议",missing_dates:[],days:[day]};
  assert.equal(previewWeather(weather).days[0].city,"杭州");
  assert.equal(previewWeather({...weather,days:[{...day,city:{}}]}),undefined);
});
