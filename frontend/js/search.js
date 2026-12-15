// Pantalla Search: cobertura por cartera, previa de la carga, confirmación y descargas.
// Las reglas (lectura de Search, teléfonos, situación laboral) están en el backend; aquí solo se muestran.
const SEARCH_API = `${location.protocol}//${location.hostname}:8000/search/complementarios`;
const BI_API = `${location.protocol}//${location.hostname}:8000/search/bi`;
const se = id => document.getElementById(id);
const seEsc = valor => String(valor ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));
const seNum = valor => Number(valor || 0).toLocaleString("es-PE");
const sePct = (parte, total) => total ? Math.round((Number(parte || 0) * 1000) / Number(total)) / 10 : 0;
const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "set", "oct", "nov", "dic"];
const ORDEN_SITUACION = ["DEPENDIENTE", "DEPENDIENTE SIN APORTE RECIENTE", "CESADO", "PENSIONISTA", "INDEPENDIENTE", "SIN DATO"];
const UMBRAL_SUGERIDA = 0.05;   // se marca la cartera si la carga trae al menos el 5 % de sus clientes

const seEstado = { carteras: [], periodoActual: null, previa: null, archivos: [], reloj: null, sondeo: null,
                   biConfigurado: false };

function periodoDeNombre(nombre) {
    const primero = String(nombre || "").matchAll(/(20\d{2})(0[1-9]|1[0-2])/g).next();
    return primero.done ? "" : primero.value[0];
}

function periodoTexto(codmes) {
    const t = String(codmes || "");
    if (!/^20\d{2}(0[1-9]|1[0-2])$/.test(t)) return "";
    return `${MESES[Number(t.slice(4)) - 1]} ${t.slice(0, 4)}`;
}

function periodoActualLocal() {
    const hoy = new Date();
    return `${hoy.getFullYear()}${String(hoy.getMonth() + 1).padStart(2, "0")}`;
}

// Avisos flotantes (13/12/2026): abajo al centro de la pantalla, siempre visibles aunque el usuario esté más abajo.
// Los de éxito se van solos a los 6 s; los de error quedan hasta cerrarlos. seMensaje("") limpia los avisos.
function seMensaje(texto, error = false) {
    const caja = se("mensaje");
    if (!caja) return;
    if (!texto) { caja.innerHTML = ""; return; }
    const aviso = document.createElement("div");
    aviso.className = `se-aviso${error ? " error" : ""}`;
    aviso.setAttribute?.("role", error ? "alert" : "status");
    aviso.innerHTML = `<span>${seEsc(texto)}</span><button type="button" class="se-aviso-cerrar" aria-label="Cerrar aviso">×</button>`;
    caja.appendChild?.(aviso);
    if (!error) setTimeout(() => aviso.remove?.(), 6000);
}

function seEstadoLocal(id, texto, tono = "") {
    const caja = se(id);
    if (!caja) return;
    caja.textContent = texto || "";
    caja.className = `se-estado${tono ? ` ${tono}` : ""}`;
}

function seError(error) {
    if (!(error instanceof SesionInvalidaError)) seMensaje(error.message || "No se pudo completar la operación.", true);
}

async function sePedir(url, opciones) {
    const respuesta = await fetchConSesion(url, opciones);
    if (!respuesta.ok) throw new Error(await mensajeErrorRespuesta(respuesta, "No se pudo completar la operación."));
    return respuesta.json();
}

async function seDescargar(url, nombrePorDefecto) {
    const respuesta = await fetchConSesion(url);
    if (!respuesta.ok) throw new Error(await mensajeErrorRespuesta(respuesta, "No se pudo descargar."));
    const disposicion = respuesta.headers?.get?.("Content-Disposition") || "";
    const nombre = (disposicion.match(/filename="([^"]+)"/) || [])[1] || nombrePorDefecto;
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(await respuesta.blob());
    enlace.download = nombre;
    document.body.appendChild(enlace);
    enlace.click();
    setTimeout(() => { URL.revokeObjectURL(enlace.href); enlace.remove(); }, 1000);
}

