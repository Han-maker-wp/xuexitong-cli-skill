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
