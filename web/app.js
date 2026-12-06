const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
let CUENTA = localStorage.getItem("cuenta") || "", MONEDA = "MXN";
const money = n => "$" + Math.round(n).toLocaleString("es-MX") + (MONEDA ? " " + MONEDA : "");
const withAcct = p => CUENTA && p.startsWith("/api/") ? p + (p.includes("?") ? "&" : "?") + "cuenta=" + encodeURIComponent(CUENTA) : p;
const api = (p, o) => fetch(withAcct(p), o).then(r => r.json());
api("/api/cuentas").then(cs => {
  const sel = $("#cuenta");
  if (!cs.some(c => c.id === CUENTA)) CUENTA = cs[0].id;
  sel.innerHTML = cs.map(c => `<option value="${c.id}" ${c.id === CUENTA ? "selected" : ""}>${c.bandera} ${esc(c.nombre)}${c.estado === "sin conectar" ? " · sin conectar" : ""}</option>`).join("");
  sel.style.display = cs.length > 1 ? "" : "none";
  sel.onchange = () => { CUENTA = sel.value; localStorage.setItem("cuenta", CUENTA); chatHistory = []; go(current); };
});
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
let chatHistory = [];

const TITLES = {inicio: "Inicio", chat: "Asistente IA", semaforo: "Confirmaciones", radar: "Seguimiento de pedidos", mapa: "Mapa de entregas", direccion: "Análisis de dirección", impacto: "Métricas e impacto", reclamos: "Pedidos reclamables", cobro: "Dinero por cobrar", productos: "Ganancia por producto", stock: "Stock y proveedores", horarios: "Mejores horas y días", catalogo: "Catálogo de Dropi", clientes: "Clientes que repiten", paqueterias: "Paquetería por costo y entrega"};
document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => go(b.dataset.view));
$("#reload").onclick = async () => { await api("/api/recargar", {method: "POST"}); go(current); };

