import {Button,Input,Popover} from "antd";
import {EnvironmentOutlined} from "@ant-design/icons";
import type {useOrigin} from "../hooks/useOrigin";

/** 定位授权由浏览器处理。顶栏提供修改和重试入口，输入区只展示用户的旅行要求。 */
export function OriginCity({origin,disabled}:{origin:ReturnType<typeof useOrigin>;disabled:boolean}){
  const {value,busy,hint,type,locate}=origin;
  const source=value.source==="ip"?"IP 估算":value.source==="profile"?"常用出发地":
    value.source==="browser"?"浏览器定位":value.source==="manual"?"手动填写":"";
  const editor=<div style={{width:"min(248px,75vw)",display:"grid",gap:10}}>
    <label htmlFor="origin-input">本次出发城市</label>
    <Input id="origin-input" aria-label="出发城市" placeholder="填写城市" value={value.city}
      allowClear maxLength={24} disabled={disabled}
      onFocus={event=>{
        // 输入法组字期间也不能让迟到的定位结果覆盖手动输入。
        if(busy)type(event.currentTarget.value);
        if(value.source!=="manual")event.currentTarget.select();
      }} onChange={event=>type(event.target.value)}/>
    <small role="status">{hint||source||"可手动填写城市，或使用浏览器定位。"}</small>
    <Button aria-label="重新定位" loading={busy} disabled={disabled} icon={<EnvironmentOutlined/>} onClick={locate}>重新定位</Button>
  </div>;
  return <div className="origin-menu">
    {/* 顶栏还要容纳外观和个人中心，居中定位允许窄屏弹层沿水平方向自动避让视口边缘。 */}
    <Popover getPopupContainer={node=>node.parentElement!} trigger="click" placement="bottom" content={editor}>
      <Button type="text" aria-label="修改出发城市" icon={<EnvironmentOutlined/>} disabled={disabled}>
        <span>{value.city|| (busy?"定位中":"出发地")}</span>
      </Button>
    </Popover>
    {value.source==="ip"&&<a href="https://db-ip.com/" target="_blank" rel="noreferrer" title="IP 估算，可修改">DB-IP</a>}
  </div>;
}