// ---------------------------------------------------------------- carteras agrupadas
function seGrupos(carteras) {
    const grupos = new Map();
    for (const c of carteras) {
        const grupo = c.Grupo || "OTRAS";
        if (!grupos.has(grupo)) grupos.set(grupo, []);
        grupos.get(grupo).push(c);
    }
    return Array.from(grupos.entries());
}

function seNombreCartera(id) {
    const c = seEstado.carteras.find(x => Number(x.IdCartera) === Number(id));
    return c ? `${c.IdCartera} · ${c.Nombre}` : String(id);
}

function htmlCarterasAgrupadas(prefijo, marcadas = new Set()) {
    if (!seEstado.carteras.length) return '<span class="se-vacio">No hay carteras de trabajo disponibles.</span>';
    return seGrupos(seEstado.carteras).map(([grupo, lista], i) => {
        const todas = lista.every(c => marcadas.has(Number(c.IdCartera)));
        return `<fieldset class="se-grupo" data-grupo="${i}">
            <legend><label><input type="checkbox" data-todo-grupo="${prefijo}-${i}" ${todas ? "checked" : ""}> ${seEsc(grupo)}</label></legend>
            ${lista.map(c => `<label class="se-cartera" title="${seEsc(c.Nombre)}">
                <input type="checkbox" value="${Number(c.IdCartera)}" data-grupo-de="${prefijo}-${i}" ${marcadas.has(Number(c.IdCartera)) ? "checked" : ""}>
                <b>${Number(c.IdCartera)}</b> ${seEsc(c.Nombre)}</label>`).join("")}
        </fieldset>`;
    }).join("");
}

function seActivarGrupos(contenedor) {
    contenedor.addEventListener("change", evento => {
        const objetivo = evento.target;
        const grupo = objetivo?.dataset?.todoGrupo;
        if (grupo) {
            contenedor.querySelectorAll(`input[data-grupo-de="${grupo}"]`).forEach(c => { c.checked = objetivo.checked; });
            return;
        }
        const de = objetivo?.dataset?.grupoDe;
        if (de) {
            const miembros = Array.from(contenedor.querySelectorAll(`input[data-grupo-de="${de}"]`));
            const todo = contenedor.querySelector(`input[data-todo-grupo="${de}"]`);
            if (todo) todo.checked = miembros.every(c => c.checked);
        }
    });
}

function seSeleccion(contenedor) {
    return Array.from(contenedor.querySelectorAll("input[data-grupo-de]:checked"), c => Number(c.value));
}

// ---------------------------------------------------------------- cobertura
async function seCargarCobertura() {
    const datos = await sePedir(`${SEARCH_API}/cobertura`);
    const porId = new Map((datos.carteras || []).map(f => [Number(f.IdCartera), f]));
    const filas = [];
    for (const [grupo, lista] of seGrupos(seEstado.carteras)) {
        filas.push(`<tr class="se-fila-grupo"><td colspan="6">${seEsc(grupo)}</td></tr>`);
        for (const c of lista) {
            const f = porId.get(Number(c.IdCartera)) || { Clientes: 0, ConDato: 0, SinDato: 0 };
            const pct = sePct(f.ConDato, f.Clientes);
            const tono = pct >= 80 ? "ok" : pct >= 40 ? "medio" : "bajo";
            filas.push(`<tr>
                <td><input type="checkbox" value="${Number(c.IdCartera)}" aria-label="Elegir ${Number(c.IdCartera)}" ${f.SinDato ? "" : "disabled"}></td>
                <td><b>${Number(c.IdCartera)}</b> ${seEsc(c.Nombre)}</td>
                <td class="num">${seNum(f.Clientes)}</td>
                <td><div class="se-barra ${tono}"><span style="width:${Math.min(pct, 100)}%"></span></div><small>${seNum(f.ConDato)} · ${pct}%</small></td>
                <td class="num">${seNum(f.SinDato)}</td>
                <td>${seEsc(periodoTexto(f.UltimaBusqueda) || "—")}</td></tr>`);
        }
    }
    se("cobertura").innerHTML = filas.join("") || '<tr><td colspan="6" class="se-vacio">Sin carteras.</td></tr>';
    seActualizarBotonDni();
}

