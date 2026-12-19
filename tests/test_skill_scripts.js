const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SCRIPTS_DIR = path.resolve(__dirname, "..", "skills", "xuexitong", "scripts");
const answerSource = require(path.join(SCRIPTS_DIR, "answer_source.js"));

test("all browser scripts parse cleanly as JavaScript expressions/modules", () => {
  const browserScripts = [
    "list_courses.js",
    "list_works.js",
    "extract_questions.js",
    "fill_answers.js",
  ];
  for (const name of browserScripts) {
    const code = fs.readFileSync(path.join(SCRIPTS_DIR, name), "utf8");
    const fn = vm.runInNewContext(`(${code})`, {});
    assert.equal(typeof fn, "function", `${name} should evaluate to a function`);
  }
});

test("answer_source cleanStem strips question numbers and point suffixes without mangling decimals", () => {
  assert.equal(answerSource.cleanStem("1. 什么是条件概率？(2.5分)"), "什么是条件概率？");
  assert.equal(answerSource.cleanStem("12、 1.5 倍速是否允许（3分）"), "1.5 倍速是否允许");
  assert.equal(answerSource.cleanStem("1.5 是小数"), "1.5 是小数");
});

test("answer_source validateAnswer rejects multi-part single-choice answers (regression for tautology bug)", () => {
  assert.equal(answerSource.validateAnswer("First\nSecond", "单选题").ok, false);
  assert.equal(answerSource.validateAnswer("A、B", "单选题").ok, false);
  assert.equal(answerSource.validateAnswer("A|C", "单选题").ok, false);
  assert.equal(answerSource.validateAnswer("正确", "单选题").ok, false);
  // Deduplicated identical parts are accepted
  assert.deepEqual(answerSource.validateAnswer("B\nB", "单选题"), { ok: true, answer: "B" });
  assert.deepEqual(answerSource.validateAnswer("C", "单选题"), { ok: true, answer: "C" });
});

test("answer_source validateAnswer handles multi-choice arrays and judgement synonyms", () => {
  assert.deepEqual(answerSource.validateAnswer(["A", "c", "A"], "多选题"), {
    ok: true,
    answer: "AC",
  });
  assert.deepEqual(answerSource.validateAnswer("A、B、D", "多选题"), {
    ok: true,
    answer: "ABD",
  });
  assert.equal(answerSource.validateAnswer("A", "多选题").ok, false);
  assert.deepEqual(answerSource.validateAnswer("√", "判断题"), { ok: true, answer: "对" });
  assert.deepEqual(answerSource.validateAnswer("false", "判断题"), { ok: true, answer: "错" });
  assert.equal(answerSource.validateAnswer("maybe", "判断题").ok, false);
});

test("list_works.js normalizes protocol-relative // URLs without doubling host", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "list_works.js"), "utf8");
  const fakeLi = (data, text) => ({
    innerText: text,
    textContent: text,
    getAttribute(attr) {
      return attr === "data" ? data : null;
    },
  });
  const doc = {
    querySelectorAll(sel) {
      if (sel === "li[data]") {
        return [
          fakeLi("//mooc1.chaoxing.com/mooc-ans/mooc2/work/task?workId=1", "作业一 未交"),
          fakeLi("/mooc-ans/mooc2/work/task?workId=2", "作业二 已交"),
        ];
      }
      return [];
    },
  };
  const fn = vm.runInNewContext(`(${code})`, { document: doc });
  const out = fn();
  assert.equal(out.count, 2);
  assert.equal(
    out.works[0].url,
    "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task?workId=1"
  );
  assert.equal(
    out.works[1].url,
    "https://mooc1-1.chaoxing.com/mooc-ans/mooc2/work/task?workId=2"
  );
  assert.equal(out.works[0].doneGuess, false);
  assert.equal(out.works[1].doneGuess, true);
});

