/* GAA Odds Dashboard — main JS
   Handles all API calls, rendering, and real-time updates. */

"use strict";

// ── State ──────────────────────────────────────────────────────────────────
const state = {
  allOdds: [],
  allInjuries: [],
  allSocial: [],
  allPreviews: [],
  selectedMatchId: null,
  currentTab: "odds",
  currentOddsType: "moneyline",
  currentPlatform: "",
  oddsChart: null,
};

// ── DOM helpers ────────────────────────────────────────────────────────────
const $ = (id) => document.getElementById(id);
const show = (el) => el && el.classList.remove("d-none");
const hide = (el) => el && el.classList.add("d-none");

function formatTime(isoStr) {
  if (!isoStr) return "TBC";
  try {
    const d = new Date(isoStr);
    return d.toLocaleDateString("en-IE", { weekday: "short", month: "short", day: "numeric" })
      + " · " + d.toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" });
  } catch { return isoStr; }
}

function timeAgo(isoStr) {
  try {
    const diff = (Date.now() - new Date(isoStr).getTime()) / 1000;
    if (diff < 60) return "just now";
    if (diff < 3600) return Math.floor(diff / 60) + "m ago";
    if (diff < 86400) return Math.floor(diff / 3600) + "h ago";
    return Math.floor(diff / 86400) + "d ago";
  } catch { return ""; }
}

function fmtOdds(v) {
  return v && v > 1 ? parseFloat(v).toFixed(2) : "–";
}

function escHtml(str) {
  return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// ── API calls ──────────────────────────────────────────────────────────────
async function fetchJson(url) {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`${resp.status} ${resp.statusText}`);
  return resp.json();
}

async function loadAll() {
  try {
    const [odds, injuries, social] = await Promise.all([
      fetchJson("/api/odds/"),
      fetchJson("/api/injuries/"),
      fetchJson("/api/social/"),
    ]);
    state.allOdds = odds;
    state.allInjuries = injuries;
    state.allSocial = social;

    renderMatchList();
    renderCurrentTab();
    updateLastUpdated();
    hide($("loadingOverlay"));
  } catch (err) {
    console.error("Load error:", err);
    hide($("loadingOverlay"));
    showToast("Failed to load data. Retrying…", "danger");
  }
}

function updateLastUpdated() {
  const el = $("lastUpdated");
  if (el) el.textContent = "Updated " + new Date().toLocaleTimeString("en-IE");
}

// ── Sidebar match list ─────────────────────────────────────────────────────
function renderMatchList() {
  const container = $("matchList");
  if (!container) return;

  if (!state.allOdds.length) {
    container.innerHTML = '<div class="p-3 text-secondary small">No matches found.</div>';
    return;
  }

  container.innerHTML = state.allOdds.map((m) => `
    <div class="match-item ${m.match_id === state.selectedMatchId ? "active" : ""}"
         onclick="selectMatch('${m.match_id}')">
      <div class="match-competition">${escHtml(m.competition)}</div>
      <div class="match-teams">${escHtml(m.home_team)} <span class="text-secondary">vs</span> ${escHtml(m.away_team)}</div>
      <div class="match-meta">${formatTime(m.commence_time)}</div>
    </div>
  `).join("");
}

// ── Select a match ─────────────────────────────────────────────────────────
function selectMatch(matchId) {
  state.selectedMatchId = matchId;

  // Highlight sidebar
  document.querySelectorAll(".match-item").forEach((el) => {
    el.classList.toggle("active", el.onclick.toString().includes(`'${matchId}'`));
  });

  renderCurrentTab();
}

// ── Tab routing ────────────────────────────────────────────────────────────
function renderCurrentTab() {
  switch (state.currentTab) {
    case "odds":     renderOdds(); break;
    case "injuries": renderInjuries(); break;
    case "social":   renderSocial(); break;
    case "preview":  renderPreview(); break;
  }
}

// ── Tab nav ────────────────────────────────────────────────────────────────
document.querySelectorAll(".dash-tabs .nav-link").forEach((link) => {
  link.addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelectorAll(".dash-tabs .nav-link").forEach((l) => l.classList.remove("active"));
    link.classList.add("active");

    const tab = link.dataset.tab;
    state.currentTab = tab;

    document.querySelectorAll(".tab-pane").forEach((p) => p.classList.add("d-none"));
    show($(`tab-${tab}`));

    if (tab === "preview" && state.selectedMatchId) loadPreview(state.selectedMatchId);
    renderCurrentTab();
  });
});