function seCarterasCobertura() {
    return Array.from(se("cobertura").querySelectorAll("input[type=checkbox]:checked"), c => Number(c.value));
}

function seActualizarBotonDni() {
    se("btnDniFaltantes").disabled = !seCarterasCobertura().length;
}

async function seDescargarDni() {
    const carteras = seCarterasCobertura();
    if (!carteras.length) return;
    se("btnDniFaltantes").disabled = true;
    seMensaje("Preparando los DNI…");
    try {
        await seDescargar(`${SEARCH_API}/dni-sin-dato.zip?carteras=${carteras.join(",")}`, "DNI_SEARCH.zip");
        seMensaje("");
    } catch (error) { seError(error); }
    finally { seActualizarBotonDni(); }
}

// ---------------------------------------------------------------- archivos y previa
function seElegirArchivos(lista) {
    seEstado.archivos = Array.from(lista || []).filter(a => /\.(xlsx|xls|csv)$/i.test(a.name));
    se("listaArchivos").innerHTML = seEstado.archivos.map(a =>
        `<li>${seEsc(a.name)} <small>${(a.size / 1048576).toFixed(1)} MB</small></li>`).join("");
    const desdeNombre = periodoDeNombre(seEstado.archivos[0]?.name);
    if (desdeNombre) se("codmes").value = desdeNombre;
    sePintarPeriodo();
}

function sePintarPeriodo() {
    const texto = periodoTexto(se("codmes").value.trim());
    se("codmesTexto").textContent = texto ? `Búsqueda de ${texto}` : "Formato AAAAMM";
}

function seIniciarReloj(cantidad) {
    const inicio = Date.now();
    se("procesando").hidden = false;
    const pintar = () => {
        const s = Math.round((Date.now() - inicio) / 1000);
        se("procesandoTexto").textContent =
            `Leyendo ${cantidad} archivo${cantidad === 1 ? "" : "s"}… puede tardar de 30 s a 2 min por archivo · ${s} s`;
    };
    pintar();
    seEstado.reloj = setInterval(pintar, 1000);
}

function seDetenerReloj() {
    clearInterval(seEstado.reloj);
    seEstado.reloj = null;
    se("procesando").hidden = true;
}

async function seRevisar(evento) {
    evento.preventDefault();
    const codmes = se("codmes").value.trim();
    if (!seEstado.archivos.length) { seMensaje("Elige al menos un archivo.", true); return; }
    if (!/^20\d{2}(0[1-9]|1[0-2])$/.test(codmes)) { seMensaje("Indica un período válido con formato AAAAMM.", true); return; }
    const datos = new FormData();
    seEstado.archivos.forEach(a => datos.append("archivos", a, a.name));
    datos.append("codmes", codmes);
    se("btnRevisar").disabled = true;
    se("revision").hidden = true;
    se("resultado").hidden = true;
    seMensaje("");
    seIniciarReloj(seEstado.archivos.length);
    try {
        seEstado.previa = await sePedir(`${SEARCH_API}/previa`, { method: "POST", body: datos });
        sePintarPrevia(seEstado.previa);
    } catch (error) { seError(error); }
    finally { seDetenerReloj(); se("btnRevisar").disabled = false; }
}

function seTile(titulo, valor, detalle = "", tono = "") {
    return `<div class="se-tile ${tono}"><span>${seEsc(titulo)}</span><b>${valor}</b><small>${detalle}</small></div>`;
}