test("fill_answers.js recognizes singleQuesId, 名词解释题, and string multi-choice values", async () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "fill_answers.js"), "utf8");
  const clicks = [];
  const makeRow = (letter) => {
    const classSet = new Set();
    const numEl = {
      innerText: letter,
      classList: classSet,
    };
    const row = {
      className: "clearfix",
      innerText: `${letter}. 选项${letter}`,
      classList: new Set(["clearfix"]),
      querySelector(sel) {
        if (sel.includes("num_option")) return numEl;
        if (sel.includes("answer_p")) return { innerText: `选项${letter}` };
        return null;
      },
      closest() {
        return row;
      },
      click() {
        clicks.push(letter);
        classSet.add("check_answ");
      },
    };
    return row;
  };
  const rows = [makeRow("A"), makeRow("B"), makeRow("C")];
  const ta = { value: "", dispatchEvent() {} };
  const q1 = {
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel.includes("newZy_TItle")) return {};
      return null;
    },
    querySelectorAll(sel) {
      if (sel.includes("clearfix")) return rows;
      return [];
    },
  };
  const q2 = {
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel.includes("newZy_TItle")) return {};
      if (sel === "textarea") return ta;
      return null;
    },
    querySelectorAll() {
      return [];
    },
  };
  const sandbox = {
    window: {},
    Event: class Event {
      constructor(type) {
        this.type = type;
      }
    },
    setTimeout: (cb) => {
      cb();
      return 0;
    },
    document: {
      querySelectorAll(sel) {
        assert.ok(sel.includes("div.singleQuesId"), "fill_answers must select div.singleQuesId");
        return [q1, q2];
      },
    },
  };
  const fn = vm.runInNewContext(`(${code})`, sandbox);
  const res = await fn({
    answers: [
      { index: 1, type: "多选题", value: "A,C" },
      { index: 2, type: "名词解释题", value: "定义说明" },
    ],
  });
  assert.equal(res.failed, 0);
  assert.deepEqual(clicks, ["A", "C"]);
  assert.equal(ta.value, "定义说明");
});