// ── Odds type pills ────────────────────────────────────────────────────────
document.querySelectorAll("#oddsTypeTabs .nav-link").forEach((link) => {
  link.addEventListener("click", (e) => {
    e.preventDefault();
    document.querySelectorAll("#oddsTypeTabs .nav-link").forEach((l) => l.classList.remove("active"));
    link.classList.add("active");
    state.currentOddsType = link.dataset.otype;
    renderOddsTable();
  });
});

// ── ODDS rendering ─────────────────────────────────────────────────────────
function renderOdds() {
  const match = state.allOdds.find((m) => m.match_id === state.selectedMatchId);
  const header = $("oddsMatchHeader");
  const placeholder = $("oddsPlaceholder");
  const movementWrap = $("movementWrap");

  if (!match) {
    hide(header);
    show(placeholder);
    hide(movementWrap);
    return;
  }

  // Header
  show(header);
  hide(placeholder);
  $("oddsMatchTitle").textContent = `${match.home_team} vs ${match.away_team}`;
  $("oddsMatchMeta").textContent = `${match.competition} · ${formatTime(match.commence_time)}`;
  $("bestHome").textContent = fmtOdds(match.best_home);
  $("bestDraw").textContent = fmtOdds(match.best_draw);
  $("bestAway").textContent = fmtOdds(match.best_away);

  renderOddsTable(match);

  // Movement chart
  if (match.odds_movement && match.odds_movement.length > 1) {
    show(movementWrap);
    renderMovementChart(match);
  } else {
    hide(movementWrap);
  }
}

function renderOddsTable(match) {
  if (!match) match = state.allOdds.find((m) => m.match_id === state.selectedMatchId);
  if (!match) return;

  ["moneyline", "handicap", "totals"].forEach((t) => {
    const el = $(`${t}Table`);
    if (el) el.classList.add("d-none");
  });

  const wrap = $(`${state.currentOddsType}Table`);
  if (!wrap) return;
  wrap.classList.remove("d-none");

  if (state.currentOddsType === "moneyline") {
    wrap.innerHTML = renderMoneylineTable(match);
  } else if (state.currentOddsType === "handicap") {
    wrap.innerHTML = renderHandicapTable(match);
  } else {
    wrap.innerHTML = renderTotalsTable(match);
  }
}

function renderMoneylineTable(match) {
  if (!match.moneyline || !match.moneyline.length) {
    return '<div class="empty-state"><i class="fa fa-ban"></i>No 1X2 odds available</div>';
  }

  const bestH = match.best_home;
  const bestD = match.best_draw;
  const bestA = match.best_away;

  const rows = match.moneyline.map((b) => {
    const hBest = b.home === bestH ? "best-home" : "";
    const dBest = b.draw === bestD ? "best-draw" : "";
    const aBest = b.away === bestA ? "best-away" : "";
    const bmClass = b.bookmaker === "Paddy Power" ? "bm-paddy-power" : "bm-boylesports";

    return `
      <tr>
        <td>
          <span class="bookmaker-name ${bmClass}">${escHtml(b.bookmaker)}</span>
        </td>
        <td><span class="odds-pill ${hBest}">${fmtOdds(b.home)}</span></td>
        <td>${b.draw ? `<span class="odds-pill ${dBest}">${fmtOdds(b.draw)}</span>` : "<span class='text-secondary'>N/A</span>"}</td>
        <td><span class="odds-pill ${aBest}">${fmtOdds(b.away)}</span></td>
        <td class="text-secondary small">${timeAgo(b.last_updated)}</td>
      </tr>
    `;
  }).join("");

  return `
    <table class="odds-table">
      <thead>
        <tr>
          <th>Bookmaker</th>
          <th>${escHtml(match.home_team)}</th>
          <th>Draw</th>
          <th>${escHtml(match.away_team)}</th>
          <th>Updated</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="mt-2 small text-secondary">
      <i class="fa fa-star text-success me-1"></i>Highlighted odds = best available
    </div>
  `;
}

