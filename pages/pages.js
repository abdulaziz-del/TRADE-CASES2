/* Serve the existing interface from generated data on a static host. */
const tradePages = (() => {
  const base = new URL(".", document.currentScript.src);
  const files = new Map();
  const load = (name) => {
    if (!files.has(name)) {
      files.set(name, window.fetch(new URL(name + ".json", base)).then((response) => {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      }).catch((error) => {
        files.delete(name);
        throw error;
      }));
    }
    return files.get(name);
  };

  const lower = (value) => (value ?? "").toLowerCase();
  const list = (value) => value.split(",").map((item) => item.trim()).filter(Boolean);
  const code = (agreement) => agreement.trim().split(/\s+/)[0].toUpperCase();
  const compare = (a, b) => a < b ? -1 : a > b ? 1 : 0;
  const relevance = {HIGH: 0, MEDIUM: 1, LOW: 2};
  const caseIndex = loadOnDemandIndex();

  function loadOnDemandIndex() {
    let index;
    return async () => {
      const cases = await load("disputes");
      index ??= new Map(cases.map((item) => [item.ds_number, item]));
      return index;
    };
  }

  async function search(params) {
    const param = (name) => params.get(name) || "";
    const checks = [];
    const add = (name, predicate) => {
      const value = param(name);
      if (value) checks.push((item) => predicate(item, value));
    };
    const addList = (name, predicate) => {
      const values = list(param(name));
      if (values.length) checks.push((item) => values.some((value) => predicate(item, value)));
    };

    add("q", (item, value) => [
      item.title, item.short_title, item.subject, item.product, item.sector,
      item.summary_en, item.complainant, item.respondent, item.measure_type,
      ...(item.agreements || []), ...(item.keywords || []), item.ds_number,
    ].join(" ").toLowerCase().includes(lower(value)));
    add("year", (item, value) => String(item.year) === value);
    addList("years", (item, value) => String(item.year) === value);
    if (/^[+-]?\d+$/.test(param("year_from"))) {
      add("year_from", (item, value) => (item.year || 0) >= Number(value));
    }
    if (/^[+-]?\d+$/.test(param("year_to"))) {
      add("year_to", (item, value) => (item.year || 9999) <= Number(value));
    }
    add("agreement", (item, value) => (item.agreements || []).some(
      (agreement) => agreement.toUpperCase().includes(value.toUpperCase())
    ));
    addList("agreements", (item, value) => (item.agreements || []).some(
      (agreement) => code(agreement) === value.toUpperCase()
    ));

    const sector = (item, value) => lower(item.sector).includes(lower(value));
    const exact = (left, right) => lower(left).trim() === lower(right).trim();
    const complainant = (item, value) => (item.complainant_list || []).some((name) => exact(name, value));
    const respondent = (item, value) => exact(item.respondent, value);
    const thirdParty = (item, value) => (item.third_parties || []).some((name) => exact(name, value));
    add("sector", sector);
    addList("sectors", sector);
    add("complainant", complainant);
    addList("complainants", complainant);
    add("respondent", respondent);
    addList("respondents", respondent);
    add("third_party", thirdParty);
    addList("third_parties", thirdParty);
    add("status", (item, value) => lower(item.stage ?? item.status).includes(lower(value)));
    add("measure_type", (item, value) => lower(item.measure_type).includes(lower(value)));
    add("saudi_relevance", (item, value) => item.saudi_relevance === value.toUpperCase());
    for (const name of ["has_ab", "has_compliance"]) {
      if (param(name) === "true") checks.push((item) => item[name] === true);
    }

    const mode = param("logic").toUpperCase() === "OR" ? "some" : "every";
    const results = (await load("disputes")).filter(
      (item) => !checks.length || checks[mode]((check) => check(item))
    );
    const year = (item) => item.year || 0;
    const number = (item) => Number(item.ds_number.slice(2));
    const sort = param("sort_by");
    const sorts = {
      year_asc: (a, b) => year(a) - year(b) || compare(a.ds_number, b.ds_number),
      year_desc: (a, b) => year(b) - year(a) || compare(a.ds_number, b.ds_number),
      ds: (a, b) => number(a) - number(b),
      saudi: (a, b) => (relevance[a.saudi_relevance] ?? 3) - (relevance[b.saudi_relevance] ?? 3),
      title: (a, b) => compare(a.title, b.title),
    };
    results.sort(sorts[sort] || sorts.year_desc);
    const page = Math.max(1, Number.parseInt(param("page"), 10) || 1);
    const perPage = Math.max(1, Number.parseInt(param("per_page"), 10) || 30);
    const start = (page - 1) * perPage;
    return {
      total: results.length, page, per_page: perPage, pages: Math.ceil(results.length / perPage),
      disputes: results.slice(start, start + perPage),
    };
  }

  const json = (body, status = 200) => new Response(JSON.stringify(body), {
    status, headers: {"Content-Type": "application/json"},
  });
  const missing = () => json({error: "Not found"}, 404);

  async function request(path, options) {
    const url = new URL(path, base);
    const route = url.pathname.slice("/api/".length);
    if (route === "disputes") return json(await search(url.searchParams));
    if (route.startsWith("disputes/")) {
      const item = (await caseIndex()).get(route.slice("disputes/".length).trim().toUpperCase());
      return item ? json(item) : missing();
    }
    if (route.startsWith("country/")) {
      const name = decodeURIComponent(route.slice("country/".length));
      const countries = await load("countries");
      if (!Object.hasOwn(countries, name)) return missing();
      const profile = structuredClone(countries[name]);
      const index = await caseIndex();
      for (const role of ["as_complainant", "as_respondent", "as_third_party"]) {
        profile[role].cases = profile[role].cases.map((id) => index.get(id));
      }
      return json(profile);
    }
    if (route === "ai/similar") {
      const id = JSON.parse(options.body).ds_number;
      const similar = await load("similar");
      return Object.hasOwn(similar, id) ? json(similar[id]) : missing();
    }
    if (route.startsWith("ai/")) {
      const {aiBackend} = await load("config");
      if (!aiBackend) return json({error: "خدمة الذكاء الاصطناعي غير مفعّلة حاليًا."}, 503);
      return window.fetch(new URL(url.pathname, aiBackend), {
        ...options,
        credentials: "omit",
        redirect: "error",
        signal: AbortSignal.timeout(30000),
      });
    }
    const routes = await load("routes");
    if (route === "saudi-watch") {
      const index = await caseIndex();
      return json({...routes[route], disputes: routes[route].disputes.map((id) => index.get(id))});
    }
    return Object.hasOwn(routes, route) ? json(routes[route]) : missing();
  }

  async function download(path) {
    try {
      const url = new URL(path, base);
      const {disputes} = await search(url.searchParams);
      const format = url.pathname.endsWith("/csv") ? "csv" : "json";
      let content = JSON.stringify(disputes, null, 2);
      if (format === "csv") {
        const {header, rows} = await load("csv");
        const quote = (value) => '"' + value.replaceAll('"', '""') + '"';
        content = "\uFEFF" + [header, ...disputes.map((item) => rows[item.ds_number])]
          .map((row) => row.map(quote).join(",")).join("\r\n");
      }
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([content], {type: format === "csv" ? "text/csv" : "application/json"}));
      link.download = "wto_disputes." + format;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (error) {
      toast("تعذّر تصدير القضايا: " + error.message);
    }
  }

  return {request, download};
})();