function sePintarPrevia(p) {
    const c = p.Calidad || {};
    se("revision").hidden = false;
    se("revisionArchivos").textContent = (p.Archivos || []).map(a =>
        `${a.Archivo} (${a.Formato === "SEARCH" ? "Search" : "exe"}, ${seNum(a.Filas)} DNI)`).join(" · ");
    se("revisionPeriodo").textContent = `Período ${periodoTexto(p.Codmes) || p.Codmes}`;
    se("tiles").innerHTML = [
        seTile("DNI en la carga", seNum(c.Dni)),
        seTile("Con departamento", `${sePct(c.ConDepartamento, c.Dni)}%`, `${seNum(c.ConDepartamento)} DNI`),
        seTile("Con entidades reportantes", `${sePct(c.ConEntidades, c.Dni)}%`, `${seNum(c.ConEntidades)} DNI`),
        seTile("En zona restringida", seNum(c.EnZonaRestringida), "no entrarán a las bases", c.EnZonaRestringida ? "alerta" : ""),
        seTile("Ya tenían datos", seNum(p.YaTenianDato), "de otra búsqueda: se actualizan"),
    ].join("");
    const alertas = [];
    if (p.SeReemplazanEnElPeriodo) {
        alertas.push(`<p class="se-alerta">${seNum(p.SeReemplazanEnElPeriodo)} DNI ya se cargaron en ${seEsc(periodoTexto(p.Codmes))} y se reemplazarán con esta carga.</p>`);
    }
    if (!(p.CrucePorCartera || []).some(f => f.EnLaCarga)) {
        alertas.push('<p class="se-alerta fuerte">Ningún DNI de la carga es cliente de una cartera del generador. Revisa que sean los archivos correctos.</p>');
    }
    se("alertas").innerHTML = alertas.join("");

    const situacion = c.SituacionLaboral || {};
    const totalSit = Object.values(situacion).reduce((a, b) => a + Number(b || 0), 0);
    se("situacion").innerHTML = ORDEN_SITUACION.filter(k => situacion[k]).map(k => `
        <div class="se-barra-fila"><span>${seEsc(k.charAt(0) + k.slice(1).toLowerCase())}</span>
        <div class="se-barra"><span style="width:${sePct(situacion[k], totalSit)}%"></span></div>
        <b>${seNum(situacion[k])}</b></div>`).join("")
        + (c.PeriodoCobroMasReciente ? `<small class="se-ayuda">Aporte más reciente en EsSalud: ${seEsc(periodoTexto(c.PeriodoCobroMasReciente))}</small>` : "");

    se("cruce").innerHTML = (p.CrucePorCartera || []).length
        ? p.CrucePorCartera.map(f => `<tr><td>${seEsc(seNombreCartera(f.IdCartera))}</td>
            <td class="num">${seNum(f.EnLaCarga)}</td><td class="num">${seNum(f.ClientesCartera)}</td>
            <td class="num">${seNum(f.NuevosConDato)} <small>(${sePct(f.EnLaCarga, f.ClientesCartera)}%)</small></td></tr>`).join("")
        : '<tr><td colspan="4" class="se-vacio">Sin cruces.</td></tr>';

    const avisos = p.Avisos || [];
    se("avisos").hidden = !avisos.length;
    se("avisos").querySelector("summary").textContent = `${avisos.length} aviso${avisos.length === 1 ? "" : "s"} de la lectura`;
    se("avisos").querySelector("ul").innerHTML = avisos.map(a => `<li>${seEsc(a)}</li>`).join("");

    sePintarTelefonos("bloqueTelefonos", "opcionesTelefonos", p.Token, p.Telefonos, p.TelefonosDescartados);

    const sugeridas = new Set((p.CrucePorCartera || [])
        .filter(f => f.ClientesCartera && f.EnLaCarga / f.ClientesCartera >= UMBRAL_SUGERIDA)
        .map(f => Number(f.IdCartera)));
    se("carterasRevision").innerHTML = htmlCarterasAgrupadas("rev", sugeridas);
    se("revision").scrollIntoView?.({ behavior: "smooth", block: "start" });
}

