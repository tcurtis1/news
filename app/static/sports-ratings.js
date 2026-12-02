(function () {
  "use strict";

  var parseNum = function (raw) {
    if (raw === null || raw === undefined) return NaN;
    var s = String(raw).trim();
    if (!s || s === "—" || s === "-") return NaN;
    var n = Number(s);
    return Number.isFinite(n) ? n : NaN;
  };

  var parseRecord = function (row, colIndex) {
    var wAttr = row.getAttribute("data-wins");
    var lAttr = row.getAttribute("data-losses");
    var w = parseNum(wAttr);
    var l = parseNum(lAttr);
    if (Number.isNaN(w) || Number.isNaN(l)) {
      var cell = row.cells[colIndex];
      var text = cell ? cell.textContent.trim() : "";
      var parts = text.split("-");
      if (parts.length === 2) {
        w = parseNum(parts[0]);
        l = parseNum(parts[1]);
      }
    }
    if (Number.isNaN(w) || Number.isNaN(l)) {
      return { valid: false, pct: -1, diff: 0, wins: -1, losses: 0 };
    }
    var games = w + l;
    return {
      valid: true,
      pct: games > 0 ? w / games : -1,
      diff: w - l,
      wins: w,
      losses: l,
    };
  };

  var readRowText = function (row, key, colIndex) {
    var attr = row.getAttribute("data-" + key);
    if (attr !== null) return attr.trim();
    var cell = row.cells[colIndex];
    return cell ? cell.textContent.trim() : "";
  };

  var readRowNum = function (row, key, colIndex) {
    var attr = row.getAttribute("data-" + key);
    if (attr !== null) return parseNum(attr);
    var cell = row.cells[colIndex];
    return cell ? parseNum(cell.textContent) : NaN;
  };

  var readOriginalRank = function (row, fallback) {
    var n = parseNum(row.getAttribute("data-rank"));
    return Number.isNaN(n) ? fallback : n;
  };

  var compareRows = function (a, b, key, sortType, dir, colIndex) {
    var sign = dir === "asc" ? 1 : -1;
    var cmp = 0;

    if (sortType === "str") {
      var sa = readRowText(a.row, key, colIndex);
      var sb = readRowText(b.row, key, colIndex);
      cmp = sa.localeCompare(sb, undefined, { sensitivity: "base" }) * sign;
    } else if (sortType === "wl") {
      var ra = parseRecord(a.row, colIndex);
      var rb = parseRecord(b.row, colIndex);
      if (ra.valid !== rb.valid) return ra.valid ? -1 : 1;
      if (ra.pct !== rb.pct) cmp = (ra.pct - rb.pct) * sign;
      else if (ra.diff !== rb.diff) cmp = (ra.diff - rb.diff) * sign;
      else if (ra.wins !== rb.wins) cmp = (ra.wins - rb.wins) * sign;
      else if (ra.losses !== rb.losses) cmp = (rb.losses - ra.losses) * sign;
    } else {
      var na = readRowNum(a.row, key, colIndex);
      var nb = readRowNum(b.row, key, colIndex);
      var aValid = !Number.isNaN(na);
      var bValid = !Number.isNaN(nb);
      if (aValid !== bValid) return aValid ? -1 : 1;
      if (aValid && bValid && na !== nb) {
        cmp = (na - nb) * sign;
      }
    }

    if (cmp !== 0) return cmp;
    return a.origRank - b.origRank;
  };

  var initTable = function (table) {
    var tbody = table.tBodies && table.tBodies[0];
    var thead = table.tHead;
    if (!tbody || !thead) return;

    var buttons = Array.prototype.slice.call(
      thead.querySelectorAll("button.strength-sort-btn[data-sort-key]")
    );
    if (!buttons.length) return;

    var section = table.closest(".sports-section") || table.parentNode;
    var statusEl = section ? section.querySelector("[data-strength-status]") : null;

    var activeKey = "srs";
    var activeDir = "desc";
    buttons.forEach(function (btn) {
      var th = btn.closest("th");
      var sortAttr = th ? th.getAttribute("aria-sort") : null;
      if (sortAttr === "ascending" || sortAttr === "descending") {
        activeKey = btn.getAttribute("data-sort-key") || activeKey;
        activeDir = sortAttr === "ascending" ? "asc" : "desc";
      }
    });

    var paintHeaders = function (key, dir) {
      buttons.forEach(function (btn) {
        var th = btn.closest("th");
        var btnKey = btn.getAttribute("data-sort-key");
        var isCurrent = btnKey === key;
        var indicator = btn.querySelector(".sort-indicator");
        btn.classList.toggle("is-sorted", isCurrent);
        if (th) {
          th.setAttribute(
            "aria-sort",
            isCurrent ? (dir === "asc" ? "ascending" : "descending") : "none"
          );
        }
        if (indicator) {
          indicator.textContent = isCurrent ? (dir === "asc" ? "▲" : "▼") : "";
        }
      });
    };

    var sortByButton = function (btn) {
      var key = btn.getAttribute("data-sort-key");
      var sortType = btn.getAttribute("data-sort-type") || "num";
      var defaultDir = btn.getAttribute("data-default-dir") || "desc";
      var th = btn.closest("th");
      var colIndex = th ? th.cellIndex : 0;

      var nextDir = key === activeKey ? (activeDir === "desc" ? "asc" : "desc") : defaultDir;
      activeKey = key;
      activeDir = nextDir;

      var items = Array.prototype.map.call(tbody.rows, function (row, idx) {
        return { row: row, origRank: readOriginalRank(row, idx + 1) };
      });

      items.sort(function (a, b) {
        return compareRows(a, b, key, sortType, nextDir, colIndex);
      });

      var frag = document.createDocumentFragment();
      items.forEach(function (item) {
        frag.appendChild(item.row);
      });
      tbody.appendChild(frag);

      paintHeaders(activeKey, activeDir);

      if (statusEl) {
        var labelEl = btn.querySelector("span");
        var label = labelEl ? labelEl.textContent.trim() : key;
        statusEl.textContent =
          "Sorted by " + label + ", " + (activeDir === "asc" ? "ascending" : "descending") + ".";
      }
    };

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        sortByButton(btn);
      });
    });
  };

  document.querySelectorAll("table.strength-table").forEach(initTable);

  var findInput = document.getElementById("strength-find");
  if (findInput) {
    var findTable = document.querySelector("table.strength-table");
    var findBody = findTable && findTable.tBodies && findTable.tBodies[0];
    var findStatus = document.querySelector("[data-strength-status]");
    findInput.addEventListener("input", function () {
      if (!findBody) return;
      var query = findInput.value.trim().toLowerCase();
      var shown = 0;
      Array.prototype.forEach.call(findBody.rows, function (row) {
        var name = (row.getAttribute("data-team") || "").toLowerCase();
        var match = !query || name.indexOf(query) !== -1;
        row.hidden = !match;
        if (match) shown += 1;
      });
      if (findStatus) {
        findStatus.textContent = query ? shown + " teams match “" + findInput.value.trim() + "”." : "";
      }
    });
  }

  var betaToggle = document.getElementById("beta-toggle");
  if (betaToggle) {
    betaToggle.addEventListener("change", function () {
      var url = new URL(window.location.href);
      if (betaToggle.checked) {
        url.searchParams.set("beta", "1");
      } else {
        url.searchParams.delete("beta");
      }
      window.location.href = url.toString();
    });
  }
})();
