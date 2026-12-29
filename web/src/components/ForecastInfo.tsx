import { Popover } from "antd";

/** 署名和加工方式靠近预报，按需查看，不打断正文和逐日安排。 */
export function ForecastInfo() {
  return <Popover trigger="click" content={<div style={{maxWidth:230}}>
    根据 <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a> 逐小时预报按当地时段整理，非实时观测。<br/>
    <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0 许可</a>
  </div>}>
    <button type="button" style={{background:"none",border:0,color:"var(--secondary)",cursor:"pointer",padding:"4px",fontSize:12,textDecoration:"underline"}}>预报说明</button>
  </Popover>;
}
