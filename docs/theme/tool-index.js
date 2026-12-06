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
 * parameter names), or is a synonym that names the tool.
 *
 * the built table also holds each program name of the other package
 * that the migration guide claims a counterpart for, which the site
 * build adds from the guide's own table (scripts/site_hooks.py), so
 * such a name finds its tool as any synonym does. a name of that
 * package with no claimed counterpart finds nothing, and the box then
 * says so in one line that links to the guide (issue #278). */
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

  // how a program name of the other package begins, and the guide
  // that claims counterparts, as addressed from the Tools page
  var THERE = "sf";
  var GUIDE = "../migrating/from-madagascar/#tool-names";

  // the first word of the query that is a name of the other package
  // with no claimed counterpart: it begins as those names do, finds
  // no tool, and begins no claimed name, which the reader may still
  // be typing. null on a site whose table holds no claimed name.
  function unclaimed(tools, q, syn) {
    var names = Object.keys(syn).filter(function (k) {
      return k.indexOf(THERE) === 0;
    });
    var left = !names.length ? [] : words(q).filter(function (w) {
      return w.indexOf(THERE) === 0 &&
        !names.some(function (k) { return k.indexOf(w) === 0; }) &&
        !tools.some(function (t) { return matches(t, w, syn); });
    });
    return left.length ? left[0] : null;
  }

  function render(box, idx, syn) {
    var input = document.createElement("input");
    input.type = "search";
    input.placeholder = "search the tools: a name, or what you want done";
    input.setAttribute("aria-label", "search the tools");
    var count = document.createElement("p");
    count.className = "gb-count";
    var note = document.createElement("p");
    note.className = "gb-note";
    var name = document.createElement("code");
    var guide = document.createElement("a");
    guide.href = GUIDE;
    guide.textContent = "The migration guide";
    note.appendChild(document.createTextNode(
      "No counterpart is claimed for "));
    note.appendChild(name);
    note.appendChild(document.createTextNode(". "));
    note.appendChild(guide);
    note.appendChild(document.createTextNode(
      " says how to look for a tool by the job."));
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
      var w = unclaimed(idx.tools, q, syn);
      name.textContent = w || "";
      note.style.display = w ? "" : "none";
    }
    input.addEventListener("input", update);
    box.appendChild(input);
    box.appendChild(count);
    box.appendChild(note);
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

  // the rules alone, for scripts/check_site.py to run against its restatement
  window.gb_tool_index = {matches: matches, unclaimed: unclaimed};

  if (window.document$) { window.document$.subscribe(init); }
  else { document.addEventListener("DOMContentLoaded", init); }
})();
