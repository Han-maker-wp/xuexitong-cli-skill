// 答案源查询(用户自备,默认关闭)——题面清洗 → 本地缓存 → 用户答案文件 → HTTP 接口 → 一致性校验
// 用法(Node 18+ 侧执行,不是页面上下文):
//   node answer_source.js --questions questions.json [--config answer-source.json]
// questions.json 为 extract_questions.js 的输出({"questions":[...]})或裸数组。
// 配置见 references/answer-sources.md;不配置 config/接口时只用用户答案文件+缓存。
// 输出: answer-source-result.json = {results:[{index, source, answer, note}], coverage:"N/M"}
// 红线:本脚本不内置任何题库地址;只请求用户配置的 endpoint;结果仅供人工审核,不自动提交。

const fs = require("fs");
const path = require("path");

// ---------- 参数 ----------
function parseArgs(argv) {
  const args = { config: "answer-source.json" };
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === "--questions") args.questions = argv[++i];
    else if (argv[i] === "--config") args.config = argv[++i];
  }
  if (!args.questions) {
    console.error("用法: node answer_source.js --questions questions.json [--config answer-source.json]");
    process.exit(1);
  }
  return args;
}

// ---------- 题面清洗 ----------
function cleanStem(s) {
  return String(s || "")
    .replace(/^\s*\d{1,3}(?:\.(?!\d)\s*|[、．]\s*)/, "") // 题号("1. "/"12、"/"12、 1.5...")不误伤"1.5"或"20 世纪"
    .replace(/[（(]\d+(\.\d+)?\s*分[)）]\s*$/, "")      // (2.5分) 分值后缀
    .replace(/\s+/g, " ")
    .trim();
}

const TYPE_CODE = { 单选题: 0, 多选题: 1, 填空题: 2, 判断题: 3 };

// ---------- 判断题同义词归一(社区实测集) ----------
const TRUE_WORDS = ["对", "正确", "√", "是", "true", "t", "1", "yes", "y"];
const FALSE_WORDS = ["错", "错误", "×", "x", "否", "不正确", "不对", "false", "f", "0", "no", "n"];
const JUDGE_LITERALS = ["对", "错", "正确", "错误", "√", "×", "不正确", "不对", "true", "false"];
function isPlainObject(v) {
  return Boolean(v) && typeof v === "object" && !Array.isArray(v);
}
function normJudgement(text) {
  const v = String(text || "").trim().toLowerCase();
  if (TRUE_WORDS.includes(v)) return "对";
  if (FALSE_WORDS.includes(v)) return "错";
  return null;
}

