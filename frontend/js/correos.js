// Correos de cobranza (14/12/2026): base de envío para Teleprom y cargas de archivos.
// Fase 1c: descarga directa de cada archivo, inválidos de la cartera para corregir, buscador, correcciones y lista negra.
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
const coEstado = { token: null, archivos: [], entidades: [] };
const ARCHIVO_TEXTO = { base: "Descargar base", operacion: "Base por operación", control: "Control" };
const ALCANCE_TEXTO = { TODOS: "Todos los bancos", BANCO: "Banco", CARTERA: "Cartera" };
// Formato de cada archivo que se sube (lo que el backend reconoce por nombre de columna).
const FORMATOS = {
    DEVOLUCIONES: { texto: "Tal como sale de Teleprom: el Excel «Detalles» de un envío (Correo, Estado, Causa, Fecha/Hora) o el .zip de la descarga histórica. No hay que tocarlo." },
    CORREOS: {
        texto: "Una columna de documento (DOCUMENTO, NRO_DOCUMENTO, NRO_DOC, DNI o RUC_DNI) y una o más columnas de correo (cualquier nombre que contenga CORREO o MAIL: CORREO, EMAIL_1, EMAIL_2…).",
        cabecera: ["DOCUMENTO", "CORREO"], nombre: "plantilla_correos.csv"
    },
    LISTA_NEGRA: {
        texto: "DOCUMENTO y/o CORREO (basta uno de los dos por fila) y, si quieres, MOTIVO. Con un banco elegido vale para ese banco; con «Todos los bancos», para todos. Por cartera, agrégalos en Lista negra (4).",
        cabecera: ["DOCUMENTO", "CORREO", "MOTIVO"], nombre: "plantilla_lista_negra.csv"
    }
};
const coLn = { pagina: 1, total: 0, porPagina: 25, espera: null };

function coPlantilla(cabecera, nombre) {
    const enlace = document.createElement("a");
    enlace.href = URL.createObjectURL(new Blob(["\ufeff" + cabecera.join(";") + "\r\n"], { type: "text/csv;charset=utf-8" }));
    enlace.download = nombre;
    document.body.appendChild(enlace);
    enlace.click();
    setTimeout(() => { URL.revokeObjectURL(enlace.href); enlace.remove(); }, 1000);
}

// Caja de archivo: muestra el nombre y el tamaño, y acepta arrastrar y soltar.
function coTamano(bytes) {
    if (bytes >= 1048576) return `${(bytes / 1048576).toLocaleString("es-PE", { maximumFractionDigits: 1 })} MB`;
    return `${Math.max(1, Math.round(bytes / 1024)).toLocaleString("es-PE")} KB`;
}

function coPintarArchivo(input) {
    const caja = input.closest?.(".co-archivo");
    if (!caja) return;
    const nombre = caja.querySelector("[data-nombre]"), detalle = caja.querySelector("[data-detalle]");
    nombre.dataset.vacio ??= nombre.textContent;
    detalle.dataset.vacio ??= detalle.textContent;
    const archivo = input.files?.[0];
    caja.classList.toggle("con-archivo", !!archivo);
    nombre.textContent = archivo ? archivo.name : nombre.dataset.vacio;
    detalle.textContent = archivo ? `${coTamano(archivo.size)} · clic para cambiarlo` : detalle.dataset.vacio;
    caja.querySelector(".co-archivo-boton").textContent = archivo ? "Cambiar" : "Elegir";
}

function coLimpiarArchivo(id) {
    co(id).value = "";
    coPintarArchivo(co(id));
}

function coPrepararArchivos() {
    document.querySelectorAll(".co-archivo").forEach(caja => {
        const input = caja.querySelector("input[type=file]");
        input.addEventListener("change", () => coPintarArchivo(input));
        ["dragenter", "dragover"].forEach(ev => caja.addEventListener(ev, e => { e.preventDefault(); caja.classList.add("arrastrando"); }));
        ["dragleave", "drop"].forEach(ev => caja.addEventListener(ev, () => caja.classList.remove("arrastrando")));
        caja.addEventListener("drop", e => {
            e.preventDefault();
            if (!e.dataTransfer?.files?.length) return;
            input.files = e.dataTransfer.files;
            input.dispatchEvent(new Event("change"));
        });
    });
}