let current = "inicio";
function go(v) {
  v = v.split("?")[0];
  current = v;
  document.querySelectorAll("[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === v));
  $("#title").textContent = TITLES[v] || "Inicio";
  document.body.classList.remove("menu-open");
  (VIEWS[v] || VIEWS.inicio)();
}

async function header() {
  const s = await api("/api/resumen");
  const el = $("#source");
  MONEDA = s.moneda || "";
  el.textContent = s.source === "demo" ? "DEMO SIMULADA" : s.source === "sin_conexion" ? "Cuenta sin conectar" : s.source === "mcp" ? (/reconectando/.test(s.label) ? "⟳ Reconectando sola · últimos datos" : s.total ? "● En vivo · MCP Dropi" : "Sin conexión al MCP") : "● Datos reales · sin datos personales"; el.title = s.label;
  el.classList.toggle("demo", s.source === "demo" || s.source === "sin_conexion" || (s.source === "mcp" && !s.total));
  if (!s.total) setTimeout(() => view.insertAdjacentHTML("afterbegin", `<div class="card empty"><b>${esc(s.label)}</b><p>${esc(s.notes)}</p></div>`), 0);
  $("#clock").textContent = "Datos al " + s.as_of.replace("T", " ") + " · se actualiza cada " + s.refresh_min + " min";
  api("/api/reclamables").then(r => { $("#recl-n").textContent = r.total; });
  api("/api/stock").then(r => { const n = $("#stock-n"); if (r.avisos.length) { n.textContent = r.avisos.length; n.hidden = false; } else n.hidden = true; });
  $("#who-sub").textContent = s.source === "demo" ? "Modo demo" : "Cuenta " + ({MX: "México", EC: "Ecuador"}[s.pais] || s.pais) + " · MCP Dropi";
  return s;
}

const VIEWS = {
  async inicio() {
    const s = await header();
    const [sem, radar] = await Promise.all([api("/api/semaforo"), api("/api/radar")]);
    const maxc = Math.max(...s.groups.map(g => g.count));
    api("/api/resumen_diario").then(r => { const el = $("#rd"); if (el) el.textContent = r.texto; });
    const red = sem.filter(r => r.level === "rojo").length, yel = sem.filter(r => r.level === "amarillo").length;
    view.innerHTML = `
      <p class="hello">¡Hola! 👋 Así va tu operación</p><p class="sub">${esc(s.notes)}</p>
      <details class="card rd"><summary><b>☀️ Resumen del día</b> <span class="muted small">· el mismo que te llega por Telegram a las 8 AM</span></summary><pre id="rd" class="small">cargando…</pre></details>
      <div class="grid k4">
        <div class="card kpi"><div class="ico g">✓</div><div><div class="n">${s.delivery_rate ?? "—"} %</div><div class="l">Tasa de entrega (${s.delivered} de ${s.closed} cerrados)</div></div></div>
        <div class="card kpi"><div class="ico b">📦</div><div><div class="n">${s.open}</div><div class="l">Abiertos · ${money(s.open_money)}</div></div></div>
        <div class="card kpi"><div class="ico">◉</div><div><div class="n">${sem.length}</div><div class="l">Por confirmar · <span class="tag rojo">${red}</span> <span class="tag amarillo">${yel}</span></div></div></div>
        <div class="card kpi"><div class="ico r">⏱</div><div><div class="n">${radar.length}</div><div class="l">Fuera de plazo · ${s.duplicates} duplicados</div></div></div>
      </div>
      <div class="grid two" style="margin-top:14px">
        <div class="card"><h3><span class="ic">▤</span>Pedidos por grupo</h3>
          ${s.groups.map(g => `<div class="bar"><span class="lab">${g.label}</span><span class="track"><span class="fill" style="width:${100*g.count/maxc}%"></span></span><span class="val">${g.count}</span></div>`).join("")}
          <p class="note">225 estados de Dropi agrupados en 10 grupos con acción.</p></div>
        <div class="card"><h3><span class="ic">⚡</span>Atiende primero</h3><div class="list">
          ${radar.slice(0, 6).map(r => rowRadar(r)).join("") || "<p class='muted'>Nada fuera de plazo.</p>"}</div>
          <button class="chip" onclick="go('radar')">Ver todos →</button></div>
      </div>`;
  },

  async semaforo() {
    await header();
    const rows = await api("/api/semaforo");
    let filter = "todos";
    const draw = () => {
      const list = rows.filter(r => filter === "todos" || r.level === filter);
      const names = {todos: "⚙ Todos", rojo: "🔴 Revisar", amarillo: "🟡 Llamar antes", verde: "🟢 Confirmar"};
      view.innerHTML = `<div class="tabs"><div class="wrap">${["todos","rojo","amarillo","verde"].map(f => `<button class="${f===filter?"on":""}" data-f="${f}">${names[f]} <span class="n">${f==="todos"?rows.length:rows.filter(r=>r.level===f).length}</span></button>`).join("")}</div></div>
        <p class="sub">Antes de confirmar se cruza la huella del comprador en Dropi, su historial en tu cuenta, la entrega de su zona y los duplicados.</p>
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

  async cobro() {
    await header();
    const c = await api("/api/cobro");
    const e = c.en_camino, pc = c.por_confirmar, pct = (a, b) => b ? Math.round(100 * a / b) : 0;
    view.innerHTML = `<div class="grid k4">
        <div class="card kpi"><div class="ico b">🚚</div><div><div class="n">${money(e.monto)}</div><div class="l">En camino · ${e.pedidos} pedidos</div></div></div>
        <div class="card kpi"><div class="ico g">💵</div><div><div class="n">${money(e.esperado)}</div><div class="l">Cobro esperado (${pct(e.esperado, e.monto)} %)</div></div></div>
        <div class="card kpi"><div class="ico r">⚠</div><div><div class="n">${money(e.monto - e.esperado)}</div><div class="l">En riesgo de devolución</div></div></div>
        <div class="card kpi"><div class="ico o">🕓</div><div><div class="n">${money(pc.monto)}</div><div class="l">Por confirmar · ${pc.pedidos} pedidos</div></div></div>
      </div>
      <div class="grid two">
        <div class="card"><h3><span class="ic">▤</span>Por etapa</h3>
          ${c.grupos.map(g => `<div class="bar"><span class="lab wide">${esc(g.label)} <span class="muted">· ${g.pedidos}</span></span>
            <span class="track"><span class="fill" style="width:${pct(g.monto, Math.max(...c.grupos.map(x => x.monto)))}%"><span class="fill2" style="width:${pct(g.esperado, g.monto)}%"></span></span></span>
            <span class="val wide">${money(g.esperado)}<small class="muted"> de ${money(g.monto)}</small></span></div>`).join("")}
          <h3 style="margin-top:18px"><span class="ic">⇄</span>Por paquetería</h3>
          ${c.paqueterias.map(g => `<div class="bar"><span class="lab wide">${esc(g.name)} <span class="muted">· ${g.pedidos}</span></span>
            <span class="track"><span class="fill" style="width:${pct(g.monto, c.paqueterias[0].monto)}%"><span class="fill2" style="width:${pct(g.esperado, g.monto)}%"></span></span></span>
            <span class="val wide">${money(g.esperado)}<small class="muted"> de ${money(g.monto)}</small></span></div>`).join("")}
          <p class="muted small"><span class="sw o"></span> monto en camino · <span class="sw g"></span> cobro esperado</p></div>
        <div class="card"><h3><span class="ic">⚠</span>Más dinero en riesgo</h3><div class="list">
          ${c.riesgo.map(r => `<div class="row"><div class="av dot-${r.prob < 50 ? "rojo" : r.prob < 70 ? "amarillo" : "verde"}">${Math.round(r.prob)}%</div>
            <div class="main"><div class="t1">Pedido ${r.order_id} · ${money(r.total)}</div>
            <div class="t2">${esc(r.group)} · ${esc(r.city)} (${esc(r.state)}) · ${esc(r.carrier)}</div>
            <div class="t2">Probabilidad de entrega ${r.prob} % según ${esc(r.base)}</div></div></div>`).join("")}</div></div>
      </div><p class="muted small">${esc(c.nota)}</p>`;
  },

  async productos() {
    await header();
    const p = await api("/api/productos");
    const cls = v => v.startsWith("Gana: ") ? "verde" : v.startsWith("Gana,") ? "amarillo" : v.startsWith("Pierde") ? "rojo" : "n";
    view.innerHTML = `<p class="sub">Ganancia real de cada producto con tus pedidos cerrados, <b>antes de publicidad</b>. Envío ${money(p.envio_supuesto)} (promedio cotizado en Dropi) y devolución ${money(p.retorno_supuesto)} (= envío cotizado; el MCP no da el flete real de retorno).</p>
      <div class="card"><table class="tbl"><thead><tr><th>Producto</th><th>Entrega</th><th>Ganancia neta</th><th>Por pedido</th><th>Máx. publicidad</th><th>Stock</th><th></th></tr></thead><tbody>
      ${p.productos.map(r => `<tr><td><b>${esc(r.nombre)}</b><div class="muted small">${r.cerrados} cerrados · costo Dropi ${r.costo_unitario != null ? money(r.costo_unitario) : "—"}${r.costo_origen && r.costo_origen !== "catálogo" ? " (" + esc(r.costo_origen) + ")" : ""}</div></td>
        <td><div class="mini"><span style="width:${r.tasa}%" class="${r.tasa < 60 ? "low" : ""}"></span></div>${r.tasa} % <span class="muted">(${r.entregados}/${r.cerrados})</span></td>
        <td class="${(r.ganancia_neta ?? 0) < 0 ? "neg" : ""}">${r.ganancia_neta != null ? money(r.ganancia_neta) : "—"}</td>
        <td>${r.por_pedido != null ? money(r.por_pedido) : "—"}</td>
        <td>${r.max_publicidad != null ? "<b>" + money(r.max_publicidad) + "</b>" : "—"}</td>
        <td>${r.stock != null ? (r.stock < 20 ? `<span class="tag rojo">${r.stock} ¡poco!</span>` : r.stock) : "—"}</td>
        <td><span class="tag ${cls(r.veredicto)}">${esc(r.veredicto)}</span></td></tr>`).join("")}
      </tbody></table></div><p class="muted small">${esc(p.nota)}</p>`;
  },

  async stock() {
    await header();
    const [st, alts] = await Promise.all([api("/api/stock"), api("/api/stock/alternos")]);
    const NV = {agotado: ["rojo", "Agotado"], critico: ["rojo", "Crítico"], bajo: ["amarillo", "Bajo"], ok: ["verde", "OK"], sin_dato: ["n", "No sale en el catálogo"]};
    const dias = r => r.dias_venta == null ? "—" : r.dias_venta > 99 ? "+99 días" : r.dias_venta + " días";
    const tend = t => t == null ? '<span class="muted">1ª lectura</span>' : t < 0 ? `<span class="neg">▼ ${Math.abs(t)}/día</span>` : t > 0 ? `▲ ${t}/día` : "= estable";
    const stockTxt = r => r.stock == null ? "—" : `<b>${r.stock}</b>` + (r.variaciones ? `<div class="muted small">${Object.entries(r.variaciones).map(([k, v]) => esc(k) + " " + v).join(" · ")}</div>` : "");
    const opts = st.productos.map(r => `<option value="${esc(r.id)}">${esc(r.id)} · ${esc(r.nombre.slice(0, 34))}</option>`).join("");
    const altList = Object.entries(alts).flatMap(([m, list]) => list.map(a => ({m, ...a})));
    view.innerHTML = `<p class="sub">Cuántos días de venta te quedan con el stock de tu proveedor, y quién más vende lo mismo. Datos de <b>list_products</b> y <b>get_order</b> del MCP de Dropi. <b>Solo avisa</b>: no hace pedidos ni cambia de proveedor.</p>
      ${st.avisos.map(a => `<div class="card alerta ${a.nivel}"><b>${a.nivel === "agotado" ? "⛔" : "⚠️"} ${esc(a.texto)}</b></div>`).join("")}
      <div class="card"><table class="tbl"><thead><tr><th>Producto</th><th>Stock proveedor</th><th>Vendes</th><th>Días de venta</th><th>Tendencia</th><th>Costo Dropi</th><th>Proveedores alternos</th></tr></thead><tbody>
      ${st.productos.map(r => `<tr><td><b>${esc(r.nombre)}</b><div class="muted small">ID ${esc(r.id)}${r.proveedor ? " · proveedor " + r.proveedor : ""}</div></td>
        <td>${stockTxt(r)}</td>
        <td>${r.por_dia}/día<div class="muted small">${r.vendidas} en ${st.ventana_dias} días</div></td>
        <td><span class="tag ${NV[r.nivel][0]}">${NV[r.nivel][1]}</span> ${dias(r)}</td>
        <td>${tend(r.tendencia_dia)}</td>
        <td>${r.costo != null ? money(r.costo) : "—"}<div class="muted small">${esc(r.costo_origen)}</div></td>
        <td>${r.alternos.map(a => `<div class="small"><b>${esc(a.id)}</b> ${esc((a.nombre || "").slice(0, 26))}: ${a.stock == null ? "sin lectura" : a.stock + " pzas"}${a.diferencia_costo != null ? ` <span class="muted">(${a.diferencia_costo > 0 ? "+" : ""}${money(a.diferencia_costo)})</span>` : ""}</div>`).join("") || '<span class="muted small">—</span>'}</td></tr>`).join("")}
      </tbody></table></div>
      <div class="grid two"><div class="card cfg"><h3><span class="ic">＋</span>Agregar proveedor alterno</h3>
        <form id="alt">
          <div class="fld"><span>Producto que vendes</span><select name="m">${opts}</select></div>
          <div class="fld"><span>ID del producto del otro proveedor (en Dropi)</span><input name="id" inputmode="numeric" placeholder="Ej. 60450" required></div>
          <div class="fld"><span>Una palabra de su nombre (el MCP busca por nombre)</span><input name="buscar" placeholder="Ej. Lavadora"></div>
          <button class="btn">Guardar alterno</button>
          <p class="muted small">Se guarda solo en DROPI MAX. Cada día lee el stock de los dos y te avisa si el tuyo se acaba y el alterno tiene.</p>
        </form></div>
        <div class="card"><h3><span class="ic">⇄</span>Tus alternos</h3><div class="list">
          ${altList.map((a, i) => `<div class="row"><div class="main"><div class="t1">${esc(a.m)} → ${esc(a.id)}</div><div class="t2">busca "${esc(a.buscar)}"</div></div><button class="ghost" data-del="${i}">Quitar</button></div>`).join("") || "<p class='muted'>Aún no tienes alternos.</p>"}
        </div></div></div>
      <p class="muted small">${esc(st.nota)} ${st.pedidos_sin_producto ? st.pedidos_sin_producto + " pedidos recientes aún sin producto leído." : ""}</p>`;
    const save = async data => { await api("/api/stock/alternos", {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)}); go("stock"); };
    $("#alt").onsubmit = e => {
      e.preventDefault();
      const f = new FormData(e.target), m = f.get("m");
      const data = JSON.parse(JSON.stringify(alts));
      (data[m] = data[m] || []).push({id: String(f.get("id")).trim(), buscar: String(f.get("buscar") || "").trim()});
      save(data);
    };
    view.querySelectorAll("[data-del]").forEach(b => b.onclick = () => {
      const a = altList[+b.dataset.del], data = JSON.parse(JSON.stringify(alts));
      data[a.m] = data[a.m].filter(x => x.id !== a.id);
      save(data);
    });
  },

  async horarios() {
    await header();
    const h = await api("/api/horarios");
    const bars = rows => rows.map(r => `<div class="bar"><span class="lab wide">${esc(r.nombre)} <span class="muted">· ${r.cerrados} cerrados</span></span>
      <span class="track"><span class="fill ${r.tasa != null && r.tasa < h.base - 5 ? "warn" : ""}" style="width:${r.tasa ?? 0}%;opacity:${r.confiable ? 1 : .45}"></span></span>
      <span class="val wide">${r.tasa != null ? r.tasa + " %" : "—"}${r.confiable ? "" : ' <small class="muted">pocos datos</small>'}</span></div>`).join("");
    const max = Math.max(1, ...h.mapa.flat());
    const D = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
    view.innerHTML = `<p class="sub">¿A qué hora y qué día entran los pedidos que <b>sí se entregan</b>? Promedio de tu cuenta: <b>${h.base} %</b> de ${h.cerrados} cerrados. Sirve para programar la pauta y la hora de confirmar.</p>
      ${h.consejos.map(c => `<div class="tip" style="margin-bottom:8px">💡 ${esc(c)}</div>`).join("")}
      <div class="grid two" style="margin-top:12px"><div class="card"><h3><span class="ic">◷</span>Por franja del día</h3>${bars(h.franjas)}</div>
        <div class="card"><h3><span class="ic">▦</span>Por día de la semana</h3>${bars(h.dias)}</div></div>
      <div class="card"><h3><span class="ic">▤</span>Cuándo entran tus pedidos (todos)</h3>
        <div class="heat"><div></div>${Array.from({length: 24}, (_, i) => `<div class="hh">${i % 3 === 0 ? i : ""}</div>`).join("")}
        ${h.mapa.map((row, d) => `<div class="hd">${D[d]}</div>` + row.map((n, i) => `<div class="hc" title="${D[d]} ${i}:00 · ${n} pedidos" style="background:rgba(255,119,0,${n ? .12 + .88 * n / max : 0})">${n || ""}</div>`).join("")).join("")}</div></div>
      <p class="muted small">${esc(h.nota)}</p>`;
  },

  async clientes() {
    await header();
    const c = await api("/api/clientes");
    const T = {"Recompra": "verde", "Regresa pedidos": "rojo", "Pidió de nuevo tras cancelar": "amarillo", "Posible duplicado": "amarillo", "Mixto": "n"};
    const chips = o => Object.entries(o).map(([k, v]) => `<span class="tag n">${esc(k)} · ${v}</span>`).join(" ") || '<span class="muted">—</span>';
    view.innerHTML = `<p class="sub">Quién vuelve a comprar, quién pide dos veces y quién regresa pedidos. El comprador se reconoce con una <b>clave anónima</b>: nunca se muestra su teléfono ni su nombre.</p>
      <div class="grid k4">
        <div class="card kpi"><div class="ico">👥</div><div><div class="n">${c.compradores}</div><div class="l">Compradores</div></div></div>
        <div class="card kpi"><div class="ico">↻</div><div><div class="n">${c.repiten}</div><div class="l">Con más de un pedido</div></div></div>
        <div class="card kpi"><div class="ico">★</div><div><div class="n">${c.recompra}</div><div class="l">Recompras reales</div></div></div>
        <div class="card kpi"><div class="ico">⛔</div><div><div class="n">${c.tipos["Regresa pedidos"] || 0}</div><div class="l">Regresan pedidos</div></div></div></div>
      ${c.consejos.map(x => `<div class="tip" style="margin:10px 0 0">💡 ${esc(x)}</div>`).join("")}
      <div class="grid two" style="margin-top:12px"><div class="card list"><h3><span class="ic">↻</span>Clientes con más de un pedido</h3>
        ${c.clientes.map(r => `<div class="row"><div class="av dot-o">${r.pedidos}</div><div class="main">
          <div class="t1">Cliente ${esc(r.clave)} · ${esc(r.ciudad)}</div>
          <div class="t2">${r.entregados} entregados · ${r.devueltos} devueltos · ${r.cancelados} cancelados · en ${r.dias_entre} días</div>
          <div class="t2">Pedidos ${r.pedidos_ids.map(esc).join(", ")}</div><div class="t2">👉 ${esc(r.accion)}</div></div>
          <span class="tag ${T[r.tipo]}">${esc(r.tipo)}</span></div>`).join("") || "<p class='muted'>Nadie repite en este periodo.</p>"}</div>
        <div class="card"><h3><span class="ic">◎</span>Historial del comprador en Dropi</h3>
          <p class="small">De los pedidos por confirmar, Dropi tiene historial de <b>${c.dropi.con_historial}</b> de ${c.dropi.consultados} compradores (con todos los vendedores, no solo contigo).</p>
          <p class="small"><b>Tipo de comprador:</b> ${chips(c.dropi.tipo_comprador)}</p>
          <p class="small"><b>Riesgo según Dropi:</b> ${chips(c.dropi.riesgo)}</p></div></div>
      <p class="muted small">${esc(c.nota)}</p>`;
  },

  async catalogo() {
    await header();
    const q = new URLSearchParams(location.hash.split("?")[1] || "");
    const c = await api("/api/catalogo?" + q.toString());
    const gan = (r, p) => { const t = (r.tasa_usada || 0) / 100; return t ? t * (p - r.costo - c.envio) - (1 - t) * c.retorno : null; };
    view.innerHTML = `<p class="sub">Productos de Dropi con stock y <b>el precio mínimo al que tienes que vender para no perder</b>, con tu tasa de entrega (${c.tasa ?? "—"} %), envío ${money(c.envio)} y devolución ${money(c.retorno)}. Escribe tu precio y ve cuánto te deja por pedido enviado.</p>
      <div class="card"><form class="addr" id="fcat">
        ${c.categorias ? `<select name="categoria"><option value="">Todas las categorías</option>${c.categorias.map(x => `<option ${q.get("categoria") === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>` : `<input name="categoria" placeholder="Categoría (exacta)" value="${esc(q.get("categoria") || "")}">`}
        <input name="texto" placeholder="Palabra (ej. lavadora)" value="${esc(q.get("texto") || "")}">
        <input name="min_precio" type="number" placeholder="Costo desde" value="${esc(q.get("min_precio") || "")}" style="max-width:130px">
        <input name="max_precio" type="number" placeholder="hasta" value="${esc(q.get("max_precio") || "")}" style="max-width:110px">
        <button class="btn">Buscar</button></form></div>
      <div class="card"><table class="tbl"><thead><tr><th>Producto</th><th>Costo Dropi</th><th>Sugerido</th><th>Stock</th><th>Precio mínimo</th><th>Si lo vendes a…</th></tr></thead><tbody>
      ${c.productos.map((r, i) => `<tr><td><b>${esc(r.nombre)}</b> ${r.ya_lo_vendes ? '<span class="tag verde">Ya lo vendes</span>' : ""}<div class="muted small">ID ${esc(r.id)} · ${esc(r.categorias.slice(0, 3).join(", "))}</div></td>
        <td>${money(r.costo)}</td><td>${r.precio_sugerido ? money(r.precio_sugerido) : "—"}</td>
        <td>${r.stock < 20 ? `<span class="tag rojo">${r.stock}</span>` : r.stock}</td>
        <td><b>${r.precio_minimo != null ? money(r.precio_minimo) : "—"}</b><div class="muted small">entrega ${r.tasa_usada ?? "—"} % de ${esc(r.tasa_origen)}</div></td>
        <td><input class="pv" data-i="${i}" type="number" value="${r.tu_precio ?? Math.round((r.precio_minimo || r.costo) * 1.5 / 10) * 10}" style="width:90px;padding:6px 8px"> <span class="gv" id="gv${i}"></span></td></tr>`).join("") || "<tr><td colspan=6 class='muted'>Sin productos con stock para ese filtro.</td></tr>"}
      </tbody></table></div>
      <p class="muted small">${esc(c.nota)} Fuente: ${esc(c.fuente)}.</p>`;
    const upd = el => { const r = c.productos[+el.dataset.i], g = gan(r, +el.value); $("#gv" + el.dataset.i).innerHTML = g == null ? "" : `<b class="${g < 0 ? "neg" : ""}">${g < 0 ? "pierdes " + money(-g) : "≈ " + money(g)}</b><span class="muted small"> por pedido</span>`; };
    view.querySelectorAll(".pv").forEach(el => { upd(el); el.oninput = () => upd(el); });
    $("#fcat").onsubmit = e => { e.preventDefault(); const p = new URLSearchParams([...new FormData(e.target)].filter(([, v]) => v)); location.hash = "catalogo?" + p; go("catalogo"); };
  },

  async paqueterias() {
    await header();
    const q = await api("/api/paqueterias");
    view.innerHTML = `<p class="sub">La más barata no siempre es la que más te deja: una devolución cuesta ${money(q.retorno_supuesto)}. Aquí se junta el precio real de Dropi con lo que entrega cada paquetería en ese estado.</p>
      <div class="grid three">${q.destinos.map(d => `<div class="card"><h3><span class="ic">📍</span>${esc(d.ciudad)} <span class="muted small">CP ${esc(d.cp)} · ${esc(d.estado)}</span></h3>
        <table class="tbl compact"><thead><tr><th>Paquetería</th><th>Envío</th><th>Entrega</th><th>Costo por entregado</th></tr></thead><tbody>
        ${d.opciones.map(o => `<tr class="${o.carrier === d.mejor ? "best" : ""}"><td><b>${esc(o.carrier)}</b>${o.carrier === d.mejor ? ' <span class="tag verde">Mejor</span>' : ""}</td><td>${money(o.costo)}</td>
          <td>${o.tasa != null ? o.tasa + " %" : "—"}<div class="muted small">${o.cerrados ? o.cerrados + " cerrados · " + esc(o.base) : esc(o.base)}</div></td>
          <td>${o.costo_por_entregado != null ? "<b>" + money(o.costo_por_entregado) + "</b>" : "—"}</td></tr>`).join("")}
        </tbody></table><div class="tip">💡 ${esc(d.consejo)}</div></div>`).join("")}</div>
      <p class="muted small">${esc(q.nota)} Pocos pedidos cerrados = señal, no verdad.</p>`;
  },

  async reclamos() {
    await header();
    const data = await api("/api/reclamables");
    const cfg = data.config;
    let filter = "todos";
    const GL = {transito: "En tránsito", ultima_milla: "Última milla", novedad: "Novedad", otro: "Otro estatus"};
    const draw = () => {
      const rows = data.rows.filter(r => filter === "todos" || r.regla === filter);
      const names = {todos: "⚙ Todos", sin_salir: "📦 Proveedor", estancado: "⏳ Estancados"};
      const cnt = f => f === "todos" ? data.total : data.por_regla[f];
      view.innerHTML = `<div class="tabs"><div class="wrap">${Object.keys(names).map(f => `<button class="${f===filter?"on":""}" data-f="${f}">${names[f]} <span class="n">${cnt(f)}</span></button>`).join("")}</div></div>
        <p class="sub"><b>${data.total} pedidos reclamables · ${money(data.monto)}</b>. Tú decides los días en la configuración. DROPI MAX solo los marca: el reclamo lo haces tú en Dropi.</p>
        <div class="grid two recl">
          <div class="card list">${rows.map(r => `
            <div class="row"><div class="av dot-${r.regla === "sin_salir" ? "o" : "rojo"}">${Math.round(r.dias)}d</div>
              <div class="main"><div class="t1">Pedido ${r.order_id} · ${esc(r.regla_label)}</div>
                <div class="t2">${esc(r.status)} · ${esc(r.city)} · ${esc(r.carrier)} · ${money(r.total)}</div>
                <div class="t2"><b>${r.dias} días${r.habiles ? " hábiles" : ""}</b> ${esc(r.base)} · límite ${r.umbral} · se pasó ${r.exceso} días</div>
                <div class="t2">👉 Reclamar a <b>${esc(r.a_quien)}</b>. ${esc(r.accion)}</div></div>
              <span class="tag ${r.regla === "sin_salir" ? "amarillo" : "rojo"}">${r.regla === "sin_salir" ? "Proveedor" : "Transportadora"}</span></div>`).join("") || "<p class='muted'>Nada que reclamar con esta configuración.</p>"}</div>
          <div class="card cfg"><h3><span class="ic">⚙</span>Configurar reglas</h3>
            <form id="cfg">
              <label class="radio ${cfg.sin_salir.activo ? "on" : ""}"><input type="checkbox" name="s_act" ${cfg.sin_salir.activo ? "checked" : ""}> <b>Proveedor no despachó</b><br>
                <span class="muted">Pedido con o sin guía que no salió a transporte en</span>
                <span class="inl"><input type="number" name="s_dias" min="0" max="60" value="${cfg.sin_salir.dias}"> días</span>
                <span class="inl"><input type="checkbox" name="s_hab" ${cfg.sin_salir.solo_habiles ? "checked" : ""}> solo días hábiles (sin sábado ni domingo)</span></label>
              <div class="fld"><span>Estatus "sin guía"</span><input name="s_sin" value="${esc(cfg.sin_salir.estados_sin_guia.join(", "))}"></div>
              <div class="fld"><span>Estatus "con guía, sin salir"</span><input name="s_con" value="${esc(cfg.sin_salir.estados_con_guia.join(", "))}"></div>
              <label class="radio ${cfg.estancado.activo ? "on" : ""}"><input type="checkbox" name="e_act" ${cfg.estancado.activo ? "checked" : ""}> <b>Estancado antes de devolución</b><br>
                <span class="muted">Más de X días en un estatus:</span>
                ${Object.keys(GL).map(g => `<span class="inl">${GL[g]} <input type="number" name="e_${g}" min="0" max="90" value="${cfg.estancado.dias_por_grupo[g] ?? 5}"> días</span>`).join("")}
                <span class="inl"><input type="checkbox" name="e_hab" ${cfg.estancado.solo_habiles ? "checked" : ""}> solo días hábiles</span></label>
              <button class="btn">Guardar y recalcular</button> <a class="btn blue" href="${withAcct("/api/reclamables.csv")}">⬇ Descargar CSV</a>
              <p class="muted small">El MCP de Dropi no da la fecha del último cambio de estatus. DROPI MAX la aprende sola: cada vez que lee tus pedidos anota cuándo cambió cada uno. Mientras no tenga ese historial, cuenta desde la creación del pedido y lo indica. ${data.con_historial} de ${data.total} ya tienen historial.</p>
            </form></div>
        </div>`;
      view.querySelectorAll("[data-f]").forEach(b => b.onclick = () => { filter = b.dataset.f; draw(); });
      $("#cfg").onsubmit = async e => {
        e.preventDefault();
        const f = new FormData(e.target), list = k => String(f.get(k) || "").split(",").map(x => x.trim()).filter(Boolean);
        const body = {sin_salir: {activo: f.has("s_act"), dias: +f.get("s_dias"), solo_habiles: f.has("s_hab"), estados_sin_guia: list("s_sin"), estados_con_guia: list("s_con")},
          estancado: {activo: f.has("e_act"), solo_habiles: f.has("e_hab"), dias_por_grupo: Object.fromEntries(Object.keys(GL).map(g => [g, +f.get("e_" + g)]))}};
        await api("/api/reclamables/config", {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
        go("reclamos");
      };
    };
    draw();
  },

  async radar() {
    await header();
    const rows = await api("/api/radar");
    const dups = await api("/api/duplicados");
    view.innerHTML = `<p class="sub">Pedidos abiertos que pasaron su plazo, ordenados por urgencia y dinero: <b>${rows.length} pedidos · ${money(rows.reduce((a, r) => a + r.total, 0))}</b></p>
      <div class="grid two"><div class="card"><h3><span class="ic">🚚</span>Pedidos fuera de plazo</h3><div class="list">${rows.map(r => rowRadar(r, true)).join("")}</div></div>
      <div class="card"><h3><span class="ic">⧉</span>Posibles duplicados (menos de 48 h)</h3>
        <table><tr><th>Pedidos</th><th>Estados</th><th>Horas</th></tr>
        ${dups.map(d => `<tr><td>${d.orders.join(" / ")}</td><td>${d.statuses.join(" / ")}</td><td>${d.hours_apart}</td></tr>`).join("")}</table>
        <p class="note">El comprador se identifica con una clave anónima, nunca con su teléfono.</p></div></div>`;
  },

  async mapa() {
    await header();
    const z = await api("/api/mapa?minimo=5");
    const color = r => r >= 80 ? "#18A957" : r >= 65 ? "#F2B705" : "#E5484D";
    view.innerHTML = `<p class="sub">Dónde entregas más y con qué transportadora. ${esc(z.note)}</p>
      <div class="grid two"><div class="card"><h3><span class="ic">⌖</span>Entrega por estado</h3><div id="map"></div></div>
      <div class="card"><h3><span class="ic">🚚</span>Por transportadora</h3>${table(z.carriers)}<h3 style="margin-top:18px"><span class="ic">▦</span>Por estado</h3>${table(z.states)}</div></div>
      <div class="card" style="margin-top:16px"><h3><span class="ic">⇄</span>Estado + transportadora</h3>${table(z.state_carrier)}</div>`;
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
    view.innerHTML = `<p class="sub">Primero el <b>MCP de Dropi</b>: el municipio existe, el CP es de ese municipio y qué paqueterías entregan ahí, con su costo y tu tasa de entrega. Luego el <b>apoyo</b>: SEPOMEX confirma la colonia (en Ecuador, la agencia Servientrega más cercana) y el mapa ubica la zona. Solo se usa CP, colonia y municipio.</p>
      <div class="card"><form class="addr">
        <input name="cp" placeholder="CP" value="64000"><input name="colonia" placeholder="Colonia" value="Centro">
        <input name="municipio" placeholder="Municipio" value="Monterrey">
        <button class="btn">Verificar</button></form>
        <div class="chips">${[["64000","Centro","Monterrey"],["64000","","Guadalajara"],["33400","","Batopilas"],["99999","","Monterrey"],["06000","Centro","Cuauhtémoc"]].map(a => `<button class="chip" data-a="${a.join("|")}">${a[0]} ${esc(a[2])}</button>`).join("")}</div>
        <div class="result" id="res"></div></div>`;
    const run = async q => {
      $("#res").innerHTML = "<p class='muted'>Consultando a Dropi…</p>";
      const r = await api("/api/direccion?" + q + "&mapas=1");
      const lvl = {ok: "verde", revisar: "amarillo", error: "rojo", sin_conexion: "n"}[r.level];
      const txt = {ok: "OK", revisar: "REVISAR", error: "ERROR", sin_conexion: "SIN CONEXIÓN"}[r.level];
      $("#res").innerHTML = `<span class="tag ${lvl}">${txt}</span>
        <h4 style="margin:10px 0 4px">MCP de Dropi</h4><ul>${(r.checks_mcp || r.checks).map(c => `<li>${esc(c)}</li>`).join("")}</ul>
        ${r.checks_apoyo && r.checks_apoyo.length ? `<h4 style="margin:10px 0 4px">Apoyo (SEPOMEX / agencias / mapa)</h4><ul>${r.checks_apoyo.map(c => `<li>${esc(c)}</li>`).join("")}</ul>` : ""}
        ${r.suggestion ? `<div class="tip">💡 ${esc(r.suggestion)}</div>` : ""}
        ${r.geo ? `<p class="small">📍 Zona aproximada: ${esc(r.geo.label)} · <a target="_blank" rel="noopener" href="https://www.openstreetmap.org/?mlat=${r.geo.lat}&mlon=${r.geo.lon}#map=14/${r.geo.lat}/${r.geo.lon}">ver mapa</a></p>` : ""}
        ${r.opciones && r.opciones.length ? `<table class="tbl compact"><thead><tr><th>Paquetería</th><th>Envío</th><th>Tu entrega</th><th>Costo por entregado</th></tr></thead><tbody>
          ${r.opciones.map(o => `<tr class="${o.carrier === r.mejor ? "best" : ""}"><td><b>${esc(o.carrier)}</b></td><td>${money(o.costo)}</td>
          <td>${o.tasa != null ? o.tasa + " % <span class='muted small'>(" + o.cerrados + " " + esc(o.base || "") + ")</span>" : "—"}</td>
          <td>${o.costo_por_entregado ? money(o.costo_por_entregado) : "—"}</td></tr>`).join("")}</tbody></table>` : ""}
        <p class="note">🔒 ${esc(r.privacy || "")} · Fuente: ${esc(r.fuente || "")}</p>`;
    };
    $("form.addr").onsubmit = e => { e.preventDefault(); run(new URLSearchParams(new FormData(e.target))); };
    view.querySelectorAll("[data-a]").forEach(b => b.onclick = () => {
      const [cp, colonia, municipio] = b.dataset.a.split("|");
      const f = $("form.addr"); f.cp.value = cp; f.colonia.value = colonia; f.municipio.value = municipio;
      run(new URLSearchParams({cp, colonia, municipio}));
    });
  },

  async impacto() {
    await header();
    const i = await api("/api/impacto");
    if (!i.available) { view.innerHTML = "<p>Sin pedidos cerrados todavía.</p>"; return; }
    view.innerHTML = `<p class="sub">Observado vs. estimado, con la fórmula a la vista.</p>
      <div class="grid k4">
        <div class="card kpi"><div class="n o">${i.rate} %</div><div class="l">Entrega observada (${i.delivered}/${i.closed})</div></div>
        <div class="card kpi"><div class="n">${i.returns_per_100}</div><div class="l">Devoluciones por cada 100 cerrados</div></div>
        <div class="card kpi"><div class="n">${money(i.freight_per_100)}</div><div class="l">Flete de devoluciones por 100 (${money(i.freight_assumption)} c/u, igual al envío cotizado en Dropi)</div></div>
        <div class="card kpi"><div class="n">${i.returns}</div><div class="l">Devoluciones en la muestra</div></div></div>
      <h3 style="margin:20px 0 10px">Escenarios (estimación, no medición)</h3>
      <div class="sc">${i.scenarios.map(s => `<div class="card"><div class="muted">${s.name} · rescate ${s.rescue_pct} %</div><div class="n">${s.new_rate} %</div><div class="muted">+${s.extra_per_100} entregas por 100 · ${money(s.freight_saved_per_100)} de flete evitado</div></div>`).join("")}</div>
      <p class="note">${esc(i.formula)} Se comprobará comparando pedidos atendidos con DROPI MAX contra pedidos no atendidos.</p>`;
  },

  async chat() {
    await header();
    view.innerHTML = `<div class="chat">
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

const STEP = {por_confirmar: 0, error_guia: 1, preparacion: 1, transito: 2, ultima_milla: 2, novedad: 2, devolucion_transito: 2, otro: 1};
function steps(r) {
  const n = STEP[r.group_key] ?? 1, bad = ["novedad", "devolucion_transito", "error_guia"].includes(r.group_key);
  const labels = ["Confirmado", "Empacado", "En camino", "Entregado"];
  return `<div class="steps">${labels.map((l, i) => {
    const cls = i < n ? "done" : i === n ? (bad ? "bad" : "now") : "";
    return (i ? `<span class="line ${i <= n ? "done" : ""}"></span>` : "") + `<span class="step ${cls}"><span class="c">${i < n ? "✓" : i === n ? (bad ? "!" : "●") : ""}</span>${i === n && bad ? esc(r.group) : l}</span>`;
  }).join("")}</div>`;
}
function rowRadar(r, withSteps) {
  const col = {novedad: "rojo", devolucion_transito: "rojo", error_guia: "rojo", ultima_milla: "o"}[r.group_key] || "n";
  return `<div class="row"><div class="av dot-${col}">${Math.round(r.age_days)}d</div>
    <div class="main"><div class="t1">Pedido ${r.order_id} · ${esc(r.group)}</div>
    <div class="t2">${esc(r.city)} · ${esc(r.carrier)} · ${money(r.total)} · ${esc(r.status)}</div>
    ${withSteps ? steps(r) : ""}
    <div class="t2">👉 ${esc(r.action)}</div></div></div>`;
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
go(location.hash.slice(1) || "inicio");
setInterval(() => { if (["inicio", "semaforo", "radar"].includes(current)) go(current); }, 15 * 60 * 1000);

// Widget flotante de chat (estilo burbuja), disponible en todas las vistas
const W = $("#widget");
$("#fab").onclick = () => { W.classList.toggle("open"); if (W.classList.contains("open")) $("#wq").focus(); };
$("#wclose").onclick = () => W.classList.remove("open");
$("#wform").onsubmit = async e => {
  e.preventDefault();
  const q = $("#wq").value; if (!q.trim()) return; $("#wq").value = "";
  const box = $("#wmsgs");
  box.insertAdjacentHTML("beforeend", `<div class="msg me">${esc(q)}</div><div class="msg bot" id="wtyping">…</div>`);
  box.scrollTop = box.scrollHeight;
  const r = await api("/api/preguntar", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pregunta: q, historial: chatHistory})});
  chatHistory.push({role: "user", content: q}, {role: "assistant", content: r.answer});
  $("#wtyping").outerHTML = `<div class="msg bot">${esc(r.answer)}</div>`;
  box.scrollTop = box.scrollHeight;
};