test("answer_source.js skips 1s rate-limit sleep on local file/cache hits", async () => {
  const os = require("node:os");
  const { execFileSync } = require("node:child_process");
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "xt-ans-"));
  try {
    fs.writeFileSync(
      path.join(tmp, "questions.json"),
      JSON.stringify({
        questions: [
          { index: 1, typeName: "单选题", stem: "1. 条件概率的定义(2分)" },
          { index: 2, typeName: "多选题", stem: "2. 大数定律成立条件" },
        ],
      })
    );
    fs.writeFileSync(
      path.join(tmp, "my-answers.json"),
      JSON.stringify({ 条件概率: "B", 大数定律: ["A", "C"] })
    );
    fs.writeFileSync(
      path.join(tmp, "answer-source.json"),
      JSON.stringify({ endpoint: "http://127.0.0.1:1/never-called" })
    );
    const t0 = Date.now();
    execFileSync(process.execPath, [
      path.join(SCRIPTS_DIR, "answer_source.js"),
      "--questions",
      "questions.json",
      "--config",
      "answer-source.json",
    ], { cwd: tmp, stdio: "pipe" });
    const elapsed = Date.now() - t0;
    assert.ok(elapsed < 900, `expected <900ms when all hits are local, got ${elapsed}ms`);
    const out = JSON.parse(fs.readFileSync(path.join(tmp, "answer-source-result.json"), "utf8"));
    assert.equal(out.coverage, "2/2");
    assert.equal(out.results[0].answer, "B");
    assert.equal(out.results[1].answer, "AC");
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test("answer_source round-2: preserves numeric stems, rejects multi-letter single-choice, skips blank keys & null JSON answers", () => {
  assert.equal(answerSource.cleanStem("20 世纪最伟大的发现？"), "20 世纪最伟大的发现？");
  assert.equal(answerSource.cleanStem("3. 算法复杂度（2.5 分）"), "算法复杂度");

  assert.equal(answerSource.validateAnswer("AB", "单选题").ok, false);
  assert.equal(answerSource.validateAnswer("A,B", "单选题").ok, false);
  assert.equal(answerSource.validateAnswer("A B", "单选题").ok, false);
  assert.deepEqual(answerSource.validateAnswer("b", "单选题"), { ok: true, answer: "B" });
  assert.deepEqual(answerSource.validateAnswer("DBA", "单选题"), { ok: true, answer: "DBA" });
  assert.deepEqual(answerSource.validateAnswer("Ada", "单选题"), { ok: true, answer: "Ada" });
  assert.deepEqual(answerSource.validateAnswer(["c", "A", "H"], "多选题"), { ok: true, answer: "ACH" });

  // Whitespace key must NOT match; longest keyword wins
  assert.equal(answerSource.lookupUserFile({ "   ": "WRONG" }, "任意题目"), null);
  const hit = answerSource.lookupUserFile({ 概率: "A", 条件概率的定义: "B" }, "条件概率的定义是什么？");
  assert.equal(hit.val, "B");

  // Endpoint JSON null / {} must NOT be stringified into "null" / "[object Object]"
  assert.equal(answerSource.parseEndpointPayload('{"answer": null}'), null);
  assert.equal(answerSource.parseEndpointPayload('{"answer": {}}'), null);
  assert.equal(answerSource.parseEndpointPayload('{"answer": {"bestAnswer": []}}'), null);
  assert.equal(answerSource.parseEndpointPayload('{"answer": ["A", "C"]}'), "A\nC");
  assert.equal(answerSource.parseEndpointPayload('{"answer": 42}'), "42");
});

test("list_works.js handles bare mooc1 host, onclick goTask, and 待批阅 doneGuess", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "list_works.js"), "utf8");
  const fakeLi = (attrs, text) => ({
    innerText: text,
    textContent: text,
    getAttribute: (k) => attrs[k] || null,
  });
  const doc = {
    querySelectorAll(sel) {
      if (sel === "li[data]") {
        return [
          fakeLi({ data: "mooc1.chaoxing.com/mooc2/work/task?workId=10" }, "作业A 待批阅"),
        ];
      }
      if (sel === 'li[onclick*="goTask"]') {
        return [
          fakeLi({ onclick: "goTask('/mooc2/work/task?workId=11')" }, "作业B 未交"),
        ];
      }
      return [];
    },
  };
  const fn = vm.runInNewContext(`(${code})`, { document: doc });
  const out = fn();
  assert.equal(out.count, 2);
  assert.equal(out.works[0].url, "https://mooc1.chaoxing.com/mooc2/work/task?workId=10");
  assert.equal(out.works[0].doneGuess, true);
  assert.equal(out.works[1].url, "https://mooc1-1.chaoxing.com/mooc2/work/task?workId=11");
  assert.equal(out.works[1].doneGuess, false);
});

test("list_courses.js extracts both clazzid and legacy classId with query boundaries", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "list_courses.js"), "utf8");
  const doc = {
    querySelectorAll() {
      return [
        {
          href: "https://mooc1.chaoxing.com/mycourse/stu?mycourseid=999&courseId=1001&classId=2002&cpi=3003",
          innerText: "数据结构",
          title: "",
          getAttribute: () => "",
        },
      ];
    },
  };
  const fn = vm.runInNewContext(`(${code})`, { document: doc });
  const out = fn();
  assert.equal(out.count, 1);
  assert.equal(out.courses[0].courseId, "1001");
  assert.equal(out.courses[0].classId, "2002");
  assert.equal(out.courses[0].cpi, "3003");
});