function coPintarFormato() {
    const f = FORMATOS[co("selTipo").value] || {};
    co("formatoCarga").textContent = f.texto || "";
    co("btnPlantillaCarga").hidden = !f.cabecera;
}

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
        usar_archivos: co("chkArchivos").checked,
        omitir_invalidos: co("chkOmitirInvalidos").checked
    };
}

function coLista(id, datos) {
    const entradas = Object.entries(datos || {});
    co(id).innerHTML = entradas.length
        ? entradas.map(([k, v]) => `<li><span>${coEsc(k)}</span><b>${coNum(v)}</b></li>`).join("")
        : '<li><span>—</span></li>';
}

function coMostrarResumen(r) {
    // Primera fila: conteos; segunda: montos a lo ancho (no se cortan aunque pasen los S/ 10 millones)
    const tiles = [
        ["Correos en la base", coNum(r.correos_base)],
        ["Clientes en la base", coNum(r.clientes_base), "", `de ${coNum(r.clientes)}`],
        ["Correos quitados", coNum(r.correos_quitados)],
        ["Para revisar", coNum(r.revisar), r.revisar > 0 ? "alerta" : ""],
        ["Deuda total", coSoles(r.deuda_total_base), "monto"],
        r.importe_base !== null && r.importe_base !== undefined
            ? ["Importe de cancelación", coSoles(r.importe_base), "monto"] : ["Capital", coSoles(r.capital_base), "monto"]
    ];
    co("tiles").innerHTML = tiles.map(([t, v, clase, extra]) =>
        `<div class="co-tile ${clase || ""}"><span>${coEsc(t)}</span><b title="${coEsc(v)}">${coEsc(v)}${extra ? ` <small>${coEsc(extra)}</small>` : ""}</b></div>`).join("");
    co("avisos").innerHTML = (r.avisos || []).map(a => `<li>${coEsc(a)}</li>`).join("");
    coLista("motivos", r.quitados_por_motivo);
    coLista("fuentes", r.por_fuente);
    co("resultado").hidden = false;
}

function coPintarDescargas() {
    co("descargas").innerHTML = coEstado.archivos.map(a =>
        `<button type="button" class="${a.tipo === "control" ? "co-secundario" : ""}" data-descargar="${coEsc(a.tipo)}" title="${coEsc(a.nombre)}">${coEsc(ARCHIVO_TEXTO[a.tipo] || a.tipo)}</button>`).join("");
}

const ACCION_TEXTO = { CORREGIR: "Corregir", VALIDO: "Usar", DESCARTAR: "Descartar" };
const ACCION_AYUDA = { CORREGIR: "Reemplazarlo por el correo correcto", VALIDO: "Está bien, usarlo aunque Teleprom lo marcó inválido", DESCARTAR: "No se puede corregir: no vuelve a aparecer" };