// Teléfonos de Search (Hardy, 05/12/2026): tres descargas, cada una un solo archivo de carga listo para subir.
// Se pintan en la revisión, en "Carga guardada" y en "Datos ya cargados" (las cargas guardadas los conservan).
const OPCIONES_TELEFONOS = [
    ["RECIENTES_24", "Últimos 24 meses", "24 meses", "RECIENTES", 24],
    ["RECIENTES_36", "Últimos 36 meses", "36 meses", "RECIENTES", 36],
    ["ANTIGUOS_36", "Más de 36 meses", "+36 meses", "ANTIGUOS", 36],
];

function sePintarTelefonos(idBloque, idOpciones, token, telefonos, descartados) {
    se(idBloque).hidden = !telefonos;
    if (!telefonos) { se(idOpciones).innerHTML = ""; return; }
    se(idOpciones).innerHTML = OPCIONES_TELEFONOS.map(([clave, titulo, , opcion, meses]) => {
        const o = telefonos[clave];
        const detalle = o ? `<b>${seNum(o.telefonos)}</b><small>teléfonos · ${seNum(o.dni)} DNI</small>` : "<small>Descargar</small>";
        return `<button type="button" class="se-opcion" data-token="${seEsc(token)}" data-opcion="${opcion}" data-meses="${meses}">
            <span>${titulo}</span>${detalle}</button>`;
    }).join("") + `<button type="button" class="se-enlace" data-token="${seEsc(token)}" data-descartes="1">`
        + `${seNum(descartados)} descartados (archivo aparte)</button>`;
}

function seBotonesTelefonosFila(token) {
    if (!token) return '<span class="se-ayuda" title="Carga anterior al 05/12 o salida del exe">—</span>';
    return OPCIONES_TELEFONOS.map(([, titulo, corto, opcion, meses]) =>
        `<button type="button" class="se-mini" title="${titulo}" data-token="${seEsc(token)}" data-opcion="${opcion}" data-meses="${meses}">${corto}</button>`).join("");
}

async function seDescargarTelefonosDe(boton, idFicticios) {
    if (!boton?.dataset?.token) return;
    const ficticios = String(se(idFicticios).checked);
    const url = boton.dataset.descartes
        ? `${SEARCH_API}/${encodeURIComponent(boton.dataset.token)}/descartes.xlsx?excluir_ficticios=${ficticios}`
        : `${SEARCH_API}/${encodeURIComponent(boton.dataset.token)}/telefonos.xlsx?`
          + new URLSearchParams({ opcion: boton.dataset.opcion, meses: boton.dataset.meses, excluir_ficticios: ficticios });
    boton.disabled = true;
    try {
        await seDescargar(url, "FONOS_SEARCH.xlsx");
    } catch (error) { seError(error); }
    finally { boton.disabled = false; }
}

function seDescargadorTelefonos(idFicticios) {
    return evento => seDescargarTelefonosDe(evento.target.closest?.("[data-token]"), idFicticios);
}

async function seDescargarResumen() {
    if (!seEstado.previa) return;
    try {
        await seDescargar(`${SEARCH_API}/${encodeURIComponent(seEstado.previa.Token)}/resumen.xlsx`, "DATOS_COMPLEMENTARIOS.xlsx");
    } catch (error) { seError(error); }
}

function seCancelar() {
    seEstado.previa = null;
    se("revision").hidden = true;
    seMensaje("Revisión descartada: no se guardó nada.");
}

