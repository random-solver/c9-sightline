const teamSelect = document.getElementById('teamSelect');
const mapSelect = document.getElementById('mapSelect');
const sideSelect = document.getElementById('sideSelect');
const tierSelect = document.getElementById('tierSelect');
const windowSelect = document.getElementById('windowSelect');
const playerSelect = document.getElementById('playerSelect');
const gridFileInput = document.getElementById('gridFileInput');
const canvas = document.getElementById('heatmapCanvas');
const ctx = canvas.getContext('2d');

let dataset = null;
let activeLayer = 'combined';

const MAP_ZONES = {
  Ascent: [
    { label: 'B Main / Lane', x: 0.22, y: 0.40 },
    { label: 'Mid Catwalk / Market', x: 0.50, y: 0.48 },
    { label: 'A Main / Tree', x: 0.75, y: 0.37 },
  ],
  Haven: [
    { label: 'A Short / Lobby', x: 0.22, y: 0.38 },
    { label: 'Mid Window', x: 0.50, y: 0.45 },
    { label: 'C Long / Garage', x: 0.80, y: 0.36 },
  ],
  Bind: [
    { label: 'B Long / Hookah', x: 0.28, y: 0.35 },
    { label: 'Showers / A Short', x: 0.72, y: 0.38 },
    { label: 'A Lamps', x: 0.71, y: 0.52 },
  ],
  Lotus: [
    { label: 'A Rubble', x: 0.20, y: 0.35 },
    { label: 'B Main', x: 0.50, y: 0.42 },
    { label: 'C Mound / Waterfall', x: 0.80, y: 0.45 },
  ],
};

function populateSelectors() {
  const teams = [...new Set(dataset.matchups.map((m) => m.team))];
  teamSelect.innerHTML = teams.map((t) => `<option value="${t}">${t}</option>`).join('');
  updateMapOptions();
}

function updateMapOptions() {
  const selectedTeam = teamSelect.value;
  const maps = [...new Set(dataset.matchups.filter((m) => m.team === selectedTeam).map((m) => m.map))];
  mapSelect.innerHTML = maps.map((m) => `<option value="${m}">${m}</option>`).join('');
  updatePlayerOptions();
}

function currentMatchup() {
  return dataset.matchups.find((m) => m.team === teamSelect.value && m.map === mapSelect.value) || dataset.matchups[0];
}

function updatePlayerOptions() {
  const m = currentMatchup();
  if (!m) return;
  const players = [...new Set([...m.utility_events.map((e) => e.player), ...m.operator_events.map((e) => e.player)])];
  playerSelect.innerHTML = '<option value="ALL">All Players</option>' + players.map((p) => `<option value="${p}">${p}</option>`).join('');
  render();
}

function filterEvents(list, isOp) {
  const side = sideSelect.value;
  const tier = tierSelect.value;
  const win = windowSelect.value;
  const player = playerSelect.value;
  return list.filter((ev) => {
    if (side !== 'ALL' && ev.side !== side) return false;
    if (!isOp && tier !== 'ALL' && ev.tier !== tier) return false;
    if (win !== 'ALL' && ev.window !== win) return false;
    if (player !== 'ALL' && ev.player !== player) return false;
    return true;
  });
}

