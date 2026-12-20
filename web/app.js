(() => {
  "use strict";

  const state = {
    overview: null,
    activeQuery: "Crocin Advance Plus",
  };

  const esc = (value) =>
    String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");

  const showToast = (msg) => {
    const el = document.getElementById("toast-banner");
    el.textContent = msg;
    el.classList.remove("hidden");
    window.setTimeout(() => el.classList.add("hidden"), 4000);
  };

  const switchTab = (tabName) => {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `tab-${tabName}`);
    });
  };

  async function apiGet(url) {
    const res = await fetch(url);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status} on ${url}`);
    }
    return res.json();
  }

  async function apiPost(url, payload = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status} on ${url}`);
    }
    return res.json();
  }

  function renderOverview(data) {
    state.overview = data;
    const { snapshot, metrics, therapeutic_dispersion, salt_variance, telemetry, catalog_ranking, snapshots, popular_queries } = data;

    document.getElementById("snapshot-badge").textContent = `Snapshot: ${snapshot.version} (${snapshot.total_listings} SKUs)`;
    document.getElementById("kpi-total-skus").textContent = metrics.counts.total_skus;
    document.getElementById("kpi-pharmacies").textContent = snapshot.pharmacies.join(" · ");
    document.getElementById("kpi-unique-drugs").textContent = metrics.counts.unique_canonical_drugs;
    document.getElementById("kpi-dedup-rate").textContent = `Dedup rate: ${metrics.catalog_deduplication_rate_pct}%`;
    document.getElementById("kpi-avg-savings").textContent = `${metrics.average_potential_savings_pct.toFixed(1)}%`;
    document.getElementById("kpi-latency").textContent = `${metrics.mean_query_lookup_time_ms.toFixed(3)} ms`;
    document.getElementById("kpi-sla").textContent = `Pandas SLA < 50 ms (${metrics.query_latency_sla_passed ? "PASS" : "FAIL"})`;

    // Quick pick chips
    const quickWrap = document.getElementById("quick-picks");
    const examples = [...popular_queries.slice(0, 6), "Paracetamol 500mg + Caffeine 30mg"];
    quickWrap.innerHTML =
      '<span class="quick-label">Quick pick:</span>' +
      examples
        .map((q) => `<button type="button" class="chip quick-chip" data-q="${esc(q)}">${esc(q)}</button>`)
        .join("");

    quickWrap.querySelectorAll(".quick-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.getElementById("search-input").value = chip.dataset.q;
        runSearch(chip.dataset.q);
      });
    });

    renderDispersion(therapeutic_dispersion);
    renderSaltVariance(salt_variance);
    renderMetricsCards(metrics);
    renderTelemetry(telemetry);
    renderCatalogRanking(catalog_ranking);
    renderSnapshots(snapshots);
  }

  function renderDispersion(rows) {
    const maxCv = Math.max(...rows.map((r) => r.unit_price_cv), 0.01);
    document.getElementById("dispersion-bars").innerHTML = rows
      .map((r) => {
        const pct = Math.min(100, (r.unit_price_cv / maxCv) * 100);
        return `
          <div class="bar-row">
            <strong>${esc(r.therapeutic_class)}</strong>
            <div class="bar-track"><div class="bar-fill" style="width:${pct.toFixed(1)}%"></div></div>
            <span>CV ${r.unit_price_cv.toFixed(3)}</span>
          </div>`;
      })
      .join("");

    document.getElementById("dispersion-table-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Therapeutic Class</th>
            <th>SKUs</th>
            <th>Unique Formulas</th>
            <th>Mean Price / mg</th>
            <th>StdDev / mg</th>
            <th>Dispersion (CV)</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (r) => `
            <tr>
              <td><strong>${esc(r.therapeutic_class)}</strong></td>
              <td>${r.sku_count}</td>
              <td>${r.unique_formulas}</td>
              <td>₹${r.mean_price_per_mg.toFixed(5)}</td>
              <td>₹${r.std_price_per_mg.toFixed(5)}</td>
              <td><span class="badge badge-info">${r.unit_price_cv.toFixed(4)}</span></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderSaltVariance(rows) {
    document.getElementById("salt-variance-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Canonical Formula</th>
            <th>Class</th>
            <th>Listings</th>
            <th>CV</th>
            <th>Branded Unit</th>
            <th>Cheapest Generic</th>
            <th>Potential Savings</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (r) => `
            <tr class="clickable-row" data-sig="${esc(r.composition_signature)}">
              <td><code>${esc(r.composition_signature)}</code></td>
              <td>${esc(r.therapeutic_class)}</td>
              <td>${r.listings_count}</td>
              <td>${r.cv_price_per_mg.toFixed(3)}</td>
              <td>₹${r.mean_branded_unit_price.toFixed(2)}</td>
              <td><strong>₹${r.cheapest_generic_unit_price.toFixed(2)}</strong></td>
              <td><span class="savings-pill savings-pos">${r.potential_savings_pct.toFixed(1)}%</span></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;

    document.querySelectorAll("#salt-variance-wrap tr.clickable-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        const sig = tr.dataset.sig.replaceAll(":", " ");
        document.getElementById("search-input").value = sig;
        switchTab("finder");
        runSearch(sig);
      });
    });
  }

  function renderMetricsCards(metrics) {
    const cards = [
      {
        title: "1. Salt Normalization Accuracy",
        value: `${metrics.salt_normalization_accuracy_pct.toFixed(2)}%`,
        desc: `${metrics.counts.correctly_parsed} / ${metrics.counts.total_skus} SKUs matched ground-truth salt-dosage pairs.`,
      },
      {
        title: "2. Average Potential Savings",
        value: `${metrics.average_potential_savings_pct.toFixed(2)}%`,
        desc: "Mean((Branded MRP - Cheapest Generic MRP) / Branded MRP) x 100.",
      },
      {
        title: "3. Cross-Catalog Match Recall",
        value: `${metrics.cross_catalog_match_recall_pct.toFixed(2)}%`,
        desc: `${metrics.counts.matched_eq_pairs} / ${metrics.counts.ground_truth_pairs} pairs matched via OOP Medicine.__eq__.`,
      },
      {
        title: "4. Unit Price Dispersion (CV)",
        value: `${metrics.unit_price_dispersion_cv_mean.toFixed(4)}`,
        desc: "Mean StdDev(Price/mg) / Mean(Price/mg) across therapeutic classes.",
      },
      {
        title: "5. Catalog Deduplication Rate",
        value: `${metrics.catalog_deduplication_rate_pct.toFixed(2)}%`,
        desc: `${metrics.counts.unique_canonical_drugs} unique canonical profiles / ${metrics.counts.total_skus} listings.`,
      },
      {
        title: "6. Mean Query Lookup Time",
        value: `${metrics.mean_query_lookup_time_ms.toFixed(4)} ms`,
        desc: `Top-5 Pandas lookup SLA (< 50 ms): ${metrics.query_latency_sla_passed ? "PASS" : "FAIL"}.`,
      },
    ];

    document.getElementById("metrics-grid").innerHTML = cards
      .map(
        (c) => `
      <div class="metric-box">
        <h4>${esc(c.title)}</h4>
        <div class="metric-num">${esc(c.value)}</div>
        <p class="metric-desc">${esc(c.desc)}</p>
      </div>`
      )
      .join("");
  }

  function renderTelemetry(telemetry) {
    document.getElementById("telemetry-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Pharmacy Scraper</th>
            <th>Pages</th>
            <th>HTTP Requests</th>
            <th>429 Retries</th>
            <th>Rate Waits</th>
            <th>SKUs</th>
          </tr>
        </thead>
        <tbody>
          ${telemetry
            .map(
              (t) => `
            <tr>
              <td><strong>${esc(t.pharmacy)}</strong></td>
              <td>${t.pages_fetched}</td>
              <td>${t.requests_made}</td>
              <td>${t.retries_triggered}</td>
              <td>${t.rate_limit_waits}</td>
              <td>${t.items_scraped}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderCatalogRanking(ranking) {
    document.getElementById("ranking-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Rank</th>
            <th>Pharmacy</th>
            <th>SKUs</th>
            <th>Formulas</th>
            <th>Mean Price / mg</th>
          </tr>
        </thead>
        <tbody>
          ${ranking
            .map(
              (r) => `
            <tr>
              <td>#${r.rank}</td>
              <td><strong>${esc(r.pharmacy_name)}</strong></td>
              <td>${r.sku_count}</td>
              <td>${r.unique_formulas}</td>
              <td>₹${r.mean_price_per_mg.toFixed(5)}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function renderSnapshots(snapshots) {
    document.getElementById("snapshots-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Version</th>
            <th>Created (UTC)</th>
            <th>Listings</th>
            <th>Unique Formulas</th>
            <th>Downloads</th>
          </tr>
        </thead>
        <tbody>
          ${snapshots
            .slice()
            .reverse()
            .map(
              (s) => `
            <tr>
              <td><strong>${esc(s.version)}</strong></td>
              <td>${esc(s.created_at.replace("T", " ").slice(0, 19))}</td>
              <td>${s.total_listings}</td>
              <td>${s.unique_canonical_drugs}</td>
              <td>
                <a class="chip" href="/api/snapshots/${esc(s.version)}/csv">CSV</a>
                <a class="chip" href="/api/snapshots/${esc(s.version)}/json">JSON</a>
                <a class="chip" href="/api/database/sqlite">SQLite DB</a>
              </td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  function statusBadgeClass(overallStatus) {
    if (overallStatus === "Widely Banned") return "badge badge-danger";
    if (overallStatus === "Mixed / Restricted") return "badge badge-warn";
    if (overallStatus === "Approved Globally") return "badge badge-generic";
    return "badge badge-info";
  }

  function renderRegulatoryBlock(reg, badgeEl, bodyEl, summaryEl = null) {
    if (!reg) {
      badgeEl.className = "badge badge-info";
      badgeEl.textContent = "Unlisted";
      bodyEl.innerHTML = '<div class="empty-state">No regulatory data available.</div>';
      return;
    }

    badgeEl.className = statusBadgeClass(reg.overall_status);
    badgeEl.textContent = reg.overall_status;
    if (summaryEl) {
      summaryEl.textContent = reg.overall_label;
    }

    const banned = reg.banned_or_restricted || [];
    const approved = reg.approved || [];
    const summaries = reg.summaries || [];

    if (!summaries.length) {
      bodyEl.innerHTML = `<div class="empty-state">No regulatory records found for "${esc(reg.query || "")}". Try searching a salt like <code>Nimesulide</code>, <code>Domperidone</code>, <code>Ranitidine</code>, <code>Metamizole</code>, or <code>Paracetamol</code>.</div>`;
      return;
    }

    const summaryHtml = summaries
      .map(
        (s) =>
          `<div class="reg-summary-item"><strong style="text-transform:capitalize">${esc(s.ingredient)}:</strong> ${esc(s.summary)}</div>`
      )
      .join("");

    const bannedHtml = banned.length
      ? banned
          .map(
            (e) => `
          <div class="reg-entry">
            <div class="reg-entry-head">
              <strong>${esc(e.country)} (${esc(e.authority)})</strong>
              <span class="badge ${e.status === "banned" ? "badge-danger" : "badge-warn"}">
                ${esc(e.status.toUpperCase())}${e.year ? " · " + esc(e.year) : ""}
              </span>
            </div>
            <div class="sub-meta"><strong>${esc(e.ingredient)}:</strong> ${esc(e.reason)}</div>
          </div>`
          )
          .join("")
      : '<div class="empty-state">No bans or major withdrawals recorded in the curated reference DB.</div>';

    const approvedHtml = approved.length
      ? approved
          .map(
            (e) => `
          <div class="reg-entry">
            <div class="reg-entry-head">
              <strong>${esc(e.country)} (${esc(e.authority)})</strong>
              <span class="badge badge-generic">APPROVED / USED</span>
            </div>
            <div class="sub-meta"><strong>${esc(e.ingredient)}:</strong> ${esc(e.reason)}</div>
          </div>`
          )
          .join("")
      : '<div class="empty-state">Not approved for marketing in the reference jurisdictions.</div>';

    bodyEl.innerHTML = `
      <div class="reg-summary-list">${summaryHtml}</div>
      <div class="reg-grid">
        <div class="reg-col reg-col-banned">
          <h4>Banned or Restricted Countries (${banned.length})</h4>
          <div class="reg-entry-list">${bannedHtml}</div>
        </div>
        <div class="reg-col reg-col-approved">
          <h4>Approved / Used Countries (${approved.length})</h4>
          <div class="reg-entry-list">${approvedHtml}</div>
        </div>
      </div>
      <p class="reg-disclaimer">${esc(reg.disclaimer || "")}</p>`;
  }

  function renderRecommendation(data) {
    document.getElementById("lookup-speed-badge").textContent = `Lookup: ${data.lookup_time_ms.toFixed(3)} ms`;
    document.getElementById("resolved-query-label").textContent = data.composition_signature
      ? `Query: ${data.query} → ${data.composition_signature}`
      : `No matching salt profile found for "${data.query}"`;
    document.getElementById("resolved-salt-hash").textContent = `hash: ${data.salt_hash || "—"}`;

    const pillsEl = document.getElementById("ingredient-pills");
    if (data.ingredients && data.ingredients.length) {
      pillsEl.innerHTML = data.ingredients
        .map(
          (ing) => `
        <div class="salt-pill">
          <strong>${esc(ing.name)}</strong>
          <span>${ing.dosage_mg} ${esc(ing.unit)}</span>
        </div>`
        )
        .join("");
    } else {
      pillsEl.innerHTML = '<div class="empty-state">No active ingredients extracted.</div>';
    }

    const summaryEl = document.getElementById("profile-summary");
    summaryEl.innerHTML = data.reference_unit_price !== null
      ? `<div><strong>Reference Unit Price:</strong> ₹${data.reference_unit_price.toFixed(2)} / tablet</div>
         <div><strong>Equivalents Found:</strong> ${data.substitutes.length}</div>`
      : `<div>Try searching a brand name like <code>Dolo 650</code> or salt formula like <code>Paracetamol 500mg + Caffeine 30mg</code>.</div>`;

    const subsEl = document.getElementById("substitutes-list");
    if (!data.substitutes || !data.substitutes.length) {
      subsEl.innerHTML = '<div class="empty-state">No substitutes found for this query.</div>';
    } else {
      subsEl.innerHTML = data.substitutes
        .map((sub, idx) => {
          const isBest = idx === 0 && sub.savings_pct > 0;
          const savClass = sub.savings_pct >= 0 ? "savings-pos" : "savings-neg";
          const savLabel =
            sub.savings_pct >= 0
              ? `Save ${sub.savings_pct.toFixed(1)}% (₹${sub.savings_per_unit.toFixed(2)}/unit)`
              : `+${Math.abs(sub.savings_pct).toFixed(1)}% costlier`;
          return `
            <div class="sub-item ${isBest ? "best-choice" : ""}">
              <div>
                <div class="sub-title-row">
                  <strong>${idx + 1}. ${esc(sub.brand_name)}</strong>
                  <span class="badge ${sub.is_generic ? "badge-generic" : "badge-branded"}">
                    ${sub.is_generic ? "Generic" : "Branded"}
                  </span>
                  <span class="badge badge-info">${esc(sub.pharmacy_name)}</span>
                </div>
                <div class="sub-meta">
                  SKU: <code>${esc(sub.sku_id)}</code> · MRP ₹${sub.mrp.toFixed(2)} / ${sub.pack_size} units · ₹${sub.price_per_mg.toFixed(5)}/mg
                </div>
              </div>
              <div class="sub-price-col">
                <div class="sub-unit-price">₹${sub.unit_price.toFixed(2)}<span class="sub-meta">/unit</span></div>
                <span class="savings-pill ${savClass}">${savLabel}</span>
              </div>
            </div>`;
        })
        .join("");
    }

    // Render regulatory status block inside Substitute Finder
    renderRegulatoryBlock(
      data.regulatory_status,
      document.getElementById("finder-reg-badge"),
      document.getElementById("finder-reg-body"),
      document.getElementById("finder-reg-summary")
    );

    const matrixWrap = document.getElementById("savings-matrix-wrap");
    if (!data.savings_matrix) {
      matrixWrap.innerHTML = '<div class="empty-state">Pairwise matrix unavailable for this query.</div>';
      return;
    }

    const { labels, matrix } = data.savings_matrix;
    matrixWrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Switch From \ To</th>
            ${labels.map((lbl) => `<th>${esc(lbl)}</th>`).join("")}
          </tr>
        </thead>
        <tbody>
          ${matrix
            .map(
              (row, i) => `
            <tr>
              <td><strong>${esc(labels[i])}</strong></td>
              ${row
                .map((val) => {
                  const bg =
                    val > 40
                      ? "rgba(5, 150, 105, 0.22)"
                      : val > 0
                        ? "rgba(5, 150, 105, 0.1)"
                        : val < 0
                          ? "rgba(185, 28, 28, 0.09)"
                          : "#f8fafc";
                  return `<td class="matrix-cell" style="background:${bg}">${val.toFixed(1)}%</td>`;
                })
                .join("")}
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;
  }

  async function runSearch(queryText) {
    const q = queryText.trim();
    if (!q) return;
    state.activeQuery = q;
    const topK = document.getElementById("top-k-select").value;
    const data = await apiGet(`/api/recommend?q=${encodeURIComponent(q)}&top_k=${topK}`);
    renderRecommendation(data);
  }

  async function loadCatalog() {
    const pharmacy = document.getElementById("filter-pharmacy").value;
    const therClass = document.getElementById("filter-class").value;
    const kind = document.getElementById("filter-kind").value;
    const search = document.getElementById("catalog-search").value;

    const params = new URLSearchParams({
      pharmacy,
      therapeutic_class: therClass,
      kind,
      search,
    });
    const data = await apiGet(`/api/catalog?${params.toString()}`);

    // Populate facet dropdowns once if empty
    const pharmSelect = document.getElementById("filter-pharmacy");
    if (pharmSelect.options.length <= 1) {
      data.facets.pharmacies.forEach((p) => {
        pharmSelect.add(new Option(p, p));
      });
    }
    const classSelect = document.getElementById("filter-class");
    if (classSelect.options.length <= 1) {
      data.facets.therapeutic_classes.forEach((c) => {
        classSelect.add(new Option(c, c));
      });
    }

    document.getElementById("catalog-count-label").textContent = `Showing ${data.total} catalog listings`;
    document.getElementById("catalog-table-wrap").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>SKU</th>
            <th>Brand</th>
            <th>Pharmacy</th>
            <th>Type</th>
            <th>Global Status</th>
            <th>Raw Composition</th>
            <th>Normalized Signature</th>
            <th>MRP</th>
            <th>Unit</th>
            <th>Price/mg</th>
          </tr>
        </thead>
        <tbody>
          ${data.items
            .map((item) => {
              const bannedList = item.banned_countries || [];
              const regText = bannedList.length
                ? `Banned in ${bannedList.slice(0, 2).join(", ")}${bannedList.length > 2 ? ` +${bannedList.length - 2}` : ""}`
                : item.regulatory_overall || "Approved";
              return `
            <tr class="clickable-row catalog-row" data-brand="${esc(item.brand_name)}">
              <td><code>${esc(item.sku_id)}</code></td>
              <td><strong>${esc(item.brand_name)}</strong></td>
              <td>${esc(item.pharmacy_name)}</td>
              <td><span class="badge ${item.is_generic ? "badge-generic" : "badge-branded"}">${item.is_generic ? "Generic" : "Branded"}</span></td>
              <td><span class="${statusBadgeClass(item.regulatory_overall)}">${esc(regText)}</span></td>
              <td>${esc(item.raw_composition)}</td>
              <td><code>${esc(item.composition_signature)}</code></td>
              <td>₹${item.mrp.toFixed(2)} (${item.pack_size})</td>
              <td>₹${item.unit_price.toFixed(2)}</td>
              <td>₹${item.price_per_mg.toFixed(5)}</td>
            </tr>`;
            })
            .join("")}
        </tbody>
      </table>`;

    document.querySelectorAll("#catalog-table-wrap tr.catalog-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        const brand = tr.dataset.brand;
        document.getElementById("search-input").value = brand;
        switchTab("finder");
        runSearch(brand);
      });
    });
  }

  async function runParserLab(composition) {
    const data = await apiPost("/api/parse", { composition });
    const outEl = document.getElementById("parser-output");
    if (!data.ingredients.length) {
      outEl.innerHTML = '<div class="empty-state">No salt-dosage pairs matched the regex pattern.</div>';
      return;
    }
    outEl.innerHTML = `
      <div class="pill-row">
        ${data.ingredients
          .map(
            (ing) => `
          <div class="salt-pill">
            <strong>${esc(ing.name)}</strong>
            <span>${ing.dosage_mg} ${esc(ing.unit)}</span>
          </div>`
          )
          .join("")}
      </div>
      <p class="muted">
        Canonical Signature: <code>${esc(data.composition_signature)}</code> ·
        Salt Hash: <code>${esc(data.salt_hash)}</code> ·
        Matching Catalog SKUs: <strong>${data.matching_skus.length}</strong>
      </p>`;
  }

  async function runRegulatorySearch(queryText) {
    const q = queryText.trim();
    if (!q) return;
    const data = await apiGet(`/api/regulatory?q=${encodeURIComponent(q)}`);
    renderRegulatoryBlock(
      data,
      document.getElementById("reg-status-badge"),
      document.getElementById("reg-detail-body")
    );
  }

  async function loadNotableRegulatory() {
    const data = await apiGet("/api/regulatory/notable");
    const rows = data.notable || [];
    document.getElementById("reg-notable-table").innerHTML = `
      <table>
        <thead>
          <tr>
            <th>Active Ingredient</th>
            <th>Banned Countries</th>
            <th>Restricted Countries</th>
            <th>Approved / Used Countries</th>
          </tr>
        </thead>
        <tbody>
          ${rows
            .map(
              (r) => `
            <tr class="clickable-row" data-ing="${esc(r.ingredient)}">
              <td><strong style="text-transform:capitalize">${esc(r.ingredient)}</strong></td>
              <td>${r.banned_countries.length ? esc(r.banned_countries.join(", ")) : "—"}</td>
              <td>${r.restricted_countries.length ? esc(r.restricted_countries.join(", ")) : "—"}</td>
              <td>${r.approved_countries.length ? esc(r.approved_countries.join(", ")) : "None in DB"}</td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>`;

    document.querySelectorAll("#reg-notable-table tr.clickable-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        const ing = tr.dataset.ing;
        document.getElementById("reg-search-input").value = ing;
        runRegulatorySearch(ing);
      });
    });
  }

  async function init() {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });

    document.getElementById("search-form").addEventListener("submit", (e) => {
      e.preventDefault();
      runSearch(document.getElementById("search-input").value);
    });

    document.getElementById("top-k-select").addEventListener("change", () => {
      runSearch(state.activeQuery);
    });

    document.getElementById("parser-form").addEventListener("submit", (e) => {
      e.preventDefault();
      runParserLab(document.getElementById("parser-input").value);
    });

    document.getElementById("reg-search-form").addEventListener("submit", (e) => {
      e.preventDefault();
      runRegulatorySearch(document.getElementById("reg-search-input").value);
    });

    document.querySelectorAll(".reg-chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("reg-search-input").value = btn.dataset.q;
        runRegulatorySearch(btn.dataset.q);
      });
    });

    document.querySelectorAll(".parser-preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("parser-input").value = btn.dataset.comp;
        runParserLab(btn.dataset.comp);
      });
    });

    ["filter-pharmacy", "filter-class", "filter-kind"].forEach((id) => {
      document.getElementById(id).addEventListener("change", loadCatalog);
    });
    document.getElementById("catalog-search").addEventListener("input", loadCatalog);

    document.getElementById("recrawl-btn").addEventListener("click", async () => {
      const btn = document.getElementById("recrawl-btn");
      btn.disabled = true;
      btn.textContent = "Crawling Pharmacies...";
      try {
        const refreshed = await apiPost("/api/crawl");
        renderOverview(refreshed);
        await runSearch(state.activeQuery);
        await loadCatalog();
        showToast(`Crawl complete — saved ${refreshed.snapshot.version} (${refreshed.snapshot.total_listings} SKUs).`);
      } catch (err) {
        showToast(`Crawl failed: ${err.message}`);
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<span class="btn-dot" aria-hidden="true"></span>Run Multi-Pharmacy Crawl';
      }
    });

    const overview = await apiGet("/api/overview");
    renderOverview(overview);
    document.getElementById("search-input").value = state.activeQuery;
    await runSearch(state.activeQuery);
    await loadCatalog();
    await runParserLab(document.getElementById("parser-input").value);
    await loadNotableRegulatory();
    await runRegulatorySearch(document.getElementById("reg-search-input").value);
  }

  window.addEventListener("DOMContentLoaded", () => {
    init().catch((err) => {
      console.error(err);
      showToast(`Initialization error: ${err.message}`);
    });
  });
})();
