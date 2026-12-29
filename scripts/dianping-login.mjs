// 随应用发布，按服务器工具目录加载固定版 Playwright。stdout 只传状态与临时图片，禁止记录登录地址或 Cookie。
import {createRequire} from "node:module";
const {chromium}=createRequire(process.env.DP_MODULE_ROOT + "/package.json")("playwright-core");
const account="https://account.dianping.com";
const target="https://www.dianping.com/search/keyword/1/0_%E7%81%AB%E9%94%85";

async function verification(page) {
  // 风控必须交给本人处理。页面进入验证中心或明确要求验证时不自动刷新。
  return new URL(page.url()).hostname==="verify.meituan.com" ||
    await page.locator(".qrcode-risk-cover").first().isVisible() ||
    await page.getByText("完成验证",{exact:true}).first().isVisible();
}

async function issue(page) {
  // 以二维码图片解码完成为准。第三方广告和统计资源不应延长等待。
  const response=await page.goto(target,{waitUntil:"commit",timeout:6500});
  if([401,403,429].includes(response?.status()))return "restricted";
  if(await verification(page))return "verification";
  const qr=page.locator("img.qrcode-img");
  await qr.waitFor({state:"visible",timeout:7000});
  if(new URL(page.url()).origin!==account)return "restricted";
  await page.waitForFunction(()=>{
    const img=document.querySelector("img.qrcode-img");
    return img?.complete&&img.naturalWidth>=100&&img.naturalHeight>=100;
  },null,{timeout:4500});
  // 不把占位图、风控遮罩或其他站点的图片交给用户扫码。
  if(await verification(page))return "verification";
  const image=await qr.screenshot({timeout:3500});
  if(new URL(page.url()).origin!==account || await verification(page))return "restricted";
  return image.toString("base64");
}

const browser=await chromium.launchPersistentContext(process.env.DP_PROFILE_DIR,{
  executablePath:process.env.DP_BROWSER_EXECUTABLE_PATH,headless:true,locale:"zh-CN",deviceScaleFactor:2,
});
let connected=false;
try{
  const page=await browser.newPage();
  for(let attempt=0;attempt<2;attempt++){
    let outcome;
    try{outcome=await issue(page);}
    catch(error){
      if(await verification(page))outcome="verification";
      else if(error.name==="TimeoutError"||error.message.includes("net::ERR_")){
        // 只在尚未发码时重试一次。已经显示给用户的码不因后台轮询失效。
        if(!attempt){
          console.log("retrying");
          await new Promise(resolve=>setTimeout(resolve,800));
          continue;
        }
        outcome="timeout";
      } else outcome="failed";
    }
    console.log(outcome);
    if(outcome.length<100)break;
    await page.locator("#shop-all-list li").first().waitFor({state:"visible",timeout:105000});
    connected=new URL(page.url()).origin==="https://www.dianping.com";
    break;
  }
}finally{
  await browser.close();
}
if(connected)console.log("connected");