async function seGuardar() {
    const p = seEstado.previa;
    if (!p) return;
    if (!(p.CrucePorCartera || []).some(f => f.EnLaCarga)
        && !confirm("Ningún DNI cruza con las carteras del generador. ¿Guardar de todos modos?")) return;
    const datos = new FormData();
    datos.append("codmes", String(p.Codmes));
    const carteras = seSeleccion(se("carterasRevision"));
    if (carteras.length) datos.append("carteras", carteras.join(","));
    se("btnGuardar").disabled = true;
    try {
        const r = await sePedir(`${SEARCH_API}/${encodeURIComponent(p.Token)}/confirmar`, { method: "POST", body: datos });
        seEstado.previa = null;
        se("revision").hidden = true;
        se("resultado").hidden = false;
        se("resultadoResumen").textContent = `${seNum(r.Dni)} DNI guardados · ${seNum(r.Insertados)} insertados · `
            + `${seNum(r.Reemplazados)} reemplazados · ${periodoTexto(r.Codmes)}`
            + (r.Carteras ? ` · referencia ${r.Carteras}` : "")
            + (r.SbsDetalle ? ` · ${seNum(r.SbsDetalle)} deudas por entidad` : "")
            + (r.Correos ? ` · ${seNum(r.Correos)} correos para la base de correos` : "");
        sePintarTelefonos("resultadoTelefonos", "opcionesTelefonosResultado", p.Token,
                          r.Telefonos || p.Telefonos, p.TelefonosDescartados);
        // El detalle SBS se guarda aparte: si falla, la carga igual queda guardada y aquí se avisa (Hardy, 10/12/2026).
        const avisoSbs = (r.Avisos || []).filter(a => a.includes("SBS") || a.includes("correos de Search")).join(" ");
        seMensaje(avisoSbs, !!avisoSbs);
        seSondearAplicacion();
        await seCargarLista();
    } catch (error) { seError(error); }
    finally { se("btnGuardar").disabled = false; }
}

async function seSondearAplicacion() {
    clearTimeout(seEstado.sondeo);
    try {
        const a = await sePedir(`${SEARCH_API}/aplicacion`);
        const caja = se("aplicacion");
        caja.classList.toggle("error", !!a.error);
        if (a.en_curso) {
            caja.textContent = "Aplicando al generador… (unos minutos)";
            seEstado.sondeo = setTimeout(seSondearAplicacion, 10000);
        } else if (a.error) {
            caja.textContent = "No se pudo aplicar al generador; se aplicará en el job diario. Revisa el log del CRM.";
        } else {
            caja.textContent = "Listo: actualiza la cartera en el generador para ver los datos.";
            seCargarCobertura().catch(seError);
        }
    } catch (error) { seError(error); }
}

// ---------------------------------------------------------------- historial y corrección de carteras
async function seCargarLista() {
    const datos = await sePedir(SEARCH_API);
    seEstado.carteras = datos.carteras_detalle || (datos.carteras || []).map(id => ({ IdCartera: id, Nombre: "", Grupo: "CARTERAS" }));
    seEstado.periodoActual = String(datos.periodo_actual || periodoActualLocal());
    seEstado.biConfigurado = !!datos.bi_configurado;
    sePintarCarterasBI();
    if (!se("codmes").value) { se("codmes").value = seEstado.periodoActual; sePintarPeriodo(); }
    seEstado.cargas = datos.cargas || [];
    se("cargas").innerHTML = seEstado.cargas.length
        ? seEstado.cargas.map((fila, i) => `<tr data-fila="${i}"><td>${seEsc(periodoTexto(fila.Codmes) || fila.Codmes)}</td>
            <td>${seEsc(fila.Carteras || "—")}</td><td>${seEsc(fila.Archivo || "—")}</td>
            <td class="num">${seNum(fila.Dni)}</td><td>${seEsc(fila.Usuario)}</td>
            <td>${seEsc(String(fila.UltimaCarga || "—").replace("T", " ").slice(0, 16))}</td>
            <td class="se-telefonos-fila">${seBotonesTelefonosFila(fila.TokenTelefonos)}</td>
            <td><button type="button" class="se-enlace" data-editar="${i}">Corregir carteras</button></td></tr>`).join("")
        : '<tr><td colspan="8" class="se-vacio">Aún no hay datos complementarios cargados.</td></tr>';
}

