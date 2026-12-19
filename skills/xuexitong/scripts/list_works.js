// 作业/测验列表提取
// 用法:在作业列表页(子 iframe 已 goto 成主文档)执行。
// 返回: {count, works:[{title, url, doneGuess, raw}]}
// 状态判断以 raw 原文为准(各校模板措辞不同),doneGuess 只是提示。

() => {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const works = [];
  const seen = new Set();

  // 教师作业:li[data] 或 li[onclick*="goTask"],data 属性是作答页 URL
  // 兼容:有些模板用 a[href*="work/"] 直接放链接
  const nodes = [
    ...new Set([
      ...document.querySelectorAll('li[data]'),
      ...document.querySelectorAll('li[onclick*="goTask"]'),
      ...document.querySelectorAll('a[href*="work/"]'),
    ]),
  ];

  const extractFromJs = (s) => {
    const m = String(s || '').match(/['"]([^'"]*(?:work|exam|task)[^'"]*)['"]/i);
    return m ? m[1].trim() : '';
  };

  nodes.forEach((el) => {
    let url = (el.getAttribute('data') || el.href || '').trim();
    if (/^javascript:/i.test(url)) url = extractFromJs(url);
    else if (url.startsWith('#')) url = '';
    if (!url && el.getAttribute('onclick')) {
      url = extractFromJs(el.getAttribute('onclick'));
    }
    if (!/work|exam|task/i.test(url)) return;

    // 相对地址补全(先判 // 协议相对、/ 根路径、裸域名 *.chaoxing.com；拒绝非 http(s) 协议)
    if (url.startsWith('//')) url = 'https:' + url;
    else if (url.startsWith('/')) url = 'https://mooc1-1.chaoxing.com' + url;
    else if (/^(?:[a-z0-9-]+\.)*chaoxing\.com(?::\d+)?\//i.test(url)) url = 'https://' + url;
    else if (/^https?:\/\//i.test(url)) { /* keep */ }
    else if (/^[a-z][a-z0-9+.-]*:/i.test(url)) return;
    else url = 'https://mooc1-1.chaoxing.com/' + url;

    const text = clean(el.innerText || el.textContent);
    if (!text) return;
    if (seen.has(url + text)) return;
    seen.add(url + text);

    works.push({
      title: text.slice(0, 100),
      url,
      doneGuess: !/未交|未完成|未开始/.test(text) && /已批阅|待批阅|已完成|已交/.test(text),
      raw: text.slice(0, 200),
    });
  });

  return { count: works.length, works };
}
