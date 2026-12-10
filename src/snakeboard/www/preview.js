// Interactive static tables (the no-extra fallback for the value pane):
// enhances every table.sb-table with click-to-sort headers, a text
// filter, and paging over the rows the server sent. With the
// `preview` extra installed, data frames go through itables instead
// and this script is unused. Plain DOM, no dependencies.
(function () {
  var PAGE = 25;

  function numeric(v) {
    return v !== "" && !isNaN(Number(v));
  }

  function enhance(table) {
    if (table.dataset.sbEnhanced) return;
    table.dataset.sbEnhanced = "1";
    var tbody = table.tBodies[0];
    if (!tbody) return;
    var rows = Array.prototype.slice.call(tbody.rows);
    var search = document.createElement("input");
    search.type = "search";
    search.placeholder = "Filter rows…";
    search.className = "form-control form-control-sm sb-table-filter";
    search.style.maxWidth = "260px";
    search.style.marginBottom = "6px";
    var pager = document.createElement("div");
    pager.className = "sb-table-pager";
    pager.style.display = "flex";
    pager.style.gap = "6px";
    pager.style.alignItems = "center";
    pager.style.marginTop = "6px";
    var prev = document.createElement("button");
    prev.type = "button";
    prev.textContent = "‹ Prev";
    prev.className = "btn btn-sm btn-outline-secondary";
    var next = document.createElement("button");
    next.type = "button";
    next.textContent = "Next ›";
    next.className = "btn btn-sm btn-outline-secondary";
    var status = document.createElement("span");
    pager.appendChild(prev);
    pager.appendChild(next);
    pager.appendChild(status);
    table.parentNode.insertBefore(search, table);
    table.parentNode.insertBefore(pager, table.nextSibling);

    var visible = rows.slice();
    var page = 0;
    var sortCol = -1;
    var sortDir = 1;

    function apply() {
      var q = search.value.trim().toLowerCase();
      visible = rows.filter(function (r) {
        return !q || r.textContent.toLowerCase().indexOf(q) !== -1;
      });
      if (sortCol >= 0) {
        visible.sort(function (a, b) {
          var av = a.cells[sortCol] ? a.cells[sortCol].textContent.trim() : "";
          var bv = b.cells[sortCol] ? b.cells[sortCol].textContent.trim() : "";
          var cmp;
          if (numeric(av) && numeric(bv)) cmp = Number(av) - Number(bv);
          else cmp = av.localeCompare(bv, undefined, { numeric: true });
          return cmp * sortDir;
        });
      }
      var pages = Math.max(1, Math.ceil(visible.length / PAGE));
      if (page >= pages) page = pages - 1;
      if (page < 0) page = 0;
      rows.forEach(function (r) { r.style.display = "none"; });
      visible.slice(page * PAGE, (page + 1) * PAGE).forEach(function (r) {
        r.style.display = "";
      });
      status.textContent = visible.length + " rows · page " + (page + 1) + " of " + pages;
      prev.disabled = page === 0;
      next.disabled = page >= pages - 1;
    }

    Array.prototype.forEach.call(table.tHead.rows[0].cells, function (th, i) {
      th.style.cursor = "pointer";
      th.title = "Sort by this column";
      th.addEventListener("click", function () {
        if (sortCol === i) sortDir = -sortDir;
        else { sortCol = i; sortDir = 1; }
        page = 0;
        apply();
      });
    });
    search.addEventListener("input", function () { page = 0; apply(); });
    prev.addEventListener("click", function () { page -= 1; apply(); });
    next.addEventListener("click", function () { page += 1; apply(); });
    apply();
  }

  function scan() {
    document.querySelectorAll("table.sb-table").forEach(enhance);
  }

  function start() {
    scan();
    // the preview pane re-renders in place; watch for new tables
    new MutationObserver(function () { scan(); }).observe(
      document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
