import { DirectReply } from "./DirectReply";
import { questionCopy, questionLabel, readableMessage } from "../selectors/thread";
import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Button, Card, Input, Space, Typography } from "antd";
import { CheckOutlined, LeftOutlined, DownOutlined, UpOutlined, ArrowUpOutlined } from "@ant-design/icons";
import { DateRangeDecisionControl, parseDateRangeAnswer } from "./DecisionDates";
import type { FestivalHint } from "../selectors/springFestival";
import { downloadText } from "../downloadText";
import { CalendarDates } from "./CalendarPicker";
import { leaveSavingWindow, nextTripWindow, overlappingTrips, weekdayLeave } from "../selectors/tripDuration";
import { clearDraft, parseDraft } from "../decisionDraft";
import type { DecisionCard as DecisionCardType, RecentPlan } from "../types";
import {
  preferenceKey,
  isActionableOption,
  buildDecisionCardMessage,
  findFirstUnansweredDecisionIndex,
  formatDateRangeAnswer,
  pastedDateRange,
  reversedDateRange,
  type DecisionAnswer,
  type DateRangeAnswer,
  normalizeDecisionItems,
  normalizeItemOptions,
  resolveExplicitDecisionAnswer
} from "../decisionMessage";

const { Text } = Typography;
const { TextArea } = Input;

interface Props {
  festival?: FestivalHint;
  latestButton?: React.ReactNode;
  preference?: string;
  unsent: string;
  changeDraft: (value: string) => void;
  onUseUnsent: () => void;
  otherPlans: RecentPlan[];
  storageKey: string;
  decision: DecisionCardType | null;
  answers: Record<string, DecisionAnswer>;
  loading: boolean;
  onAnswersChange: (value: Record<string, DecisionAnswer>) => void;
  onSubmit: (message: string, researchScope?: "public" | "rates") => void;
}

