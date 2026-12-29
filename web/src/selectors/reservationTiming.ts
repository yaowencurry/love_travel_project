import type { Reservation } from "../types";

/** 只核对同一天的明确离开时间。按时段顺序比较固定宽度的时分，允许中间时段没有记录。 */
export function departureConflicts<Period extends string>(periods: Period[], active: Period, day: number,
  value: string | undefined, saved: Record<string, string> = {}) {
  if (!value) return [];
  const position = periods.indexOf(active);
  return periods.flatMap((period, index) => {
    const time = saved[`${day}/${period}`];
    if (!time || position === index) return [];
    return (index < position ? time >= value : time <= value) ? [{period, time}] : [];
  });
}

/** 统一表单、日程和分享的预订类型文案。未填写提前量的入场预约默认只按票面时间提醒。 */
export const bookingKinds = {
  train: {name:"火车票", timing:"发车", placeholder:"车次", buffer:30},
  hotel: {name:"酒店", timing:"最晚到店", placeholder:"酒店名称", buffer:0},
  admission: {name:"预约入场", timing:"入场", placeholder:"场馆或活动名称", buffer:0},
  flight: {name:"航班", timing:"起飞", placeholder:"航班号", buffer:120},
} satisfies Record<Reservation["kind"], {name:string; timing:string; placeholder:string; buffer:number}>;

/** 按北京时间挑选未来一天需要到场的预订。多个窗口已开始时，优先提醒最早截止的一项。 */
export function upcomingBooking(bookings: Reservation[], now: number) {
  const minute = 60000;
  const candidates = bookings.flatMap(booking => {
    const end = Date.parse(`${booking.date}T${booking.deadline.slice(0,5)}:00+08:00`);
    const arrival = end - booking.buffer_minutes * minute;
    if (!Number.isFinite(end) || end <= now || arrival > now + 1440 * minute) return [];
    return [{booking, end, arrival}];
  });
  const next = candidates.sort((left,right) =>
    Math.max(now, left.arrival) - Math.max(now, right.arrival) || left.end - right.end)[0];
  if (!next) return null;
  const untilArrival = Math.ceil((next.arrival - now) / minute);
  const untilDeadline = Math.ceil((next.end - now) / minute);
  const timing = bookingKinds[next.booking.kind].timing;
  return {
    booking: next.booking,
    message: untilArrival > 0 ? `距建议抵达还有 ${untilArrival} 分钟` :
      `${untilArrival === 0 ? "已到" : "已过"}建议抵达时间，距${timing}还有 ${untilDeadline} 分钟`
  };
}

/** 把票面当地时间当作纯日历值做减法，自动处理跨月、跨年。忽略旧归档中的秒和时区后缀。 */
export function timeBeforeBooking(booking: Reservation, minutes: number) {
  const cutoff = new Date(`${booking.date}T${booking.deadline.slice(0, 5)}:00Z`);
  cutoff.setUTCMinutes(cutoff.getUTCMinutes() - minutes);
  return cutoff.toISOString();
}

/** 只按已保存的提前量和用户估计的路程倒推，避免把编辑中的提前量当成归档值。 */
export function departureEstimate(booking: Reservation, minutes: number | null) {
  if (minutes === null || !Number.isSafeInteger(minutes) || minutes < 0 || minutes > 1440) return null;
  const localClock = (offset: number) => timeBeforeBooking(booking, offset).slice(0, 16).replace("T", " ");
  return {
    depart: localClock(booking.buffer_minutes + minutes),
    arrive: localClock(booking.buffer_minutes)
  };
}

/** 只比较倒推日期当天、同一路线同一耗时的手填班次。没有合适班次时不猜测前一天班表。 */
export function shuttleChoice(depart: string, timetable: string) {
  if (!timetable.trim()) return "";
  const [date, clock] = depart.split(" ");
  const times = timetable.normalize("NFKC").trim().split(/[\s,、;]+/).filter(Boolean);
  if (!times.length || times.some(item => !/^(?:[01]?\d|2[0-3]):[0-5]\d$/.test(item))) {
    return "请检查发车时刻，按 08:30 格式填写。";
  }
  // 补齐小时后按字符串比较，班表不要求按先后顺序录入。
  const choice = times.map(item => item.padStart(5, "0")).filter(item => item <= clock).sort().pop();
  if (!choice) return "所填时刻中没有能按时抵达的班次。";
  const minutes = (time: string) => Number(time.slice(0,2)) * 60 + Number(time.slice(3));
  return `建议乘坐 ${date} ${choice}，余量 ${minutes(clock) - minutes(choice)} 分钟。`;
}