function coPintarInvalidos(invalidos, total, conSugerencia = 0) {
    co("bloqueInvalidos").hidden = !invalidos.length;
    coEstadoLocal("estadoInvalidos", total > invalidos.length ? `La tabla muestra ${coNum(invalidos.length)} de ${coNum(total)}; los botones de arriba resuelven todos.` : "");
    const textos = {
        SUGERENCIAS_Y_DESCARTAR: `Corregir ${coNum(conSugerencia)} con sugerencia y descartar ${coNum(total - conSugerencia)}`,
        SUGERENCIAS: `Solo corregir los ${coNum(conSugerencia)} con sugerencia`, DESCARTAR: `Descartar todos (${coNum(total)})`
    };
    co("bloqueInvalidos").querySelectorAll("[data-todos]").forEach(b => {
        b.textContent = textos[b.dataset.todos];
        b.hidden = !conSugerencia && b.dataset.todos !== "DESCARTAR";
    });
    co("invalidos").innerHTML = invalidos.map(f => {
        const sintaxis = /SINTAXIS/.test(f.MOTIVO || "");
        const accion = f.SUGERENCIA ? "CORREGIR" : "";
        // «Usar» no tiene sentido si el correo está mal escrito: se corrige o se descarta
        const botones = Object.entries(ACCION_TEXTO).filter(([v]) => !(v === "VALIDO" && sintaxis))
            .map(([v, t]) => `<button type="button" data-accion="${v}" title="${coEsc(ACCION_AYUDA[v])}" aria-pressed="${v === accion}">${t}</button>`).join("");
        const devuelto = /DEVOLUCI[ÓO]N: INVALIDO/.test(f.MOTIVO || "");
        return `<tr class="accion-${accion}" data-original="${coEsc(f.EMAIL)}" data-accion-fila="${accion}" data-sugerencia="${f.SUGERENCIA ? "1" : ""}" data-sintaxis="${sintaxis ? "1" : ""}" data-devuelto="${devuelto ? "1" : ""}">
            <td>${coEsc(f.DOCUMENTO)}<small>${coEsc(f.NOMBRE)}</small></td>
            <td>${coEsc(f.EMAIL)}<small>${coEsc(f.MOTIVO)}</small></td>
            <td><div class="co-accion" role="group" aria-label="Qué hacer con ${coEsc(f.EMAIL)}">${botones}</div></td>
            <td><input class="co-corregir${f.SUGERENCIA ? " sugerido" : ""}" value="${coEsc(f.SUGERENCIA || "")}" placeholder="correo correcto" aria-label="Correo correcto de ${coEsc(f.EMAIL)}"></td></tr>`;
    }).join("");
}

// tocada: la decisión es del usuario (no la sugerencia automática) y manda sobre los botones masivos
function coAccionFila(fila, accion) {
    if (accion && !fila.querySelector(`[data-accion="${accion}"]`)) return;
    fila.dataset.accionFila = accion;
    fila.dataset.tocada = accion ? "1" : "";
    fila.className = `accion-${accion}`;
    fila.querySelectorAll("[data-accion]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.accion === accion)));
}

function coParesInvalidos(soloTocadas = false) {
    const pares = [];
    for (const fila of co("invalidos").querySelectorAll("tr")) {
        const accion = fila.dataset.accionFila, corregido = fila.querySelector("input.co-corregir").value.trim();
        if (!accion || (soloTocadas && !fila.dataset.tocada) || (accion === "CORREGIR" && !corregido)) continue;
        pares.push({ original: fila.dataset.original, accion, corregido: accion === "CORREGIR" ? corregido : "" });
    }
    return pares;
}

function coEventosInvalidos() {
    co("invalidos").addEventListener("click", e => {
        const accion = e.target?.dataset?.accion;
        if (!accion) return;
        const fila = e.target.closest("tr");
        coAccionFila(fila, fila.dataset.accionFila === accion ? "" : accion);     // segundo clic: queda pendiente
        if (fila.dataset.accionFila === "CORREGIR") fila.querySelector("input.co-corregir").focus();
    });
    co("invalidos").addEventListener("input", e => {       // escribir el correo ya elige «Corregir»
        if (e.target.matches("input.co-corregir")) coAccionFila(e.target.closest("tr"), e.target.value.trim() ? "CORREGIR" : "");
    });
    co("bloqueInvalidos").addEventListener("click", e => {
        if (e.target?.dataset?.todos) { coResolverTodos(e.target.dataset.todos); return; }
        if (e.target?.dataset?.masivo !== "VALIDO") return;
        // Teleprom los devolvió como inválidos pero el correo está bien escrito (suelen estar mal tipificados)
        co("invalidos").querySelectorAll("tr").forEach(fila => {
            if (!fila.dataset.accionFila && !fila.dataset.sintaxis && !fila.dataset.sugerencia && fila.dataset.devuelto) coAccionFila(fila, "VALIDO");
        });
    });
    co("btnDeshacerMasivo").addEventListener("click", coDeshacerMasivo);
}

async function coResolverTodos(accion) {
    const token = coEstado.token, botones = co("bloqueInvalidos").querySelectorAll("button");
    botones.forEach(b => { b.disabled = true; });
    coEstadoLocal("estadoInvalidos", "Guardando…", "proceso");
    try {
        const r = await coPedir(`${CORREOS_API}/correcciones/masivo`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ token, accion, marcados: coParesInvalidos(true) })
        });
        coEstado.tokenMasivo = token;
        await coGenerar();
        co("masivoHecho").querySelector("span").textContent = `${coNum(r.guardadas)} correos resueltos${r.errores?.length ? ` y ${coNum(r.errores.length)} con error` : ""}.`;
        co("masivoHecho").hidden = false;
    } catch (error) {
        coEstadoLocal("estadoInvalidos", error.message, "error");
    } finally {
        botones.forEach(b => { b.disabled = false; });
    }
}