function drawHeatmap(matchup, utilEvents, opEvents) {
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Blueprint tactical grid
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.12)';
  ctx.lineWidth = 1;
  for (let i = 1; i < 12; i++) {
    ctx.beginPath();
    ctx.moveTo((w / 12) * i, 0);
    ctx.lineTo((w / 12) * i, h);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, (h / 12) * i);
    ctx.lineTo(w, (h / 12) * i);
    ctx.stroke();
  }

  // Site / lane guide boxes
  ctx.strokeStyle = 'rgba(0, 174, 239, 0.22)';
  ctx.strokeRect(24, 30, w * 0.27, h - 60);
  ctx.strokeRect(w * 0.36, 44, w * 0.28, h - 88);
  ctx.strokeRect(w * 0.69, 30, w * 0.27, h - 60);

  // Density gradient for utility
  if (activeLayer !== 'operator') {
    for (const ev of utilEvents) {
      const cx = ev.x * w;
      const cy = ev.y * h;
      const grad = ctx.createRadialGradient(cx, cy, 2, cx, cy, 34);
      const col = ev.tier === 'Placeable' ? '0, 174, 239' : '34, 197, 94';
      grad.addColorStop(0, `rgba(${col}, 0.34)`);
      grad.addColorStop(1, `rgba(${col}, 0)`);
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, 34, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // Operator sightline markers
  if (activeLayer !== 'utility') {
    for (const op of opEvents) {
      const cx = op.x * w;
      const cy = op.y * h;
      ctx.fillStyle = op.stance === 'aggressive_forward' ? 'rgba(239, 68, 68, 0.85)' : 'rgba(249, 115, 22, 0.78)';
      ctx.beginPath();
      ctx.arc(cx, cy, 5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // Map callouts
  ctx.font = '600 12px sans-serif';
  const zones = MAP_ZONES[matchup.map] || MAP_ZONES.Ascent;
  for (const z of zones) {
    const zx = z.x * w;
    const zy = z.y * h;
    ctx.fillStyle = 'rgba(7, 11, 20, 0.82)';
    ctx.fillRect(zx - 55, zy - 12, 118, 22);
    ctx.fillStyle = '#e2e8f0';
    ctx.fillText(z.label, zx - 48, zy + 3);
  }
}

function render() {
  const m = currentMatchup();
  if (!m) return;

  const utilEvents = filterEvents(m.utility_events, false);
  const opEvents = filterEvents(m.operator_events, true);

  document.getElementById('kpiRounds').textContent = `${m.rounds_analyzed} rounds`;
  document.getElementById('kpiSubMap').textContent = `${m.team} · ${m.map}`;
  document.getElementById('kpiPlaceable').textContent = m.early_placeable_evidence;
  document.getElementById('kpiPlaceableCI').textContent =
    `95% Wilson CI: [${(m.early_placeable_ci95[0] * 100).toFixed(1)}%, ${(m.early_placeable_ci95[1] * 100).toFixed(1)}%]`;

  const wrDelta = ((m.win_rate_with_op - m.win_rate_without_op) * 100).toFixed(1);
  document.getElementById('kpiOpWin').textContent = `${(m.win_rate_with_op * 100).toFixed(0)}% WR (+${wrDelta}%)`;
  document.getElementById('kpiOpSub').textContent =
    `${m.primary_op_player}: ${m.operator_aggressive_hits}/${m.operator_rounds} aggressive 0–20s`;

  document.getElementById('kpiEvents').textContent = `${utilEvents.length} util · ${opEvents.length} Op`;
  document.getElementById('kpiZoneTop').textContent = `Primary hot-zone: ${m.top_placeable_zone}`;

  drawHeatmap(m, utilEvents, opEvents);

  document.getElementById('antiStratList').innerHTML = m.anti_strats.length
    ? m.anti_strats
        .map(
          (rec) => `
          <div class="item-box ${rec.type === 'SELF_SCOUT_ALERT' ? 'self-alert' : ''}">
            <div class="item-top">
              <span>${rec.title}</span>
              <span class="pill-mini">${rec.type}</span>
            </div>
            <div class="subtitle"><strong>Evidence:</strong> ${rec.evidence}</div>
            <div style="margin-top:4px">${rec.action}</div>
          </div>`
        )
        .join('')
    : '<div class="item-box subtitle">No major predictable triggers flagged for current sample.</div>';

  // Player summary
  const byPlayer = new Map();
  for (const ev of utilEvents) {
    if (!byPlayer.has(ev.player)) byPlayer.set(ev.player, { agent: ev.agent, util: 0, op: 0, topZone: ev.zone });
    byPlayer.get(ev.player).util += 1;
  }
  for (const op of opEvents) {
    if (!byPlayer.has(op.player)) byPlayer.set(op.player, { agent: op.agent, util: 0, op: 0, topZone: op.zone });
    byPlayer.get(op.player).op += 1;
  }

  document.getElementById('playerBreakdown').innerHTML = [...byPlayer.entries()]
    .map(
      ([player, stats]) => `
        <div class="item-box">
          <div class="item-top">
            <span>${player} (${stats.agent})</span>
            <span>${stats.util} util · ${stats.op} Op</span>
          </div>
          <div class="subtitle">Frequent zone: ${stats.topZone}</div>
        </div>`
    )
    .join('') || '<div class="item-box subtitle">No events match current filter combination.</div>';
}

async function init() {
  const res = await fetch('./data/demo_aggregates.json');
  dataset = await res.json();
  populateSelectors();
}

teamSelect.addEventListener('change', updateMapOptions);
mapSelect.addEventListener('change', updatePlayerOptions);
sideSelect.addEventListener('change', render);
tierSelect.addEventListener('change', render);
windowSelect.addEventListener('change', render);
playerSelect.addEventListener('change', render);

for (const btn of document.querySelectorAll('.layer-btn')) {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.layer-btn').forEach((b) => b.classList.remove('active'));
    btn.classList.add('active');
    activeLayer = btn.dataset.layer;
    render();
  });
}

gridFileInput.addEventListener('change', async (ev) => {
  const file = ev.target.files?.[0];
  if (!file) return;
  const parsed = JSON.parse(await file.text());
  if (!Array.isArray(parsed.matchups)) return;
  dataset = parsed;
  document.getElementById('sourceTag').textContent = `Local Aggregate Loaded (${file.name})`;
  populateSelectors();
});

init();
