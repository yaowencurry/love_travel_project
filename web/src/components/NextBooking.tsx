import { useEffect, useState } from "react";
import type { Reservation } from "../types";
import { upcomingBooking } from "../selectors/reservationTiming";

/** 到站和取消期限共用同一套刷新规则，回到前台立即校准，不请求通知权限。 */
export function useCurrentMinute() {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    let timer: number;
    function refresh() {
      window.clearTimeout(timer);
      if (document.hidden) return;
      const current = Date.now();
      setNow(current);
      timer = window.setTimeout(refresh, 60000 - current % 60000);
    }
    refresh();
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);
  return now;
}

export function NextBooking({bookings}: {bookings: Reservation[]}) {
  const next = upcomingBooking(bookings, useCurrentMinute());
  if (!next) return null;
  return <aside aria-label="下一项预订" role="status">
    <strong>下一项 · {next.booking.name}</strong>
    <div>{next.message}（北京时间）</div>
  </aside>;
}