async function coDeshacerMasivo() {
    const boton = co("btnDeshacerMasivo");
    boton.disabled = true;
    try {
        const r = await coPedir(`${CORREOS_API}/correcciones/masivo/deshacer`, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: coEstado.tokenMasivo })
        });
        coMensaje(`${coNum(r.deshechas)} marcas quitadas. Volviendo a armar la base…`);
        await coGenerar();
    } catch (error) {
        coMensaje(error.message, true);
    } finally {
        boton.disabled = false;
    }
}

async function coGenerar() {
    const boton = co("btnGenerar");
    coOcupado(boton, true);
    co("resultado").hidden = true;
    co("masivoHecho").hidden = true;
    coEstadoLocal("estadoBase", "Armando la base: asignación, bases internas y devoluciones…", "proceso");
    try {
        const datos = await coPedir(`${CORREOS_API}/generar`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ idcartera: Number(co("selCartera").value), opciones: coOpciones() })
        });
        coEstado.token = datos.token;
        coEstado.archivos = datos.archivos || [];
        coMostrarResumen(datos.resumen);
        coPintarDescargas();
        coPintarInvalidos(datos.invalidos || [], datos.resumen.invalidos || 0, datos.invalidos_con_sugerencia || 0);
        const corregidos = datos.resumen.corregidos ? ` (${coNum(datos.resumen.corregidos)} corregidos)` : "";
        coEstadoLocal("estadoBase", `Lista: ${coNum(datos.resumen.correos_base)} correos${corregidos}.${
            co("chkOmitirInvalidos").checked && datos.resumen.invalidos ? ` ${coNum(datos.resumen.invalidos)} inválidos quedaron fuera sin revisar.` : ""}`, "ok");
    } catch (error) {
        coEstadoLocal("estadoBase", error.message, "error");
    } finally {
        coOcupado(boton, false);
    }
}

async function coDescargar(tipo) {
    const archivo = coEstado.archivos.find(a => a.tipo === tipo);
    if (!coEstado.token || !archivo) return;
    try {
        const r = await fetchConSesion(`${CORREOS_API}/descarga/${encodeURIComponent(coEstado.token)}/${encodeURIComponent(tipo)}`);
        if (!r.ok) throw new Error(await mensajeErrorRespuesta(r, "No se pudo descargar."));
        const enlace = document.createElement("a");
        enlace.href = URL.createObjectURL(await r.blob());
        enlace.download = archivo.nombre;
        document.body.appendChild(enlace);
        enlace.click();
        setTimeout(() => { URL.revokeObjectURL(enlace.href); enlace.remove(); }, 1000);
    } catch (error) {
        coMensaje(error.message, true);
    }
}

async function coGuardarPares(pares) {
    const r = await coPedir(`${CORREOS_API}/correcciones`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pares })
    });
    if (r.errores?.length) {
        coMensaje(`No se guardaron ${r.errores.length}: ${r.errores.slice(0, 3).map(e => `${e.original} (${e.motivo})`).join("; ")}`, true);
    }
    return r;
}

async function coCorregirInvalidos() {
    const pares = coParesInvalidos();
    if (!pares.length) { coEstadoLocal("estadoInvalidos", "Elige qué hacer con al menos un correo.", "error"); return; }
    const boton = co("btnCorregirInvalidos");
    coOcupado(boton, true);
    try {
        const r = await coGuardarPares(pares);
        coMensaje(`${coNum(r.guardadas)} correos guardados. Volviendo a armar la base…`);
        await coGenerar();
    } catch (error) {
        coEstadoLocal("estadoInvalidos", error.message, "error");
    } finally {
        coOcupado(boton, false);
    }
}