// ---------- 题型-答案一致性校验 ----------
function validateAnswer(raw, typeName) {
  const t = typeName || "";
  if (Array.isArray(raw)) {
    const parts = raw.map((x) => String(x == null ? "" : x).trim()).filter(Boolean);
    if (!parts.length) return { ok: false, answer: "" };
    if (t === "多选题") {
      if (parts.every((p) => /^[A-Ja-j]$/.test(p))) {
        const uniq = [...new Set(parts.map((p) => p.toUpperCase()))].sort();
        return uniq.length >= 2 ? { ok: true, answer: uniq.join("") } : { ok: false, answer: uniq.join("") };
      }
      return parts.length >= 2 ? { ok: true, answer: parts } : { ok: false, answer: parts.join("、") };
    }
    const uniq = [...new Set(parts)];
    if (t === "单选题") {
      return uniq.length === 1 ? validateAnswer(uniq[0], t) : { ok: false, answer: parts.join("、") };
    }
    return validateAnswer(parts.join("\n"), t);
  }

  let answer = String(raw == null ? "" : raw).trim();
  if (!answer) return { ok: false, answer: "" };
  if (t === "判断题") {
    const j = normJudgement(answer);
    return j ? { ok: true, answer: j } : { ok: false, answer };
  }
  if (t === "单选题") {
    // 强分隔符(多段答案)或判断题字面 → 多半是错源,弃用(除非各段去重后完全一致)
    const parts = [...new Set(answer.split(/[\n|#\t、]+/).map((x) => x.trim()).filter(Boolean))];
    if (parts.length > 1) {
      return { ok: false, answer };
    }
    answer = parts[0] || answer;
    // 带分隔符的多选项字母(如 "A,B" / "A B" / "A;C") → 拒绝
    if (/^[A-Ja-j](?:[\s,，、;|#]+[A-Ja-j])+$/.test(answer)) {
      const letters = [...new Set(answer.toUpperCase().match(/[A-J]/g) || [])];
      if (letters.length > 1) return { ok: false, answer };
      answer = letters[0];
    } else if (/^[A-G]{2,}$/.test(answer) && [...answer].every((c, idx, arr) => idx === 0 || arr[idx - 1] < c)) {
      // 无分隔符且严格递增的大写选项串(如 "AB" / "ACD") → 多选题错源,不误伤 "Ada"/"DBA"/"ADD"/"ECC"
      return { ok: false, answer };
    } else if (/^[A-Ja-j][.、．]?$/.test(answer)) {
      answer = answer[0].toUpperCase();
    }
    if (JUDGE_LITERALS.includes(answer.toLowerCase())) return { ok: false, answer };
    return { ok: true, answer };
  }
  if (t === "多选题") {
    if (/^[\sA-Ja-j,，、;|#.\n]+$/.test(answer)) {
      const letters = [...new Set(answer.toUpperCase().match(/[A-J]/g) || [])].sort();
      return letters.length >= 2 ? { ok: true, answer: letters.join("") } : { ok: false, answer };
    }
    const parts = [...new Set(answer.split(/[\n|#\t、]+/).map((x) => x.trim()).filter(Boolean))];
    return parts.length >= 2 ? { ok: true, answer: parts } : { ok: false, answer };
  }
  // 填空/简答/其它:非空即可,质量靠人工审核
  return { ok: true, answer };
}

// ---------- 缓存 ----------
function loadJson(file, fallback) {
  try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch (e) { return fallback; }
}
function saveJson(file, data) {
  fs.writeFileSync(file, JSON.stringify(data, null, 2), "utf8");
}

// ---------- 用户答案文件(题干子串 → 答案,优先最长关键词) ----------
function lookupUserFile(answers, stem) {
  if (!isPlainObject(answers)) return null;
  let best = null;
  for (const [key, val] of Object.entries(answers)) {
    const k = String(key || "").trim();
    if (k && stem.includes(k)) {
      if (!best || k.length > best.key.trim().length) {
        best = { key, val };
      }
    }
  }
  return best;
}

function parseEndpointPayload(text) {
  const trimmed = String(text || "").trim();
  if (!trimmed) return null;
  try {
    const j = JSON.parse(trimmed);
    if (j == null || typeof j !== "object") return null;
    if (j.answer && typeof j.answer === "object") {
      if (Array.isArray(j.answer.bestAnswer)) {
        const items = j.answer.bestAnswer.map((x) => String(x == null ? "" : x).trim()).filter(Boolean);
        return items.length ? items.join("\n") : null;
      }
      if (Array.isArray(j.answer)) {
        const items = j.answer.map((x) => String(x == null ? "" : x).trim()).filter(Boolean);
        return items.length ? items.join("\n") : null;
      }
      return null;
    }
    if (typeof j.answer === "string") return j.answer.trim() || null;
    if (typeof j.answer === "number" || typeof j.answer === "boolean") return String(j.answer);
    if (Array.isArray(j.bestAnswer)) {
      const items = j.bestAnswer.map((x) => String(x == null ? "" : x).trim()).filter(Boolean);
      return items.length ? items.join("\n") : null;
    }
    return null;
  } catch (e) {
    /* 纯文本响应 */
    return trimmed;
  }
}

// ---------- HTTP 接口 ----------
async function askEndpoint(endpoint, token, timeoutMs, q) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs || 8000);
  try {
    const headers = { "Content-Type": "application/json" };
    if (token) headers.Authorization = "Bearer " + token;
    const res = await fetch(endpoint, {
      method: "POST",
      headers,
      signal: ctrl.signal,
      body: JSON.stringify({
        question: q.stem,
        options: (q.options || []).map((o) => String((o && o.text) || "").replace(/^[A-Ja-j][.、．]\s*/, "")),
        type: TYPE_CODE[q.typeName] != null ? TYPE_CODE[q.typeName] : 4,
      }),
    });
    if (!res.ok) return null;
    return parseEndpointPayload(await res.text());
  } catch (e) {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

// ---------- 主流程 ----------
async function main(argv) {
  const args = parseArgs(argv || process.argv);
  const cwd = process.cwd();
  const cfgPath = path.resolve(cwd, args.config);
  const rawCfg = fs.existsSync(cfgPath) ? loadJson(cfgPath, {}) : {};
  const cfg = isPlainObject(rawCfg) ? rawCfg : {};
  const cacheFile = cfg.cacheFile ? path.resolve(cwd, cfg.cacheFile) : path.join(cwd, "answer-cache.json");

  const qraw = loadJson(path.resolve(cwd, args.questions), null);
  if (!qraw) { console.error("读取 questions 文件失败"); process.exit(1); }
  const questions = Array.isArray(qraw) ? qraw : qraw.questions || [];
  // 用户答案文件默认找 my-answers.json(存在即用,无需配置)
  const defaultAnswers = path.join(cwd, "my-answers.json");
  const answersFile = cfg.answersFile ? path.resolve(cwd, cfg.answersFile)
    : (fs.existsSync(defaultAnswers) ? defaultAnswers : null);
  const rawUserAnswers = answersFile ? loadJson(answersFile, null) : null;
  const userAnswers = isPlainObject(rawUserAnswers) ? rawUserAnswers : null;
  const rawCache = loadJson(cacheFile, {});
  const cache = isPlainObject(rawCache) ? rawCache : {};

  const results = [];
  let hits = 0;
  for (let idx = 0; idx < questions.length; idx++) {
    const q = questions[idx];
    const stem = cleanStem(q.stem);
    let out = { index: q.index, source: "none", answer: "", note: "" };
    let queriedEndpoint = false;

    // 1) 缓存
    if (Object.prototype.hasOwnProperty.call(cache, stem) && cache[stem] != null) {
      const v = validateAnswer(cache[stem], q.typeName);
      if (v.ok) { out = { index: q.index, source: "缓存", answer: v.answer, note: "本地缓存命中" }; }
    }
    // 2) 用户答案文件
    if (out.source === "none" && userAnswers) {
      const hit = lookupUserFile(userAnswers, stem);
      if (hit) {
        const v = validateAnswer(hit.val, q.typeName);
        if (v.ok) out = { index: q.index, source: "用户答案", answer: v.answer, note: `匹配自用户文件关键词"${hit.key}"` };
        else out.note = `用户文件命中"${hit.key}"但答案与题型不符,已弃用`;
      }
    }
    // 3) HTTP 接口
    if (out.source === "none" && cfg.endpoint) {
      queriedEndpoint = true;
      const raw = await askEndpoint(cfg.endpoint, cfg.token, cfg.timeoutMs, { stem, options: q.options, typeName: q.typeName });
      if (raw) {
        const v = validateAnswer(raw, q.typeName);
        if (v.ok) out = { index: q.index, source: "接口命中", answer: v.answer, note: "来自用户配置接口" };
        else out.note = "接口返回与题型不符,已弃用";
      } else {
        out.note = "接口未命中或请求失败";
      }
    }
    if (out.source !== "none") {
      hits++;
      cache[stem] = out.answer; // 命中结果进缓存
    }
    results.push(out);
    if (queriedEndpoint && idx + 1 < questions.length) {
      await new Promise((r) => setTimeout(r, 1000)); // 仅实际请求接口且非最后一题时限速 ≥1s
    }
  }

  saveJson(cacheFile, cache);
  const result = { coverage: `${hits}/${questions.length}`, results };
  const outFile = path.join(cwd, "answer-source-result.json");
  saveJson(outFile, result);
  console.log(`答案源命中 ${result.coverage},已写入 ${outFile}`);
  for (const r of results) {
    console.log(`  #${r.index} [${r.source}] ${String(r.answer).slice(0, 40)}${r.note ? "  // " + r.note : ""}`);
  }
}

module.exports = { cleanStem, normJudgement, validateAnswer, lookupUserFile, parseEndpointPayload, parseArgs, main };

if (require.main === module) {
  main();
}
