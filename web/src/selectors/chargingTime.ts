import type { ChargingStop } from "../types";

/** 电量、功率及百公里电耗都以一位小数录入，返回放大十倍的整数。 */
function tenths(value: string) {
  const match = /^(\d{1,4})(?:\.(\d))?$/.exec(value.trim());
  return match ? Number(match[1]) * 10 + Number(match[2] ?? 0) : 0;
}

/** 两项单价按分相加，乘十分之一度后统一四舍五入到分。空白费用必须由用户确认是否为零。 */
export function chargingCost(energy: string, price: string, service: string) {
  const amount = tenths(energy);
  const rates = [price.trim(), service.trim()];
  if (!amount || !rates.every(rate => /^\d{1,3}(?:\.\d{1,2})?$/.test(rate))) return;
  const cents = rates.reduce((sum, rate) => sum + Math.round(Number(rate) * 100), 0);
  return (Math.round(amount * cents / 10) / 100).toFixed(2);
}

/** 两段距离转为米，先判断能否抵达充电站，再将全程所需补电量向上取到十分之一度。 */
export function energyGap(stop: ChargingStop, initial: string, rate: string, reserve: string) {
  const start = tenths(initial);
  const consumption = tenths(rate);
  if (!start || !consumption || !/^\d{1,4}(?:\.\d)?$/.test(reserve.trim())) return;
  const arrival = Math.round(stop.arrival.km * 1000);
  const onward = Math.round(stop.onward.km * 1000);
  if (![arrival, onward].every(value => Number.isSafeInteger(value) && value >= 0)) return;
  if (arrival * consumption >= start * 100000) return {short: true, energy: ""};
  const gap = Math.ceil((arrival + onward) * consumption / 100000) + tenths(reserve) - start;
  return {short: false, energy: gap > 0 ? (gap / 10).toFixed(1) : ""};
}

/** 将电量和平均功率统一放大十倍再相除，避免浮点舍入让整分钟多出一分钟。 */
export function chargingDwell(energy: string, power: string, queue: string) {
  const amount = tenths(energy);
  const average = tenths(power);
  if (!amount || !average || !/^\d{1,4}$/.test(queue.trim())) return;
  const charging = Math.ceil(amount * 60 / average);
  return { charging, total: charging + Number(queue) };
}

/** 按用户输入的当地时钟和归档路程估算，不将出发时间转换到设备所在时区。 */
export function chargingTime(stop: ChargingStop, departure: string, dwell: number | null) {
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(departure)) return;
  if (dwell === null || !Number.isSafeInteger(dwell) || dwell < 0) return;
  const [hour, minute] = departure.split(":").map(Number);
  const arrival = hour * 60 + minute + stop.arrival.minutes;
  const total = stop.arrival.minutes + dwell + stop.onward.minutes;
  if (!Number.isSafeInteger(total)) return;
  return { station: clock(arrival), destination: clock(arrival + dwell + stop.onward.minutes), total };
}

/** 保留跨日信息，避免午夜后的时间被误解为当天凌晨。 */
function clock(minutes: number) {
  const days = Math.floor(minutes / 1440);
  const prefix = days === 0 ? "" : days === 1 ? "次日 " : `${days} 天后 `;
  const hour = String(Math.floor(minutes / 60) % 24).padStart(2, "0");
  return `${prefix}${hour}:${String(minutes % 60).padStart(2, "0")}`;
}