// ---------------------------------------------------------------- buscar y corregir
function coPintarCorreo(c) {
    const devol = c.devoluciones || [];
    const fuentes = (c.fuentes || []).map(f => `${f.Fuente} (${coNum(f.Documentos)} doc.)`).join(" · ")
        || "no está en los archivos cargados; puede venir de la asignación o de las bases internas";
    const chips = [c.sintaxis_ok ? "" : '<span class="co-chip malo">Sintaxis inválida</span>',
        c.correccion && c.correccion.original === c.email && c.correccion.tipo === "CORREGIR" ? `<span class="co-chip aviso">Se corrige a ${coEsc(c.correccion.corregido)}</span>` : "",
        c.correccion && c.correccion.original === c.email && c.correccion.tipo === "VALIDO" ? '<span class="co-chip bien">Marcado como correcto</span>' : "",
        c.correccion && c.correccion.original === c.email && c.correccion.tipo === "DESCARTAR" ? '<span class="co-chip malo">Descartado</span>' : "",
        c.correccion && c.correccion.corregido === c.email ? `<span class="co-chip bien">Corrección de ${coEsc(c.correccion.original)}</span>` : "",
        devol.length ? "" : '<span class="co-chip bien">Sin devoluciones</span>'].join("");
    const anular = c.correccion ? `<button type="button" class="co-link" data-anular-correccion="${coEsc(c.correccion.original)}">Quitar marca</button>` : "";
    return `<article class="co-correo">
        <header><b>${coEsc(c.email)}</b>${chips}</header>
        <small>Fuentes: ${coEsc(fuentes)}</small>
        ${devol.length ? `<ul class="co-lista">${devol.map(d => `<li><span>${coEsc(CATEGORIA_TEXTO[d.Categoria] || d.Categoria)} · ${coEsc(d.Causa || "")} · ${coEsc(d.Banco)}</span><b>${coNum(d.Veces)} · ${coEsc(coFecha(d.Ultima))}</b></li>`).join("")}</ul>` : ""}
        <div class="co-fila">
            <input class="co-corregir" data-original="${coEsc(c.email)}" placeholder="correo correcto" aria-label="Correo correcto">
            <button type="button" class="co-secundario co-chico" data-corregir="${coEsc(c.email)}">Corregir</button>
            ${c.sintaxis_ok ? `<button type="button" class="co-link" data-marcar="VALIDO" data-email="${coEsc(c.email)}">Está bien, usarlo</button>` : ""}
            <button type="button" class="co-link" data-marcar="DESCARTAR" data-email="${coEsc(c.email)}">Descartar</button>
            <button type="button" class="co-link" data-negra="${coEsc(c.email)}">Lista negra</button>
            ${anular}
        </div>
    </article>`;
}

async function coBuscar() {
    const q = co("txtBuscar").value.trim();
    if (!q) return;
    const boton = co("btnBuscar");
    coOcupado(boton, true);
    try {
        const r = await coPedir(`${CORREOS_API}/buscar?q=${encodeURIComponent(q)}`);
        const negra = (r.lista_negra || []).length
            ? `<article class="co-correo"><header><b>En lista negra</b></header><ul class="co-lista">${r.lista_negra.map(l => `<li><span>${coEsc(l.Documento || l.Email)} · ${coEsc(ALCANCE_TEXTO[l.Alcance] || l.Alcance)} ${coEsc(l.Banco || (l.IdCartera ?? ""))} · ${coEsc(l.Motivo || "")}</span><b>${coEsc(l.Origen)}</b></li>`).join("")}</ul></article>` : "";
        const vacio = r.correos.length ? "" : `<p>${r.tipo === "DOCUMENTO" ? "Ese documento no tiene correos en los archivos cargados (Search, banco). Puede tenerlos en la asignación." : ""}</p>`;
        co("resultadoBuscar").innerHTML = r.correos.map(coPintarCorreo).join("") + negra + vacio
            + (r.tipo === "DOCUMENTO" ? `<div><button type="button" class="co-link" data-negra-doc="${coEsc(r.texto)}">Pasar el documento a lista negra</button></div>` : "");
    } catch (error) {
        co("resultadoBuscar").innerHTML = `<p class="co-estado error">${coEsc(error.message)}</p>`;
    } finally {
        coOcupado(boton, false);
    }
}