test("extract_questions.js detects typeName after leading number and preserves first letter of English options", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "extract_questions.js"), "utf8");
  const stemEl = {
    innerText: "1. (单选题) 以下哪种算法求最短路径？",
    querySelectorAll: () => [],
  };
  const li1 = { innerText: "A. Dijkstra算法", className: "", querySelectorAll: () => [] };
  const li2 = { innerText: "CPU", className: "cur", querySelectorAll: () => [] };
  const q = {
    className: "questionLi",
    getAttribute: () => null,
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel.includes("newZy_TItle") && sel.includes("mark_name")) return stemEl;
      if (sel === ".newZy_TItle") return null;
      if (sel.includes("h3.mark_name")) return stemEl;
      return null;
    },
    querySelectorAll(sel) {
      if (sel.includes("Cy_ul")) return [li1, li2];
      return [];
    },
  };
  const fn = vm.runInNewContext(`(${code})`, { document: { querySelectorAll: () => [q] } });
  const out = fn();
  assert.equal(out.count, 1);
  assert.equal(out.questions[0].typeName, "单选题");
  assert.equal(out.questions[0].stem, "以下哪种算法求最短路径？");
  assert.equal(out.questions[0].options[0].text, "Dijkstra算法");
  assert.equal(out.questions[0].options[1].text, "CPU");
});

test("fill_answers.js exact priority matching, negation guard, Dijkstra/CPU intact, numeric 0 blank, and textarea change event", async () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "fill_answers.js"), "utf8");
  const clicked = [];
  const makeRow = (letter, text) => {
    const cls = new Set();
    const row = {
      className: "clearfix",
      innerText: `${letter}. ${text}`,
      classList: new Set(["clearfix"]),
      querySelector(sel) {
        if (sel.includes("num_option")) return { innerText: letter, classList: cls };
        if (sel.includes("answer_p")) return { innerText: text };
        return null;
      },
      closest: () => row,
      click() {
        clicked.push(`${letter}:${text}`);
        cls.add("check_answ");
      },
    };
    return row;
  };
  const q1Rows = [makeRow("A", "1"), makeRow("B", "10")];
  const q2Rows = [makeRow("A", "C"), makeRow("B", "Dijkstra算法"), makeRow("C", "Java")];
  const q3Rows = [makeRow("A", "对"), makeRow("B", "不对")];
  const blankEl = { tagName: "INPUT", offsetParent: {}, value: "init", events: [], dispatchEvent(e) { this.events.push(e.type); } };
  const taEl = { value: "", events: [], dispatchEvent(e) { this.events.push(e.type); } };
  const makeQ = (rows, blanks, ta) => ({
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel.includes("mark_name")) return {};
      if (sel === "textarea") return ta || null;
      return null;
    },
    querySelectorAll(sel) {
      if (sel.includes("clearfix")) return rows;
      if (sel.includes("input")) return blanks;
      return [];
    },
  });
  const fn = vm.runInNewContext(`(${code})`, {
    window: {},
    Event: class Event { constructor(t) { this.type = t; } },
    setTimeout: (cb) => { cb(); return 0; },
    document: {
      querySelectorAll: () => [
        makeQ(q1Rows, []),
        makeQ(q2Rows, []),
        makeQ(q2Rows, []),
        makeQ(q3Rows, []),
        makeQ([], [blankEl]),
        makeQ([], [], taEl),
      ],
    },
  });
  const res = await fn([
    { index: 1, type: "单选题", value: "10" },
    { index: 2, type: "单选题", value: "C" },
    { index: 3, type: "单选题", value: "Dijkstra算法" },
    { index: 4, type: "单选题", value: "不对" },
    { index: 5, type: "填空题", value: [0] },
    { index: 6, type: "简答题", value: "答案内容" },
  ]);
  assert.equal(res.failed, 0);
  assert.deepEqual(clicked, ["B:10", "C:Java", "B:Dijkstra算法", "B:不对"]);
  assert.equal(blankEl.value, "0");
  assert.deepEqual(taEl.events, ["input", "change"]);
});