export function DecisionCard({ festival, latestButton, preference, unsent, changeDraft, onUseUnsent, decision, otherPlans, storageKey, answers, loading, onAnswersChange, onSubmit }: Props) {
  const [saved, setSaved] = useState(() => {
    try { return storageKey ? sessionStorage.getItem(storageKey) : null; }
    catch { return null; }
  });
  const [draftError, setDraftError] = useState(false);
  const storedAnswers = useMemo(() => decision
    ? parseDraft(saved, normalizeDecisionItems(decision).map(item => item.id)) : {}, [decision, saved]);
  const [direct, setDirect] = useState(false);
  const [folded,fold]=useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  // 只在切题时平移内容，不卸载日历或改变键盘焦点。上一题和下一题方向相反。
  const questionPanel = useRef<HTMLDivElement>(null);
  const previousIndex = useRef(activeIndex);
  useEffect(() => {
    // 切题后从新问题开头阅读；不抢占触屏焦点，不自动弹出键盘。
    if(questionPanel.current)questionPanel.current.scrollTop=0;
    const direction = Math.sign(activeIndex - previousIndex.current);
    previousIndex.current = activeIndex;
    if (!direction || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const slide = questionPanel.current?.animate?.([
      { translate: `${direction * 12}px 0`, opacity: .5 },
      { translate: "0 0", opacity: 1 }
    ], { duration: 280, easing: "cubic-bezier(.18,.85,.25,1)" });
    return () => slide?.cancel();
  }, [activeIndex]);
  // 只在题目已可见且用户没有操作其它输入时提供键盘入口，避免调起手机键盘。
  useEffect(()=>{
    if(direct||folded||matchMedia("(pointer: coarse)").matches)return;
    const node=questionPanel.current;
    if(!node)return;
    const focused=document.activeElement;
    if(focused===document.body||focused?.closest(".batch-decision-card")){
      // 组合选择器会命中文档中的第一项。返回上一题时优先定位到真正选过的答案。
      const target = node.querySelector<HTMLButtonElement>(".choice-row[aria-pressed=true]") ??
        node.querySelector<HTMLButtonElement>(".choice-row");
      target?.focus({preventScroll:true});
    }
  },[activeIndex,folded,direct]);
  const [submitError, setSubmitError] = useState("");

  useEffect(() => {
    setActiveIndex(0);
    setSubmitError("");
  }, [decision?.id]);

  if (!decision) {
    return null;
  }
  const items = normalizeDecisionItems(decision);
  // 只在点击暂存后写入，回看和翻题不隐式发送内容。
  const draft = JSON.stringify(answers);
  function storeAnswers() {
    try {
      sessionStorage.setItem(storageKey, draft);
      setSaved(draft);
      setDraftError(false);
    } catch {
      setDraftError(true);
    }
  }
  const activeItem = items[Math.min(activeIndex, items.length - 1)];
  // 全部回答有效后允许回看预览。实际提交仍由最后一题的确认操作触发。
  const firstUnanswered = findFirstUnansweredDecisionIndex(items, answers);
  const submission = firstUnanswered < 0
    ? buildDecisionCardMessage(items, answers, preference) : "";

  // 核对、下载和聊天记录采用同一展示格式，服务端仍收到完整的确认协议。
  const preview = readableMessage({role: "user", content: submission});

  function updateAnswer(itemId: string, patch: Partial<DecisionAnswer>) {
    setSubmitError("");
    onAnswersChange({
      ...answers,
      [itemId]: {
        selected: answers[itemId]?.selected,
        selectedOptions: answers[itemId]?.selectedOptions,
        custom: answers[itemId]?.custom ?? "",
        dateRange: answers[itemId]?.dateRange,
        researchScope: answers[itemId]?.researchScope,
        ...patch
      }
    });
  }

  function submitCard() {
    if (loading) return;
    const currentAnswer = answers[items[activeIndex]?.id];
    if (!currentAnswer?.custom.trim() && reversedDateRange(currentAnswer?.dateRange)) {
      setSubmitError("结束日期或时段早于开始，请调整。");
      return;
    }
    // 回看时后续题目可能已经答完；“下一题”仍只翻页，最终确认才发出请求。
    if (activeIndex < items.length - 1) {
      if (!resolveExplicitDecisionAnswer(answers[items[activeIndex].id])) {
        setSubmitError("请先选择一个选项或输入补充说明。");
        return;
      }
      move(1);
      return;
    }
    if (firstUnanswered >= 0) {
      setActiveIndex(firstUnanswered);
      setSubmitError(firstUnanswered === activeIndex ? "请先选择一个选项或输入补充说明。" : "");
      return;
    }
    if (!submission) return;
    // 只有本次目的地确认主动勾选了查询，才附带授权。普通回答沿用单参数提交。
    if (activeItem.topic === "destination" && currentAnswer?.researchScope) {
      onSubmit(submission, currentAnswer.researchScope);
      return;
    }
    onSubmit(submission);
  }

  function submitOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.nativeEvent.isComposing || event.shiftKey || event.metaKey || event.ctrlKey || event.altKey) {
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (!event.repeat) submitCard();
    }
  }

  function move(delta: number) {
    setSubmitError("");
    setActiveIndex((current) => Math.min(Math.max(current + delta, 0), items.length - 1));
  }

  // 日期操作由日期选择器承担，不能把“请选择出行时间”当作有效回答。
  const question = questionCopy(activeItem);
  const activeOptions = activeItem?.input_type==="date_range" ? [] : normalizeItemOptions(activeItem);
  // 部分模型只在推荐字段里写答案。仅在确有其他可选项时补回短推荐，不补“请选择日期”。
  const recommended=activeItem.recommended_option.trim();
  if(activeOptions.length&&isActionableOption(recommended)&&!activeOptions.includes(recommended))activeOptions.unshift(recommended);
  const activeAnswer = activeItem ? answers[activeItem.id] ?? { custom: "" } : { custom: "" };
  const previous = activeItem ? storedAnswers[activeItem.id] : undefined;

  // 未填完的日期可以暂存，删空文字留下的空对象不能覆盖先前暂存。
  const hasDraft = !!preference || items.some(item=>{
    const answer = answers[item.id];
    return answer && (answer.custom.trim() || answer.selected || answer.selectedOptions?.length ||
      answer.dateRange?.startDate || answer.dateRange?.endDate);
  });
  const hasChoice = activeAnswer.selected || activeAnswer.selectedOptions?.length || activeAnswer.dateRange;
  const isMultipleChoice = activeItem?.selection_mode === "multiple";
  // 自定义文本优先，不能拿被覆盖的日期继续提醒。仅核对已加载的近期摘要。
  const dates = activeItem?.input_type === "date_range" && !activeAnswer.custom.trim()
    ? activeAnswer.dateRange ?? parseDateRangeAnswer(activeAnswer.selected) : null;
  const leave = weekdayLeave(dates);
  const saving = dates && leaveSavingWindow(dates,otherPlans);
  const overlaps = dates ? overlappingTrips(dates, otherPlans) : [];
  const alternative = dates && overlaps.length ? nextTripWindow(dates, otherPlans) : null;
  const pasted = activeItem?.input_type === "date_range" ? pastedDateRange(activeAnswer.custom) : undefined;

  function choose(option:string) {
    if(loading)return;
    updateAnswer(activeItem.id,isMultipleChoice
      ? {selected:undefined,dateRange:undefined,selectedOptions:toggleSelectedOption(activeAnswer.selectedOptions??[],option)}
      : {selected:option,selectedOptions:[],dateRange:undefined});
  }

  // 数字键仅作用在选项区及卡片空白焦点，文字、日期和输入法组合键完全交给原控件。
  function navigate(event:KeyboardEvent<HTMLDivElement>){
    if(loading||folded||event.nativeEvent.isComposing||event.ctrlKey||event.metaKey||event.altKey)return;
    const target=event.target;
    if(!(target instanceof HTMLElement)||target.closest("input,textarea,select,[contenteditable]"))return;
    // 长按回车不可连续翻页或越过最后确认。在输入框、日期和列表中保留原生操作。
    if(event.key==="Enter" && event.repeat){event.preventDefault();return;}
    const choices=Array.from(questionPanel.current?.querySelectorAll<HTMLButtonElement>(".choice-row")??[]);
    const index=choices.findIndex(button=>button===target);
    if(index>=0&&event.key==="Enter"&&choices[index].getAttribute("aria-pressed")==="true"){
      event.preventDefault();
      submitCard();
      return;
    }
    if(/^[1-9]$/.test(event.key)&&choices[+event.key-1]){
      event.preventDefault();
      const next=choices[+event.key-1];
      next.focus();
      next.click();
    }else if(index>=0&&["ArrowUp","ArrowDown"].includes(event.key)){
      event.preventDefault();
      choices[(index+(event.key==="ArrowUp"?-1:1)+choices.length)%choices.length].focus();
    }
  }

  // 两种输入方式共享同一决策编号，前端只切换编辑器，不替模型判断用户意图。
  if (direct) return <DirectReply text={unsent} currentNote={activeAnswer.custom} change={changeDraft}
    send={onSubmit} back={() => setDirect(false)} loading={loading} latestButton={latestButton}/>;

  return (
    <Card className="batch-decision-card" onKeyDown={navigate}>
      <div className="decision-card-header">
        <strong>{question.title}{isMultipleChoice&&<small>可多选</small>}</strong>
        <div className="question-nav">
        {latestButton}
        <Button className="direct-switch" type="text" size="small" disabled={loading}
          onClick={() => setDirect(true)}>直接回复</Button>
        {items.length > 1 ? <label className="question-position">
          <span aria-hidden="true">{activeIndex+1} / {items.length}</span>
          <select aria-label="跳转确认题" title="跳转到其他问题" className="decision-count"
          disabled={loading} value={activeIndex}
          onChange={event => {fold(false);move(Number(event.target.value) - activeIndex);}}>
          {items.map((item, index) => <option key={item.id} value={index}>
            {index + 1} / {items.length} · {resolveExplicitDecisionAnswer(answers[item.id]) ? "已答" : "待答"} · {questionLabel(item.title)}
          </option>)}
        </select></label> : null}
          <Button size="small" type="text" aria-label={folded?"展开问题":"收起问题"} aria-expanded={!folded}
            onClick={()=>fold(!folded)} icon={folded?<UpOutlined/>:<DownOutlined/>}/>
        </div>
      </div>
      <div className="question-body" hidden={folded}>
      {activeItem ? (
        <div className="decision-item-card" ref={questionPanel}>
          {preference && <div className="attached-plan">
            <span>方案偏好 · {preference}</span>
            <Button type="text" size="small" disabled={loading} onClick={() => {
              const next = {...answers};
              delete next[preferenceKey(items)];
              onAnswersChange(next);
            }}>移除</Button>
          </div>}
          {question.summary&&
            <Text className="decision-item-summary">{question.summary}</Text>}
          {activeOptions.length>0&&<div className="decision-option-list" role="group" aria-label={question.title}>
            {activeOptions.map((option,index)=>{
              const chosen=isMultipleChoice?activeAnswer.selectedOptions?.includes(option):activeAnswer.selected===option;
              const selected=!!chosen&&!activeAnswer.custom.trim();
              return <button type="button" key={option} className={"choice-row"+(isMultipleChoice?" decision-multi-option":"")}
                disabled={loading} aria-label={option} aria-pressed={selected} aria-description={option===recommended?"推荐":undefined} onClick={()=>choose(option)}>
                <span className="choice-key">{index+1}</span>
                <span>{option}{option===recommended&&<small>推荐</small>}</span>
                {selected&&<CheckOutlined/>}
              </button>;
            })}
          </div>}
          {dates && <CalendarDates key={`calendar-${activeItem.id}`} choose={(startDate, endDate) => {
            const dateRange: DateRangeAnswer = {startDate, endDate, startPeriod:"morning", endPeriod:"afternoon"};
            updateAnswer(activeItem.id, {dateRange, selected:formatDateRangeAnswer(dateRange)});
          }}/>}
          {activeItem.input_type === "date_range" ? (
            <DateRangeDecisionControl
              key={activeItem.id}
              festival={festival}
              value={activeAnswer.dateRange ?? parseDateRangeAnswer(activeAnswer.selected)}
              onChange={(dateRange) => updateAnswer(activeItem.id, { dateRange, selected: formatDateRangeAnswer(dateRange) })}
            />
          ) : null}
          {leave !== null && <div className="meta-line" role="status" aria-label="请假估算">
            按双休估算需请假 {leave} 天，未计节假日和调休。
          </div>}
          {saving && <details>
            <summary>比较前后几天的请假成本</summary>
            <div className="meta-line">前后 3 天内，改为 {saving.range.startDate} 至 {saving.range.endDate} 预计请假 {saving.leave} 天。仅排除近期已完成行程的冲突。</div>
            <Button type="link" size="small" onClick={()=>updateAnswer(activeItem.id,{
              dateRange:saving.range,selected:formatDateRangeAnswer(saving.range),
            })}>采用省假日期</Button>
          </details>}
          {overlaps.length > 0 && <div className="meta-line" role="status" aria-label="日期重叠提醒">
            与最近行程同日，可继续规划备选方案。
            {overlaps.map(item => <div key={item.id}>{item.date} · {item.title}</div>)}
            {alternative && <Button type="link" size="small" disabled={loading}
              onClick={() => updateAnswer(activeItem.id, {
                dateRange: alternative, selected: formatDateRangeAnswer(alternative),
              })}>顺延至 {alternative.startDate} 至 {alternative.endDate}</Button>}
          </div>}
          {unsent.trim() && <div className="unsent-note">
            <span title={unsent}>未发送 · {unsent}</span>
            <Button size="small" type="link" disabled={loading} onClick={() => {
              // 等待时写下的文字可能与本题无关。主动选择后再合入，不替换已填写的文字。
              updateAnswer(activeItem.id, {custom: [activeAnswer.custom.trim(), unsent.trim()].filter(Boolean).join("，")});
              onUseUnsent();
              questionPanel.current?.querySelector("textarea")?.focus();
            }}>填入本题</Button>
          </div>}
          <TextArea
            disabled={loading}
            value={activeAnswer.custom}
            onChange={(event) => updateAnswer(activeItem.id, { custom: event.target.value })}
            onKeyDown={submitOnEnter}
            aria-label="补充或修改要求"
            placeholder={question.placeholder}
            autoSize={{ minRows: 1, maxRows: 3 }}
          />
          {activeAnswer.custom.trim() && !!hasChoice && <div className="meta-line">当前以补充文字为准。
            <Button size="small" type="link" disabled={loading}
              onClick={()=>updateAnswer(activeItem.id,{custom:""})}>改用已选答案</Button>
          </div>}
          {(!!hasChoice || !!activeAnswer.custom) && <Button className="reset-answer" size="small" type="link" disabled={loading}
            onClick={()=>{
              // 只清空当前题的内存答案，之前主动暂存的内容仍可恢复。
              const next = {...answers};
              delete next[activeItem.id];
              setSubmitError("");
              onAnswersChange(next);
            }}>清空本题</Button>}
          {pasted && <Button size="small" type="link" disabled={loading}
            onClick={() => updateAnswer(activeItem.id, {
              dateRange:pasted, selected:formatDateRangeAnswer(pasted), custom:"",
            })}>转到日历核对</Button>}
          {/* 公开地名检索与按入住人查价分开授权，不预选。勾选不发送，也不替用户选择目的地。 */}
          {activeItem.topic==="destination" && <div className="trip-research-options">
            <label><input type="checkbox" checked={!!activeAnswer.researchScope} disabled={loading}
              onChange={e=>updateAnswer(activeItem.id,{researchScope:e.target.checked?"public":undefined})}/>
              查询住宿位置、大众点评餐厅和门票</label>
            {activeAnswer.researchScope && <label><input type="checkbox" disabled={loading}
              checked={activeAnswer.researchScope==="rates"}
              onChange={e=>updateAnswer(activeItem.id,{researchScope:e.target.checked?"rates":"public"})}/>
              也查房价（向 trivago、Brek 提供目的地、日期、人数和儿童年龄）</label>}
          </div>}
          {submitError ? <Text role="alert" className="decision-error">{submitError}</Text> : null}
          {previous && JSON.stringify(previous) !== JSON.stringify(activeAnswer) &&
            <Button type="link" size="small" disabled={loading} onClick={() => {
              // 整题替换，避免当前的自定义文本覆盖暂存的日期或选择。其余题目保持原样。
              setSubmitError("");
              onAnswersChange({...answers, [activeItem.id]: previous});
            }}>恢复本题暂存</Button>}
        </div>
      ) : null}
      {(items.length > 1 || preference) && submission && <details>
        <summary>核对即将发送的内容</summary>
        <p style={{whiteSpace:"pre-wrap", overflowWrap:"anywhere"}}>{preview}</p>
        {/* 直接下载预览使用的自然语言，不复制会话编号、备选项或未采用的建议。 */}
        <Button type="link" size="small" onClick={()=>downloadText("旅行确认草稿.txt",preview)}>下载确认草稿</Button>
      </details>}
      <div className="decision-inline-composer">
        <div>
          <Button type="link" size="small" disabled={loading || !hasDraft || saved === draft}
            onClick={storeAnswers}>{saved === draft ? "已暂存" : "暂存回答"}</Button>
          {saved && <Button type="link" size="small" disabled={loading} onClick={() => {
            if (!window.confirm("删除此标签页暂存的全部回答？当前页面的答案会保留。")) return;
            if (clearDraft(storageKey)) {setSaved(null);setDraftError(false);}
            else setDraftError(true);
          }}>删除暂存</Button>}
          {draftError&&<small role="alert">浏览器未能更新暂存</small>}
        </div>
        <Space className="decision-actions">
          {items.length>1&&<Button aria-label="上一题" title="上一题" className="decision-nav-button" icon={<LeftOutlined />} disabled={activeIndex <= 0} onClick={() => move(-1)} />}

          <Button type="primary" title={activeIndex < items.length - 1 ? "下一题 · Enter" : "发送回答 · Enter"} icon={activeIndex===items.length-1?<ArrowUpOutlined/>:undefined} loading={loading} onClick={submitCard}>
            {activeIndex < items.length - 1 ? "下一题" :
              firstUnanswered >= 0 && firstUnanswered < activeIndex ? "返回未答题" : "确认并继续"}
          </Button>
        </Space>
      </div>
      </div>
    </Card>
  );
}

/** 多选保留点击顺序，再按一次只取消当前项。 */
function toggleSelectedOption(current: string[], option: string) {
  return current.includes(option) ? current.filter((value) => value !== option) : [...current, option];
}
