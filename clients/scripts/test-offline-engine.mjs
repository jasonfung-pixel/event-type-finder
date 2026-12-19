import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const clientsDir = path.resolve(__dirname, "..");
const repoRoot = path.resolve(clientsDir, "..");

const engine = require(path.join(repoRoot, "static", "offline-engine.js"));
const catalog = JSON.parse(fs.readFileSync(path.join(repoRoot, "data", "catalog.json"), "utf-8"));

assert.equal(catalog.items.length, 414);
assert.equal(catalog.l1_categories.length, 30);

const salaryHits = engine.searchItems(catalog, "老板拖欠工人薪资", { limit: 10 });
assert.ok(salaryHits.length > 0);
assert.equal(salaryHits[0].l3, "欠薪纠纷");
assert.ok(salaryHits[0].match_score >= 86);

const ebikeHits = engine.searchItems(catalog, "电瓶车楼道飞线充电", { limit: 10 });
assert.ok(ebikeHits.some((x) => x.l3.includes("电动车") || x.l2.includes("电动车")));

const codeHits = engine.searchItems(catalog, "09", { limit: 5 });
assert.ok(codeHits.some((x) => x.l1_code === "09"));

const clsRes = await engine.classifyOffline(catalog, { query: "井盖破损" });
assert.equal(clsRes.mode, "local");
assert.equal(clsRes.top_choices.length, 3);
assert.ok(clsRes.top_choices[0].match_score >= clsRes.top_choices[1].match_score);
assert.ok(clsRes.top_choices[1].match_score >= clsRes.top_choices[2].match_score);
assert.ok(clsRes.optimized_description.includes("【请补充具体点位/楼栋】"));

const streetlightHits = engine.searchItems(catalog, "路灯不亮", { limit: 5 });
assert.ok(streetlightHits.some((x) => x.l2.includes("路灯") || x.l3.includes("路灯")));

const optLocal = await engine.optimizeOffline(catalog, {
  query: "江北某小区路灯坏了",
  current_text: "原始描述",
  instruction: "突出安全隐患",
  use_llm: false,
});
assert.equal(optLocal.mode, "local");
assert.ok(optLocal.optimized_description.includes("突出安全隐患"));

const optLlm = await engine.optimizeOffline(
  catalog,
  {
    query: "某小区门口井盖破损",
    llm_config: { api_key: "sk-test", base_url: "https://mock.local/v1", model: "deepseek-flash" },
    use_llm: true,
  },
  async () => ({
    choices: [
      {
        message: {
          content: JSON.stringify({
            summary: "离线直连模型优化完成",
            optimized_description: "网格巡查发现某小区门口市政井盖破损存在安全隐患，已设立警示标识并上报处置。",
          }),
        },
      },
    ],
  })
);
assert.equal(optLlm.mode, "llm");
assert.ok(optLlm.optimized_description.includes("井盖破损"));

const distWebHtml = fs.readFileSync(path.join(clientsDir, "dist-web", "index.html"), "utf-8");
assert.ok(!distWebHtml.includes("/static/"), "Packaged index.html must use relative ./ paths");
assert.ok(distWebHtml.includes("./catalog-bundle.js"), "Packaged index.html must load catalog-bundle.js");
assert.ok(fs.existsSync(path.join(clientsDir, "dist-web", "catalog-bundle.js")));

console.log("OFFLINE_ENGINE_AND_BUNDLE_TESTS_OK");