test("list_works.js broadens bare-host regex to *.chaoxing.com subdomains", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "list_works.js"), "utf8");
  const fakeLi = (data, text) => ({
    innerText: text,
    textContent: text,
    getAttribute: (k) => (k === "data" ? data : null),
  });
  const doc = {
    querySelectorAll(sel) {
      if (sel === "li[data]") {
        return [
          fakeLi("mooc2-ans.chaoxing.com/mooc2-ans/work/dowork?workId=1", "作业1 未交"),
          fakeLi("i.chaoxing.com/work/task?workId=2", "作业2 已交"),
          fakeLi("sub.mooc2-ans.chaoxing.com/work/view?workId=3", "作业3 已批阅"),
        ];
      }
      return [];
    },
  };
  const fn = vm.runInNewContext(`(${code})`, { document: doc });
  const out = fn();
  assert.equal(out.count, 3);
  assert.equal(out.works[0].url, "https://mooc2-ans.chaoxing.com/mooc2-ans/work/dowork?workId=1");
  assert.equal(out.works[1].url, "https://i.chaoxing.com/work/task?workId=2");
  assert.equal(out.works[2].url, "https://sub.mooc2-ans.chaoxing.com/work/view?workId=3");
});

test("list_courses.js accepts mooc2-ans.chaoxing.com course links", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "list_courses.js"), "utf8");
  const doc = {
    querySelectorAll() {
      return [
        {
          href: "https://mooc2-ans.chaoxing.com/mooc2-ans/course?courseId=555&clazzId=666&cpi=777",
          innerText: "操作系统",
          title: "",
          getAttribute: () => "",
        },
        {
          href: "https://evil.example/course?courseId=999&clazzId=888",
          innerText: "伪造课程",
          title: "",
          getAttribute: () => "",
        },
      ];
    },
  };
  const fn = vm.runInNewContext(`(${code})`, { document: doc });
  const out = fn();
  assert.equal(out.count, 1);
  assert.equal(out.courses[0].name, "操作系统");
  assert.equal(out.courses[0].courseId, "555");
  assert.equal(out.courses[0].classId, "666");
  assert.equal(out.courses[0].cpi, "777");
});

test("extract_questions.js excludes stem bullet lists from fallback options and prefers ul.Cy_ul", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "extract_questions.js"), "utf8");
  const stemBullet1 = { innerText: "要点一：复杂度", className: "", querySelectorAll: () => [] };
  const stemBullet2 = { innerText: "要点二：证明", className: "", querySelectorAll: () => [] };
  const shortStemEl = {
    innerText: "1. (简答题) 请从以下两点作答：",
    querySelectorAll: () => [],
    contains: (node) => node === stemBullet1 || node === stemBullet2,
  };
  const qShort = {
    className: "questionLi",
    getAttribute: () => "简答题",
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel === ".newZy_TItle") return null;
      if (sel.includes("h3.mark_name") || sel.includes("mark_name")) return shortStemEl;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "ul li") return [stemBullet1, stemBullet2];
      return [];
    },
  };

  const cyOpt = { innerText: "A. 正确选项", className: "", querySelectorAll: () => [] };
  const cyStemEl = {
    innerText: "2. (单选题) 带项目符号题干：",
    querySelectorAll: () => [],
    contains: (node) => node === stemBullet1,
  };
  const qCy = {
    className: "questionLi",
    getAttribute: () => "单选题",
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel === ".newZy_TItle") return null;
      if (sel.includes("h3.mark_name") || sel.includes("mark_name")) return cyStemEl;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "ul.Cy_ul li") return [cyOpt];
      if (sel === "ul li") return [stemBullet1, cyOpt];
      return [];
    },
  };

  const legacyOptA = { innerText: "A. 外部选项A", className: "", querySelectorAll: () => [] };
  const legacyOptB = { innerText: "B. 外部选项B", className: "cur", querySelectorAll: () => [] };
  const legacyStemEl = {
    innerText: "3. (单选题) 旧模板无 Cy_ul：",
    querySelectorAll: () => [],
    contains: (node) => node === stemBullet1,
  };
  const qLegacy = {
    className: "questionLi",
    getAttribute: () => "单选题",
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel === ".newZy_TItle") return null;
      if (sel.includes("h3.mark_name") || sel.includes("mark_name")) return legacyStemEl;
      return null;
    },
    querySelectorAll(sel) {
      if (sel === "ul li") return [stemBullet1, legacyOptA, legacyOptB];
      return [];
    },
  };

  const fn = vm.runInNewContext(`(${code})`, { document: { querySelectorAll: () => [qShort, qCy, qLegacy] } });
  const out = fn();
  assert.equal(out.count, 3);
  assert.equal(out.questions[0].options.length, 0);
  assert.equal(out.questions[1].options.length, 1);
  assert.equal(out.questions[1].options[0].text, "正确选项");
  assert.equal(out.questions[2].options.length, 2);
  assert.equal(out.questions[2].options[0].text, "外部选项A");
  assert.equal(out.questions[2].options[1].text, "外部选项B");
  assert.equal(out.questions[2].options[1].selectedNow, true);
});