async function coAccionBusqueda(e) {
    const d = e.target?.dataset || {};
    try {
        if (d.corregir) {
            const input = e.target.parentElement.querySelector("input.co-corregir");
            if (!input.value.trim()) { input.focus(); return; }
            const r = await coGuardarPares([{ original: d.corregir, corregido: input.value.trim() }]);
            if (r.guardadas) { coMensaje(`Corregido: ${d.corregir} → ${input.value.trim()}`); await coBuscar(); }
        } else if (d.marcar) {
            const r = await coGuardarPares([{ original: d.email, accion: d.marcar }]);
            if (r.guardadas) { coMensaje(`${d.email}: ${ACCION_TEXTO[d.marcar].toLowerCase()}.`); await coBuscar(); }
        } else if (d.anularCorreccion) {
            if (!confirm(`¿Quitar la marca de ${d.anularCorreccion}? Vuelve a tratarse como antes.`)) return;
            await coPedir(`${CORREOS_API}/correcciones/anular`, {
                method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ original: d.anularCorreccion })
            });
            coMensaje("Marca quitada.");
            await coBuscar();
        } else if (d.negra || d.negraDoc) {
            co("lnEmail").value = d.negra || "";
            co("lnDocumento").value = d.negraDoc || "";
            co("lnMotivo").focus();
            co("tLista").scrollIntoView?.({ behavior: "smooth", block: "start" });
        }
    } catch (error) {
        coMensaje(error.message, true);
    }
}

async function coArchivoCorrecciones(confirmar) {
    const archivo = co("archivoCorrecciones").files?.[0];
    if (!archivo) { coEstadoLocal("estadoCorrecciones", "Elige el archivo.", "error"); return; }
    const boton = co(confirmar ? "btnGuardarCorrecciones" : "btnRevisarCorrecciones");
    coOcupado(boton, true);
    try {
        const datos = new FormData();
        datos.append("archivo", archivo);
        if (confirmar) datos.append("confirmar", "1");
        const r = await coPedir(`${CORREOS_API}/correcciones/archivo`, { method: "POST", body: datos });
        const errores = r.con_error ? ` · ${coNum(r.con_error)} con error (corregido inválido o igual al original)` : "";
        if (confirmar) {
            coEstadoLocal("estadoCorrecciones", `${coNum(r.guardadas)} correcciones guardadas${errores}.`, "ok");
            coLimpiarArchivo("archivoCorrecciones");
            co("btnGuardarCorrecciones").disabled = true;
        } else {
            coEstadoLocal("estadoCorrecciones", `${coNum(r.pares)} pares para guardar${errores}.`, "ok");
            co("btnGuardarCorrecciones").disabled = !r.pares;
        }
    } catch (error) {
        coEstadoLocal("estadoCorrecciones", error.message, "error");
        if (confirmar) boton.disabled = false;
    } finally {
        boton.classList.remove("ocupado");
        if (!confirmar) boton.disabled = false;
    }
}

// ---------------------------------------------------------------- lista negra
function coPintarAlcance() {
    const alcance = co("lnAlcance").value;
    co("campoLnBanco").hidden = alcance !== "BANCO";
    co("campoLnCartera").hidden = alcance !== "CARTERA";
}

