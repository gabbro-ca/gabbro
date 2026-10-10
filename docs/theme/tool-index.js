/* tool-index.js: the searchable tool index, PLAN.md sect. 7.6.2.
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 *
 * fills a div.gb-tool-index from the aggregated --describe json that
 * scripts/codegen.py writes (docs/tools/tools.json) and the synonyms
 * of docs/theme/synonyms.json. the rule, which scripts/check_site.py
 * restates and tests: a tool is shown when every word of the query
 * is a substring of its text (name, binary, summary, description,
 * parameter names), or is a synonym that names the tool. */
(function () {
  "use strict";

  function words(q) {
    return q.toLowerCase().split(/\s+/).filter(function (w) { return w; });
  }

  function haystack(t) {
    var p = t.params.map(function (x) { return x.name; }).join(" ");
    return [t.name, t.binary, t.summary, t.description, p].join(" ").toLowerCase();
  }

  function matches(t, q, syn) {
    var hay = haystack(t);
    return words(q).every(function (w) {
      return hay.indexOf(w) >= 0 || (syn[w] || []).indexOf(t.name) >= 0;
    });
  }

  function render(box, idx, syn) {
    var input = document.createElement("input");
    input.type = "search";
    input.placeholder = "search the tools: a name, or what you want done";
    input.setAttribute("aria-label", "search the tools");
    var count = document.createElement("p");
    count.className = "gb-count";
    var table = document.createElement("table");
    var head = table.createTHead().insertRow();
    ["tool", "summary"].forEach(function (h) {
      var th = document.createElement("th");
      th.textContent = h;
      head.appendChild(th);
    });
    var body = table.createTBody();
    var rows = idx.tools.map(function (t) {
      var tr = body.insertRow();
      var a = document.createElement("a");
      a.href = t.page.replace(/\.md$/, "/");
      a.textContent = t.binary;
      tr.insertCell().appendChild(a);
      tr.insertCell().textContent = t.summary;
      return {tool: t, row: tr};
    });
    function update() {
      var q = input.value, shown = 0;
      rows.forEach(function (r) {
        var on = matches(r.tool, q, syn);
        r.row.style.display = on ? "" : "none";
        shown += on ? 1 : 0;
      });
      count.textContent = shown + " of " + rows.length + " tools";
    }
    input.addEventListener("input", update);
    box.appendChild(input);
    box.appendChild(count);
    box.appendChild(table);
    box.classList.add("gb-live");
    // the static table that follows is what a reader without javascript sees
    var next = box.nextElementSibling;
    if (next && (next.tagName === "TABLE" || next.querySelector("table"))) {
      next.style.display = "none";
    }
    var q = new URLSearchParams(window.location.search).get("find");
    if (q) { input.value = q; }
    update();
  }

  function load(box) {
    var get = function (u) {
      return fetch(new URL(u, window.location.href)).then(function (r) {
        if (!r.ok) { throw new Error(u + ": " + r.status); }
        return r.json();
      });
    };
    Promise.all([get(box.dataset.index), get(box.dataset.synonyms)])
      .then(function (v) { render(box, v[0], v[1]); })
      .catch(function () { /* the static table stays */ });
  }

  function init() {
    document.querySelectorAll(".gb-tool-index").forEach(function (box) {
      if (!box.classList.contains("gb-live")) { load(box); }
    });
  }

  // the rule alone, for scripts/check_site.py to run against its restatement
  window.gb_tool_index = {matches: matches};

  if (window.document$) { window.document$.subscribe(init); }
  else { document.addEventListener("DOMContentLoaded", init); }
})();