test("fill_answers.js rejects null/undefined/blank subjective answers and accepts numeric 0", async () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "fill_answers.js"), "utf8");
  const ta1 = { value: "keep-untouched", events: [], dispatchEvent(e) { this.events.push(e.type); } };
  const ta2 = { value: "keep-untouched", events: [], dispatchEvent(e) { this.events.push(e.type); } };
  const ta3 = { value: "keep-untouched", events: [], dispatchEvent(e) { this.events.push(e.type); } };
  const ta4 = { value: "", events: [], dispatchEvent(e) { this.events.push(e.type); } };
  const ueWrites = [];
  const ueBox = { id: "ue-box" };
  const makeQ = (ta, hasUe) => ({
    contains: (box) => Boolean(hasUe && box === ueBox),
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel.includes("mark_name")) return {};
      if (sel === "textarea") return ta || null;
      return null;
    },
    querySelectorAll: () => [],
  });

  const qUe = makeQ(null, true);
  const fn = vm.runInNewContext(`(${code})`, {
    window: {
      UE: {
        instants: {
          ed1: {
            container: ueBox,
            setContent(v) { ueWrites.push(v); },
            sync() {},
          },
        },
      },
    },
    UE: {
      instants: {
        ed1: {
          container: ueBox,
          setContent(v) { ueWrites.push(v); },
          sync() {},
        },
      },
    },
    Event: class Event { constructor(t) { this.type = t; } },
    setTimeout: (cb) => { cb(); return 0; },
    document: {
      querySelectorAll: () => [makeQ(ta1), makeQ(ta2), makeQ(ta3), makeQ(ta4), qUe],
    },
  });

  const res = await fn([
    { index: 1, type: "简答题", value: null },
    { index: 2, type: "论述题", value: undefined },
    { index: 3, type: "简答题", value: "   \n  " },
    { index: 4, type: "计算题", value: 0 },
    { index: 5, type: "简答题", value: undefined },
    { index: 1, type: "单选题", value: null },
  ]);
  assert.equal(res.failed, 5);
  assert.equal(res.log[0].ok, false);
  assert.equal(res.log[1].ok, false);
  assert.equal(res.log[2].ok, false);
  assert.equal(res.log[3].ok, true);
  assert.equal(res.log[4].ok, false);
  assert.equal(res.log[5].ok, false);
  assert.match(res.log[5].msg, /答案为空/);
  assert.equal(ta1.value, "keep-untouched");
  assert.equal(ta2.value, "keep-untouched");
  assert.equal(ta3.value, "keep-untouched");
  assert.equal(ta4.value, "0");
  assert.deepEqual(ueWrites, []);
});