function coPintarListaNegra(r) {
    coLn.total = r.total || 0;
    coLn.porPagina = r.por_pagina || 25;
    const filas = r.filas || [];
    co("listaNegra").innerHTML = filas.length ? filas.map(l => `
        <tr><td>${coEsc(l.Documento || "—")}${l.Email ? `<small>${coEsc(l.Email)}</small>` : ""}</td>
            <td>${coEsc(ALCANCE_TEXTO[l.Alcance] || l.Alcance)}${l.Alcance === "BANCO" ? `<small>${coEsc(l.Banco)}</small>` : l.Alcance === "CARTERA" ? `<small>${coEsc(l.IdCartera)}</small>` : ""}</td>
            <td>${coEsc(l.Motivo || "")}</td>
            <td>${coEsc(coFecha(l.Fecha))}<small>${coEsc(l.Usuario || "")}${l.Origen !== "MANUAL" ? ` · ${coEsc(l.Origen)}` : ""}</small></td>
            <td>${l.Origen === "MANUAL" ? `<button type="button" class="co-mini" data-levantar="${Number(l.IdListaNegra)}">Levantar</button>` : ""}</td></tr>`).join("")
        : '<tr><td colspan="5">Nada con ese filtro.</td></tr>';
    const paginas = Math.max(1, Math.ceil(coLn.total / coLn.porPagina));
    co("lnPagina").textContent = `Página ${coLn.pagina} de ${paginas}`;
    co("lnAnterior").disabled = coLn.pagina <= 1;
    co("lnSiguiente").disabled = coLn.pagina >= paginas;
    co("lnConteo").textContent = `${coNum(coLn.total)} con este filtro · ${coNum(r.manuales)} agregados aquí · ${coNum(r.por_archivo)} por archivo.`;
}

async function coCargarListaNegra() {
    const params = new URLSearchParams({
        q: co("lnBuscar").value.trim(), alcance: co("lnFiltroAlcance").value,
        origen: co("lnFiltroOrigen").value, pagina: String(coLn.pagina)
    });
    try {
        coPintarListaNegra(await coPedir(`${CORREOS_API}/lista-negra?${params}`));
    } catch (error) {
        co("listaNegra").innerHTML = `<tr><td colspan="5">${coEsc(error.message)}</td></tr>`;
    }
}

function coFiltrarListaNegra() {
    clearTimeout(coLn.espera);
    coLn.espera = setTimeout(() => { coLn.pagina = 1; coCargarListaNegra(); }, 350);
}

async function coAgregarListaNegra() {
    const boton = co("btnListaNegra");
    coOcupado(boton, true);
    try {
        await coPedir(`${CORREOS_API}/lista-negra`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                documento: co("lnDocumento").value.trim(), email: co("lnEmail").value.trim(), alcance: co("lnAlcance").value,
                id_entidad: co("lnEntidad").value, idcartera: co("lnCartera").value, motivo: co("lnMotivo").value.trim()
            })
        });
        coEstadoLocal("estadoListaNegra", "Agregado. Sale desde la próxima base que armes.", "ok");
        ["lnDocumento", "lnEmail", "lnMotivo"].forEach(id => { co(id).value = ""; });
        coLn.pagina = 1;
        await coCargarListaNegra();
    } catch (error) {
        coEstadoLocal("estadoListaNegra", error.message, "error");
    } finally {
        coOcupado(boton, false);
    }
}

