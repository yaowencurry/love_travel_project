import { BasisPreview } from "./BasisPreview";
import { DuplicateRequests, RequestPrivacy } from "../components/RequestPrivacy";
import { TripStarters } from "../components/TripStarters";

type Props = {home:boolean; loading:boolean; text:string; change:(value:string)=>void};

/** 按输入框所在阶段选择工具。对话补充不能误写到首页草稿，模型执行中隐藏预览。 */
export function ComposerTools({home, loading, text, change}: Props) {
  return <>
    {!loading && <BasisPreview text={text} change={change}/>}
    {home && <>
      <RequestPrivacy text={text} change={change}/>
      <DuplicateRequests text={text} change={change}/>
      <TripStarters text={text} change={change}/>
    </>}
  </>;
}
