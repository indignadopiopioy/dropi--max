const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const money = n => "$" + Math.round(n).toLocaleString("es-MX") + " MXN";
const api = (p, o) => fetch(p, o).then(r => r.json());
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let chatHistory = [];

// barra inferior en el teléfono = misma navegación que la barra lateral
$(".tabbar").innerHTML = $(".rail nav").innerHTML;
document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => go(b.dataset.view));
$("#reload").onclick = async () => { await api("/api/recargar", {method: "POST"}); go(current); };

let current = "inicio";
function go(v) {
  current = v;
  document.querySelectorAll("[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  (VIEWS[v] || VIEWS.inicio)();
}

async function header() {
  const s = await api("/api/resumen");
  const el = $("#source");
  el.textContent = s.label; el.classList.toggle("demo", s.source === "demo");
  $("#clock").textContent = "Datos al " + s.as_of.replace("T", " ") + " · refresco cada " + s.refresh_min + " min";
  return s;
}

const VIEWS = {
  async inicio() {
    const s = await header();
    const [sem, radar] = await Promise.all([api("/api/semaforo"), api("/api/radar")]);
    const maxc = Math.max(...s.groups.map(g => g.count));
    const red = sem.filter(r => r.level === "rojo").length, yel = sem.filter(r => r.level === "amarillo").length;
    view.innerHTML = `
      <h2>Hola 👋 así va tu operación</h2><p class="sub">${esc(s.notes)}</p>
      <div class="grid k4">
        <div class="card kpi"><div class="n o">${s.delivery_rate ?? "—"} %</div><div class="l">Tasa de entrega (${s.delivered} de ${s.closed} cerrados)</div></div>
        <div class="card kpi"><div class="n">${s.open}</div><div class="l">Pedidos abiertos · ${money(s.open_money)}</div></div>
        <div class="card kpi"><div class="n">${sem.length}</div><div class="l">Por confirmar · <span class="tag rojo">${red} rojos</span> <span class="tag amarillo">${yel} amarillos</span></div></div>
        <div class="card kpi"><div class="n">${radar.length}</div><div class="l">Fuera de plazo · ${s.duplicates} duplicados</div></div>
      </div>
      <div class="grid two" style="margin-top:14px">
        <div class="card"><b>Pedidos por grupo</b>
          ${s.groups.map(g => `<div class="bar"><span class="lab">${g.label}</span><span class="track"><span class="fill" style="width:${100*g.count/maxc}%"></span></span><span class="val">${g.count}</span></div>`).join("")}
          <p class="note">225 estados de Dropi agrupados en 10 grupos con acción.</p></div>
        <div class="card"><b>Atiende primero</b><div class="list">
          ${radar.slice(0, 6).map(rowRadar).join("") || "<p class='muted'>Nada fuera de plazo.</p>"}</div>
          <button class="chip" onclick="go('radar')">Ver todos →</button></div>
      </div>`;
  },

  async semaforo() {
    await header();
    const rows = await api("/api/semaforo");
    let filter = "todos";
    const draw = () => {
      const list = rows.filter(r => filter === "todos" || r.level === filter);
      view.innerHTML = `<h2>Semáforo antes de confirmar</h2>
        <p class="sub">Cruza la huella del comprador en Dropi, su historial en tu cuenta, la entrega de su zona y los duplicados.</p>
        <div class="chips">${["todos","rojo","amarillo","verde"].map(f => `<button class="chip ${f===filter?"on":""}" data-f="${f}">${f[0].toUpperCase()+f.slice(1)} (${f==="todos"?rows.length:rows.filter(r=>r.level===f).length})</button>`).join("")}</div>
        <div class="card list">${list.map(r => `
          <div class="row"><div class="av dot-${r.level}">${r.order_id.slice(-3)}</div>
            <div class="main"><div class="t1">Pedido ${r.order_id} · ${esc(r.city)} <span class="muted">(${esc(r.state)})</span></div>
              <div class="t2">${esc(r.carrier)} · ${money(r.total)} · hace ${r.age_days} días · ${esc(r.status)}</div>
              <ul class="reasons">${r.reasons.map(x => `<li>${esc(x)}</li>`).join("")}</ul>
              ${r.carrier_tip ? `<div class="tip">💡 ${esc(r.carrier_tip)}</div>` : ""}</div>
            <span class="tag ${r.level}">${esc(r.action)}</span></div>`).join("") || "<p class='muted'>Sin pedidos.</p>"}</div>`;
      view.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { filter = b.dataset.f; draw(); });
    };
    draw();
  },

  async radar() {
    await header();
    const rows = await api("/api/radar");
    const dups = await api("/api/duplicados");
    view.innerHTML = `<h2>Pedidos parados</h2><p class="sub">Abiertos que pasaron su plazo, ordenados por urgencia y dinero. ${rows.length} pedidos · ${money(rows.reduce((a, r) => a + r.total, 0))}</p>
      <div class="grid two"><div class="card list">${rows.map(rowRadar).join("")}</div>
      <div class="card"><b>Posibles duplicados (mismo comprador, menos de 48 h)</b>
        <table><tr><th>Pedidos</th><th>Estados</th><th>Horas</th></tr>
        ${dups.map(d => `<tr><td>${d.orders.join(" / ")}</td><td>${d.statuses.join(" / ")}</td><td>${d.hours_apart}</td></tr>`).join("")}</table>
        <p class="note">El comprador se identifica con una clave anónima, nunca con su teléfono.</p></div></div>`;
  },

  async mapa() {
    await header();
    const z = await api("/api/mapa?minimo=5");
    const color = r => r >= 80 ? "#18A957" : r >= 65 ? "#F2B705" : "#E5484D";
    view.innerHTML = `<h2>Mapa de entregas</h2><p class="sub">Dónde entregas más y con qué transportadora. ${esc(z.note)}</p>
      <div class="grid two"><div class="card"><div id="map"></div></div>
      <div class="card"><b>Por transportadora</b>${table(z.carriers)}<br><b>Por estado</b>${table(z.states)}</div></div>
      <div class="card" style="margin-top:14px"><b>Estado + transportadora</b>${table(z.state_carrier)}</div>`;
    if (window.L) {
      const map = L.map("map").setView([23.6, -102.5], 5);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {attribution: "© OpenStreetMap"}).addTo(map);
      z.states.filter(s => s.latlon).forEach(s => L.circleMarker(s.latlon, {radius: 8 + Math.sqrt(s.closed) * 3, color: color(s.rate), fillOpacity: .55})
        .bindPopup(`<b>${s.name}</b><br>${s.rate} % entregado<br>${s.delivered} de ${s.closed} cerrados`).addTo(map));
    }
    function table(rows) {
      return `<table><tr><th>Nombre</th><th>Entrega</th><th>Cerrados</th></tr>${rows.map(r => `<tr><td>${esc(r.name)}</td><td class="rate" style="color:${color(r.rate)}">${r.rate} %</td><td>${r.closed}</td></tr>`).join("")}</table>`;
    }
  },

  async direccion() {
    await header();
    view.innerHTML = `<h2>Verificar dirección</h2>
      <p class="sub">CP comprobado por colonia con el catálogo postal oficial (SEPOMEX en México), cobertura de Dropi, ubicación con Google Maps u OpenStreetMap y agencia más cercana. Solo se usa CP, colonia y municipio.</p>
      <div class="card"><form class="addr">
        <input name="cp" placeholder="CP" value="64000"><input name="colonia" placeholder="Colonia" value="Monterrey Centro">
        <input name="municipio" placeholder="Municipio" value="Monterrey"><select name="pais"><option>MX</option><option>EC</option></select>
        <button class="btn">Verificar</button></form><div class="result" id="res"></div></div>`;
    $("form.addr").onsubmit = async e => {
      e.preventDefault();
      const q = new URLSearchParams(new FormData(e.target));
      $("#res").innerHTML = "<p class='muted'>Verificando…</p>";
      const r = await api("/api/direccion?" + q);
      const lvl = {ok: "verde", revisar: "amarillo", error: "rojo"}[r.level];
      $("#res").innerHTML = `<span class="tag ${lvl}">${r.level.toUpperCase()}</span>
        <ul>${r.checks.map(c => `<li>${esc(c)}</li>`).join("")}</ul>
        ${r.suggestion ? `<div class="tip">💡 ${esc(r.suggestion)}</div>` : ""}
        ${r.geo ? `<p class="note">📍 ${esc(r.geo.label)} (${r.geo.provider})</p>` : "<p class='note'>Sin geolocalización (sin red o sin resultado).</p>"}
        <p class="note">🔒 ${esc(r.privacy)} · Fuente: ${esc(r.fuente)}</p>`;
    };
  },

  async impacto() {
    await header();
    const i = await api("/api/impacto");
    if (!i.available) { view.innerHTML = "<p>Sin pedidos cerrados todavía.</p>"; return; }
    view.innerHTML = `<h2>Impacto en pedidos entregados</h2><p class="sub">Observado vs. estimado, con la fórmula a la vista.</p>
      <div class="grid k4">
        <div class="card kpi"><div class="n o">${i.rate} %</div><div class="l">Entrega observada (${i.delivered}/${i.closed})</div></div>
        <div class="card kpi"><div class="n">${i.returns_per_100}</div><div class="l">Devoluciones por cada 100 cerrados</div></div>
        <div class="card kpi"><div class="n">${money(i.freight_per_100)}</div><div class="l">Flete de retorno por 100 (supuesto ${i.freight_assumption} MXN c/u)</div></div>
        <div class="card kpi"><div class="n">${i.returns}</div><div class="l">Devoluciones en la muestra</div></div></div>
      <h3>Escenarios (estimación, no medición)</h3>
      <div class="sc">${i.scenarios.map(s => `<div class="card"><div class="muted">${s.name} · rescate ${s.rescue_pct} %</div><div class="n">${s.new_rate} %</div><div class="muted">+${s.extra_per_100} entregas por 100 · ${money(s.freight_saved_per_100)} de flete evitado</div></div>`).join("")}</div>
      <p class="note">${esc(i.formula)} Se comprobará comparando pedidos atendidos con DROPI MAX contra pedidos no atendidos.</p>`;
  },

  async chat() {
    await header();
    view.innerHTML = `<div class="chat"><h2>Asistente DROPI MAX</h2>
      <div class="chips">${["¿Qué confirmo hoy?", "¿Qué está parado?", "¿Con qué transportadora mando a Monterrey?", "¿Dónde pongo la pauta?", "¿Hay pedidos duplicados?", "64000 Monterrey Centro, Monterrey"].map(q => `<button class="chip" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>
      <div class="msgs" id="msgs"><div class="msg bot">Hola, soy tu copiloto de Dropi. Pregúntame por tus pedidos, zonas, transportadoras o una dirección.</div></div>
      <form class="composer"><input id="q" placeholder="Escribe tu pregunta…" autocomplete="off"><button class="btn">Enviar</button></form></div>`;
    const send = async q => {
      if (!q.trim()) return;
      const box = $("#msgs");
      box.insertAdjacentHTML("beforeend", `<div class="msg me">${esc(q)}</div><div class="msg bot" id="typing">…</div>`);
      box.scrollTop = box.scrollHeight;
      const r = await api("/api/preguntar", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pregunta: q, historial: chatHistory})});
      chatHistory.push({role: "user", content: q}, {role: "assistant", content: r.answer});
      $("#typing").outerHTML = `<div class="msg bot">${esc(r.answer)}<span class="eng">${r.engine === "claude" ? "Claude + MCP de Dropi" : "Modo local (sin Claude)"}</span></div>`;
      box.scrollTop = box.scrollHeight;
    };
    view.querySelectorAll("[data-q]").forEach(b => b.onclick = () => send(b.dataset.q));
    $("form.composer").onsubmit = e => { e.preventDefault(); const q = $("#q").value; $("#q").value = ""; send(q); };
  },
};

function rowRadar(r) {
  const col = {novedad: "rojo", devolucion_transito: "rojo", error_guia: "rojo", ultima_milla: "o"}[r.group_key] || "n";
  return `<div class="row"><div class="av dot-${col}">${Math.round(r.age_days)}d</div>
    <div class="main"><div class="t1">Pedido ${r.order_id} · ${esc(r.group)}</div>
    <div class="t2">${esc(r.city)} · ${esc(r.carrier)} · ${money(r.total)} · ${esc(r.status)}</div>
    <div class="t2">👉 ${esc(r.action)}</div></div></div>`;
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
go(location.hash.slice(1) || "inicio");
setInterval(() => { if (["inicio", "semaforo", "radar"].includes(current)) go(current); }, 15 * 60 * 1000);