function renderHandicapTable(match) {
  if (!match.handicap || !match.handicap.length) {
    return '<div class="empty-state"><i class="fa fa-ban"></i>No handicap odds available</div>';
  }

  const rows = match.handicap.map((h) => {
    const hmSign = h.home_handicap > 0 ? "+" : "";
    const amSign = h.away_handicap > 0 ? "+" : "";
    const bmClass = h.bookmaker === "Paddy Power" ? "bm-paddy-power" : "bm-boylesports";
    return `
      <tr>
        <td><span class="bookmaker-name ${bmClass}">${escHtml(h.bookmaker)}</span></td>
        <td>
          <span class="text-secondary small">${hmSign}${h.home_handicap}</span>
          <span class="odds-pill ms-2">${fmtOdds(h.home_odds)}</span>
        </td>
        <td>
          <span class="text-secondary small">${amSign}${h.away_handicap}</span>
          <span class="odds-pill ms-2">${fmtOdds(h.away_odds)}</span>
        </td>
        <td class="text-secondary small">${timeAgo(h.last_updated)}</td>
      </tr>
    `;
  }).join("");

  return `
    <table class="odds-table">
      <thead>
        <tr>
          <th>Bookmaker</th>
          <th>${escHtml(match.home_team)} (Hcap)</th>
          <th>${escHtml(match.away_team)} (Hcap)</th>
          <th>Updated</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function renderTotalsTable(match) {
  if (!match.totals || !match.totals.length) {
    return '<div class="empty-state"><i class="fa fa-ban"></i>No totals odds available</div>';
  }

  const rows = match.totals.map((t) => {
    const bmClass = t.bookmaker === "Paddy Power" ? "bm-paddy-power" : "bm-boylesports";
    return `
      <tr>
        <td><span class="bookmaker-name ${bmClass}">${escHtml(t.bookmaker)}</span></td>
        <td class="text-secondary">${t.line}</td>
        <td><span class="odds-pill best-home">Over ${fmtOdds(t.over)}</span></td>
        <td><span class="odds-pill best-away">Under ${fmtOdds(t.under)}</span></td>
        <td class="text-secondary small">${timeAgo(t.last_updated)}</td>
      </tr>
    `;
  }).join("");

  return `
    <table class="odds-table">
      <thead>
        <tr>
          <th>Bookmaker</th>
          <th>Line</th>
          <th>Over</th>
          <th>Under</th>
          <th>Updated</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="mt-2 small text-secondary">
      <i class="fa fa-info-circle me-1"></i>Lines shown in points (GAA scoring units)
    </div>
  `;
}

// ── Odds movement chart ────────────────────────────────────────────────────
function renderMovementChart(match) {
  const ctx = $("oddsChart");
  if (!ctx) return;

  if (state.oddsChart) state.oddsChart.destroy();

  const labels = match.odds_movement.map((m) => {
    try { return new Date(m.timestamp).toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" }); }
    catch { return ""; }
  });

  state.oddsChart = new Chart(ctx, {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: match.home_team,
          data: match.odds_movement.map((m) => m.home),
          borderColor: "#22c55e",
          backgroundColor: "rgba(34,197,94,.1)",
          tension: 0.4,
          fill: false,
          pointRadius: 4,
        },
        {
          label: "Draw",
          data: match.odds_movement.map((m) => m.draw).filter(Boolean),
          borderColor: "#f59e0b",
          backgroundColor: "rgba(245,158,11,.1)",
          tension: 0.4,
          fill: false,
          pointRadius: 4,
        },
        {
          label: match.away_team,
          data: match.odds_movement.map((m) => m.away),
          borderColor: "#38bdf8",
          backgroundColor: "rgba(56,189,248,.1)",
          tension: 0.4,
          fill: false,
          pointRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: {
        legend: { labels: { color: "#7a8499", font: { size: 12 } } },
        tooltip: { mode: "index" },
      },
      scales: {
        x: { ticks: { color: "#7a8499" }, grid: { color: "#2a3040" } },
        y: { ticks: { color: "#7a8499" }, grid: { color: "#2a3040" } },
      },
    },
  });
}

// ── INJURIES rendering ─────────────────────────────────────────────────────
function renderInjuries(teamFilter, statusFilter) {
  const container = $("injuriesContainer");
  if (!container) return;

  const tf = teamFilter ?? $("injuryTeamFilter")?.value ?? "";
  const sf = statusFilter ?? $("injuryStatusFilter")?.value ?? "";

  let injuries = state.allInjuries;
  if (tf) injuries = injuries.filter((i) => i.team === tf);
  if (sf) injuries = injuries.filter((i) => i.status === sf);

  // Populate team filter
  const teamSelect = $("injuryTeamFilter");
  if (teamSelect && teamSelect.options.length <= 1) {
    const teams = [...new Set(state.allInjuries.map((i) => i.team))].sort();
    teams.forEach((t) => {
      const opt = document.createElement("option");
      opt.value = t;
      opt.textContent = t;
      teamSelect.appendChild(opt);
    });
  }

  if (!injuries.length) {
    container.innerHTML = `
      <div class="col-12">
        <div class="empty-state">
          <i class="fa fa-user-check"></i>
          No injury updates found for the selected filters.
        </div>
      </div>`;
    return;
  }

  container.innerHTML = injuries.map((inj) => `
    <div class="col-md-6 col-xl-4">
      <div class="injury-card">
        <div class="d-flex justify-content-between align-items-start mb-2">
          <div>
            <div class="player-name">${escHtml(inj.player_name)}</div>
            <div class="team-name">${escHtml(inj.team)}</div>
          </div>
          <span class="status-badge status-${escHtml(inj.status)}">${escHtml(inj.status)}</span>
        </div>
        <div class="d-flex gap-2 mb-2">
          <span class="injury-type-badge">${escHtml(inj.injury_type)}</span>
        </div>
        <p class="small text-secondary mb-2">${escHtml(inj.details)}</p>
        <div class="d-flex justify-content-between align-items-center">
          <a class="source-link" href="${escHtml(inj.source_url)}" target="_blank" rel="noopener">
            <i class="fa fa-external-link-alt me-1"></i>${escHtml(inj.source)}
          </a>
          <span class="text-secondary small">${timeAgo(inj.published_at)}</span>
        </div>
      </div>
    </div>
  `).join("");
}

// Exposed for HTML onchange
window.filterInjuries = function () {
  renderInjuries();
};

// ── SOCIAL rendering ───────────────────────────────────────────────────────
function renderSocial(searchTerm) {
  const container = $("socialContainer");
  if (!container) return;

  const term = (searchTerm ?? $("socialSearch")?.value ?? "").toLowerCase();
  let posts = state.allSocial;

  if (state.currentPlatform) {
    posts = posts.filter((p) => p.platform === state.currentPlatform);
  }
  if (term) {
    posts = posts.filter(
      (p) => p.content.toLowerCase().includes(term) ||
             (p.match_tags || []).some((t) => t.toLowerCase().includes(term)) ||
             p.author.toLowerCase().includes(term)
    );
  }

  if (!posts.length) {
    container.innerHTML = `<div class="empty-state"><i class="fab fa-reddit-alien"></i>No posts found.</div>`;
    return;
  }

  container.innerHTML = posts.map((p) => {
    const icon = p.platform === "reddit"
      ? `<i class="fab fa-reddit-alien platform-icon-reddit"></i>`
      : `<i class="fab fa-x-twitter platform-icon-twitter"></i>`;

    const tags = (p.match_tags || []).map((t) => `<span class="team-tag">${escHtml(t)}</span>`).join("");
    const sub = p.subreddit ? `<span>r/${escHtml(p.subreddit)}</span> ·` : "";
    const sentimentClass = `sentiment-${p.sentiment || "neutral"}`;
    const sentimentIcon = p.sentiment === "positive" ? "fa-arrow-up" :
                          p.sentiment === "negative" ? "fa-arrow-down" : "fa-minus";

    return `
      <div class="social-post">
        <div class="d-flex justify-content-between align-items-start">
          <div class="d-flex align-items-center gap-2">
            ${icon}
            <span class="author">@${escHtml(p.author)}</span>
            ${tags}
          </div>
          <i class="fa ${sentimentIcon} ${sentimentClass} small"></i>
        </div>
        <p class="content">${escHtml(p.content)}</p>
        <div class="meta">
          ${sub}
          <span><i class="fa fa-arrow-up me-1"></i>${p.upvotes.toLocaleString()}</span>
          <span><i class="fa fa-comment me-1"></i>${p.comments}</span>
          <span>${timeAgo(p.published_at)}</span>
          <a href="${escHtml(p.url)}" target="_blank" rel="noopener" class="ms-auto text-secondary text-decoration-none">
            <i class="fa fa-external-link-alt"></i>
          </a>
        </div>
      </div>
    `;
  }).join("");
}

window.filterSocial = function (term) {
  renderSocial(term);
};

// Platform filter buttons
document.querySelectorAll("#platformFilter button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#platformFilter button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.currentPlatform = btn.dataset.platform;
    renderSocial();
  });
});

// ── PREVIEW rendering ──────────────────────────────────────────────────────
async function loadPreview(matchId) {
  if (!matchId) return;
  try {
    const preview = await fetchJson(`/api/previews/${matchId}`);
    renderPreviewData(preview);
  } catch (err) {
    console.error("Preview load error:", err);
  }
}

function renderPreview() {
  const placeholder = $("previewPlaceholder");
  const content = $("previewContent");

  if (!state.selectedMatchId) {
    show(placeholder);
    hide(content);
    return;
  }

  loadPreview(state.selectedMatchId);
}

function renderPreviewData(p) {
  const placeholder = $("previewPlaceholder");
  const content = $("previewContent");
  hide(placeholder);
  show(content);

  // H2H
  const total = p.h2h_home_wins + p.h2h_draws + p.h2h_away_wins || 1;
  $("h2hHomeWins").textContent = `${p.h2h_home_wins}W`;
  $("h2hDraws").textContent = `${p.h2h_draws}D`;
  $("h2hAwayWins").textContent = `${p.h2h_away_wins}W`;
  $("h2hHomeName").textContent = p.home_team;
  $("h2hAwayName").textContent = p.away_team;
  $("h2hHomeBar").style.width = `${(p.h2h_home_wins / total) * 100}%`;
  $("h2hDrawBar").style.width = `${(p.h2h_draws / total) * 100}%`;
  $("h2hAwayBar").style.width = `${(p.h2h_away_wins / total) * 100}%`;

  $("h2hRecent").innerHTML = (p.h2h_recent || []).map((m) => `
    <div class="h2h-result">
      <span class="text-secondary">${m.date}</span>
      <span>${escHtml(m.home)} ${escHtml(m.home_score)} – ${escHtml(m.away_score)} ${escHtml(m.away)}</span>
      <span class="${m.winner === p.home_team ? "text-success" : m.winner === p.away_team ? "text-info" : "text-warning"}">
        ${escHtml(m.winner)}
      </span>
    </div>
  `).join("");

  // Form
  $("formHomeLabel").textContent = p.home_team;
  $("formAwayLabel").textContent = p.away_team;
  $("homeForm").innerHTML = (p.home_form || []).map((r) => `<span class="form-badge form-${r}">${r}</span>`).join("");
  $("awayForm").innerHTML = (p.away_form || []).map((r) => `<span class="form-badge form-${r}">${r}</span>`).join("");
  $("homeAvgScore").textContent = parseFloat(p.home_avg_score).toFixed(2);
  $("homeAvgName").textContent = p.home_team;
  $("awayAvgScore").textContent = parseFloat(p.away_avg_score).toFixed(2);
  $("awayAvgName").textContent = p.away_team;

  // Prediction
  $("predictionText").textContent = p.prediction;
  $("confidenceBar").style.width = `${p.confidence}%`;
  $("confidenceLabel").textContent = `${p.confidence}% confidence`;

  // Key battles
  $("keyBattles").innerHTML = (p.key_battles || []).map((b) => `<li class="mb-1">${escHtml(b)}</li>`).join("");

  // Analysis
  $("analysisText").textContent = p.analysis;
}

// ── Sidebar toggle ─────────────────────────────────────────────────────────
$("sidebarToggle").addEventListener("click", () => {
  $("sidebar").classList.toggle("collapsed");
});

// ── Global search ──────────────────────────────────────────────────────────
window.doSearch = function () {
  const q = $("globalSearch").value.trim().toLowerCase();
  if (!q) return;

  // Switch to social tab and filter
  const socialTab = document.querySelector('[data-tab="social"]');
  if (socialTab) socialTab.click();

  const socialInput = $("socialSearch");
  if (socialInput) { socialInput.value = q; filterSocial(q); }
};

$("globalSearch").addEventListener("keydown", (e) => {
  if (e.key === "Enter") window.doSearch();
});

// ── Auto-refresh ───────────────────────────────────────────────────────────
function scheduleRefresh() {
  setTimeout(async () => {
    await loadAll();
    scheduleRefresh();
  }, REFRESH_INTERVAL);
}

// ── Init ───────────────────────────────────────────────────────────────────
(async function init() {
  // Show odds tab by default
  show($("tab-odds"));

  await loadAll();
  scheduleRefresh();
})();