test("fill_answers.js verification does not falsely match 'on' inside num_option", async () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "fill_answers.js"), "utf8");
  const deadRow = {
    className: "clearfix inactive",
    innerText: "A. 选项A",
    classList: new Set(["clearfix", "inactive"]),
    querySelector(sel) {
      if (sel.includes("num_option")) return { innerText: "A", classList: new Set(["num_option"]) };
      if (sel.includes("answer_p")) return { innerText: "选项A" };
      return null;
    },
    closest: () => deadRow,
    click() {
      // Simulate failed click: selection class never added
    },
  };
  const q = {
    querySelector: (sel) => (sel.includes("mark_name") ? {} : null),
    querySelectorAll: (sel) => (sel.includes("clearfix") ? [deadRow] : []),
  };
  const fn = vm.runInNewContext(`(${code})`, {
    window: {},
    Event: class Event { constructor(t) { this.type = t; } },
    setTimeout: (cb) => { cb(); return 0; },
    document: { querySelectorAll: () => [q] },
  });
  const res = await fn([{ index: 1, type: "单选题", value: "A" }]);
  assert.equal(res.failed, 0);
  assert.match(res.log[0].msg, /未确认/);
});

test("fill_answers.js rejects null/empty blanks, flags short blank arrays, and rejects empty HTML on subjective", async () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "fill_answers.js"), "utf8");
  const b1 = { tagName: "INPUT", offsetParent: {}, value: "keep-1", dispatchEvent() {} };
  const b2a = { tagName: "INPUT", offsetParent: {}, value: "old-a", dispatchEvent() {} };
  const b2b = { tagName: "INPUT", offsetParent: {}, value: "keep-b", dispatchEvent() {} };
  const taEmptyHtml = { value: "keep-ta", dispatchEvent() {} };
  const taImg = { value: "", dispatchEvent() {} };
  const makeQ = (blanks, ta) => ({
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel.includes("mark_name")) return {};
      if (sel === "textarea") return ta || null;
      return null;
    },
    querySelectorAll: (sel) => (sel.includes("input") ? blanks : []),
  });
  const fn = vm.runInNewContext(`(${code})`, {
    window: {},
    Event: class Event { constructor(t) { this.type = t; } },
    setTimeout: (cb) => { cb(); return 0; },
    document: {
      querySelectorAll: () => [
        makeQ([b1], null),
        makeQ([b2a, b2b], null),
        makeQ([], taEmptyHtml),
        makeQ([], taImg),
      ],
    },
  });
  const res = await fn([
    { index: 1, type: "填空题", value: null },
    { index: 2, type: "填空题", value: ["新值A"] },
    { index: 3, type: "简答题", value: "<p><br></p>" },
    { index: 4, type: "简答题", value: '<p><img src="https://p.ananas.chaoxing.com/eq.png"></p>' },
  ]);
  assert.equal(res.log[0].ok, false);
  assert.equal(b1.value, "keep-1");
  assert.equal(res.log[1].ok, false);
  assert.equal(b2a.value, "新值A");
  assert.equal(b2b.value, "keep-b");
  assert.equal(res.log[2].ok, false);
  assert.equal(taEmptyHtml.value, "keep-ta");
  assert.equal(res.log[3].ok, true);
  assert.match(taImg.value, /eq\.png/);
});

test("extract_questions.js handles non-h3 .mark_name stems and word-bounded selectedNow classes", () => {
  const code = fs.readFileSync(path.join(SCRIPTS_DIR, "extract_questions.js"), "utf8");
  const bullet = { innerText: "要点1", className: "inactive", querySelectorAll: () => [] };
  const optA = { innerText: "A. 未选项", className: "inactive cursor", querySelectorAll: () => [] };
  const optB = { innerText: "B. 已选项", className: "cur", querySelectorAll: () => [] };
  const divMarkName = {
    innerText: "1. (简答题) 论述题干",
    querySelectorAll: () => [],
    contains: (n) => n === bullet,
  };
  const qDiv = {
    className: "questionLi",
    getAttribute: () => "简答题",
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel === ".newZy_TItle") return null;
      if (sel.includes(".mark_name")) return divMarkName;
      return null;
    },
    querySelectorAll: (sel) => (sel === "ul li" ? [bullet] : []),
  };
  const qOpt = {
    className: "questionLi",
    getAttribute: () => "单选题",
    querySelector(sel) {
      if (sel.includes("singleQuesId")) return null;
      if (sel === ".newZy_TItle") return null;
      if (sel.includes(".mark_name")) return { innerText: "2. (单选题) 选择题", querySelectorAll: () => [] };
      return null;
    },
    querySelectorAll: (sel) => (sel === "ul.Cy_ul li" ? [optA, optB] : []),
  };
  const fn = vm.runInNewContext(`(${code})`, { document: { querySelectorAll: () => [qDiv, qOpt] } });
  const out = fn();
  assert.equal(out.questions[0].stem, "论述题干");
  assert.equal(out.questions[0].options.length, 0);
  assert.equal(out.questions[1].options[0].selectedNow, false);
  assert.equal(out.questions[1].options[1].selectedNow, true);
});

