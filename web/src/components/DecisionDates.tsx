import { useState } from "react";
import { Button, DatePicker, Radio, Space } from "antd";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import zhCN from "antd/es/date-picker/locale/zh_CN";
import { applyFestivalDates, festivalOptions, type FestivalHint } from "../selectors/springFestival";
import { lunarCell } from "../selectors/lunarCalendar";
import { changeStart, nextWeekend, tripDuration } from "../selectors/tripDuration";
import type { DateRangeAnswer } from "../decisionMessage";

/** 春节和周末快捷选择都只更新日期草稿，提交仍由确认卡统一处理。 */
export function DateRangeDecisionControl({ festival, value, onChange }: {
  festival?: FestivalHint;
  value: DateRangeAnswer;
  onChange: (value: DateRangeAnswer) => void;
}) {
  // 仅在本题内锁定天数。直接指定结束日期或当天往返时，以用户刚选的范围为准。
  const [keepDuration, setKeepDuration] = useState(false);
  const days = tripDuration(value);
  // 手动锁定后，快捷改期也遵守当前长度。未锁定时展示原需求中的天数。
  const duration = keepDuration && days ? days : festival?.days;
  const options = festival ? festivalOptions({...festival, days: duration}) : [];
  // 只填充本题的日期草稿，不代用户提交。保留上午半日游等有效组合，
  // 只有下午出发、上午返回在同一天会倒序，此时将结束时段同步到下午。
  function useSameDayRange() {
    if (!value.startDate) return;
    setKeepDuration(false);
    onChange({
      ...value,
      endDate: value.startDate,
      endPeriod: value.startPeriod === "afternoon" ? "afternoon" : value.endPeriod,
    });
  }

  return (
    <div className="date-range-control">
      {festival && options.length > 0 && <div className="festival-options" role="group" aria-label="春节出发日期">
        <strong>{festival.first.slice(0, 4)} 年春节 · {duration ? `玩 ${duration} 天` : "选出发日"}</strong>
        {options.map(option => <Button key={option.startDate}
          aria-pressed={value.startDate === option.startDate && value.endDate === option.endDate}
          onClick={() => onChange(applyFestivalDates(value, option))}>
          {option.name}出发 <span>{option.dates}</span>
        </Button>)}
      </div>}
      <div className="date-range-group">
        <span className="date-range-label">开始</span>
        <DatePickerInput ariaLabel="开始日期" value={value.startDate} anchor={value.endDate ?? festival?.first}
          onChange={startDate => onChange(changeStart(value, startDate, keepDuration))} />
        <PeriodToggle name="start-period" value={value.startPeriod ?? "morning"} onChange={(startPeriod) => onChange({ ...value, startPeriod })} />
      </div>
      <div className="date-range-group">
        <span className="date-range-label">结束</span>
        <DatePickerInput ariaLabel="结束日期" value={value.endDate} anchor={value.startDate ?? festival?.first} onChange={endDate => {
          setKeepDuration(false);
          onChange({ ...value, endDate });
        }} />
        <PeriodToggle name="end-period" value={value.endPeriod ?? "afternoon"} onChange={(endPeriod) => onChange({ ...value, endPeriod })} />
      </div>
      <Space wrap>
        <Button size="small" type="link" disabled={!value.startDate} onClick={useSameDayRange}>当天往返</Button>
        <Button size="small" type="link" onClick={() => {
          // 双日快捷选择明确替换日期范围，解除旧天数锁定。自定义文字仍由父组件优先处理。
          setKeepDuration(false);
          onChange(nextWeekend());
        }}>下个周末</Button>
        {/* 与改期共用含首尾日的天数，日期未选全或倒序时不显示推算结果。 */}
        {days !== null && <span role="status" className="meta-line">共 {days} 天 {days - 1} 晚</span>}
        {days !== null && <label className="meta-line">
          <input type="checkbox" checked={keepDuration} onChange={event => setKeepDuration(event.target.checked)}/>
          改期时保持天数
        </label>}
      </Space>
    </div>
  );
}

function PeriodToggle({ name, value, onChange }: { name: string; value: "morning" | "afternoon"; onChange: (value: "morning" | "afternoon") => void }) {
  return (
    <Radio.Group
      className="period-toggle"
      aria-label={name}
      block
      optionType="button"
      buttonStyle="solid"
      value={value}
      options={[{ label: "上午", value: "morning" }, { label: "下午", value: "afternoon" }]}
      onChange={(event) => onChange(event.target.value as "morning" | "afternoon")}
    />
  );
}

/** 空白日历定位到另一端或春节所在月，不预选日期。已有值始终优先。 */
function DatePickerInput({ ariaLabel, value, anchor, onChange }: {
  ariaLabel: string; value?: string; anchor?: string; onChange: (value: string) => void;
}) {
  return (
    <DatePicker
      locale={zhCN}
      defaultPickerValue={!value && anchor ? dayjs(anchor) : undefined}
      classNames={{popup: {root: "trip-date-calendar"}}}
      cellRender={(date, info) => {
        // 月、年面板仍用原控件。日期格保留选中和焦点样式，节日独立一行，不遮掉农历。
        if (info.type !== "date" || !dayjs.isDayjs(date)) return info.originNode;
        const lunar = lunarCell(date);
        return lunar ? <div className="ant-picker-cell-inner lunar-day" title={lunar.full} aria-label={lunar.full}>
          {date.date()}<small>{lunar.label}</small>
          {lunar.festivals.map(name => <strong key={name}>{name}</strong>)}
        </div> : info.originNode;
      }}
      aria-label={ariaLabel}
      className="date-picker-input"
      value={value ? dayjs(value) : null}
      format="YYYY/MM/DD"
      inputReadOnly
      allowClear={false}
      placeholder="选择日期"
      onChange={(date) => onChange(date ? date.format("YYYY-MM-DD") : "")}
    />
  );
}

export function parseDateRangeAnswer(answer?: string): DateRangeAnswer {
  const match = answer?.match(/(\d{4}-\d{2}-\d{2})\s*(上午|下午)\s*-\s*(\d{4}-\d{2}-\d{2})\s*(上午|下午)/);
  if (!match) {
    return { startPeriod: "morning", endPeriod: "afternoon" };
  }
  return {
    startDate: match[1],
    startPeriod: match[2] === "上午" ? "morning" : "afternoon",
    endDate: match[3],
    endPeriod: match[4] === "上午" ? "morning" : "afternoon"
  };
}
