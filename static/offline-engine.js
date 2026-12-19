/**
 * Offline & hybrid local search, scoring, report optimization, and optional direct LLM client
 * mirroring app/search.py and app/llm.py for packaged Desktop & Android builds.
 */
(function initOfflineEngine(rootFactory) {
  const engine = rootFactory();
  if (typeof module === "object" && module && module.exports) {
    module.exports = engine;
  }
  if (typeof globalThis !== "undefined") {
    globalThis.ETFOfflineEngine = engine;
  }
})(function createOfflineEngine() {
  const SPLIT_RE = /[\s,，。；;、/\\|()（）【】\[\]"'“”‘’!！?？:：]+/g;
  const CJK_RUN_RE = /[\u4e00-\u9fff]+/g;
  const ALNUM_RE = /[a-zA-Z0-9]+/g;
  const LOCATION_HINT_RE = /(小区|社区|村|路|街|巷|号|栋|幢|单元|室|广场|公园|门口|楼下|桥|河)/;

  const QUERY_SYNONYMS = {
    "电瓶车": ["电动车", "电瓶车", "非机动车"],
    "电动车": ["电动车", "电瓶车", "非机动车"],
    "飞线": ["电动车违规充电", "电气线路", "私拉乱接"],
    "充电": ["电动车违规充电", "充电桩"],
    "楼道": ["电瓶车楼道内违规停放", "乱堆物堆料"],
    "牛皮癣": ["非法涂写张贴小广告", "小广告"],
    "小广告": ["非法涂写张贴小广告", "街头擅自散发小广告", "金融小广告"],
    "摆摊": ["店外(占道)经营", "街面无照经营游商"],
    "游商": ["街面无照经营游商", "店外(占道)经营"],
    "占道": ["店外(占道)经营", "施工占道", "占道废品收购", "消防通道", "乱停放"],
    "噪音": ["噪声污染", "商业噪音", "施工噪声", "生活噪声", "装修噪声", "娱乐噪声"],
    "噪声": ["噪声污染", "商业噪音", "施工噪声", "生活噪声", "装修噪声", "娱乐噪声"],
    "吵": ["噪声", "商业噪音", "生活噪声", "娱乐噪声", "装修噪声"],
    "扰民": ["噪声", "油烟", "犬只"],
    "广场舞": ["娱乐噪声", "噪声污染"],
    "烧烤": ["餐饮油烟污染", "油烟污染", "店外(占道)经营"],
    "餐馆": ["餐饮油烟污染", "油烟污染", "餐厨垃圾", "食品卫生"],
    "饭店": ["餐饮油烟污染", "油烟污染", "餐厨垃圾", "食品卫生"],
    "油烟": ["餐饮油烟污染", "油烟污染"],
    "漏水": ["自来水管破裂", "污水横流", "空调外机低挂", "下水道堵塞或损坏"],
    "爆管": ["自来水管破裂", "燃气管道破裂", "热力管道破裂"],
    "水管": ["自来水管破裂", "上水井盖"],
    "停水": ["自来水管破裂", "次生问题", "公厕养护管理"],
    "停电": ["电力设施", "次生问题"],
    "下水道": ["下水道堵塞或损坏", "雨水设施堵塞", "化粪池满溢"],
    "堵塞": ["下水道堵塞或损坏", "雨水设施堵塞", "消防通道"],
    "化粪池": ["化粪池", "化粪池满溢"],
    "违停": ["机动车路面违停", "非机动车乱停放"],
    "乱停": ["机动车路面违停", "非机动车乱停放", "电瓶车楼道内违规停放"],
    "僵尸车": ["废弃车辆(僵尸车)", "废弃非机动车辆"],
    "违建": ["违法搭建", "违规改变房屋结构"],
    "搭棚": ["违法搭建"],
    "讨薪": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "拖欠工资": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "拖欠": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "薪资": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "工钱": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "农民工": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "工资": ["欠薪纠纷", "劳动人事(就业)纠纷"],
    "欠薪": ["欠薪纠纷"],
    "工伤": ["工伤纠纷"],
    "物业": ["物业管理纠纷", "擅自改建、占用物业共用部位", "岗亭"],
    "电梯": ["物业管理纠纷", "特种设备隐患"],
    "遛狗": ["犬只管理不规范"],
    "狗": ["犬只管理不规范"],
    "犬": ["犬只管理不规范"],
    "垃圾": ["暴露垃圾", "垃圾箱", "垃圾未分类", "积存垃圾渣土", "违法焚烧垃圾"],
    "臭": ["化粪池满溢", "污水横流", "暴露垃圾", "河湖水质异常、水体黑臭"],
    "异味": ["油烟污染", "化粪池满溢", "污水横流", "工业废气污染"],
    "传单": ["街头擅自散发小广告", "非法涂写张贴小广告"],
    "私搭乱建": ["违法搭建", "违规改变房屋结构"],
    "不亮": ["路灯(灯杆)", "景观灯", "安全出口指示灯破损、脱落、缺失"],
    "独居老人": ["家庭异动求助类", "高龄空巢老人", "居家养老"],
    "空巢老人": ["家庭异动求助类", "高龄空巢老人"],
    "老人": ["家庭异动求助类", "老龄殡葬"],
    "残疾": ["家庭异动求助类", "残疾人家庭"],
    "低保": ["家庭异动求助类", "生活困难救助类"],
    "家暴": ["家暴救助", "家庭婚姻纠纷"],
    "诈骗": ["诈骗类", "非法集资"],
    "煤气": ["燃气", "液化石油气", "燃气管道破裂"],
    "燃气": ["燃气", "燃气管道破裂", "燃气井盖", "燃气调压站"],
    "液化气": ["液化石油气", "重大危险源"],
    "消防": ["消防安全", "消防通道", "消火栓", "灭火器", "消防应急"],
    "火灾": ["山林火灾隐患", "电力设施着火", "消防应急", "消防安全"],
    "门头": ["招牌标识", "户外招牌设置不规范"],
    "招牌": ["招牌标识", "户外招牌设置不规范"],
    "店招": ["招牌标识", "户外招牌设置不规范"],
    "亮化": ["景观灯", "景观照明"],
    "路灯": ["路灯(灯杆)", "路灯井盖"],
    "景观灯": ["景观灯", "地灯"],
    "砍树": ["乱砍乱伐偷伐林木", "毁绿占绿"],
    "绿化": ["毁绿占绿", "行道树、绿地树木", "绿地脏乱", "绿化弃料"],
    "采沙": ["水域秩序", "非法采矿/采沙"],
    "河道": ["河道标志", "擅自填堵河道", "水域秩序", "水体污染"],
    "黑臭": ["河湖水质异常、水体黑臭"],
    "溺水": ["防溺水"],
    "积水": ["道路(桥涵)积水", "社区(村落)内涝"],
    "内涝": ["社区(村落)内涝", "道路(桥涵)积水"],
    "渣土": ["违章运输渣土", "无证消纳、乱倒渣土", "积存垃圾渣土"],
    "电信": ["通讯(网络)井盖", "通讯交接箱"],
    "移动": ["通讯(网络)井盖"],
    "联通": ["通讯(网络)井盖"],
    "网通": ["通讯(网络)井盖"],
    "自来水": ["上水井盖", "自来水管破裂"],
    "偷盗": ["违法犯罪线索"],
    "打架": ["违法犯罪线索", "邻里纠纷"],
    "邻里": ["邻里纠纷"],
    "装修": ["装修噪声", "住宅违法装修"],
    "空调": ["空调外机低挂(脏乱、滴水)"],
    "假冒": ["假冒伪劣", "生产、销售假药、劣药", "商标侵权"],
    "过期食品": ["食品卫生问题", "消费问题"],
    "代办": ["手续代办", "政务代办"],
    "企业": ["企业服务", "企业安全生产资质不全"],
  };

  function uniq(arr) {
    return Array.from(new Set(arr));
  }

  function extractTokens(query) {
    const q = String(query || "").trim();
    const rawParts = q.split(SPLIT_RE).filter(Boolean);
    const directTerms = [];
    for (const part of rawParts) {
      directTerms.push(part);
      const alnumMatches = part.match(ALNUM_RE) || [];
      for (const m of alnumMatches) {
        if (!directTerms.includes(m)) directTerms.push(m);
      }
    }

    const bigrams = [];
    const cjkRuns = q.match(CJK_RUN_RE) || [];
    for (const run of cjkRuns) {
      if (run.length <= 6 && !directTerms.includes(run)) {
        directTerms.push(run);
      }
      for (const size of [3, 2]) {
        for (let idx = 0; idx <= Math.max(0, run.length - size); idx += 1) {
          const gram = run.slice(idx, idx + size);
          if (!bigrams.includes(gram) && !directTerms.includes(gram)) {
            bigrams.push(gram);
          }
        }
      }
    }

    const expanded = [];
    for (const [key, targets] of Object.entries(QUERY_SYNONYMS)) {
      if (q.includes(key)) {
        for (const t of targets) {
          if (!directTerms.includes(t) && !expanded.includes(t)) {
            expanded.push(t);
          }
        }
      }
    }

    return [uniq(directTerms), uniq(expanded), bigrams];
  }

  function scoreTermFields(item, term, weightScale) {
    const t = term.toLowerCase();
    let score = 0;
    const l3 = String(item.l3 || "").toLowerCase();
    const l2 = String(item.l2 || "").toLowerCase();
    if (t === l3 || t === l2) {
      score += 14.0;
    } else if (l3.includes(t)) {
      score += 7.0;
    }
    if (l2.includes(t)) score += 6.0;
    if (Array.isArray(item.keywords) && item.keywords.some((kw) => String(kw).toLowerCase().includes(t))) {
      score += 5.0;
    }
    if (String(item.note || "").toLowerCase().includes(t)) score += 4.5;
    if (String(item.subcat || "").toLowerCase().includes(t)) score += 3.5;
    if (String(item.l1_name || "").toLowerCase().includes(t)) score += 2.5;
    if (String(item.sector || "").toLowerCase().includes(t)) score += 1.5;
    return score * weightScale;
  }

  function assignMatchScores(results, hasQuery = true) {
    if (!results.length) return results;
    if (!hasQuery) return results.map((item) => ({ ...item, match_score: 100 }));

    const topRaw = Math.max(...results.map((item) => Number(item.score || 0)));
    if (topRaw <= 0) return results.map((item) => ({ ...item, match_score: 0 }));

    let topPct;
    if (topRaw >= 150) {
      topPct = 99;
    } else if (topRaw >= 25) {
      topPct = Math.min(96, 86 + Math.floor((topRaw - 25) / 6));
    } else if (topRaw >= 12) {
      topPct = 78 + Math.floor(((topRaw - 12) * 8) / 13);
    } else {
      topPct = Math.max(55, 55 + Math.floor(topRaw * 2));
    }

    let prevPct = 100;
    return results.map((item, idx) => {
      const raw = Number(item.score || 0);
      let pct;
      if (idx === 0) {
        pct = topPct;
      } else {
        const ratio = Math.max(0.0, Math.min(1.0, raw / topRaw));
        const ceiling = prevPct > 26 ? prevPct - 1 : 25;
        pct = Math.max(25, Math.min(ceiling, Math.round(topPct * (0.45 + 0.55 * ratio))));
      }
      prevPct = pct;
      return { ...item, match_score: pct };
    });
  }

  function searchItems(catalog, query, { sector = "", l1 = "", limit = 20 } = {}) {
    const q = String(query || "").trim();
    const allItems = Array.isArray(catalog?.items) ? catalog.items : [];
    const candidates = allItems.filter(
      (item) => (!sector || item.sector === sector) && (!l1 || item.l1_code === l1)
    );

    if (!q) {
      return assignMatchScores(
        candidates.slice(0, limit).map((item) => ({ ...item, score: 1.0, matched_terms: [] })),
        false
      );
    }

    const [directTerms, expanded, bigrams] = extractTokens(q);
    const scored = [];
    const qLower = q.toLowerCase();

    for (const item of candidates) {
      let score = 0;
      const matched = [];

      if (q === item.seq || q === item.l1_code || q === item.id) {
        score += 200.0;
        matched.push(q);
      }

      const fullHaystack = [
        item.l1_name,
        item.subcat,
        item.l2,
        item.l3,
        item.note,
        ...(item.keywords || []),
      ]
        .join(" ")
        .toLowerCase();
      if (q.length >= 2 && fullHaystack.includes(qLower)) {
        score += 22.0;
        matched.push(q);
      }

      for (const term of directTerms) {
        if (term.length < 2 && !/^\d+$/.test(term)) continue;
        const pts = scoreTermFields(item, term, 1.0);
        if (pts > 0) {
          score += pts;
          if (!matched.includes(term)) matched.push(term);
        }
      }

      for (const syn of expanded) {
        const pts = scoreTermFields(item, syn, 0.85);
        if (pts > 0) {
          score += pts;
          const label = `近义:${syn}`;
          if (!matched.includes(label)) matched.push(label);
        }
      }

      let gramHits = 0;
      for (const gram of bigrams) {
        const pts = scoreTermFields(item, gram, 0.45);
        if (pts > 0) {
          score += pts;
          gramHits += 1;
          if (!matched.includes(gram) && matched.length < 6) matched.push(gram);
        }
      }

      if (score > 0) {
        score += Math.min(gramHits, 4) * 0.5;
        scored.push({
          score: Math.round(score * 100) / 100,
          item,
          matched: matched.slice(0, 6),
        });
      }
    }

    scored.sort((a, b) => {
      if (b.score !== a.score) return b.score - a.score;
      const seqA = parseInt(a.item.seq || "9999", 10) || 9999;
      const seqB = parseInt(b.item.seq || "9999", 10) || 9999;
      if (seqA !== seqB) return seqA - seqB;
      return String(a.item.id).localeCompare(String(b.item.id));
    });

    const rawResults = scored.slice(0, limit).map(({ score, item, matched }) => ({
      ...item,
      score,
      matched_terms: matched,
    }));
    return assignMatchScores(rawResults, true);
  }

  function buildLocalReportText(query, topItem, sceneDesc = "") {
    const facts = [String(query || "").trim(), String(sceneDesc || "").trim()]
      .filter(Boolean)
      .join("，");
    if (!facts) return "";
    const locPrefix = LOCATION_HINT_RE.test(facts) ? "" : "【请补充具体点位/楼栋】";
    let tagHint = "";
    if (topItem) {
      const leaf = topItem.l3 || topItem.l2 || topItem.l1_name;
      tagHint = `初步对照「${topItem.l1_name}-${leaf}」类别，`;
    }
    return (
      `网格巡查发现：${locPrefix}${facts}。${tagHint}` +
      "现场存在相关管理或安全隐患，网格员已现场核查并拍照留痕，" +
      "现上报平台流转，请相关职能部门（或物业）协同核实处置。"
    );
  }

  function buildTopChoices(items, limit = 3) {
    let prevScore = 100;
    return items.slice(0, limit).map((item, idx) => {
      let score = Number(item.match_score || 60);
      if (idx > 0 && score > prevScore) {
        score = Math.max(10, prevScore - 1);
      }
      prevScore = score;
      return { ...item, rank: idx + 1, match_score: score };
    });
  }

  function parseLlmJson(rawContent) {
    let text = String(rawContent || "").trim();
    if (text.startsWith("```")) {
      const lines = text.splitlines ? text.splitlines() : text.split(/\r?\n/);
      if (lines.length >= 3) {
        text = lines.slice(1, -1).join("\n").trim();
      }
    }
    return JSON.parse(text);
  }

  async function defaultPostJson(url, payload, apiKey) {
    const headers = { "Content-Type": "application/json" };
    if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
    if (typeof globalThis.ETF_NATIVE?.httpRequest === "function") {
      const res = await globalThis.ETF_NATIVE.httpRequest({
        url,
        method: "POST",
        headers,
        body: JSON.stringify(payload),
        timeoutMs: 45000,
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}: ${String(res.text || "").slice(0, 200)}`);
      }
      return JSON.parse(res.text);
    }
    const resp = await fetch(url, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
    const text = await resp.text();
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}: ${text.slice(0, 200)}`);
    }
    return JSON.parse(text);
  }

  function resolveModelConfig(override) {
    if (!override || !override.api_key) return null;
    const baseUrl = String(override.base_url || "https://api.deepseek.com/v1")
      .trim()
      .replace(/\/+$/, "");
    const model = String(override.model || "deepseek-flash").trim();
    return { apiKey: String(override.api_key).trim(), baseUrl, model };
  }

  async function testModelConnection(role, cfgOverride, postJson = defaultPostJson) {
    const cfg = resolveModelConfig(cfgOverride);
    if (!cfg) {
      return { ok: false, role, model: "", error: "离线模式下请填写个人 API Key 后测试。" };
    }
    try {
      await postJson(
        `${cfg.baseUrl}/chat/completions`,
        {
          model: cfg.model,
          messages: [
            { role: "system", content: '请返回严格 JSON：{"ok": true}' },
            { role: "user", content: "连通性检测" },
          ],
          temperature: 0.1,
          response_format: { type: "json_object" },
        },
        cfg.apiKey
      );
      return { ok: true, role, model: cfg.model, message: `连通正常（模型：${cfg.model}）` };
    } catch (err) {
      return { ok: false, role, model: cfg.model, error: `连接失败：${err.message || err}` };
    }
  }

  async function optimizeOffline(catalog, body, postJson = defaultPostJson) {
    const query = String(body.query || "").trim();
    const currentText = String(body.current_text || "").trim();
    const instruction = String(body.instruction || "").trim();
    const selectedId = String(body.selected_id || "").trim();
    const useLlm = Boolean(body.use_llm ?? true);
    const allItems = Array.isArray(catalog?.items) ? catalog.items : [];
    const selectedItem = selectedId ? allItems.find((x) => x.id === selectedId) || null : null;
    const baseFact = query || currentText;

    if (!baseFact) {
      return {
        mode: "local",
        model: "",
        summary: "请先输入事件描述或待优化文本。",
        optimized_description: "",
        llm_enabled: false,
      };
    }

    const cfg = useLlm ? resolveModelConfig(body.llm_config) : null;
    if (!cfg) {
      let fallbackText = currentText || buildLocalReportText(baseFact, selectedItem);
      if (instruction && fallbackText) {
        fallbackText = `${fallbackText}（已附优化要求：${instruction}）`;
      }
      return {
        mode: "local",
        model: "",
        summary: "当前处于离线模式，已按标准上报模板完成本地整理。",
        optimized_description: fallbackText,
        llm_enabled: false,
      };
    }

    const typeHint = selectedItem
      ? `\n当前选定事件类型参考：${selectedItem.path}${selectedItem.note ? `（备注：${selectedItem.note}）` : ""}。请让上报描述贴合该分类。`
      : "";
    const systemPrompt =
      "你是基层智治（社会治理数字化）平台的资深事件上报润色助手。\n" +
      "请将用户输入润色优化为适合平台「事件描述」栏提交的标准文本（70~150字，严禁编造输入中不存在的时间、门牌号、当事人姓名或检测数值；缺少点位则在开头标注「【请补充具体小区/楼栋点位】」）。" +
      typeHint +
      '\n请返回严格 JSON：{"summary": "一句话优化说明", "optimized_description": "完整描述"}';
    const userParts = [];
    if (query) userParts.push(`原始事件信息：${query}`);
    if (currentText) userParts.push(`当前待优化文本：${currentText}`);
    if (instruction) userParts.push(`附加优化要求：${instruction}`);

    try {
      const res = await postJson(
        `${cfg.baseUrl}/chat/completions`,
        {
          model: cfg.model,
          messages: [
            { role: "system", content: systemPrompt },
            { role: "user", content: userParts.join("\n") },
          ],
          temperature: 0.1,
          response_format: { type: "json_object" },
        },
        cfg.apiKey
      );
      const parsed = parseLlmJson(res?.choices?.[0]?.message?.content || "{}");
      const optimizedDesc = String(parsed.optimized_description || "").trim() || currentText || buildLocalReportText(baseFact, selectedItem);
      return {
        mode: "llm",
        model: cfg.model,
        summary: String(parsed.summary || "").trim() || `已通过个人模型（${cfg.model}）优化完成。`,
        optimized_description: optimizedDesc,
        llm_enabled: true,
      };
    } catch (err) {
      return {
        mode: "local_fallback",
        model: cfg.model,
        summary: `大模型直连失败（可能无网络），已保留本地模板文本（${err.message || err}）。`,
        optimized_description: currentText || buildLocalReportText(baseFact, selectedItem),
        llm_enabled: true,
      };
    }
  }

  async function classifyOffline(catalog, body, postJson = defaultPostJson) {
    const query = String(body.query || "").trim();
    const sector = String(body.sector || "");
    const l1 = String(body.l1 || "");
    const selectedId = String(body.selected_id || "").trim();
    const limit = Math.max(1, Math.min(50, parseInt(body.limit || "15", 10) || 15));
    const hasImage = Boolean(String(body.image_data_url || "").trim());
    const useLlm = Boolean(body.use_llm ?? true);
    const allItems = Array.isArray(catalog?.items) ? catalog.items : [];
    const byId = new Map(allItems.map((item) => [item.id, item]));
    const selectedItem = selectedId ? byId.get(selectedId) || null : null;

    let effectiveQuery = query;
    let imageAnalysis = null;
    const visionCfg = hasImage && useLlm ? resolveModelConfig(body.vision_config) : null;
    if (hasImage && visionCfg) {
      try {
        const l1Overview = (catalog.l1_categories || []).map((c) => `${c.code}${c.name}`).join("、");
        const vRes = await postJson(
          `${visionCfg.baseUrl}/chat/completions`,
          {
            model: visionCfg.model,
            messages: [
              {
                role: "system",
                content:
                  "你是基层智治网格巡查识图助手。观察图片提取问题线索并返回严格 JSON：" +
                  '{"scene_description": "客观问题描述", "keywords": ["词1"], "l1_codes": ["09"]}\n参考一级分类：' +
                  l1Overview,
              },
              {
                role: "user",
                content: [
                  { type: "text", text: query ? `补充文字说明：${query}` : "请识别图片中的治理事件。" },
                  { type: "image_url", image_url: { url: String(body.image_data_url).trim() } },
                ],
              },
            ],
            temperature: 0.1,
            response_format: { type: "json_object" },
          },
          visionCfg.apiKey
        );
        const vp = parseLlmJson(vRes?.choices?.[0]?.message?.content || "{}");
        imageAnalysis = {
          scene_description: String(vp.scene_description || "").trim(),
          keywords: Array.isArray(vp.keywords) ? vp.keywords.map(String).slice(0, 8) : [],
          l1_codes: Array.isArray(vp.l1_codes) ? vp.l1_codes.map(String).slice(0, 3) : [],
        };
        effectiveQuery = [query, imageAnalysis.scene_description, imageAnalysis.keywords.join(" ")]
          .filter(Boolean)
          .join(" ");
      } catch (err) {
        imageAnalysis = { scene_description: "", keywords: [], l1_codes: [], error: String(err.message || err) };
      }
    }

    const localHits = effectiveQuery ? searchItems(catalog, effectiveQuery, { sector, l1, limit: Math.max(limit, 3) }) : [];
    let orderedHits = [...localHits];
    if (selectedItem) {
      orderedHits = [
        { ...selectedItem, score: 999, match_score: 98, matched_terms: [], ai_reason: "已按你选定的事件类型生成上报描述。" },
        ...localHits.filter((x) => x.id !== selectedItem.id),
      ];
    }

    const llmCfg = useLlm ? resolveModelConfig(body.llm_config) : null;
    if (llmCfg && effectiveQuery) {
      const pool = orderedHits.length ? orderedHits.slice(0, 25) : allItems.slice(0, 25);
      const candLines = pool.map(
        (item) => `- id=${item.id} | 路径=${item.path}${item.note ? ` | 备注=${item.note}` : ""}`
      );
      try {
        const lRes = await postJson(
          `${llmCfg.baseUrl}/chat/completions`,
          {
            model: llmCfg.model,
            messages: [
              {
                role: "system",
                content:
                  "你是基层智治事件分类与上报优化助手。请严格从候选 id 中选出 3 个最匹配类型并润色 70~150 字上报描述（严禁编造时间、地点、姓名等）。" +
                  '返回严格 JSON：{"summary": "一句话分类判断", "optimized_description": "标准描述", "matches": [{"id": "候选id", "score": 95, "confidence": "高|中|低", "reason": "理由"}]}',
              },
              { role: "user", content: `原始事件信息：${effectiveQuery}\n\n候选条目：\n${candLines.join("\n")}` },
            ],
            temperature: 0.1,
            response_format: { type: "json_object" },
          },
          llmCfg.apiKey
        );
        const parsed = parseLlmJson(lRes?.choices?.[0]?.message?.content || "{}");
        const seen = new Set();
        const llmResults = [];
        if (selectedItem) {
          seen.add(selectedItem.id);
          llmResults.push({ ...selectedItem, score: 100, match_score: 98, matched_terms: [], ai_reason: "已按你选定的事件类型生成专属上报描述。", confidence: "高", ai_picked: true });
        }
        for (const m of parsed.matches || []) {
          const item = byId.get(String(m.id || "").trim());
          if (!item || seen.has(item.id)) continue;
          seen.add(item.id);
          const pct = Math.max(0, Math.min(100, Math.round(Number(m.score ?? 85))));
          llmResults.push({
            ...item,
            score: pct,
            match_score: pct,
            matched_terms: [],
            ai_reason: String(m.reason || "").trim(),
            confidence: String(m.confidence || "中").trim(),
            ai_picked: true,
          });
        }
        for (const item of localHits) {
          if (!seen.has(item.id) && llmResults.length < Math.max(limit, 3)) {
            seen.add(item.id);
            llmResults.push(item);
          }
        }
        const topChoices = buildTopChoices(llmResults, 3);
        const optText =
          String(parsed.optimized_description || "").trim() ||
          buildLocalReportText(query, topChoices[0], imageAnalysis?.scene_description || "");
        return {
          mode: imageAnalysis?.scene_description ? "vision_llm" : "llm",
          model: llmCfg.model,
          summary: String(parsed.summary || "").trim() || `已使用个人模型（${llmCfg.model}）完成分类与优化。`,
          optimized_description: optText,
          top_choices: topChoices,
          results: llmResults.slice(0, limit),
          image_analysis: imageAnalysis,
          llm_enabled: true,
        };
      } catch (_err) {
        // Fall back seamlessly to local engine below when truly offline
      }
    }

    const topChoices = buildTopChoices(orderedHits, 3);
    const mode = hasImage && !visionCfg ? "local_no_vision" : "local";
    const summary =
      hasImage && !visionCfg
        ? query
          ? "离线模式下未配置个人视觉模型 Key，已按输入文字完成本地检索打分。"
          : "离线模式下未配置视觉模型 Key，暂无法离线识图，请输入文字关键词检索。"
        : topChoices.length
          ? `离线本地检索命中 ${orderedHits.length} 条，已推荐前 ${topChoices.length} 个最契合事件类型。`
          : "离线未找到匹配分类，可切换下方完整目录浏览。";

    return {
      mode,
      model: "",
      summary,
      optimized_description: buildLocalReportText(
        query,
        selectedItem || topChoices[0] || null,
        imageAnalysis?.scene_description || ""
      ),
      top_choices: topChoices,
      results: orderedHits.slice(0, limit),
      image_analysis: imageAnalysis,
      llm_enabled: false,
    };
  }

  return {
    QUERY_SYNONYMS,
    extractTokens,
    searchItems,
    assignMatchScores,
    buildLocalReportText,
    buildTopChoices,
    classifyOffline,
    optimizeOffline,
    testModelConnection,
  };
});