/** 从首项票面时刻起算，扣除首项持续时间和转场用时，第二项按建议抵达时刻核算。 */
export function connectionMargin(first: Reservation, second: Reservation, duration: number | null, travel: number | null) {
  if (duration === null || travel === null || ![duration, travel].every(
    value => Number.isSafeInteger(value) && value >= 0 && value <= 10080)) return null;
  const start = Date.parse(timeBeforeBooking(first, 0));
  const arrive = Date.parse(timeBeforeBooking(second, second.buffer_minutes));
  return (arrive - start) / 60000 - duration - travel;
}

/** 按建议抵达日安排行前提醒。用 UTC 做纯日历运算，防止设备所在时区改变票面时刻。 */
export function arrivalReminders(bookings: Reservation[] = [], availableDays: number[]) {
  return bookings.map(booking => {
    const arrival = timeBeforeBooking(booking, booking.buffer_minutes);
    const previous = arrival.slice(0, 10) !== booking.date;
    // 提前量最多 240 分钟，只可能跨到前一天。首日凌晨的票仍需在首日提示。
    const shift = previous && availableDays.includes(booking.day - 1);
    const day = shift ? booking.day - 1 : booking.day;
    const time = (previous && !shift ? "前一日 " : "") + arrival.slice(11, 16);
    const deadline = (shift ? "次日 " : "") + booking.deadline.slice(0, 5);
    return { booking, day, time, deadline, arrival };
  }).sort((left, right) => left.arrival.localeCompare(right.arrival));
}

/** 按票面日期和时刻查看预订。保留原始索引，避免修改提前量时写到另一张票。 */
export function chronologicalBookings(bookings: Reservation[] = []) {
  // 接口以固定宽度的年月日、时分秒返回，直接比较可避免浏览器时区影响。
  // 同一时刻沿用添加顺序，只排序新数组，归档及日历事件标识不变。
  return bookings.map((booking, index) => ({ booking, index }))
    .sort((left, right) => left.booking.date.localeCompare(right.booking.date)
      || left.booking.deadline.localeCompare(right.booking.deadline)
      || left.index - right.index);
}

/** 对比所有预订的建议抵达至截止区间，含端点。酒店允许提前入住，不能据此判定订单不可用。 */
export function bookingOverlaps(bookings: Reservation[] = []) {
  const sorted = chronologicalBookings(bookings);
  return sorted.flatMap(({ booking, index }, position) => {
    const arrival = timeBeforeBooking(booking, booking.buffer_minutes);
    // 后一项结束得更晚，只需检查其开始时间是否早于前一项结束。不能只检查相邻项。
    return sorted.slice(0, position).flatMap(previous => {
      const end = timeBeforeBooking(previous.booking, 0);
      if (arrival > end) return [];
      const otherArrival = timeBeforeBooking(previous.booking, previous.booking.buffer_minutes);
      const start = arrival > otherArrival ? arrival : otherArrival;
      const format = (value: string) => value.slice(5, 16).replace("T", " ");
      return [{
        key: `${previous.index}-${index}`,
        names: `${previous.booking.name}、${booking.name}`,
        time: start === end ? format(end) : `${format(start)} 至 ${format(end)}`
      }];
    });
  });
}

/** 当天的选择排在次日前，原预订数组保持原顺序供归档和日历导出使用。 */
export function reachableBookings(bookings: Reservation[], activityDay: number) {
  return [...bookings.filter(item => item.day === activityDay),
          ...bookings.filter(item => item.day === activityDay + 1)];
}

/** 国内行程按日历日和票面时刻比较，次日 00:00 对应活动当天起算的第 1440 分钟。 */
export function arrivalMargin(booking: Reservation, activityDay: number, departure: string, driveMinutes: number) {
  function minuteOfDay(clock: string) {
    const [hours, minutes] = clock.split(":").map(Number);
    return hours * 60 + minutes;
  }
  const daysAhead = booking.day - activityDay;
  return daysAhead * 1440 + minuteOfDay(booking.deadline) - minuteOfDay(departure)
    - driveMinutes - booking.buffer_minutes;
}