async function coLevantar(id) {
    if (!confirm("¿Levantar de la lista negra? Vuelve a entrar en la próxima base.")) return;
    try {
        await coPedir(`${CORREOS_API}/lista-negra/${id}/levantar`, { method: "POST" });
        coMensaje("Levantado de la lista negra.");
        await coCargarListaNegra();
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
        coLimpiarArchivo("archivo");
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
    coPintarSelectsListaNegra();
    coPintarCargas(datos.cargas || []);
}

// En resultados de Teleprom se puede elegir «según el remitente»: la descarga histórica trae varios bancos y cada
// fila dice su buzón de salida (correo.Remitente lo asocia al banco).
function coPintarEntidades() {
    const actual = co("selEntidad").value;
    const tipo = co("selTipo").value;
    const remitente = tipo === "DEVOLUCIONES"
        ? `<option value=""${actual === "" ? " selected" : ""}>Según el remitente (descarga histórica)</option>` : "";
    // Correos de la persona (Search, otra base general) o lista negra general: valen para todos los bancos.
    // Va al final para no elegirlo sin querer.
    const todos = tipo === "CORREOS" || tipo === "LISTA_NEGRA"
        ? `<option value=""${actual === "" ? " selected" : ""}>Todos los bancos${tipo === "CORREOS" ? " (Search u otra base general)" : ""}</option>` : "";
    co("selEntidad").innerHTML = remitente + coEstado.entidades.map(e => {
        const carteras = (e.carteras_detalle || []).map(c => c.id).join(", ");
        return `<option value="${Number(e.id)}"${String(e.id) === actual ? " selected" : ""}>${coEsc(e.codigo)}${carteras ? ` (${coEsc(carteras)})` : ""}</option>`;
    }).join("") + todos;
}

function coPintarSelectsListaNegra() {
    const banco = co("lnEntidad").value, cartera = co("lnCartera").value;
    co("lnEntidad").innerHTML = coEstado.entidades.map(e =>
        `<option value="${Number(e.id)}"${String(e.id) === banco ? " selected" : ""}>${coEsc(e.codigo)}</option>`).join("");
    const carteras = coEstado.entidades.flatMap(e => (e.carteras_detalle || []).map(c => ({ ...c, banco: e.codigo })))
        .sort((a, b) => Number(a.id) - Number(b.id));
    co("lnCartera").innerHTML = carteras.map(c =>
        `<option value="${Number(c.id)}"${String(c.id) === cartera ? " selected" : ""}>${Number(c.id)} · ${coEsc(c.nombre || c.banco)}</option>`).join("");
}

function coIniciar() {
    co("btnGenerar").addEventListener("click", coGenerar);
    co("descargas").addEventListener("click", e => { if (e.target?.dataset?.descargar) coDescargar(e.target.dataset.descargar); });
    co("btnCorregirInvalidos").addEventListener("click", coCorregirInvalidos);
    coEventosInvalidos();
    co("btnBuscar").addEventListener("click", coBuscar);
    co("txtBuscar").addEventListener("keydown", e => { if (e.key === "Enter") coBuscar(); });
    co("resultadoBuscar").addEventListener("click", coAccionBusqueda);
    co("btnRevisarCorrecciones").addEventListener("click", () => coArchivoCorrecciones(false));
    co("btnGuardarCorrecciones").addEventListener("click", () => coArchivoCorrecciones(true));
    co("archivoCorrecciones").addEventListener("change", () => { co("btnGuardarCorrecciones").disabled = true; coEstadoLocal("estadoCorrecciones", ""); });
    co("lnAlcance").addEventListener("change", coPintarAlcance);
    co("btnListaNegra").addEventListener("click", coAgregarListaNegra);
    co("listaNegra").addEventListener("click", e => { const id = e.target?.dataset?.levantar; if (id) coLevantar(Number(id)); });
    co("lnBuscar").addEventListener("input", coFiltrarListaNegra);
    co("lnFiltroAlcance").addEventListener("change", coFiltrarListaNegra);
    co("lnFiltroOrigen").addEventListener("change", coFiltrarListaNegra);
    co("lnAnterior").addEventListener("click", () => { coLn.pagina = Math.max(1, coLn.pagina - 1); coCargarListaNegra(); });
    co("lnSiguiente").addEventListener("click", () => { coLn.pagina += 1; coCargarListaNegra(); });
    co("btnPlantillaCarga").addEventListener("click", () => {
        const f = FORMATOS[co("selTipo").value];
        if (f?.cabecera) coPlantilla(f.cabecera, f.nombre);
    });
    co("btnPlantillaCorrecciones").addEventListener("click", () => coPlantilla(["CORREO_ORIGINAL", "CORREO_CORREGIDO"], "plantilla_correcciones.csv"));
    coPrepararArchivos();
    coPintarFormato();
    coPintarAlcance();
    co("btnRevisar").addEventListener("click", coRevisar);
    co("btnGuardar").addEventListener("click", coGuardar);
    co("selTipo").addEventListener("change", () => {
        co("campoFuente").hidden = co("selTipo").value !== "CORREOS";
        coPintarEntidades();
        coPintarFormato();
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
    coCargarListaNegra();
    coCargarInicio().catch(error => {
        if (!(typeof SesionInvalidaError !== "undefined" && error instanceof SesionInvalidaError)) coMensaje(error.message, true);
    });
}

if (typeof document !== "undefined" && document.addEventListener) {
    document.addEventListener("DOMContentLoaded", coIniciar);
}