function seEditarCarteras(i) {
    const fila = seEstado.cargas[i];
    if (!fila) return;
    se("cargas").querySelector(".se-editor")?.remove();
    const marcadas = new Set(String(fila.Carteras || "").split(",").filter(Boolean).map(Number));
    const editor = document.createElement("tr");
    editor.className = "se-editor";
    editor.innerHTML = `<td colspan="7"><div class="se-grupos">${htmlCarterasAgrupadas(`ed${i}`, marcadas)}</div>
        <div class="se-pie"><span class="se-espacio"></span>
        <button type="button" class="se-secundario" data-cancelar-editor>Cancelar</button>
        <button type="button" data-guardar-editor="${i}">Guardar carteras</button></div></td>`;
    se("cargas").querySelector(`tr[data-fila="${i}"]`).after(editor);
    seActivarGrupos(editor);
}

async function seGuardarCarteras(i, editor) {
    const fila = seEstado.cargas[i];
    try {
        await sePedir(`${SEARCH_API}/etiqueta`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ codmes: Number(fila.Codmes), archivo: fila.Archivo, carteras_anterior: fila.Carteras,
                                   carteras: seSeleccion(editor) }),
        });
        seMensaje("Carteras de referencia corregidas.");
        await seCargarLista();
    } catch (error) { seError(error); }
}

function seClicHistorial(evento) {
    const objetivo = evento.target;
    const telefonos = objetivo?.closest?.("[data-token]");
    if (telefonos) { seDescargarTelefonosDe(telefonos, "quitarFicticiosHistorial"); return; }
    if (objetivo?.dataset?.editar !== undefined) seEditarCarteras(Number(objetivo.dataset.editar));
    else if (objetivo?.dataset?.cancelarEditor !== undefined) objetivo.closest(".se-editor")?.remove();
    else if (objetivo?.dataset?.guardarEditor !== undefined) seGuardarCarteras(Number(objetivo.dataset.guardarEditor), objetivo.closest(".se-editor"));
}

// ---------------------------------------------------------------- teléfonos de bases internas
const OPCIONES_BI = [["TODO", "Todo", "TODO", 36], ...OPCIONES_TELEFONOS.map(([c, t, , o, m]) => [c, t, o, m])];

function sePintarCarterasBI() {
    const actual = se("biCartera").value;
    se("biCartera").innerHTML = '<option value="">Elige una cartera</option>'
        + seGrupos(seEstado.carteras).map(([grupo, lista]) => `<optgroup label="${seEsc(grupo)}">`
            + lista.map(c => `<option value="${c.IdCartera}">${c.IdCartera} ${seEsc(c.Nombre)}</option>`).join("")
            + "</optgroup>").join("");
    if (actual) se("biCartera").value = actual;
    se("btnBuscarBI").disabled = !seEstado.biConfigurado;
    seEstadoLocal("biEstado", seEstado.biConfigurado ? ""
        : "Falta conectar el CRM con la PC de bases internas (variables BI_DB_* en el .env del servidor).", seEstado.biConfigurado ? "" : "error");
}

