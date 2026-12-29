import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { runInNewContext } from "node:vm";
import { offlineCardStyle, parsePreference, resolveScheme } from "../web/src/theme/appearance.ts";

// UI-T01 覆盖脚本加载前的真实入口。同步启动逻辑必须与 React 运行期一致，
// 否则系统深色但手动白天的用户刷新时会先看到一次错误的底色。
test("首帧与运行期对缺省、手动选择、脏数据和存储异常的处理一致", () => {
  const html = readFileSync(new URL("../web/index.html", import.meta.url), "utf8");
  const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
  const appearanceKey = html.match(/data-appearance-key="([^"]+)"/)[1];
  for (const stored of [null, "system", "light", "dark", "legacy", undefined]) {
    for (const dark of [false, true]) {
      const dataset = { appearanceKey };
      let key;
      runInNewContext(script, {
        document: { documentElement: { dataset } },
        localStorage: { getItem(name) {
          key = name;
          if (stored === undefined) throw new Error("禁止存储");
          return stored;
        } },
        matchMedia: query => ({ matches: query === "(prefers-color-scheme: dark)" && dark })
      });
      assert.equal(key, "travel:appearance:v1");
      const preference = parsePreference(stored);
      assert.equal(dataset.preference, preference);
      assert.equal(dataset.theme, resolveScheme(preference, dark));
      assert.equal(dataset.theme, ["light", "dark"].includes(stored) ? stored : dark ? "dark" : "light");
    }
  }
});

// UI-T02 手动模式保持锁定。恢复系统模式后要立即读到最近一次变化。
test("系统变化只影响跟随系统的页面", () => {
  for (const mode of ["light", "dark"]) {
    assert.equal(resolveScheme(mode, false), mode);
    assert.equal(resolveScheme(mode, true), mode);
  }
  assert.deepEqual([true, false, true].map(dark => resolveScheme("system", dark)), ["dark", "light", "dark"]);
});

// UI-T03 下载后不再依赖应用脚本或 localStorage，暗色只影响屏幕显示。
test("导出的礼物卡和明信片沿用阅读偏好，保留浅色打印", () => {
  assert.equal(offlineCardStyle("light"), "");
  assert.match(offlineCardStyle("dark"), /^@media screen \{/);
  assert.match(offlineCardStyle("system"), /^@media screen and \(prefers-color-scheme: dark\)/);
});

// UI-T04 检查实际由组件引入的样式，避免浮层使用只在主布局内生效的局部变量。
// 打印页面、透明蒙版和照片遮罩可以固定颜色，普通背景和文本必须由主题控制。
test("业务样式使用有定义的主题变量，印刷和照片遮罩除外", () => {
  const base = new URL("../web/src/", import.meta.url);
  const read = path => readFileSync(new URL(path, base), "utf8");
  const palette = read("theme/palette.css") + read("../index.html");
  const names = new Set([...palette.matchAll(/(--[\w-]+)\s*:/g)].map(match => match[1]));
  const sheets = new Set();
  // 通过业务入口的相对依赖定位文件，避免扫描未加载的旧样式和构建目录。
  const visited = new Set();
  function visit(url) {
    if (visited.has(url.href)) return;
    visited.add(url.href);
    const source = readFileSync(url, "utf8");
    for (const [, path] of source.matchAll(/(?:from\s*|import\s*)["'](\.[^"']+)["']/g)) {
      const dep = new URL(path, url);
      if (path.endsWith(".css")) sheets.add(dep.href);
      else if (!path.endsWith(".ts")) {
        const component = new URL(path + ".tsx", url);
        if (existsSync(component)) visit(component);
      }
    }
  }
  visit(new URL("main.tsx", base));
  assert.ok(sheets.has(new URL("components/personalCenter.css", base).href));
  for (const href of sheets) {
    if (href.endsWith("/palette.css")) continue;
    const css = readFileSync(new URL(href), "utf8").replace(/@media print\s*\{[\s\S]*?\n\}/g, "");
    assert.doesNotMatch(css, /(?:^|[;{\s])(?:background(?:-color)?|color):\s*(?:white\b|black\b|#[a-f\d]{3,6}\b|rgb)/im, href);
    for (const [, name] of css.matchAll(/var\((--[\w-]+)/g)) {
      assert.ok(names.has(name) || css.includes(name + ":"), href + " 缺少 " + name);
    }
  }
});
