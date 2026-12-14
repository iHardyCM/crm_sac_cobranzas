// Correos de cobranza (14/12/2026): base de envío para Teleprom y cargas de archivos.
// Las reglas (fuentes, devoluciones, condiciones, tipo de cartera) están en el backend (/correos/*); aquí solo se muestran.
const CORREOS_API = `${location.protocol}//${location.hostname}:8000/correos`;
const co = id => document.getElementById(id);
const coEsc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const coNum = v => Number(v || 0).toLocaleString("es-PE");
const coSoles = v => (v === null || v === undefined) ? "—" : `S/ ${Number(v).toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const TIPO_TEXTO = { DEVOLUCIONES: "Teleprom", CORREOS: "Correos", LISTA_NEGRA: "Lista negra" };
const CATEGORIA_TEXTO = {
    EXITO: "Éxito (aceptado, abierto, clic)", PENDIENTE: "Esperando entrega", TEMPORAL: "Rebote temporal",
    PERMANENTE: "Rebote o rechazo", INVALIDO: "Inválido", DESUSCRITO: "Desuscrito (solo este banco)",
    SPAM: "Spam (solo este banco)", OTRO: "Otro fallido"
};
const coEstado = { token: null, nombre: null, entidades: [] };

function coMensaje(texto, error = false) {
    const caja = co("mensaje");
    if (!caja) return;
    if (!texto) { caja.innerHTML = ""; return; }
    const aviso = document.createElement("div");
    aviso.className = `co-aviso${error ? " error" : ""}`;
    aviso.setAttribute?.("role", error ? "alert" : "status");
    aviso.innerHTML = `<span>${coEsc(texto)}</span><button type="button" aria-label="Cerrar aviso">×</button>`;
    aviso.querySelector?.("button")?.addEventListener("click", () => aviso.remove());
    caja.appendChild?.(aviso);
    if (!error) setTimeout(() => aviso.remove?.(), 6000);
}

function coEstadoLocal(id, texto, tono = "") {
    const caja = co(id);
    if (!caja) return;
    caja.textContent = texto || "";
    caja.className = `co-estado${tono ? ` ${tono}` : ""}`;
}

async function coPedir(url, opciones) {
    const r = await fetchConSesion(url, opciones);
    if (!r.ok) {
        const porDefecto = typeof esAccesoDenegado === "function" && esAccesoDenegado(r)
            ? "Solo administración y jefes de cartera arman las bases de correos." : "No se pudo completar la operación.";
        throw new Error(await mensajeErrorRespuesta(r, porDefecto));
    }
    return r.json();
}

function coOcupado(boton, si) {
    if (!boton) return;
    boton.disabled = si;
    boton.classList.toggle("ocupado", si);
}

// ---------------------------------------------------------------- base de envío
function coMarcados(id) {
    return Array.from(co(id).querySelectorAll("input:checked"), c => c.value);
}

function coOpciones() {
    return {
        quitar_condiciones: coMarcados("chkCondicion"),
        quitar_pdp: coMarcados("chkPdp"),
        quitar_temporales: co("chkTemporales").checked,
        usar_bases_internas: co("chkBI").checked,
        usar_archivos: co("chkArchivos").checked
    };
}

function coLista(id, datos) {
    const entradas = Object.entries(datos || {});
    co(id).innerHTML = entradas.length
        ? entradas.map(([k, v]) => `<li><span>${coEsc(k)}</span><b>${coNum(v)}</b></li>`).join("")
        : '<li><span>—</span></li>';
}

function coMostrarResumen(r) {
    const tiles = [
        ["Correos en la base", coNum(r.correos_base)],
        ["Clientes en la base", `${coNum(r.clientes_base)} de ${coNum(r.clientes)}`],
        ["Deuda total", coSoles(r.deuda_total_base)],
        r.importe_base !== null && r.importe_base !== undefined ? ["Importe de cancelación", coSoles(r.importe_base)] : ["Capital", coSoles(r.capital_base)],
        ["Correos quitados", coNum(r.correos_quitados)],
        ["Para revisar", coNum(r.revisar), r.revisar > 0]
    ];
    co("tiles").innerHTML = tiles.map(([t, v, alerta]) =>
        `<div class="co-tile${alerta ? " alerta" : ""}"><span>${coEsc(t)}</span><b>${coEsc(v)}</b></div>`).join("");
    co("avisos").innerHTML = (r.avisos || []).map(a => `<li>${coEsc(a)}</li>`).join("");
    coLista("motivos", r.quitados_por_motivo);
    coLista("fuentes", r.por_fuente);
    co("resultado").hidden = false;
}

async function coGenerar() {
    const boton = co("btnGenerar");
    coOcupado(boton, true);
    co("resultado").hidden = true;
    coEstadoLocal("estadoBase", "Armando la base: asignación, bases internas y devoluciones…", "proceso");
    try {
        const datos = await coPedir(`${CORREOS_API}/generar`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ idcartera: Number(co("selCartera").value), opciones: coOpciones() })
        });
        coEstado.token = datos.token;
        coEstado.nombre = datos.nombre;
        coMostrarResumen(datos.resumen);
        coEstadoLocal("estadoBase", `Lista: ${coNum(datos.resumen.correos_base)} correos.`, "ok");
    } catch (error) {
        coEstadoLocal("estadoBase", error.message, "error");
    } finally {
        coOcupado(boton, false);
    }
}

async function coDescargar() {
    if (!coEstado.token) return;
    try {
        const r = await fetchConSesion(`${CORREOS_API}/descarga/${encodeURIComponent(coEstado.token)}`);
        if (!r.ok) throw new Error(await mensajeErrorRespuesta(r, "No se pudo descargar."));
        const enlace = document.createElement("a");
        enlace.href = URL.createObjectURL(await r.blob());
        enlace.download = coEstado.nombre || "correos.zip";
        document.body.appendChild(enlace);
        enlace.click();
        setTimeout(() => { URL.revokeObjectURL(enlace.href); enlace.remove(); }, 1000);
    } catch (error) {
        coMensaje(error.message, true);
    }
}

// ---------------------------------------------------------------- cargas
function coFormulario(conHoja) {
    const archivo = co("archivo").files?.[0];
    if (!archivo) throw new Error("Elige el archivo.");
    const datos = new FormData();
    datos.append("archivo", archivo);
    datos.append("tipo", co("selTipo").value);
    if (conHoja && co("selHoja").value) datos.append("hoja", co("selHoja").value);
    return datos;
}

function coMostrarPrevia(p) {
    const filas = [
        ["Hojas que se usan", (p.hojas_usadas || []).join(", ") || "—"],
        ["Hojas sin las columnas necesarias", (p.hojas_ignoradas || []).join(", ") || "ninguna"],
        ["Filas del archivo", coNum(p.filas_archivo)],
        ["Correos distintos", coNum(p.correos)]
    ];
    if (p.documentos !== undefined) filas.push(["Documentos distintos", coNum(p.documentos)]);
    if (p.desde) filas.push(["Envíos", `del ${p.desde} al ${p.hasta}`]);
    for (const [cat, n] of Object.entries(p.por_categoria || {})) filas.push([CATEGORIA_TEXTO[cat] || cat, coNum(n)]);
    for (const r of p.remitentes || []) {
        filas.push([`Buzón ${r.remitente}`, `${coNum(r.filas)} filas · ${r.banco || "SIN BANCO: se usa el banco elegido"}`]);
    }
    co("previa").innerHTML = filas.map(([k, v]) => `<li><span>${coEsc(k)}</span><b>${coEsc(v)}</b></li>`).join("");
    co("previa").hidden = false;
    const hojas = p.hojas || [];
    if (hojas.length > 1) {
        const actual = co("selHoja").value;
        co("selHoja").innerHTML = '<option value="">Todas las que tengan las columnas</option>'
            + hojas.map(h => `<option value="${coEsc(h)}"${h === actual ? " selected" : ""}>${coEsc(h)}</option>`).join("");
        co("campoHoja").hidden = false;
    }
}

async function coRevisar() {
    const boton = co("btnRevisar");
    coOcupado(boton, true);
    co("btnGuardar").disabled = true;
    coEstadoLocal("estadoCarga", "Leyendo el archivo…", "proceso");
    try {
        const p = await coPedir(`${CORREOS_API}/cargas/previa`, { method: "POST", body: coFormulario(true) });
        coMostrarPrevia(p);
        coEstadoLocal("estadoCarga", "Revisa el resumen y guarda.", "ok");
        co("btnGuardar").disabled = false;
    } catch (error) {
        coEstadoLocal("estadoCarga", error.message, "error");
    } finally {
        coOcupado(boton, false);
    }
}

async function coGuardar() {
    const boton = co("btnGuardar");
    coOcupado(boton, true);
    coEstadoLocal("estadoCarga", "Guardando… (la descarga histórica puede tardar unos minutos)", "proceso");
    try {
        const datos = coFormulario(true);
        datos.append("id_entidad", co("selEntidad").value);
        if (co("selTipo").value === "CORREOS") datos.append("fuente", co("txtFuente").value);
        const r = await coPedir(`${CORREOS_API}/cargas`, { method: "POST", body: datos });
        const repetidas = r.filas_ya_cargadas ? ` (${coNum(r.filas_ya_cargadas)} ya estaban cargadas)` : "";
        coEstadoLocal("estadoCarga", `Guardada la carga ${r.id_carga}: ${coNum(r.filas_guardadas)} filas nuevas${repetidas}.`, "ok");
        coMensaje(`Carga ${r.id_carga} guardada.`);
        co("archivo").value = "";
        co("previa").hidden = true;
        co("campoHoja").hidden = true;
        await coCargarInicio();
    } catch (error) {
        coEstadoLocal("estadoCarga", error.message, "error");
        boton.disabled = false;
    } finally {
        boton.classList.remove("ocupado");
    }
}

async function coAnular(id) {
    if (!confirm(`¿Anular la carga ${id}? Deja de usarse al armar la base.`)) return;
    try {
        await coPedir(`${CORREOS_API}/cargas/${id}/anular`, { method: "POST" });
        coMensaje(`Carga ${id} anulada.`);
        await coCargarInicio();
    } catch (error) {
        coMensaje(error.message, true);
    }
}

function coFecha(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return isNaN(d) ? String(iso) : d.toLocaleString("es-PE", { dateStyle: "short", timeStyle: "short" });
}

function coPintarCargas(cargas) {
    co("cargas").innerHTML = cargas.length ? cargas.map(c => `
        <tr class="${c.Estado === "ANULADA" ? "co-anulada" : ""}">
            <td>${coEsc(c.IdCarga)}</td><td><span class="co-chip">${coEsc(TIPO_TEXTO[c.Tipo] || c.Tipo)}</span></td>
            <td>${coEsc(c.Entidad)}</td><td>${coEsc(c.Fuente || "")}</td><td>${coEsc(c.Archivo)}</td><td>${coEsc(c.Hojas || "")}</td>
            <td class="num">${coNum(c.FilasGuardadas)}</td><td>${coEsc(c.Usuario)}</td><td>${coEsc(coFecha(c.FechaCarga))}</td>
            <td>${c.Estado === "VIGENTE" ? `<button type="button" class="co-mini" data-anular="${Number(c.IdCarga)}">Anular</button>` : "Anulada"}</td>
        </tr>`).join("") : '<tr><td colspan="10">Aún no hay archivos cargados.</td></tr>';
}

async function coCargarInicio() {
    const datos = await coPedir(`${CORREOS_API}/inicio`);
    const cartera = co("selCartera").value;
    co("selCartera").innerHTML = datos.carteras.map(c =>
        `<option value="${Number(c.IdCartera)}"${String(c.IdCartera) === cartera ? " selected" : ""}>${Number(c.IdCartera)} · ${coEsc(c.Nombre)}</option>`).join("");
    coEstado.entidades = datos.entidades || [];
    coPintarEntidades();
    coPintarCargas(datos.cargas || []);
}

// En resultados de Teleprom se puede elegir «según el remitente»: la descarga histórica trae varios bancos y cada
// fila dice su buzón de salida (correo.Remitente lo asocia al banco).
function coPintarEntidades() {
    const actual = co("selEntidad").value;
    const remitente = co("selTipo").value === "DEVOLUCIONES"
        ? `<option value=""${actual === "" ? " selected" : ""}>Según el remitente (descarga histórica)</option>` : "";
    co("selEntidad").innerHTML = remitente + coEstado.entidades.map(e => {
        const carteras = (e.carteras_detalle || []).map(c => c.id).join(", ");
        return `<option value="${Number(e.id)}"${String(e.id) === actual ? " selected" : ""}>${coEsc(e.codigo)}${carteras ? ` (${coEsc(carteras)})` : ""}</option>`;
    }).join("");
}

function coIniciar() {
    co("btnGenerar").addEventListener("click", coGenerar);
    co("btnDescargar").addEventListener("click", coDescargar);
    co("btnRevisar").addEventListener("click", coRevisar);
    co("btnGuardar").addEventListener("click", coGuardar);
    co("selTipo").addEventListener("change", () => {
        co("campoFuente").hidden = co("selTipo").value !== "CORREOS";
        coPintarEntidades();
        co("btnGuardar").disabled = true;
        co("previa").hidden = true;
    });
    co("archivo").addEventListener("change", () => {
        co("btnGuardar").disabled = true;
        co("previa").hidden = true;
        co("campoHoja").hidden = true;
        co("selHoja").innerHTML = "";
    });
    co("cargas").addEventListener("click", e => {
        const id = e.target?.dataset?.anular;
        if (id) coAnular(Number(id));
    });
    coCargarInicio().catch(error => {
        if (!(typeof SesionInvalidaError !== "undefined" && error instanceof SesionInvalidaError)) coMensaje(error.message, true);
    });
}

if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("DOMContentLoaded", coIniciar);
}