async function seBuscarBI() {
    const idcartera = Number(se("biCartera").value);
    if (!idcartera) { seMensaje("Elige la cartera para buscar en las bases internas.", true); return; }
    se("btnBuscarBI").disabled = true;
    se("btnBuscarBI").classList.add("ocupado");
    se("biResultado").hidden = true;
    seMensaje("");
    seEstadoLocal("biEstado", "Buscando en las bases internas…", "proceso");
    try {
        const r = await sePedir(`${BI_API}/telefonos`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ idcartera }) });
        const todo = r.Opciones?.TODO || {};
        // Teléfonos válidos encontrados = los que ya están en SISCOB + los nuevos (opción Todo).
        const nuevos = Number(todo.telefonos || 0);
        const validos = Number(todo.ya_en_siscob || 0) + nuevos;
        se("biResumen").textContent = `${seNum(r.DniBuscados)} clientes activos · ${seNum(r.DniConTelefonoBI)} con teléfono en `
            + `bases internas · ${seNum(validos)} teléfonos encontrados: ${seNum(todo.ya_en_siscob)} ya están en SISCOB y `
            + (nuevos ? `${seNum(nuevos)} son nuevos para cargar` : "no hay ninguno nuevo para cargar");
        se("biOpciones").innerHTML = OPCIONES_BI.map(([clave, titulo, opcion, meses]) => {
            const o = r.Opciones?.[clave] || {};
            return `<button type="button" class="se-opcion" data-bi-token="${seEsc(r.Token)}" data-opcion="${opcion}" data-meses="${meses}">
                <span>${titulo}</span><b>${seNum(o.telefonos)}</b><small>teléfonos · ${seNum(o.dni)} DNI</small></button>`;
        }).join("");
        se("biResultado").hidden = false;
        seEstadoLocal("biEstado", `Búsqueda en ${seNum(r.SegundosBI)} s. Disponible por ${r.VenceEnHoras} horas.`, "ok");
        seMensaje("Búsqueda en bases internas lista: elige qué teléfonos descargar.");
    } catch (error) {
        // El error se ve junto al botón (donde está el usuario) y también en el aviso flotante.
        if (!(error instanceof SesionInvalidaError)) seEstadoLocal("biEstado", error.message || "No se pudo buscar.", "error");
        seError(error);
    } finally {
        se("btnBuscarBI").disabled = !seEstado.biConfigurado;
        se("btnBuscarBI").classList.remove("ocupado");
    }
}

async function seDescargarBI(evento) {
    const boton = evento.target.closest?.("[data-bi-token]");
    if (!boton) return;
    const params = new URLSearchParams({ opcion: boton.dataset.opcion, meses: boton.dataset.meses });
    boton.disabled = true;
    try {
        await seDescargar(`${BI_API}/${encodeURIComponent(boton.dataset.biToken)}/telefonos.xlsx?${params}`, "FONOS_BI.xlsx");
    } catch (error) { seError(error); }
    finally { boton.disabled = false; }
}

// ---------------------------------------------------------------- inicio
document.addEventListener("DOMContentLoaded", async () => {
    if (typeof asegurarSesionBackend !== "function" || !(await asegurarSesionBackend())) return;
    const zona = se("zona");
    se("archivos").addEventListener("change", () => seElegirArchivos(se("archivos").files));
    ["dragenter", "dragover"].forEach(n => zona.addEventListener(n, e => { e.preventDefault(); zona.classList.add("activa"); }));
    ["dragleave", "drop"].forEach(n => zona.addEventListener(n, e => { e.preventDefault(); zona.classList.remove("activa"); }));
    zona.addEventListener("drop", e => seElegirArchivos(e.dataTransfer?.files));
    se("codmes").addEventListener("input", sePintarPeriodo);
    se("formRevisar").addEventListener("submit", seRevisar);
    se("opcionesTelefonos").addEventListener("click", seDescargadorTelefonos("quitarFicticios"));
    se("opcionesTelefonosResultado").addEventListener("click", seDescargadorTelefonos("quitarFicticiosResultado"));
    se("btnResumen").addEventListener("click", seDescargarResumen);
    se("btnCancelar").addEventListener("click", seCancelar);
    se("btnGuardar").addEventListener("click", seGuardar);
    seActivarGrupos(se("carterasRevision"));
    se("cobertura").addEventListener("change", seActualizarBotonDni);
    se("btnDniFaltantes").addEventListener("click", seDescargarDni);
    se("btnCobertura").addEventListener("click", () => seCargarCobertura().catch(seError));
    se("btnRefrescar").addEventListener("click", () => seCargarLista().catch(seError));
    se("cargas").addEventListener("click", seClicHistorial);
    se("btnBuscarBI").addEventListener("click", seBuscarBI);
    se("biOpciones").addEventListener("click", seDescargarBI);
    se("mensaje").addEventListener("click", evento => {
        if (evento.target.closest?.(".se-aviso-cerrar")) evento.target.closest(".se-aviso")?.remove?.();
    });
    try {
        await seCargarLista();
        await seCargarCobertura();
    } catch (error) { seError(error); }
});