test("list_works.js and list_courses.js handle javascript: hrefs, apex/port hosts, and spoofed hostnames", () => {
  const lwCode = fs.readFileSync(path.join(SCRIPTS_DIR, "list_works.js"), "utf8");
  const docLw = {
    querySelectorAll(sel) {
      if (sel === 'a[href*="work/"]') {
        return [
          { href: "javascript:goTask('/mooc2/work/dowork?workId=1')", innerText: "作业X 未交", getAttribute: () => null },
          { href: "mailto:work/help@example.com", innerText: "联系 未交", getAttribute: () => null },
        ];
      }
      if (sel === 'li[onclick*="goTask"]') {
        return [
          {
            href: "javascript:void(0)",
            innerText: "测验Y 未交",
            getAttribute: (k) => (k === "onclick" ? "goTask('/mooc2/exam/doexam?id=2')" : null),
          },
        ];
      }
      if (sel === "li[data]") {
        return [
          { innerText: "作业Z 已交", getAttribute: (k) => (k === "data" ? "chaoxing.com/work/task?workId=3" : null) },
        ];
      }
      return [];
    },
  };
  const lwOut = vm.runInNewContext(`(${lwCode})`, { document: docLw })();
  assert.equal(lwOut.count, 3);
  assert.deepEqual(
    Array.from(lwOut.works, (w) => w.url),
    [
      "https://chaoxing.com/work/task?workId=3",
      "https://mooc1-1.chaoxing.com/mooc2/exam/doexam?id=2",
      "https://mooc1-1.chaoxing.com/mooc2/work/dowork?workId=1",
    ]
  );

  const lcCode = fs.readFileSync(path.join(SCRIPTS_DIR, "list_courses.js"), "utf8");
  const docLc = {
    querySelectorAll: () => [
      {
        href: "https://mooc1.chaoxing.com.evil.com/course?courseId=1&clazzId=2",
        innerText: "钓鱼课1",
        title: "",
        getAttribute: () => "",
      },
      {
        href: "https://evil.example/mycourse/stu?courseId=3&clazzId=4",
        innerText: "钓鱼课2",
        title: "",
        getAttribute: () => "",
      },
      {
        href: "https://mooc2-ans.chaoxing.com:443/mooc2-ans/course?courseId=5&clazzId=6",
        innerText: "计算机网络",
        title: "",
        getAttribute: () => "",
      },
    ],
  };
  const lcOut = vm.runInNewContext(`(${lcCode})`, { document: docLc })();
  assert.equal(lcOut.count, 1);
  assert.equal(lcOut.courses[0].name, "计算机网络");
});

test("answer_source.js accepts numeric 0/1 for single-choice and ignores non-object user answer files", () => {
  assert.deepEqual(answerSource.validateAnswer("1", "单选题"), { ok: true, answer: "1" });
  assert.deepEqual(answerSource.validateAnswer("0", "单选题"), { ok: true, answer: "0" });
  assert.equal(answerSource.validateAnswer("对", "单选题").ok, false);
  assert.equal(answerSource.validateAnswer("false", "单选题").ok, false);
  assert.deepEqual(answerSource.validateAnswer("1", "判断题"), { ok: true, answer: "对" });
  assert.deepEqual(answerSource.validateAnswer("0", "判断题"), { ok: true, answer: "错" });
  assert.equal(answerSource.lookupUserFile(["A", "B"], "第0题"), null);
});
