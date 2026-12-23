// documento.js
const BASE_URL_DOCUMENTOS = `${window.location.protocol}//${window.location.hostname}:8000`;

let documentosResultados = [];
let documentoSeleccionado = null;
let documentosTipos = [];
let documentosCarteras = [];
let correosPreviewActuales = {};
let agenciasDestinoCastigo = [];
let previewRealUrl = null;
let previewRealTimer = null;
let previewRealRequest = 0;
let previewRealContext = null;

const CARTERA_GRUPOS = ["Mibanco", "Compartamos Banco", "Financiera OH", "Propia Biznescob"];

document.addEventListener("DOMContentLoaded", () => {
    inicializarCatalogosDocumento();
    pintarFechaDocumentoHoy();

    document.getElementById("btnBuscar")?.addEventListener("click", buscarDatosDocumento);
    document.getElementById("btnLimpiar")?.addEventListener("click", limpiarVista);
    document.getElementById("btnGenerar")?.addEventListener("click", generarDocumento);
    document.getElementById("btnDirectorioAgencias")?.addEventListener("click", abrirDirectorioAgencias);
    document.getElementById("btnCerrarDirectorio")?.addEventListener("click", cerrarDirectorioAgencias);
    document.getElementById("btnBuscarAgencia")?.addEventListener("click", cargarDirectorioAgencias);
    document.getElementById("archivoDirectorioAgencias")?.addEventListener("change", importarDirectorioAgencias);
    document.getElementById("buscarAgencia")?.addEventListener("keydown", event => {
        if (event.key === "Enter") cargarDirectorioAgencias();
    });
    document.getElementById("correoFormato")?.addEventListener("change", pintarPreviewCorreo);
    document.getElementById("btnCopiarCorreo")?.addEventListener("click", copiarCorreoPreview);
    document.addEventListener("click", event => {
        const button = event.target.closest("[data-copy-pago-directo]");
        if (button) copiarCorreoPagoDirecto(button.dataset.copyPagoDirecto);
        const mailButton = event.target.closest("[data-copy-mail-card]");
        if (mailButton) copiarCorreoTarjeta(mailButton.dataset.copyMailCard);
    });
    document.getElementById("documentoCartera")?.addEventListener("change", () => {
        poblarTiposDocumento();
        limpiarCamposGeneracion();
        limpiarSeleccion();
        actualizarModoDocumento();
    });
    document.getElementById("documentoEntidad")?.addEventListener("change", () => {
        poblarCarterasDocumento();
        poblarTiposDocumento();
        limpiarCamposGeneracion();
        limpiarSeleccion();
        actualizarModoDocumento();
    });
    document.getElementById("documentoTipo")?.addEventListener("change", () => {
        limpiarCamposGeneracion();
        limpiarSeleccion();
        actualizarModoDocumento();
    });
    document.getElementById("cancelacion")?.addEventListener("input", () => {
        if (esDocumentoPropia()) {
            sincronizarCronogramaPropia();
            actualizarCondonacion();
            pintarPreviewDocumento();
            return;
        }
        if (esDocumentoSipConstancia()) {
            actualizarResumenSipConstancia();
            pintarPreviewDocumento();
            return;
        }
        if (esDocumentoSip()) {
            actualizarResumenSip();
            pintarPreviewDocumento();
            return;
        }
        if (esDocumentoMibanco()) {
            if (esDocumentoMibancoCuotas()) sincronizarPagosMibanco(true);
            actualizarResumenMibanco();
            pintarPreviewDocumento();
            return;
        }
        const tienePlanPagos = ["armadas", "cuotas"].includes(modalidadCastigo());
        autocompletarPagosCastigo(tienePlanPagos);
        sincronizarFechasCuotasCastigo(tienePlanPagos);
        actualizarCondonacion();
        pintarPreviewDocumento();
    });
    document.getElementById("modalidadCastigo")?.addEventListener("change", () => {
        autocompletarPagosCastigo(true);
        sincronizarFechasCuotasCastigo(true);
        actualizarModoDocumento();
        actualizarCondonacion();
        pintarPreviewDocumento();
    });
    document.getElementById("cuotasCastigo")?.addEventListener("input", () => {
        if (esDocumentoMibancoCuotas() || esDocumentoSip()) {
            sincronizarPagosMibanco(true, esDocumentoSip() ? "sip_convenio" : "mibanco");
            pintarPreviewDocumento();
            return;
        }
        autocompletarPagosCastigo(true);
        sincronizarFechasCuotasCastigo(true);
        actualizarModoDocumento();
        actualizarCondonacion();
        pintarPreviewDocumento();
    });
    document.getElementById("cuotasIndividual")?.addEventListener("change", () => {
        actualizarMontoSugeridoIndividual();
        actualizarCondonacion();
        pintarPreviewDocumento();
    });
    document.getElementById("inicialCastigo")?.addEventListener("input", () => {
        if (esDocumentoMibancoCuotas() || esDocumentoSip()) {
            if (esDocumentoSip()) {
                pintarPreviewDocumento();
                return;
            }
            sincronizarPagosMibanco(true, "mibanco");
            pintarPreviewDocumento();
            return;
        }
        autocompletarCuotaCastigoDesdeInicial();
        pintarPreviewDocumento();
    });
    document.getElementById("cuotaPagoCastigo")?.addEventListener("input", () => {
        if (esDocumentoSip()) {
            pintarPreviewDocumento();
            return;
        }
        sincronizarFechasCuotasCastigo(["armadas", "cuotas"].includes(modalidadCastigo()));
        pintarPreviewDocumento();
    });
    document.getElementById("agenciaDestinoCastigo")?.addEventListener("change", pintarPreviewDocumento);
    document.getElementById("fechasCuotasCastigo")?.addEventListener("input", event => {
        if (esDocumentoSip() && event.target.matches(".monto-mibanco")) {
            actualizarConvenioSipDesdeCronograma();
        }
        pintarPreviewDocumento();
    });
    document.getElementById("fechasCuotasCastigo")?.addEventListener("change", event => {
        const montoInput = event.target.closest(".monto-cuota-castigo");
        if (montoInput) recalcularCuotasPosterioresCastigo(Number(montoInput.dataset.cuota || 0));
        pintarPreviewDocumento();
    });
    document.getElementById("excepcionDocumento")?.addEventListener("change", pintarPreviewDocumento);
    document.querySelectorAll("[data-formato]").forEach(button => {
        button.addEventListener("click", () => seleccionarFormato(button.dataset.formato));
    });
    document.querySelectorAll("input[name='encargadoModo']").forEach(input => {
        input.addEventListener("change", () => {
            actualizarModoEncargado();
            pintarPreviewDocumento();
        });
    });

    [
        "encargadoParticipante",
        "encargadoProvinciaParticipante",
        "encargadoNombreLibre",
        "encargadoDniLibre",
        "encargadoDireccionLibre",
        "encargadoDistritoLibre",
        "encargadoProvinciaLibre",
    ].forEach(id => {
        document.getElementById(id)?.addEventListener("input", pintarPreviewDocumento);
        document.getElementById(id)?.addEventListener("change", pintarPreviewDocumento);
    });

    ["dni", "operacion", "codigoGrupo", "codCreGrupal", "codigoClienteMibanco", "nombreClienteMibanco"].forEach(id => {
        document.getElementById(id)?.addEventListener("keydown", event => {
            if (event.key === "Enter") buscarDatosDocumento();
        });
    });
    document.getElementById("fechaPagoMibanco")?.addEventListener("change", () => {
        if (esDocumentoPropia()) {
            if (esDocumentoPropiaCuotas()) {
                document.getElementById("propiaFechaInicial").value = document.getElementById("fechaPagoMibanco").value;
                sincronizarCronogramaPropia(false);
            }
            pintarPreviewDocumento();
            return;
        }
        if (esDocumentoSipAtencion()) {
            pintarPreviewDocumento();
            programarPreviewReal();
            return;
        }
        if (esDocumentoSipConstancia()) {
            pintarPreviewDocumento();
            return;
        }
        if (esDocumentoMibanco() || esDocumentoSip()) {
            sincronizarPagosMibanco(false);
            pintarPreviewDocumento();
        }
    });
    ["propiaCantidadCuotas", "propiaPrimerPago"].forEach(id => {
        document.getElementById(id)?.addEventListener("input", () => {
            sincronizarCronogramaPropia();
            pintarPreviewDocumento();
        });
    });
    document.getElementById("propiaFechaInicial")?.addEventListener("change", () => {
        sincronizarCronogramaPropia(false);
        pintarPreviewDocumento();
    });
    document.getElementById("propiaCronograma")?.addEventListener("change", event => {
        if (event.target.matches(".fecha-propia")) pintarPreviewDocumento();
    });
    document.getElementById("tbodyResultados")?.addEventListener("change", event => {
        if (!event.target.matches(".credito-propia-check")) return;
        if (!creditosPropiaSeleccionados().length) {
            event.target.checked = true;
            mostrarEstado("Selecciona al menos un crédito para el acuerdo.", "warning");
            return;
        }
        actualizarResumenCreditosPropia();
        if (esDocumentoPropiaCuotas()) sincronizarCronogramaPropia();
        pintarPreviewDocumento();
    });
    ["cancelacion", "inicialCastigo", "cuotaPagoCastigo"].forEach(id => {
        document.getElementById(id)?.addEventListener("change", () => {
            if (!esDocumentoSip()) return;
            sincronizarPagosMibanco(true, id === "cuotaPagoCastigo" ? "sip_cuota" : "sip_convenio");
            actualizarResumenSip();
            pintarPreviewDocumento();
        });
    });
});


async function inicializarCatalogosDocumento() {
    try {
        const [tiposResponse, carterasResponse] = await Promise.all([
            fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/tipos`, { cache: "no-store" }),
            fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/carteras`, { cache: "no-store" }),
        ]);
        const tiposResult = await tiposResponse.json();
        const carterasResult = await carterasResponse.json();

        if (!tiposResponse.ok) {
            throw new Error(tiposResult.detail || "No se pudieron cargar los tipos de documento.");
        }
        if (!carterasResponse.ok) {
            throw new Error(carterasResult.detail || "No se pudieron cargar las carteras.");
        }

        documentosTipos = tiposResult.data || [];
        documentosCarteras = carterasResult.data || [];
        poblarEntidadesDocumento();
        poblarCarterasDocumento();
        poblarTiposDocumento();
        actualizarModoDocumento();
        await cargarPreparacionCuotasGrupo();
    } catch (error) {
        mostrarEstado(error.message, "error");
    }
}


function entidadesDocumentoDisponibles() {
    const grupos = [...CARTERA_GRUPOS];
    documentosCarteras.forEach(item => {
        const grupo = item.entidad || "Compartamos Banco";
        if (!grupos.includes(grupo)) grupos.push(grupo);
    });
    return grupos;
}


function carteraPredeterminadaDocumento() {
    const carteraSesion = String(localStorage.getItem("idcartera") || "").trim();
    return documentosCarteras.find(item => String(item.id) === carteraSesion && item.activo) || null;
}


function poblarEntidadesDocumento() {
    const select = document.getElementById("documentoEntidad");
    if (!select) return;

    const asignada = carteraPredeterminadaDocumento();
    const anterior = select.value || asignada?.entidad || "Compartamos Banco";
    select.innerHTML = entidadesDocumentoDisponibles().map(grupo => {
        const total = documentosCarteras.filter(item => (item.entidad || "Compartamos Banco") === grupo).length;
        const label = total ? `${grupo} (${total})` : `${grupo} - sin carteras`;
        return `<option value="${escapeAttr(grupo)}">${escapeHtml(label)}</option>`;
    }).join("");
    select.value = entidadesDocumentoDisponibles().includes(anterior) ? anterior : "Compartamos Banco";
}


function poblarCarterasDocumento() {
    const select = document.getElementById("documentoCartera");
    if (!select) return;

    const entidad = document.getElementById("documentoEntidad")?.value || "Compartamos Banco";
    const carteras = documentosCarteras.filter(item => (item.entidad || "Compartamos Banco") === entidad);

    if (!carteras.length) {
        select.innerHTML = '<option value="">Sin carteras configuradas</option>';
        select.value = "";
        return;
    }

    const anterior = select.value;
    const asignada = carteraPredeterminadaDocumento();
    select.innerHTML = carteras.map(item => (
        `<option value="${escapeAttr(item.id)}" ${item.activo ? "" : "disabled"}>${escapeHtml(item.id)} - ${escapeHtml(item.nombre)}${item.activo ? "" : " (pendiente)"}</option>`
    )).join("");

    if (carteras.some(item => String(item.id) === String(anterior))) {
        select.value = anterior;
    } else if (asignada && carteras.some(item => String(item.id) === String(asignada.id))) {
        select.value = String(asignada.id);
    } else if (entidad === "Compartamos Banco" && carteras.some(item => Number(item.id) === 133)) {
        select.value = "133";
    } else {
        const primeraActiva = carteras.find(item => item.activo) || carteras[0];
        select.value = String(primeraActiva.id || "");
    }
}


function poblarTiposDocumento() {
    const select = document.getElementById("documentoTipo");
    if (!select) return;

    const carteraValue = document.getElementById("documentoCartera")?.value || "";
    if (!carteraValue) {
        select.innerHTML = '<option value="">Sin documentos configurados</option>';
        return;
    }
    const cartera = Number(carteraValue);
    const tipos = documentosTipos.filter(item => Number(item.cartera_id || 0) === cartera);
    select.innerHTML = tipos.length
        ? tipos.map(item => (
            `<option value="${escapeAttr(item.id)}">${escapeHtml(item.nombre)}</option>`
        )).join("")
        : '<option value="">Sin documentos configurados</option>';
}


function documentoTipoActualConfig() {
    const tipo = document.getElementById("documentoTipo")?.value || "";
    return documentosTipos.find(item => item.id === tipo) || {};
}


function esDocumentoSoloCorreo() {
    return Boolean(documentoTipoActualConfig().solo_correo);
}


function esDocumentoGrupal() {
    return ["cancelacion_grupal", "compromiso_cuota_grupal"].includes(document.getElementById("documentoTipo")?.value);
}


function esDocumentoCuotaGrupal() {
    return document.getElementById("documentoTipo")?.value === "compromiso_cuota_grupal";
}


function esDocumentoCuotaIndividual() {
    return ["compromiso_cuota_individual", "vigente_individual_cuota", "ccm_cuota"].includes(document.getElementById("documentoTipo")?.value);
}


function esDocumentoCuotaIndividualGrupal() {
    return document.getElementById("documentoTipo")?.value === "compromiso_cuota_individual";
}


function esDocumentoVigenteIndividual() {
    return ["vigente_individual_cancelacion", "vigente_individual_cuota", "ccm_cancelacion", "ccm_cuota"].includes(document.getElementById("documentoTipo")?.value);
}


function esDocumentoCorreoPagoDirecto() {
    return ["correo_pago_directo_cancelacion", "correo_pago_directo_cuota"].includes(document.getElementById("documentoTipo")?.value);
}


function esDocumentoCorreoPagoDirectoCuota() {
    return document.getElementById("documentoTipo")?.value === "correo_pago_directo_cuota";
}


function esDocumentoCastigoCorreo() {
    return (document.getElementById("documentoTipo")?.value || "").startsWith("castigo_");
}


function esDocumentoMibanco() {
    return (document.getElementById("documentoTipo")?.value || "").startsWith("mibanco_castigo_");
}


function esDocumentoMibancoCuotas() {
    return document.getElementById("documentoTipo")?.value === "mibanco_castigo_cuotas";
}


function esDocumentoSip() {
    return document.getElementById("documentoTipo")?.value === "sip_convenio_pagos_mes";
}


function esDocumentoSipConstancia() {
    return document.getElementById("documentoTipo")?.value === "sip_constancia_pago";
}


function esDocumentoSipAtencion() {
    return document.getElementById("documentoTipo")?.value === "sip_constancia_atencion";
}


function esDocumentoSipCualquiera() {
    return esDocumentoSip() || esDocumentoSipConstancia() || esDocumentoSipAtencion();
}

function esDocumentoPropia() {
    return (document.getElementById("documentoTipo")?.value || "").startsWith("propia_");
}

function esDocumentoPropiaSip() {
    return (document.getElementById("documentoTipo")?.value || "").startsWith("propia_sip_");
}

function esDocumentoPropiaCuotas() {
    return esDocumentoPropia() && (document.getElementById("documentoTipo")?.value || "").endsWith("_cuotas");
}

function esDocumentoPropiaCancelacion() {
    return esDocumentoPropia() && (document.getElementById("documentoTipo")?.value || "").endsWith("_cancelacion");
}

function esDocumentoPropiaConSeleccion() {
    return esDocumentoPropiaCancelacion() || esDocumentoPropiaCuotas();
}

function creditosPropiaSeleccionados() {
    if (!esDocumentoPropiaConSeleccion()) return [];
    return Array.from(document.querySelectorAll(".credito-propia-check:checked"))
        .map(input => documentosResultados[Number(input.dataset.index)])
        .filter(Boolean);
}

function actualizarResumenCreditosPropia() {
    const seleccionados = creditosPropiaSeleccionados();
    const deuda = seleccionados.reduce((sum, item) => sum + montoEnCentimos(Number(item.DeudaTotal || 0)), 0);
    const referencia = seleccionados.reduce((sum, item) => sum + montoEnCentimos(Number(esDocumentoPropiaSip()
        ? item.MontoReferenciaPropia || 0 : item.MtoCancelacionCliente || 0)), 0);
    const cancelacion = document.getElementById("cancelacion");
    if (cancelacion) {
        cancelacion.value = referencia > 0 ? numeroInputValue(referencia / 100) : "";
        cancelacion.max = deuda > 0 ? numeroInputValue(deuda / 100) : "";
    }
    document.getElementById("montoMinimo").textContent = referencia > 0 ? money(referencia / 100) : "--";
    document.getElementById("deudaTotal").textContent = deuda > 0 ? money(deuda / 100) : "--";
    document.getElementById("operacionSeleccionada").textContent = `${seleccionados.length} obligación${seleccionados.length === 1 ? "" : "es"} seleccionada${seleccionados.length === 1 ? "" : "s"}`;
    if (seleccionados.length) documentoSeleccionado = seleccionados[0];
    actualizarCondonacion();
}

function distribuirCancelacionPropia(seleccionados, totalCentimos) {
    if (!seleccionados.length || totalCentimos <= 0) return seleccionados.map(() => 0);
    const deudas = seleccionados.map(item => montoEnCentimos(Number(item.DeudaTotal)));
    if (deudas.some(deuda => !Number.isFinite(deuda) || deuda < 1)
        || totalCentimos < seleccionados.length
        || totalCentimos > deudas.reduce((sum, deuda) => sum + deuda, 0)) return null;
    const referencias = seleccionados.map(item => montoEnCentimos(Number(esDocumentoPropiaSip()
        ? item.MontoReferenciaPropia : item.MtoCancelacionCliente)));
    const minimoSip = esDocumentoPropiaSip() && referencias.every((ref, index) => ref > 0 && ref <= deudas[index])
        && totalCentimos >= referencias.reduce((sum, ref) => sum + ref, 0);
    const montos = minimoSip ? [...referencias] : seleccionados.map(() => 1);
    let restante = totalCentimos - montos.reduce((sum, monto) => sum + monto, 0);
    while (restante > 0) {
        const disponibles = montos.map((monto, index) => ({index, capacidad: deudas[index] - monto}))
            .filter(item => item.capacidad > 0);
        if (!disponibles.length) return null;
        const pesoTotal = disponibles.reduce((sum, item) => sum + Math.max(1, referencias[item.index] || deudas[item.index]), 0);
        const cuotas = disponibles.map(item => ({...item,
            exacta: restante * Math.max(1, referencias[item.index] || deudas[item.index]) / pesoTotal}));
        let asignado = 0;
        for (const item of cuotas) {
            const adicional = Math.min(item.capacidad, Math.floor(item.exacta));
            montos[item.index] += adicional;
            asignado += adicional;
        }
        restante -= asignado;
        if (restante && asignado === 0) {
            cuotas.sort((a, b) => (b.exacta % 1) - (a.exacta % 1) || a.index - b.index);
            montos[cuotas[0].index] += 1;
            restante -= 1;
        }
    }
    return montos;
}


function sincronizarCronogramaPropia(preservarFechas = true) {
    if (!esDocumentoPropiaCuotas()) return;
    const box = document.getElementById("propiaCronograma");
    if (!box) return;
    const cantidad = Number(document.getElementById("propiaCantidadCuotas")?.value);
    if (!Number.isInteger(cantidad) || cantidad < 1 || cantidad > 120) {
        box.innerHTML = "";
        document.getElementById("propiaMontoCuota").value = "";
        return;
    }
    const total = Number(document.getElementById("cancelacion")?.value || 0);
    const inicial = Number(document.getElementById("propiaPrimerPago")?.value || 0);
    const totalCentimos = Number.isFinite(total) && total > 0 ? montoEnCentimos(total) : 0;
    const inicialCentimos = Number.isFinite(inicial) && inicial >= 0 ? montoEnCentimos(inicial) : 0;
    const saldo = totalCentimos - inicialCentimos;
    const cuotaCentimos = saldo >= cantidad ? Math.floor(saldo / cantidad) : 0;
    const cuotaInput = document.getElementById("propiaMontoCuota");
    if (cuotaInput) cuotaInput.value = cuotaCentimos > 0 ? numeroInputValue(cuotaCentimos / 100) : "";
    const fechasActuales = preservarFechas ? Array.from(box.querySelectorAll(".fecha-propia")).map(input => input.value) : [];
    const fechaInicio = document.getElementById("propiaFechaInicial")?.value || document.getElementById("fechaPagoMibanco")?.value || fechaInputLimaHoy();
    const fechaBase = parseDateInput(fechaInicio);
    const filas = Array.from({ length: cantidad + 1 }, (_, index) => {
        const centimos = index === 0 ? inicialCentimos : cuotaCentimos > 0
            ? index === cantidad ? saldo - cuotaCentimos * (cantidad - 1) : cuotaCentimos
            : 0;
        const monto = (index === 0 && Number.isFinite(inicial) && inicial >= 0) || (index > 0 && centimos > 0)
            ? numeroInputValue(centimos / 100) : "";
        const fecha = fechasActuales[index] || fechaInputValue(ajustarFechaPagoCastigo(sumarMeses(fechaBase, index)));
        return `<tr><td>${index === 0 ? "Cuota inicial" : `Cuota ${index}`}</td><td class="monto-propia" data-monto="${escapeAttr(monto)}">${monto ? escapeHtml(monto) : "—"}</td><td><input class="fecha-propia" type="date" value="${escapeAttr(fecha)}"></td></tr>`;
    }).join("");
    box.innerHTML = `<div class="documentos-installments-table-wrap"><table class="documentos-installments-table"><thead><tr><th>Pago</th><th>Monto</th><th>Fecha</th></tr></thead><tbody>${filas}</tbody></table></div>`;
}


function datosAcuerdoPropia() {
    const montoIngresado = Number(document.getElementById("cancelacion")?.value || 0);
    const cancelacion = Number.isFinite(montoIngresado) && montoIngresado > 0 ? montoIngresado : null;
    const seleccionados = creditosPropiaSeleccionados();
    const montos = esDocumentoPropiaCancelacion()
        ? distribuirCancelacionPropia(seleccionados, montoEnCentimos(cancelacion || 0)) : [];
    const fechaComun = document.getElementById("fechaPagoMibanco")?.value || "";
    const creditos = seleccionados.map((item, index) => {
        return {operacion: String(item.Operacion), deuda: Number(item.DeudaTotal),
            referencia: Number(item.MontoReferenciaPropia),
            monto: esDocumentoPropiaCancelacion() ? (montos ? montos[index] / 100 : 0) : null,
            fecha: fechaComun};
    });
    const deudaTotal = seleccionados.reduce((sum, item) => sum + Number(item.DeudaTotal), 0);
    const referenciaSip = seleccionados.length && seleccionados.every(item => Number(item.MontoReferenciaPropia) > 0)
        ? seleccionados.reduce((sum, item) => sum + montoEnCentimos(item.MontoReferenciaPropia), 0) / 100 : null;
    const cantidad = esDocumentoPropiaCuotas() ? Number(document.getElementById("propiaCantidadCuotas")?.value) : null;
    const pagos = esDocumentoPropiaCuotas()
        ? Array.from(document.querySelectorAll("#propiaCronograma tbody tr"), (row, index) => ({
            numero: index,
            monto: Number(row.querySelector(".monto-propia")?.dataset.monto || 0),
            fecha: row.querySelector(".fecha-propia")?.value || "",
        })) : [];
    let errorPreview = null;
    const inicial = Number(document.getElementById("propiaPrimerPago")?.value || 0);
    if (esDocumentoPropiaConSeleccion() && !creditos.length) {
        errorPreview = "Selecciona al menos un crédito para el acuerdo.";
    } else if (montoIngresado < 0) {
        errorPreview = "La cancelación no puede ser negativa.";
    } else if (cancelacion && Math.abs(cancelacion * 100 - montoEnCentimos(cancelacion)) > 0.000001) {
        errorPreview = "La cancelación admite como máximo dos decimales.";
    } else if (esDocumentoPropiaCancelacion() && cancelacion && !montos) {
        errorPreview = "La cancelación total debe permitir un importe positivo por cada crédito y no superar la deuda total.";
    } else if (cancelacion && (!Number.isFinite(deudaTotal) || deudaTotal <= 0)) {
        errorPreview = "La asignación no tiene una deuda total válida para limitar la cancelación.";
    } else if (cancelacion && montoEnCentimos(cancelacion) > montoEnCentimos(deudaTotal)) {
        errorPreview = `La cancelación no puede superar la deuda total de ${money(deudaTotal)}.`;
    } else if (esDocumentoPropiaCancelacion() && creditos.some(item => item.monto > 0 && (!Number.isFinite(item.deuda) || item.deuda <= 0 || montoEnCentimos(item.monto) > montoEnCentimos(item.deuda)))) {
        errorPreview = "La cancelación de un crédito no puede superar su deuda total.";
    } else if (esDocumentoPropiaCancelacion() && esDocumentoPropiaSip() && creditos.some(item => item.monto > 0 && (!Number.isFinite(item.referencia) || item.referencia <= 0))) {
        errorPreview = "Un crédito SIP no tiene capital válido para calcular el 50 % de referencia.";
    } else if (esDocumentoPropiaCancelacion() && esDocumentoPropiaSip() && !tieneExcepcion() && creditos.some(item => item.monto > 0 && montoEnCentimos(item.monto) < montoEnCentimos(item.referencia))) {
        errorPreview = "La cancelación de un crédito es menor al 50 % de su capital. Marca Excepción para permitirla.";
    } else if (!esDocumentoPropiaCancelacion() && esDocumentoPropiaSip() && cancelacion && (!Number.isFinite(referenciaSip) || referenciaSip <= 0)) {
        errorPreview = "La asignación SIP no tiene un capital válido para calcular el 50 % de referencia.";
    } else if (!esDocumentoPropiaCancelacion() && esDocumentoPropiaSip() && cancelacion && montoEnCentimos(cancelacion) < montoEnCentimos(referenciaSip) && !tieneExcepcion()) {
        errorPreview = `La cancelación es menor al 50 % del capital (${money(referenciaSip)}). Marca Excepción para permitirla.`;
    } else if (esDocumentoPropiaCuotas() && (!Number.isInteger(cantidad) || cantidad < 1 || cantidad > 120)) {
        errorPreview = "Ingresa una cantidad de cuotas entre 1 y 120.";
    } else if (esDocumentoPropiaCuotas() && (!Number.isFinite(inicial) || inicial < 0)) {
        errorPreview = "La cuota inicial no puede ser negativa.";
    } else if (esDocumentoPropiaCuotas() && cancelacion && montoEnCentimos(inicial) >= montoEnCentimos(cancelacion)) {
        errorPreview = "La cuota inicial debe ser menor que la cancelación acordada.";
    }
    let error = errorPreview;
    if (!error && !cancelacion) error = "Ingresa la cancelación acordada para generar el documento.";
    if (!error && esDocumentoPropiaCancelacion() && creditos.some(item => item.monto <= 0 || !item.fecha)) {
        error = "Ingresa la cancelación total y la fecha de pago.";
    }
    if (!error && esDocumentoPropiaCuotas()) {
        if (pagos.length !== cantidad + 1 || pagos.some((pago, index) => (index > 0 && pago.monto <= 0) || !pago.fecha)) {
            error = "Completa el cronograma: cada cuota regular debe ser mayor a cero y tener fecha.";
        } else if (pagos.some((pago, index) => index > 0 && pago.fecha < pagos[index - 1].fecha)) {
            error = "Las fechas del cronograma deben estar en orden.";
        } else if (pagos.reduce((sum, pago) => sum + montoEnCentimos(pago.monto), 0) !== montoEnCentimos(cancelacion)) {
            error = "La cuota inicial y las cuotas regulares deben sumar la cancelación acordada.";
        }
    }
    return { cancelacion, cantidad, pagos, creditos, error, errorPreview };
}


function mostrarMensajePreviewPropia(mensaje) {
    const preview = document.getElementById("documentoPreview");
    if (!preview) return;
    if (previewRealUrl) URL.revokeObjectURL(previewRealUrl);
    previewRealUrl = null;
    previewRealContext = null;
    preview.className = "documentos-preview-page";
    preview.innerHTML = `<p class="documentos-preview-status" role="status">${escapeHtml(mensaje)}</p>`;
}


function contextoPreviewPropia() {
    const operaciones = esDocumentoPropiaConSeleccion()
        ? creditosPropiaSeleccionados().map(item => item.Operacion).join(",")
        : documentoSeleccionado?.Operacion;
    return [document.getElementById("documentoTipo")?.value, documentoSeleccionado?.NumDocumento, operaciones].join("|");
}


function requiereAgenciaDestino() {
    return esDocumentoCastigoCorreo() || esDocumentoVigenteIndividual() || esCarteraVigenteGrupal();
}


function esDocumentoCastigoFormatos() {
    return (document.getElementById("documentoTipo")?.value || "").endsWith("_formatos");
}


function esDocumentoCastigoAcuerdo() {
    return esDocumentoCastigoCorreo() && !esDocumentoCastigoFormatos();
}


function actualizarModoDocumento() {
    const cancelacionLabel = document.getElementById("cancelacion")?.closest("label");
    const esMibanco = esDocumentoMibanco();
    const esMibancoCuotas = esDocumentoMibancoCuotas();
    const esSip = esDocumentoSip();
    const esSipConstancia = esDocumentoSipConstancia();
    const esSipAtencion = esDocumentoSipAtencion();
    const esSipCualquiera = esDocumentoSipCualquiera();
    const esPropia = esDocumentoPropia();
    const esPropiaCuotas = esDocumentoPropiaCuotas();
    const esPropiaCancelacion = esDocumentoPropiaCancelacion();
    if (!esPropia) document.getElementById("cancelacion")?.removeAttribute("max");
    if (document.getElementById("cancelacion")) document.getElementById("cancelacion").readOnly = false;
    const usaCronogramaSIP = esMibancoCuotas || esSip;
    cancelacionLabel?.classList.toggle("hidden", esDocumentoGrupal() || (esMibanco && !esMibancoCuotas) || esSipAtencion);
    if (cancelacionLabel?.firstChild) {
        let textoMonto = "Cancelacion a ingresar\n";
        if (esDocumentoCorreoPagoDirectoCuota()) textoMonto = "Monto de cuota a ingresar\n";
        if (esDocumentoCastigoCorreo() || esDocumentoMibanco()) textoMonto = "Monto total a cancelar\n";
        if (esSip) textoMonto = "Monto del convenio\n";
        if (esSipConstancia) textoMonto = "Monto pagado\n";
        if (esPropia) textoMonto = esPropiaCancelacion ? "Cancelación acordada total\n" : "Cancelación acordada\n";
        cancelacionLabel.firstChild.textContent = textoMonto;
    }
    document.getElementById("panelGrupal")?.classList.toggle("hidden", !esDocumentoGrupal() || !documentoSeleccionado);
    document.getElementById("thCuotaGrupal")?.classList.toggle("hidden", !esDocumentoCuotaGrupal());
    document.getElementById("thCuotaCalculada")?.classList.toggle("hidden", !esDocumentoCuotaGrupal());
    const esCastigoAcuerdo = esDocumentoCastigoAcuerdo();
    const modalidad = modalidadCastigo();
    const esUnPago = modalidad === "un_pago";
    const esArmadas = modalidad === "armadas";
    const esCuotas = modalidad === "cuotas";
    document.getElementById("modalidadCastigoBox")?.classList.toggle("hidden", !esCastigoAcuerdo);
    document.getElementById("cuotasCastigoBox")?.classList.toggle("hidden", (!esCastigoAcuerdo || esUnPago) && !usaCronogramaSIP);
    poblarOpcionesCuotasIndividual();
    document.getElementById("cuotasIndividualBox")?.classList.toggle("hidden", !esDocumentoCuotaIndividual());
    document.getElementById("inicialCastigoBox")?.classList.toggle("hidden", !usaCronogramaSIP);
    document.getElementById("cuotaPagoCastigoBox")?.classList.toggle("hidden", (!esCastigoAcuerdo || esUnPago) && !usaCronogramaSIP);
    document.getElementById("fechasCuotasCastigoBox")?.classList.toggle("hidden", (!esCastigoAcuerdo || (!esArmadas && !esCuotas)) && !usaCronogramaSIP);
    document.getElementById("agenciaDestinoCastigoBox")?.classList.toggle("hidden", !requiereAgenciaDestino());
    const generacionGrid = document.querySelector(".documentos-generate-grid");
    generacionGrid?.classList.toggle("castigo-mail-grid", esDocumentoCastigoCorreo());
    generacionGrid?.classList.toggle("castigo-acuerdo-grid", esCastigoAcuerdo);
    generacionGrid?.classList.toggle("castigo-un-pago-grid", esCastigoAcuerdo && esUnPago);
    generacionGrid?.classList.toggle("vigente-individual-grid", esDocumentoVigenteIndividual() || esDocumentoCuotaIndividualGrupal());
    generacionGrid?.classList.toggle("mibanco-cuotas-grid", usaCronogramaSIP);
    const cuotasLabel = document.getElementById("cuotasCastigoBox");
    if (cuotasLabel?.firstChild) cuotasLabel.firstChild.textContent = esArmadas ? "Cantidad de pagos\n" : "Cantidad de cuotas\n";
    const cuotaPagoLabel = document.getElementById("cuotaPagoCastigoBox");
    if (cuotaPagoLabel?.firstChild) cuotaPagoLabel.firstChild.textContent = esSip ? "Cuota regular\n" : esArmadas ? "Monto de armada\n" : "Cuota a pagar\n";
    const inicialLabel = document.getElementById("inicialCastigoBox");
    if (inicialLabel?.firstChild) inicialLabel.firstChild.textContent = esSip ? "Cuota inicial\n" : "Inicial\n";
    const fechaPagoLabel = document.getElementById("fechaPagoMibancoBox");
    if (fechaPagoLabel?.firstChild) {
        fechaPagoLabel.firstChild.textContent = esSipAtencion
            ? "Fecha de solicitud\n"
            : esSip
                ? "Fecha de solicitud / pago\n"
                : esPropia
                    ? esPropiaCancelacion ? "Fecha de pago\n" : "Fecha del acuerdo\n"
                : "Fecha del documento y pago\n";
    }
    if (usaCronogramaSIP) sincronizarPagosMibanco(false);
    else sincronizarFechasCuotasCastigo(false);
    document.querySelector(".documentos-format-box")?.classList.toggle("hidden", esDocumentoSoloCorreo());
    document.querySelector(".documentos-exception-box")?.classList.toggle("hidden", esDocumentoMibancoCuotas() || esSipConstancia || esSipAtencion || (esPropia && !esDocumentoPropiaSip()) || (esDocumentoSoloCorreo() && !esDocumentoCastigoAcuerdo()));
    const excepcionAyuda = document.querySelector(".documentos-exception-box small");
    if (excepcionAyuda) excepcionAyuda.textContent = esDocumentoPropiaSip()
        ? "Permite una cancelación menor al 50 % del capital."
        : esDocumentoCuotaGrupal()
            ? "Permite un monto menor a la cuota calculada con cargos."
        : "Permite monto menor al Mto CancelacionCliente.";
    document.getElementById("btnGenerar")?.classList.toggle("hidden", esDocumentoSoloCorreo());
    document.querySelector(".documentos-rule")?.classList.toggle("hidden", esDocumentoSoloCorreo() || esDocumentoMibancoCuotas());
    document.getElementById("fechaDocumentoBox")?.classList.toggle("hidden", esMibanco || esSipCualquiera || esPropia);
    document.getElementById("fechaPagoMibancoBox")?.classList.toggle("hidden", !(esMibanco || esSipCualquiera || esPropia));
    document.getElementById("propiaPagosBox")?.classList.toggle("hidden", !esPropiaCuotas);
    document.getElementById("propiaCronogramaBox")?.classList.toggle("hidden", !esPropiaCuotas);
    document.getElementById("btnDirectorioAgencias")?.classList.toggle("hidden", esMibanco);
    document.getElementById("codigoGrupoBusquedaBox")?.classList.toggle("hidden", esMibanco || esSipCualquiera || esPropia);
    document.getElementById("codCreGrupalBusquedaBox")?.classList.toggle("hidden", esMibanco || esSipCualquiera || esPropia);
    document.getElementById("codigoClienteMibancoBox")?.classList.toggle("hidden", !esMibanco);
    document.getElementById("nombreClienteMibancoBox")?.classList.toggle("hidden", !(esMibanco || esSipCualquiera || esPropia));
    document.querySelector(".documentos-form-grid")?.classList.toggle("mibanco-form-grid", esMibanco || esSipCualquiera || esPropia);
    const deudaHeader = document.querySelector("#panelResultados th:nth-child(5)");
    if (deudaHeader) deudaHeader.textContent = "Deuda total";
    const importeHeader = document.querySelector("#panelResultados th:nth-child(6)");
    if (importeHeader) importeHeader.textContent = esDocumentoPropiaSip() ? "Referencia 50 % capital" : esPropia ? "Importe sugerido" : "Monto mínimo";
    const regla = document.querySelector(".documentos-rule");
    if (regla && esDocumentoCuotaGrupal()) {
        regla.innerHTML = "Cada monto debe ser igual o mayor a la <strong>cuota calculada con cargos</strong>; si es menor, marca <strong>Excepción</strong> antes de generar. Revisa el fiador y la provincia.";
    }
    if (regla && esMibanco) {
        regla.innerHTML = "Cada operación debe registrar su <strong>monto a pagar</strong>. El pago debe ser igual o mayor a la campaña de esa operación; marca <strong>Excepción</strong> solo si se permitirá un monto menor.";
    }
    if (regla && esSip) {
        regla.innerHTML = "El <strong>monto del convenio</strong> se calcula con la cuota inicial más las cuotas regulares. Debe ser igual o mayor a la campaña <strong>MEJOR_LTD</strong>; marca <strong>Excepción</strong> solo si se permitirá un monto menor.";
    }
    if (regla && esSipConstancia) {
        regla.innerHTML = "Ingresa el <strong>monto pagado</strong> y confirma la fecha de pago. La fecha de emisión de la constancia usa la fecha actual.";
    }
    if (regla && esSipAtencion) {
        regla.innerHTML = "Los datos del cliente y la tarjeta se obtienen de <strong>Desarrollo.dbo.actualizacionfoh</strong>. La fecha de solicitud propone la fecha actual de Lima, pero puede modificarse; el canal es siempre <strong>CALL CENTER</strong>.";
    }
    if (regla && esPropia) regla.textContent = esPropiaCuotas
        ? esDocumentoPropiaSip()
            ? "El monto del convenio usa las obligaciones seleccionadas. Si es menor al 50 % del capital total, marca Excepción."
            : "El monto del convenio y el cronograma usan las obligaciones seleccionadas y no pueden superar su deuda total."
        : esDocumentoPropiaSip()
            ? "El total se distribuye entre los créditos seleccionados. Cada crédito tiene como referencia el 50 % de su capital; un monto menor requiere marcar Excepción."
            : "La cancelación total se distribuye entre los créditos seleccionados sin superar la deuda de cada uno. Confirma la fecha antes de descargar.";
    const ayudaResultados = document.querySelector("#panelResultados .documentos-section-head p");
    if (ayudaResultados) ayudaResultados.textContent = esDocumentoPropiaConSeleccion()
        ? "Marca las operaciones que incluirá el acuerdo. Al elegir el cliente se marcan todas sus operaciones."
        : "Selecciona la operación que se usará para completar la carta.";
    const tituloPersona = document.getElementById("tituloPersonaGrupal");
    if (tituloPersona) tituloPersona.textContent = esDocumentoCuotaGrupal() ? "Datos del fiador" : "Datos del encargado";
    const ayudaMontos = document.getElementById("ayudaMontosGrupales");
    if (ayudaMontos) {
        ayudaMontos.textContent = esDocumentoCuotaGrupal()
            ? "N° Cuota usa Ult_CuotaAtrasada. La cuota se calcula con CT1 + CT11 + CT12 + CT13 + CT14 + CT15. El monto manual debe ser igual o mayor a la cuota, salvo Excepcion."
            : "La columna Cuenta usa CtaCliente de la consulta SQL. Ingresa el monto a pagar por cada operacion.";
    }
    setSummaryLabels();
}


function propuestasContencion(item = documentoSeleccionado) {
    return item?.Contencion?.propuestas || [];
}


function propuestaContencion(item, cantidad) {
    return propuestasContencion(item).find(propuesta => propuesta.cuotas === cantidad) || null;
}


function seleccionarCuotasContencion() {
    if (!esDocumentoCuotaIndividualGrupal()) return;
    poblarOpcionesCuotasIndividual();
    const contencion = documentoSeleccionado?.Contencion;
    const select = document.getElementById("cuotasIndividual");
    if (select) select.value = String(contencion?.estado === "CAMPANA" ? contencion.cuotas : 1);
}


function actualizarAyudaContencion() {
    const ayuda = document.getElementById("ayudaContencion");
    if (!ayuda) return;
    const contencion = documentoSeleccionado?.Contencion;
    const visible = Boolean(contencion) && (esDocumentoCuotaIndividualGrupal() || esDocumentoCorreoPagoDirectoCuota());
    ayuda.classList.toggle("hidden", !visible);
    if (!visible) return;

    const cuotas = contencion.numeros?.length ? contencion.numeros.join(" y ") : contencion.cuotas;
    const varias = contencion.cuotas > 1;
    let banco = "La asignación no trae monto de contención para este cliente.";
    if (contencion.estado === "CAMPANA") {
        const detalle = varias ? `: ${contencion.detalle.map(item => `cuota ${item.numero} ${money(item.pago)}`).join(" + ")}` : "";
        banco = `La contención del banco (${money(contencion.monto)}) cubre ${varias ? "las cuotas" : "la cuota"} ${cuotas}${varias ? " juntas" : ""}${detalle}.`;
    } else if (contencion.estado === "CANCELACION") {
        banco = `Pagar todo lo pendiente cancela el crédito: ${money(contencion.monto)}. Para eso usa el Convenio de Cancelación.`;
    } else if (contencion.estado === "YA_PAGO") {
        banco = `El cliente pagó cuotas después de la asignación: el monto del banco (${money(contencion.monto)}) ya no aplica. Cobra según la cuota pendiente.`;
    } else if (contencion.estado === "NO_CUADRA") {
        banco = `El monto de contención del banco (${money(contencion.monto)}) no cuadra con las cuotas del SAC de hoy: pudo haber un pago parcial. Valídalo antes de usarlo.`;
    }

    const cantidad = esDocumentoCuotaIndividualGrupal() ? cantidadCuotasIndividual() : 1;
    const propuesta = propuestaContencion(documentoSeleccionado, cantidad);
    const reglas = {
        COMPLETA: "se cobra completa, sin descuento, porque es menor a S/ 100",
        CAMPANA: "monto de contención del banco",
        CANCELACION: "son las últimas cuotas: es la cancelación, usa el Convenio de Cancelación",
        DESCUENTO: "capital con el descuento de la campaña",
        SIN_CAMPANA: "capital completo, sin campaña",
    };
    const cobro = propuesta?.monto != null
        ? `Por ${cantidad} cuota${cantidad === 1 ? "" : "s"}: ${money(propuesta.monto)} (${reglas[propuesta.regla]}). Debe ${money(propuesta.total)} con cargos.`
        : "No hay un monto sugerido para esa cantidad de cuotas.";
    ayuda.innerHTML = `<strong>${escapeHtml(banco)}</strong><br>${escapeHtml(cobro)}`;
}


function poblarOpcionesCuotasIndividual() {
    const select = document.getElementById("cuotasIndividual");
    if (!select) return;
    // En grupal solo se ofrecen las cuotas que el SAC trae con monto (como máximo 3).
    const maximo = esDocumentoCuotaIndividualGrupal() ? (propuestasContencion().length || 5) : 4;
    const actual = Math.max(1, Math.min(maximo, Number.parseInt(select.value || "1", 10) || 1));
    select.innerHTML = Array.from({ length: maximo }, (_, index) => {
        const value = index + 1;
        return `<option value="${value}">${value} cuota${value === 1 ? "" : "s"}</option>`;
    }).join("");
    select.value = String(actual);
}


function setSummaryLabels() {
    const summary = document.querySelectorAll(".documentos-summary span");
    if (summary.length < 3) return;

    if (esDocumentoMibanco()) {
        summary[0].textContent = "Campaña total SQL";
        summary[1].textContent = "Deuda total seleccionada";
        summary[2].textContent = "Capital seleccionado";
    } else if (esDocumentoSip()) {
        summary[0].textContent = "Campaña MEJOR_LTD";
        summary[1].textContent = "Deuda total";
        summary[2].textContent = "Monto del convenio";
    } else if (esDocumentoSipConstancia()) {
        summary[0].textContent = "Campaña MEJOR_LTD";
        summary[1].textContent = "Deuda total";
        summary[2].textContent = "Monto pagado";
    } else if (esDocumentoPropia()) {
        summary[0].textContent = esDocumentoPropiaSip() ? "Referencia total: 50 % del capital" : "Importe sugerido total";
        summary[1].textContent = "Deuda total (suma)";
        summary[2].textContent = esDocumentoPropiaCancelacion() ? "Cancelación total" : "Cancelación acordada";
    } else if (esDocumentoSipAtencion()) {
        summary[0].textContent = "Tipo de documento";
        summary[1].textContent = "Nro. documento";
        summary[2].textContent = "Nro. tarjeta";
    } else if (esDocumentoCastigoCorreo()) {
        summary[0].textContent = "Monto campaña SQL";
        summary[1].textContent = "Deuda total";
        summary[2].textContent = "Tipo de acuerdo";
    } else if (esDocumentoCuotaGrupal()) {
        summary[0].textContent = "Integrantes";
        summary[1].textContent = "Cuota total calculada";
        summary[2].textContent = "Saldo estimado a condonar";
    } else if (esDocumentoCuotaIndividual() || esDocumentoCorreoPagoDirectoCuota()) {
        summary[0].textContent = "Campaña cuota SQL";
        summary[1].textContent = "Total cuotas seleccionadas";
        summary[2].textContent = "Saldo estimado a condonar";
    } else if (esDocumentoGrupal()) {
        summary[0].textContent = "Integrantes";
        summary[1].textContent = "Deuda total SQL";
        summary[2].textContent = "Condonacion estimada";
    } else {
        summary[0].textContent = "Mto CancelacionCliente SQL";
        summary[1].textContent = "Deuda total";
        summary[2].textContent = "Condonacion estimada";
    }
}


function pintarFechaDocumentoHoy() {
    const target = document.getElementById("fechaDocumentoHoy");
    if (!target) return;

    target.textContent = new Date().toLocaleDateString("es-PE", {
        timeZone: "America/Lima",
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
    });
    const fechaMibanco = document.getElementById("fechaPagoMibanco");
    if (fechaMibanco) fechaMibanco.value = fechaInputLimaHoy();
}


function obtenerFiltros() {
    return {
        dni: document.getElementById("dni")?.value.trim() || "",
        operacion: document.getElementById("operacion")?.value.trim() || "",
        codigo_grupo: document.getElementById("codigoGrupo")?.value.trim() || "",
        cod_cre_grupal: document.getElementById("codCreGrupal")?.value.trim() || "",
        codigo_cliente: document.getElementById("codigoClienteMibanco")?.value.trim() || "",
        nombre_cliente: document.getElementById("nombreClienteMibanco")?.value.trim() || "",
    };
}


async function buscarDatosDocumento({ preparacion = null } = {}) {
    const filtros = obtenerFiltros();
    const carteraId = document.getElementById("documentoCartera")?.value || "";

    if (!carteraId) {
        mostrarEstado("Selecciona una cartera configurada para buscar.", "warning");
        return;
    }

    if (!Object.values(filtros).some(Boolean)) {
        mostrarEstado(esDocumentoMibanco()
            ? "Ingresa DNI, operación, código de cliente o nombre para buscar en Mibanco."
            : esDocumentoSipCualquiera()
                ? "Ingresa documento, nombre u operación para buscar en Financiera OH - SIP."
            : esDocumentoPropia()
                ? "Ingresa documento, cuenta o nombre para buscar en cartera propia."
            : "Ingresa DNI, operación, cta grupal o cod grupal para buscar.", "warning");
        return;
    }

    mostrarEstado("Consultando datos del cliente...", "info");
    limpiarSeleccion();

    try {
        const params = new URLSearchParams();
        Object.entries(filtros).forEach(([key, value]) => {
            if (value) params.append(key, value);
        });
        params.append("cartera_id", carteraId);

        const response = await fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/buscar?${params.toString()}`, { cache: "no-store" });
        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.detail || "Error consultando datos.");
        }

        documentosResultados = result.data || [];

        if (!documentosResultados.length) {
            limpiarResultados();
            mostrarEstado("No se encontraron operaciones con esos datos.", "warning");
            return;
        }

        pintarResultados(documentosResultados);
        if (preparacion) {
            const error = validarPreparacionCuotasGrupo(preparacion, documentosResultados);
            if (error) {
                mostrarEstado(error, "warning");
                return;
            }
            seleccionarDocumento(0);
            aplicarPreparacionCuotasGrupo(preparacion);
            mostrarEstado(`Propuesta del Radar cargada para ${preparacion.pagos.length} integrante(s) de las cuotas ${preparacion.cuotas.join(" y ")}. Los importes usan solo capital; la cuota calculada del documento incluye cargos. Revisa montos, fiador, provincia y excepción antes de generar.`, "info");
        } else {
            seleccionarDocumento(0);
            ocultarEstado();
        }
    } catch (error) {
        mostrarEstado(error.message || "No se pudo completar la consulta.", "error");
    }
}

async function cargarPreparacionCuotasGrupo() {
    const preparacion = extraerPreparacionCuotasGrupo();
    if (!preparacion) return;

    const cartera = document.getElementById("documentoCartera");
    const tipo = document.getElementById("documentoTipo");
    document.getElementById("documentoEntidad").value = "Compartamos Banco";
    poblarCarterasDocumento();
    if (!Array.from(cartera?.options || []).some(opcion => opcion.value === "133" && !opcion.disabled)) {
        mostrarEstado("La cartera grupal 133 no está disponible en Documentos Automatizados.", "warning");
        return;
    }
    cartera.value = "133";
    poblarTiposDocumento();
    if (!Array.from(tipo?.options || []).some(opcion => opcion.value === "compromiso_cuota_grupal")) {
        mostrarEstado("El convenio de cancelación cuota grupo no está disponible para la cartera 133.", "warning");
        return;
    }
    tipo.value = "compromiso_cuota_grupal";
    actualizarModoDocumento();
    document.dispatchEvent(new Event("documentos:seleccion-desde-radar"));
    document.getElementById("codigoGrupo").value = preparacion.codigo_grupo || "";
    document.getElementById("codCreGrupal").value = preparacion.codigo_grupo ? "" : (preparacion.cod_cre_grupal || "");
    await buscarDatosDocumento({ preparacion });
}

function extraerPreparacionCuotasGrupo() {
    const fragmento = /^#radar_cuotas=([a-f0-9]{32})$/.exec(window.location.hash || "");
    if (!fragmento) return null;
    history.replaceState(null, "", window.location.pathname + window.location.search);
    const clave = `crm_documento_cuotas_grupo:${fragmento[1]}`;
    const guardado = localStorage.getItem(clave);
    if (!guardado) return null;
    localStorage.removeItem(clave);
    let preparacion;
    try { preparacion = JSON.parse(guardado); } catch (_) { return null; }
    if (preparacion?.version !== 1 || !Number.isFinite(preparacion.creado) ||
        Date.now() - preparacion.creado > 15 * 60 * 1000 || preparacion.creado > Date.now() ||
        preparacion.usuario !== String(localStorage.getItem("dni") || "") ||
        !Array.isArray(preparacion.pagos) || !preparacion.pagos.length) return null;
    return preparacion;
}

function claveIntegranteDocumento(valor) {
    return String(valor || "").trim().replace(/\.0+$/, "").replace(/^0+(?=\d)/, "");
}

function validarPreparacionCuotasGrupo(preparacion, resultados) {
    const codigo = claveIntegranteDocumento(preparacion.codigo_grupo);
    const credito = claveIntegranteDocumento(preparacion.cod_cre_grupal);
    const grupoCoincide = item => codigo
        ? claveIntegranteDocumento(item.CodigoGrupo) === codigo
        : credito && claveIntegranteDocumento(item.CodCreGrupal) === credito;
    if (!resultados.length || resultados.some(item => !grupoCoincide(item))) {
        return "El grupo consultado en Documentos no coincide con el cronograma. Revisa la búsqueda antes de continuar.";
    }
    const operaciones = new Set();
    for (const pago of preparacion.pagos) {
        const operacion = claveIntegranteDocumento(pago.operacion);
        const coincidencias = resultados.filter(item =>
            claveIntegranteDocumento(item.Operacion) === operacion &&
            claveIntegranteDocumento(item.NumDocumento) === claveIntegranteDocumento(pago.dni));
        if (!operacion || coincidencias.length !== 1 || operaciones.has(operacion) ||
            !/^\d+\.\d{2}$/.test(String(pago.monto)) || Number(pago.monto) <= 0) {
            return "No se pudieron verificar todos los integrantes y montos del cronograma con la consulta de Documentos. No se aplicó la propuesta.";
        }
        operaciones.add(operacion);
    }
    const total = preparacion.pagos.reduce((suma, pago) => suma + Math.round(Number(pago.monto) * 100), 0);
    if (total !== Math.round(Number(preparacion.propuesta) * 100)) {
        return "Los importes del cronograma no suman la propuesta del grupo. No se aplicó la selección.";
    }
    return "";
}

function aplicarPreparacionCuotasGrupo(preparacion) {
    const porOperacion = new Map(preparacion.pagos.map(pago => [claveIntegranteDocumento(pago.operacion), pago.monto]));
    document.querySelectorAll(".integrante-activo-input").forEach(input => {
        input.checked = porOperacion.has(claveIntegranteDocumento(input.dataset.operacion));
    });
    document.querySelectorAll(".monto-grupal-input").forEach(input => {
        input.value = porOperacion.get(claveIntegranteDocumento(input.dataset.operacion)) || "";
    });
    const encargado = documentosResultados.find(item => porOperacion.has(claveIntegranteDocumento(item.Operacion)));
    const selectEncargado = document.getElementById("encargadoParticipante");
    if (encargado && selectEncargado) selectEncargado.value = String(encargado.Operacion);
    actualizarCondonacion();
    pintarPreviewDocumento();
}


function pintarResultados(rows) {
    const panel = document.getElementById("panelResultados");
    const tbody = document.getElementById("tbodyResultados");
    const contador = document.getElementById("contadorResultados");

    if (!panel || !tbody || !contador) return;

    if (esDocumentoMibanco()) {
        panel.classList.add("hidden");
        tbody.innerHTML = "";
        contador.textContent = `${rows.length} registro${rows.length === 1 ? "" : "s"}`;
        return;
    }
    panel.classList.remove("hidden");
    contador.textContent = `${rows.length} registro${rows.length === 1 ? "" : "s"}`;
    tbody.innerHTML = "";

    rows.forEach((item, index) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td>
                ${esDocumentoPropiaConSeleccion() ? `<input class="credito-propia-check" type="checkbox" data-index="${index}" aria-label="Incluir crédito ${escapeAttr(item.Operacion)}">` : ""}
                <strong>${escapeHtml(item.NomCliente)}</strong>
                <small>${escapeHtml(item.DireccionPrincipal || "")}</small>
            </td>
            <td>${escapeHtml(item.NumDocumento)}</td>
            <td>${escapeHtml(item.Operacion)}</td>
            <td>
                <strong>${escapeHtml(item.CodigoGrupo)}</strong>
                <small>${escapeHtml(item.CodCreGrupal || item.NomGrupo || "")}</small>
            </td>
            <td>${money(item.DeudaTotal)}</td>
            <td>${(esDocumentoPropiaSip() ? item.MontoReferenciaPropia : item.MtoCancelacionCliente) == null
                ? "--" : money(esDocumentoPropiaSip() ? item.MontoReferenciaPropia : item.MtoCancelacionCliente)}</td>
            <td><button class="documentos-mini-btn" type="button" data-index="${index}">${esDocumentoGrupal() ? "Usar grupo" : esDocumentoPropiaConSeleccion() ? "Usar cliente" : esDocumentoSoloCorreo() ? "Usar correo" : "Seleccionar"}</button></td>
        `;
        tbody.appendChild(tr);
    });

    tbody.querySelectorAll("button[data-index]").forEach(button => {
        button.addEventListener("click", () => seleccionarDocumento(Number(button.dataset.index)));
    });
}


function seleccionarDocumento(index) {
    documentoSeleccionado = documentosResultados[index] || documentosResultados[0];
    if (!documentoSeleccionado) return;

    document.getElementById("panelGeneracion")?.classList.remove("hidden");
    actualizarModoDocumento();

    if (esDocumentoPropia()) {
        const excepcion = document.getElementById("excepcionDocumento");
        if (excepcion) excepcion.checked = false;
        document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomCliente)} - ${valueOrDash(documentoSeleccionado.NumDocumento)}`;
        document.getElementById("operacionSeleccionada").textContent = `Obligación ${valueOrDash(documentoSeleccionado.Operacion)}`;
        document.getElementById("panelOperacionesMibanco")?.classList.add("hidden");
        if (esDocumentoPropiaConSeleccion()) {
            document.querySelectorAll(".credito-propia-check").forEach(check => {
                const item = documentosResultados[Number(check.dataset.index)];
                check.checked = String(item?.NumDocumento || "") === String(documentoSeleccionado.NumDocumento);
                check.disabled = !check.checked;
            });
            if (esDocumentoPropiaCuotas()) {
                document.getElementById("propiaCantidadCuotas").value = "1";
                document.getElementById("propiaFechaInicial").value = document.getElementById("fechaPagoMibanco")?.value || fechaInputLimaHoy();
                document.getElementById("propiaPrimerPago").value = "0.00";
            }
            actualizarResumenCreditosPropia();
            if (esDocumentoPropiaCuotas()) sincronizarCronogramaPropia(false);
            pintarPreviewDocumento();
            return;
        }
    }

    if (esDocumentoMibanco()) {
        document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomCliente)} - DNI ${valueOrDash(documentoSeleccionado.NumDocumento)}`;
        document.getElementById("operacionSeleccionada").textContent = `${documentosResultados.length} operación(es) encontrada(s)`;
        pintarOperacionesMibanco();
        const cancelacion = document.getElementById("cancelacion");
        if (cancelacion) cancelacion.value = numeroInputValue(totalPagoMibanco());
        if (esDocumentoMibancoCuotas()) sincronizarPagosMibanco(true);
        actualizarResumenMibanco();
        pintarPreviewDocumento();
        return;
    }

    if (esDocumentoSipConstancia()) {
        document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomCliente)} - ${valueOrDash(documentoSeleccionado.TipoDocumento)} ${valueOrDash(documentoSeleccionado.NumDocumento)}`;
        document.getElementById("operacionSeleccionada").textContent = `Tarjeta ${valueOrDash(documentoSeleccionado.Operacion)}`;
        document.getElementById("panelOperacionesMibanco")?.classList.add("hidden");
        document.getElementById("montoMinimo").textContent = money(documentoSeleccionado.MtoCancelacionCliente);
        document.getElementById("deudaTotal").textContent = money(documentoSeleccionado.DeudaTotal);
        const monto = document.getElementById("cancelacion");
        if (monto) monto.value = "";
        actualizarResumenSipConstancia();
        pintarPreviewDocumento();
        return;
    }

    if (esDocumentoSipAtencion()) {
        document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomCliente)} - ${valueOrDash(documentoSeleccionado.TipoDocumento)} ${valueOrDash(documentoSeleccionado.NumDocumento)}`;
        document.getElementById("operacionSeleccionada").textContent = `Tarjeta ${valueOrDash(documentoSeleccionado.Operacion)}`;
        document.getElementById("panelOperacionesMibanco")?.classList.add("hidden");
        document.getElementById("montoMinimo").textContent = valueOrDash(documentoSeleccionado.TipoDocumento);
        document.getElementById("deudaTotal").textContent = valueOrDash(documentoSeleccionado.NumDocumento);
        document.getElementById("condonacionEstimada").textContent = valueOrDash(documentoSeleccionado.Operacion);
        pintarPreviewDocumento();
        return;
    }

    if (esDocumentoSip()) {
        document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomCliente)} - ${valueOrDash(documentoSeleccionado.TipoDocumento)} ${valueOrDash(documentoSeleccionado.NumDocumento)}`;
        document.getElementById("operacionSeleccionada").textContent = `Tarjeta ${valueOrDash(documentoSeleccionado.Operacion)}`;
        document.getElementById("panelOperacionesMibanco")?.classList.add("hidden");
        const campania = Number(documentoSeleccionado.MtoCancelacionCliente || 0);
        const cancelacion = document.getElementById("cancelacion");
        const inicial = document.getElementById("inicialCastigo");
        const cuotas = document.getElementById("cuotasCastigo");
        const cuota = document.getElementById("cuotaPagoCastigo");
        if (cuotas) cuotas.value = "1";
        if (inicial) inicial.value = "0.00";
        if (cuota) cuota.value = numeroInputValue(campania);
        if (cancelacion) cancelacion.value = numeroInputValue(campania);
        sincronizarPagosMibanco(true);
        actualizarResumenSip();
        pintarPreviewDocumento();
        return;
    }

    if (esDocumentoGrupal()) {
        document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomGrupo)} - ${documentosResultados.length} integrante${documentosResultados.length === 1 ? "" : "s"}`;
        document.getElementById("operacionSeleccionada").textContent = `Grupo ${valueOrDash(documentoSeleccionado.CodigoGrupo)}`;
        document.getElementById("montoMinimo").textContent = String(documentosResultadosActivos().length || documentosResultados.length);
        document.getElementById("deudaTotal").textContent = money(esDocumentoCuotaGrupal() ? totalCuotaGrupo() : totalDeudaGrupo());
        pintarEncargadosParticipantes();
        pintarMontosGrupales();
        cargarAgenciasDestinoCastigo();
        actualizarCondonacion();
        pintarPreviewDocumento();
        return;
    }

    document.getElementById("clienteSeleccionado").textContent = `${valueOrDash(documentoSeleccionado.NomCliente)} - DNI ${valueOrDash(documentoSeleccionado.NumDocumento)}`;
    document.getElementById("operacionSeleccionada").textContent = `Operacion ${valueOrDash(documentoSeleccionado.Operacion)}`;
    seleccionarCuotasContencion();
    const usaCuotaIndividual = esDocumentoCuotaIndividual() || esDocumentoCorreoPagoDirectoCuota();
    document.getElementById("montoMinimo").textContent = money(usaCuotaIndividual ? minimoCuotaDocumento(documentoSeleccionado) : documentoSeleccionado.MtoCancelacionCliente);
    document.getElementById("deudaTotal").textContent = money(documentoSeleccionado.DeudaTotal);

    const cancelacion = document.getElementById("cancelacion");
    const minimo = Number(usaCuotaIndividual ? minimoCuotaDocumento(documentoSeleccionado) : documentoSeleccionado.MtoCancelacionCliente || 0);
    if (cancelacion) {
        const sugerido = montoCampaniaSugerido(minimo);
        cancelacion.min = sugerido || "0.01";
        cancelacion.value = esDocumentoCorreoPagoDirecto() ? "" : sugerido;
        cancelacion.focus();
    }

    const cuotas = document.getElementById("cuotasCastigo");
    if (cuotas && esDocumentoCastigoAcuerdo()) cuotas.value = cuotas.value || "1";
    autocompletarPagosCastigo(true);
    if (requiereAgenciaDestino()) {
        cargarAgenciasDestinoCastigo();
    }

    actualizarCondonacion();
    pintarPreviewDocumento();
}


function operacionesMibancoSeleccionadas() {
    const seleccionadas = new Set(Array.from(document.querySelectorAll(".mibanco-operacion-check:checked")).map(input => input.value));
    return documentosResultados.filter(item => seleccionadas.has(String(item.Operacion)));
}


function totalCampaniaMibanco() {
    return operacionesMibancoSeleccionadas().reduce((total, item) => total + Number(item.MtoCancelacionCliente || 0), 0);
}


function pagoMibancoOperacion(operacion) {
    return Number(document.querySelector(`.mibanco-pago-input[data-operacion="${cssEscape(String(operacion))}"]`)?.value || 0);
}


function totalPagoMibanco() {
    return operacionesMibancoSeleccionadas().reduce((total, item) => total + pagoMibancoOperacion(item.Operacion), 0);
}


function totalDeudaMibanco() {
    return operacionesMibancoSeleccionadas().reduce((total, item) => total + Number(item.DeudaTotal || 0), 0);
}


function totalCapitalMibanco() {
    return operacionesMibancoSeleccionadas().reduce((total, item) => total + Number(item.SdoCapital || 0), 0);
}


function actualizarResumenMibanco() {
    if (!esDocumentoMibanco()) return;
    document.getElementById("montoMinimo").textContent = money(totalCampaniaMibanco());
    document.getElementById("deudaTotal").textContent = money(totalDeudaMibanco());
    document.getElementById("condonacionEstimada").textContent = money(totalCapitalMibanco());
    document.getElementById("totalPagoMibanco").textContent = money(totalPagoMibanco());
}


function actualizarResumenSip() {
    if (!esDocumentoSip() || !documentoSeleccionado) return;
    const campania = Number(documentoSeleccionado.MtoCancelacionCliente || 0);
    const monto = Number(document.getElementById("cancelacion")?.value || 0);
    document.getElementById("montoMinimo").textContent = campania > 0 ? money(campania) : "CONVENIO";
    document.getElementById("deudaTotal").textContent = money(documentoSeleccionado.DeudaTotal);
    document.getElementById("condonacionEstimada").textContent = money(monto);
}


function pintarOperacionesMibanco() {
    const panel = document.getElementById("panelOperacionesMibanco");
    const tbody = document.getElementById("tbodyOperacionesMibanco");
    if (!panel || !tbody) return;
    panel.classList.remove("hidden");
    tbody.innerHTML = documentosResultados.map(item => `
        <tr>
            <td><input class="mibanco-operacion-check" type="checkbox" value="${escapeAttr(item.Operacion)}" checked></td>
            <td>${escapeHtml(item.CtaCliente)}</td><td>${escapeHtml(item.Operacion)}</td>
            <td>${money(item.SdoCapital)}</td><td>${money(item.DeudaTotal)}</td><td>${money(item.MtoCancelacionCliente)}</td>
            <td><input class="mibanco-pago-input" type="number" step="0.01" min="0.01" data-operacion="${escapeAttr(item.Operacion)}" value="${escapeAttr(numeroInputValue(item.MtoCancelacionCliente))}"></td>
        </tr>`).join("");
    tbody.querySelectorAll(".mibanco-operacion-check").forEach(input => input.addEventListener("change", () => {
        const pagoInput = tbody.querySelector(`.mibanco-pago-input[data-operacion="${cssEscape(String(input.value))}"]`);
        if (pagoInput) pagoInput.disabled = !input.checked;
        const cancelacion = document.getElementById("cancelacion");
        if (cancelacion) cancelacion.value = numeroInputValue(totalPagoMibanco());
        if (esDocumentoMibancoCuotas()) sincronizarPagosMibanco(true);
        actualizarResumenMibanco();
        pintarPreviewDocumento();
    }));
    tbody.querySelectorAll(".mibanco-pago-input").forEach(input => input.addEventListener("input", () => {
        const cancelacion = document.getElementById("cancelacion");
        if (cancelacion) cancelacion.value = numeroInputValue(totalPagoMibanco());
        actualizarResumenMibanco();
        pintarPreviewDocumento();
    }));
}


function actualizarConvenioSipDesdeCronograma() {
    if (!esDocumentoSip()) return;
    const montos = Array.from(document.querySelectorAll(".monto-mibanco")).map(input => Number(input.value || 0));
    if (montos.length < 2) return;
    const montoConvenio = montos.reduce((total, monto) => total + monto, 0);
    const inicial = document.getElementById("inicialCastigo");
    const total = document.getElementById("cancelacion");
    const cuota = document.getElementById("cuotaPagoCastigo");
    if (inicial) inicial.value = numeroInputValue(montos[0]);
    if (total) total.value = numeroInputValue(montoConvenio);
    if (cuota) cuota.value = numeroInputValue(montos[1]);
    actualizarResumenSip();
}


function sincronizarPagosMibanco(forzar = false, origen = "mibanco") {
    if (!esDocumentoMibancoCuotas() && !esDocumentoSip()) return;
    const box = document.getElementById("fechasCuotasCastigo");
    if (!box) return;
    const cantidad = Math.max(1, Number.parseInt(document.getElementById("cuotasCastigo")?.value || "1", 10) || 1);
    const total = Number(document.getElementById("cancelacion")?.value || 0);
    const inicial = Number(document.getElementById("inicialCastigo")?.value || 0);
    const cuotaIngresada = Number(document.getElementById("cuotaPagoCastigo")?.value || 0);
    const totalCentimos = montoEnCentimos(total);
    const inicialCentimos = montoEnCentimos(inicial);
    const saldoCuotasSip = Math.max(totalCentimos - inicialCentimos, 0);
    const cuota = esDocumentoSip()
        ? (origen === "sip_cuota" ? montoEnCentimos(cuotaIngresada) / 100 : Math.round(saldoCuotasSip / cantidad) / 100)
        : Math.max((total - inicial) / cantidad, 0);
    const montoConvenio = esDocumentoSip()
        ? (origen === "sip_cuota"
            ? (inicialCentimos + (cantidad * montoEnCentimos(cuota))) / 100
            : totalCentimos / 100)
        : total;
    if (esDocumentoSip()) {
        const montoInput = document.getElementById("cancelacion");
        if (montoInput) montoInput.value = numeroInputValue(montoConvenio);
        const cuotaInput = document.getElementById("cuotaPagoCastigo");
        if (cuotaInput) cuotaInput.value = numeroInputValue(cuota);
    }
    const actuales = Array.from(box.querySelectorAll(".monto-mibanco")).map(input => input.value);
    const fechas = Array.from(box.querySelectorAll(".fecha-mibanco")).map(input => input.value);
    const filas = Array.from({ length: cantidad + 1 }, (_, index) => {
        const numero = index + 1;
        const esInicial = index === 0;
        const monto = esInicial
            ? inicial
            : index === cantidad
                ? Math.max((montoEnCentimos(montoConvenio) - inicialCentimos - (montoEnCentimos(cuota) * (cantidad - 1))) / 100, 0)
                : cuota;
        const fechaBase = document.getElementById("fechaPagoMibanco")?.value ? parseDateInput(document.getElementById("fechaPagoMibanco").value) : new Date();
        const fecha = !forzar && fechas[index] ? fechas[index] : fechaInputValue(ajustarFechaPagoCastigo(sumarMeses(fechaBase, index)));
        const valor = !forzar && actuales[index] ? actuales[index] : numeroInputValue(monto);
        return `<tr><td><strong>${esInicial ? "Inicial" : `Cuota ${index}`}</strong></td><td><input class="monto-mibanco" type="number" step="0.01" min="0" data-numero="${numero}" value="${escapeAttr(valor)}"></td><td><input class="fecha-mibanco" type="date" value="${escapeAttr(fecha)}"></td></tr>`;
    }).join("");
    box.innerHTML = `<div class="documentos-installments-table-wrap"><table class="documentos-installments-table"><thead><tr><th>Pago</th><th>Monto</th><th>Fecha</th></tr></thead><tbody>${filas}</tbody></table></div>`;
    const cuotaInput = document.getElementById("cuotaPagoCastigo");
    if (cuotaInput && !esDocumentoSip()) cuotaInput.value = numeroInputValue(cuota);
    if (esDocumentoSip()) actualizarResumenSip();
}


function montoCampaniaSugerido(minimo) {
    const centimos = montoEnCentimos(minimo);
    return centimos > 0 ? numeroInputValue(centimos / 100) : "";
}


function actualizarMontoSugeridoIndividual() {
    if (!documentoSeleccionado || !esDocumentoCuotaIndividual()) return;
    const minimo = minimoCuotaDocumento(documentoSeleccionado);
    const cancelacion = document.getElementById("cancelacion");
    if (cancelacion) {
        const sugerido = montoCampaniaSugerido(minimo);
        cancelacion.min = sugerido || "0.01";
        cancelacion.value = sugerido;
    }
    document.getElementById("montoMinimo").textContent = money(minimo);
}


function pintarEncargadosParticipantes() {
    const select = document.getElementById("encargadoParticipante");
    if (!select) return;

    select.innerHTML = documentosResultados.map((item, index) => (
        `<option value="${escapeAttr(item.Operacion)}" data-dni="${escapeAttr(item.NumDocumento)}" ${index === 0 ? "selected" : ""}>${escapeHtml(item.NomCliente)} - DNI ${escapeHtml(item.NumDocumento)}</option>`
    )).join("");
    actualizarModoEncargado();
}


function actualizarModoEncargado() {
    const modo = document.querySelector("input[name='encargadoModo']:checked")?.value || "participante";
    document.getElementById("encargadoParticipanteBox")?.classList.toggle("hidden", modo !== "participante");
    document.getElementById("encargadoLibreBox")?.classList.toggle("hidden", modo !== "libre");
}


function pintarMontosGrupales() {
    const tbody = document.getElementById("tbodyMontosGrupales");
    if (!tbody) return;

    tbody.innerHTML = documentosResultados.map(item => `
        <tr>
            <td><input class="integrante-activo-input" type="checkbox" data-operacion="${escapeAttr(item.Operacion)}" checked></td>
            <td><strong>${escapeHtml(cuentaDocumento(item))}</strong></td>
            <td>${escapeHtml(item.Operacion)}</td>
            ${esDocumentoCuotaGrupal() ? `<td>${escapeHtml(nroCuotaDocumento(item))}</td>` : ""}
            <td>
                <strong>${escapeHtml(item.NomCliente)}</strong>
                <small>DNI ${escapeHtml(item.NumDocumento)}</small>
            </td>
            <td>${money(item.DeudaTotal)}</td>
            ${esDocumentoCuotaGrupal() ? `<td>${money(cuotaDocumento(item))}</td>` : ""}
            <td><input class="monto-grupal-input" type="number" step="0.01" min="0.01" data-operacion="${escapeAttr(item.Operacion)}" placeholder="0.00"></td>
        </tr>
    `).join("");

    tbody.querySelectorAll(".monto-grupal-input, .integrante-activo-input").forEach(input => {
        input.addEventListener("input", () => {
            actualizarCondonacion();
            pintarPreviewDocumento();
        });
        input.addEventListener("change", () => {
            actualizarCondonacion();
            pintarPreviewDocumento();
        });
    });
    actualizarCondonacion();
}


function documentosResultadosActivos() {
    if (!esDocumentoGrupal()) return documentosResultados;
    const checks = Array.from(document.querySelectorAll(".integrante-activo-input"));
    if (!checks.length) return documentosResultados;
    const activas = new Set(checks.filter(input => input.checked).map(input => String(input.dataset.operacion || "")));
    return documentosResultados.filter(item => activas.has(String(item.Operacion)));
}


function operacionActiva(operacion) {
    const input = document.querySelector(`.integrante-activo-input[data-operacion="${cssEscape(String(operacion))}"]`);
    return input ? input.checked : true;
}


function totalDeudaGrupo() {
    return documentosResultadosActivos().reduce((total, item) => total + Number(item.DeudaTotal || 0), 0);
}


function cuotaDocumento(item) {
    if (esDocumentoCuotaIndividual()) {
        const cantidad = cantidadCuotasIndividual();
        if (esDocumentoCuotaIndividualGrupal()) return cuotaGrupalAcumulada(item, cantidad);
        return Number(item?.[`CT${cantidad}`] || 0);
    }
    return ["CT1", "CT11", "CT12", "CT13", "CT14", "CT15"].reduce((total, field) => total + Number(item?.[field] || 0), 0);
}


function cuotaGrupalNumero(item, numero) {
    const suffixes = [String(numero), ...Array.from({ length: 5 }, (_, index) => `${numero}${index + 1}`)];
    return suffixes.reduce((total, suffix) => total + Number(item?.[`CT${suffix}`] || 0), 0);
}


function cuotaGrupalAcumulada(item, cantidad) {
    const totalCuotas = Math.max(1, Math.min(5, Number.parseInt(cantidad || "1", 10) || 1));
    let total = 0;
    for (let numero = 1; numero <= totalCuotas; numero += 1) {
        total += cuotaGrupalNumero(item, numero);
    }
    return total;
}


function minimoCuotaDocumento(item) {
    if (esDocumentoCuotaIndividual()) {
        const cantidad = cantidadCuotasIndividual();
        if (esDocumentoCuotaIndividualGrupal()) {
            return Number(propuestaContencion(item, cantidad)?.monto || 0);
        }
        return Number(item?.[`MtoCuotaCampania${cantidad}`] || item?.MtoCuotaCampania || cuotaDocumento(item) || 0);
    }
    return Number(propuestaContencion(item, 1)?.monto || cuotaDocumento(item) || 0);
}


function nroCuotaDocumento(item) {
    if (esDocumentoCuotaIndividual()) return nroCuotasIndividualTexto(item);
    return item?.UltCuotaAtrasada || "1";
}


function cantidadCuotasIndividual() {
    const maximo = esDocumentoCuotaIndividualGrupal() ? 5 : 4;
    return Math.max(1, Math.min(maximo, Number.parseInt(document.getElementById("cuotasIndividual")?.value || "1", 10) || 1));
}


function nroCuotasIndividualTexto(item) {
    const inicioTexto = String(item?.UltCuotaAtrasada || "").trim();
    if (!inicioTexto) return "";
    const inicio = Number.parseInt(inicioTexto, 10);
    if (!Number.isFinite(inicio)) return inicioTexto;
    const cantidad = cantidadCuotasIndividual();
    return Array.from({ length: cantidad }, (_, index) => String(inicio + index)).join(cantidad === 2 ? " y " : ", ");
}


function totalCuotaGrupo() {
    return documentosResultadosActivos().reduce((total, item) => total + cuotaDocumento(item), 0);
}


function obtenerPagosGrupales() {
    return Array.from(document.querySelectorAll(".monto-grupal-input")).map(input => ({
        operacion: input.dataset.operacion || "",
        monto: Number(input.value || 0),
        activo: operacionActiva(input.dataset.operacion || ""),
    }));
}


function totalPagoGrupo() {
    return obtenerPagosGrupales().filter(item => item.activo).reduce((total, item) => total + Number(item.monto || 0), 0);
}


function tieneExcepcion() {
    return Boolean(document.getElementById("excepcionDocumento")?.checked);
}


function montoCastigoBajoSinExcepcion() {
    if (!esDocumentoCastigoAcuerdo()) return false;
    const minimo = Number(documentoSeleccionado?.MtoCancelacionCliente || 0);
    const pago = montoCastigoActual();
    return montoEnCentimos(minimo) > 0
        && montoEnCentimos(pago) > 0
        && montoEnCentimos(pago) < montoEnCentimos(minimo)
        && !tieneExcepcion();
}


// Control "monto a cancelar mayor a la deuda total". No aplica a documentos de cuota ni a constancias.
// Si la fuente no trae la deuda total no hay contra qué comparar y no se bloquea.
function excesosSobreDeuda() {
    if (!documentoSeleccionado || esDocumentoSipConstancia() || esDocumentoSipAtencion()) return [];
    const esCuotaIntegrante = esDocumentoCuotaIndividualGrupal() || esDocumentoCorreoPagoDirectoCuota();
    if (esCorreoCuota() && !esCuotaIntegrante) return [];

    const comparar = (etiqueta, monto, deuda, toleranciaCentimos = 0, input = document.getElementById("cancelacion")) => (
        montoEnCentimos(deuda) > 0 && montoEnCentimos(monto) > montoEnCentimos(deuda) + toleranciaCentimos
            ? [{ etiqueta, monto: Number(monto), deuda: Number(deuda), input }]
            : []
    );
    const monto = Number(document.getElementById("cancelacion")?.value || 0);

    // Cuota de un integrante: no puede pagar más que las cuotas elegidas con sus cargos.
    if (esCuotaIntegrante) return comparar("", monto, cuotaDocumento(documentoSeleccionado));

    if (esDocumentoGrupal()) {
        return documentosResultadosActivos().flatMap(item => comparar(
            `${valueOrDash(item.NomCliente)} (operación ${valueOrDash(item.Operacion)})`,
            obtenerPagoPorOperacion(item.Operacion), item.DeudaTotal, 0,
            document.querySelector(`.monto-grupal-input[data-operacion="${cssEscape(String(item.Operacion))}"]`),
        ));
    }
    if (esDocumentoMibanco() && !esDocumentoMibancoCuotas()) {
        return operacionesMibancoSeleccionadas().flatMap(item => comparar(
            `Operación ${valueOrDash(item.Operacion)}`, pagoMibancoOperacion(item.Operacion), item.DeudaTotal, 0,
            document.querySelector(`.mibanco-pago-input[data-operacion="${cssEscape(String(item.Operacion))}"]`),
        ));
    }
    if (esDocumentoPropia()) {
        const deuda = creditosPropiaSeleccionados().reduce((total, item) => total + Number(item.DeudaTotal || 0), 0);
        return comparar("", monto, deuda);
    }

    const deuda = esDocumentoMibancoCuotas() ? totalDeudaMibanco() : documentoSeleccionado.DeudaTotal;
    const exceso = comparar("", esDocumentoCastigoCorreo() ? montoCastigoActual() : monto, deuda);
    if (exceso.length) return exceso;

    // Con pagos en partes también cuenta la suma; se tolera un céntimo por pago por el redondeo de cuotas iguales.
    let pagos = [];
    if (esDocumentoCastigoAcuerdo() && modalidadCastigo() !== "un_pago") pagos = cronogramaCastigo().map(item => item.monto);
    if (esDocumentoMibancoCuotas() || esDocumentoSip()) {
        pagos = Array.from(document.querySelectorAll(".monto-mibanco")).map(input => Number(input.value || 0));
    }
    return comparar("Suma de los pagos", pagos.reduce((total, pago) => total + Number(pago || 0), 0), deuda, pagos.length);
}


function bloquearPorMontoMayorDeuda() {
    const excesos = excesosSobreDeuda();
    const bloqueado = excesos.length > 0;
    document.querySelectorAll(".monto-sobre-deuda").forEach(input => input.classList.remove("monto-sobre-deuda"));
    document.getElementById("btnGenerar")?.classList.toggle("hidden", bloqueado || esDocumentoSoloCorreo());
    document.getElementById("panelPreview")?.classList.toggle("mail-only", bloqueado || esDocumentoSoloCorreo());
    if (!bloqueado) return false;

    clearTimeout(previewRealTimer);
    ++previewRealRequest;
    if (previewRealUrl) URL.revokeObjectURL(previewRealUrl);
    previewRealUrl = null;
    previewRealContext = null;
    correosPreviewActuales = {};
    excesos.forEach(item => item.input?.classList.add("monto-sobre-deuda"));

    const esCuota = esCorreoCuota();
    const contencion = documentoSeleccionado?.Contencion;
    const cuotasElegidas = esDocumentoCuotaIndividualGrupal() ? cantidadCuotasIndividual() : 1;
    const pista = esCuota && contencion?.estado === "CAMPANA" && contencion.cuotas > cuotasElegidas
        ? `<p>La contención del banco (${escapeHtml(money(contencion.monto))}) es por ${contencion.cuotas} cuotas juntas, no por ${cuotasElegidas}.</p>`
        : "";
    const detalle = item => `${item.etiqueta ? `${item.etiqueta}: ` : ""}${money(item.monto)} supera ${esCuota ? `los ${money(item.deuda)} que debe con cargos en ${cuotasElegidas} cuota${cuotasElegidas === 1 ? "" : "s"},` : `la deuda total de ${money(item.deuda)}`} por ${money(item.monto - item.deuda)}.`;
    const preview = document.getElementById("documentoPreview");
    if (preview) {
        preview.className = "documentos-preview-page";
        preview.innerHTML = `
            <div class="documentos-mail-warning documentos-monto-warning" role="alert">
                <strong>${esCuota ? "El monto es mayor a lo que debe en las cuotas elegidas" : "El monto a cancelar es mayor a la deuda total"}</strong>
                ${excesos.map(item => `<p>${escapeHtml(detalle(item))}</p>`).join("")}
                ${pista}
                <p>Corrige el monto para ver el documento y generarlo.</p>
            </div>
        `;
    }
    document.getElementById("panelPreview")?.classList.remove("hidden");
    return true;
}


function mensajeExcepcionCastigo() {
    return `El pago ingresado es menor que la campaña mínima ${money(documentoSeleccionado?.MtoCancelacionCliente || 0)}. Marca Excepción para permitirlo.`;
}


function actualizarCondonacion() {
    const target = document.getElementById("condonacionEstimada");
    actualizarAyudaContencion();
    if (!target || !documentoSeleccionado) return;

    if (esDocumentoPropia()) {
        const monto = Number(document.getElementById("cancelacion")?.value || 0);
        target.textContent = monto > 0 ? money(monto) : "--";
        return;
    }

    if (esDocumentoCastigoCorreo()) {
        document.getElementById("montoMinimo").textContent = money(documentoSeleccionado.MtoCancelacionCliente);
        document.getElementById("deudaTotal").textContent = money(documentoSeleccionado.DeudaTotal);
        target.textContent = tipoAcuerdoCastigo();
        return;
    }

    if (esDocumentoGrupal()) {
        const pago = totalPagoGrupo();
        const condonacion = Math.max(totalDeudaGrupo() - pago, 0);
        target.textContent = money(condonacion);
        document.getElementById("montoMinimo").textContent = String(documentosResultadosActivos().length);
        document.getElementById("deudaTotal").textContent = money(esDocumentoCuotaGrupal() ? totalCuotaGrupo() : totalDeudaGrupo());
        const total = document.getElementById("totalGrupalPreview");
        if (total) total.textContent = money(pago);
        return;
    }

    const deuda = Number(documentoSeleccionado.DeudaTotal || 0);
    if (esDocumentoCuotaIndividual() || esDocumentoCorreoPagoDirectoCuota()) {
        const cuota = cuotaDocumento(documentoSeleccionado);
        const pago = Number(document.getElementById("cancelacion")?.value || 0);
        document.getElementById("deudaTotal").textContent = money(cuota);
        target.textContent = money(Math.max(cuota - pago, 0));
        return;
    }

    const cancelacion = Number(document.getElementById("cancelacion")?.value || 0);
    target.textContent = money(Math.max(deuda - cancelacion, 0));
}


function seleccionarFormato(formato) {
    document.getElementById("formatoDocumento").value = formato || "docx";
    document.querySelectorAll("[data-formato]").forEach(button => {
        button.classList.toggle("active", button.dataset.formato === formato);
    });
    if (documentoSeleccionado) pintarPreviewDocumento();
}


function pintarPreviewDocumento() {
    if (bloquearPorMontoMayorDeuda()) return;
    if (!esDocumentoSipConstancia() && !esDocumentoSipAtencion()) {
        document.getElementById("documentoPreview")?.classList.remove("sip-constancia-page", "sip-atencion-page");
        // El PDF real quita los márgenes de la hoja; al volver al borrador hay que restaurarlos.
        if (!esDocumentoPropia()) document.getElementById("documentoPreview")?.classList.remove("documentos-preview-real");
    }
    if (esDocumentoPropia()) {
        const preview = document.getElementById("documentoPreview");
        document.getElementById("panelPreview")?.classList.remove("hidden");
        document.querySelector(".documentos-mail-preview")?.classList.add("hidden");
        const error = datosAcuerdoPropia().errorPreview;
        if (error) mostrarMensajePreviewPropia(error);
        else if (preview && (!preview.querySelector("iframe") || previewRealContext !== contextoPreviewPropia())) {
            mostrarMensajePreviewPropia("Preparando vista previa del acuerdo...");
        }
    } else if (esDocumentoSipAtencion()) {
        pintarPreviewSipAtencion();
    } else if (esDocumentoSipConstancia()) {
        pintarPreviewSipConstancia();
    } else if (esDocumentoSip()) {
        pintarPreviewSip();
    } else if (esDocumentoMibanco()) {
        pintarPreviewMibanco();
    } else if (esDocumentoCastigoCorreo()) {
        pintarPreviewCastigoCorreo();
    } else if (esDocumentoCorreoPagoDirecto()) {
        pintarPreviewPagoDirecto();
    } else if (esDocumentoCuotaGrupal()) {
        pintarPreviewCuotaGrupal();
    } else if (esDocumentoGrupal()) {
        pintarPreviewGrupal();
    } else if (esDocumentoCuotaIndividual()) {
        pintarPreviewCuotaIndividual();
    } else {
        pintarPreviewIndividual();
    }
    if (!esDocumentoSoloCorreo() && !esDocumentoMibanco() && !esDocumentoPropia()) pintarPreviewCorreo();
    programarPreviewReal();
}


function pintarPreviewSipAtencion() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;
    panel.classList.remove("hidden", "mibanco-preview");
    document.querySelector(".documentos-mail-preview")?.classList.add("hidden");
    const fila = (etiqueta, valor, clase = "") => `<div class="sip-atencion-field ${clase}"><strong>${escapeHtml(etiqueta)}:</strong><span>${escapeHtml(valor || "")}</span></div>`;
    const seccion = (titulo, contenido) => `<section class="sip-atencion-section"><h2>${escapeHtml(titulo)}</h2><div class="sip-atencion-fields">${contenido}</div></section>`;
    preview.classList.add("sip-atencion-page");
    preview.classList.remove("documentos-preview-real", "sip-constancia-page");
    const fechaSolicitud = document.getElementById("fechaPagoMibanco")?.value || fechaInputLimaHoy();
    preview.innerHTML = `
        <div class="sip-atencion-preview">
            <header><span class="sip-atencion-brand" aria-label="SIP">sip<sup>•</sup></span><strong>www.sip.pe</strong></header>
            <h1>Constancia de Atención</h1>
            ${seccion("DATOS DEL CLIENTE", `${fila("Tipo Documento", documentoSeleccionado.TipoDocumento)}${fila("Nro. Documento", documentoSeleccionado.NumDocumento, "valor-fuerte")}${fila("Nombre completo", documentoSeleccionado.NomCliente, "ancho-completo valor-fuerte")}`)}
            ${seccion("DATOS DE LA SOLICITUD", `${fila("Fecha solicitud", fechaCortaDesdeFecha(parseDateInput(fechaSolicitud)))}${fila("Canal", "CALL CENTER")}${fila("Nro. Tarjeta", documentoSeleccionado.Operacion, "ancho-completo")}`)}
            ${seccion("DATOS DE LA CUENTA Y TARJETA", `${fila("Número de tarjeta del titular", documentoSeleccionado.Operacion, "ancho-completo valor-fuerte")}`)}
            <p class="sip-atencion-legal">Mediante el envío del presente documento, el cliente declara que los datos consignados son correctos, y han sido proporcionados de forma voluntaria. Asimismo, autoriza a registrar y utilizar esta información conforme a la normativa vigente sobre protección de datos personales.</p>
        </div>`;
}


function pintarPreviewSipConstancia() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;
    const fecha = document.getElementById("fechaPagoMibanco")?.value || new Date().toISOString().slice(0, 10);
    const fechaPago = fechaCortaDesdeFecha(parseDateInput(fecha));
    const fechaCarta = new Date().toLocaleDateString("es-PE", { day: "numeric", month: "long", year: "numeric" });
    panel.classList.remove("hidden", "mibanco-preview");
    document.querySelector(".documentos-mail-preview")?.classList.add("hidden");
    // Mientras se prepara el siguiente PDF, conservar el último documento real evita el salto visual.
    if (preview.classList.contains("documentos-preview-real") && preview.querySelector("iframe")) return;
    preview.classList.add("sip-constancia-page");
    preview.classList.remove("documentos-preview-real");
    preview.innerHTML = `<div class="sip-document-preview sip-constancia-preview"><div class="sip-constancia-header" aria-label="SIP"><span>S</span>IP<sup>•</sup></div><p class="sip-constancia-date">Lima, ${escapeHtml(fechaCarta)}</p><h1>CONSTANCIA DE PAGO</h1><div class="sip-constancia-recipient">Estimado(a):<br><strong>${escapeHtml(documentoSeleccionado.NomCliente)}</strong><br>${escapeHtml(documentoSeleccionado.TipoDocumento || "DNI")} ${escapeHtml(documentoSeleccionado.NumDocumento)}<br>TC ${escapeHtml(documentoSeleccionado.Operacion)}</div><p>Le expedimos la presente constancia que acredita el abono realizado por usted el día ${escapeHtml(fechaPago)}, correspondiente a la facilidad de pago denominada "Limpia Tu Deuda" por la suma de ${money(document.getElementById("cancelacion")?.value || 0)}, en el marco de la campaña vigente.</p><p>Este documento <strong>confirma la recepción del pago indicado</strong>, el cual será validado en nuestro sistema. Una vez completada la verificación, se procederá con la condonación de la deuda total conforme a las condiciones pactadas.</p><p class="sip-constancia-signoff">Cordialmente,<br><br>Financiera Sip<br>Área de Cobranzas</p></div>`;
}


function actualizarResumenSipConstancia() {
    const target = document.getElementById("condonacionEstimada");
    if (target) target.textContent = money(document.getElementById("cancelacion")?.value || 0);
}


function pintarPreviewSip() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;
    const pagos = Array.from(document.querySelectorAll(".monto-mibanco")).map((input, index) => ({
        nombre: index === 0 ? "CUOTA INICIAL" : "CUOTA MENSUAL",
        monto: Number(input.value || 0),
        fecha: document.querySelectorAll(".fecha-mibanco")[index]?.value || "",
    }));
    const rows = pagos.map((pago, index) => {
        const fecha = parseDateInput(pago.fecha || "");
        return `<tr><td>${index || ""}</td><td>${pago.nombre}</td><td>${escapeHtml(fecha ? fecha.toLocaleString("es-PE", { month: "long" }).toUpperCase() : "")}</td><td>${fecha?.getFullYear?.() || ""}</td><td>${fecha ? String(fecha.getDate()).padStart(2, "0") : ""}</td><td>${money(pago.monto)}</td><td></td><td></td></tr>`;
    }).join("");
    panel.classList.remove("hidden");
    panel.classList.remove("mibanco-preview");
    document.querySelector(".documentos-mail-preview")?.classList.add("hidden");
    preview.classList.remove("documentos-preview-real");
    preview.innerHTML = `<div class="sip-document-preview"><h1>Pagos por mes Convenio Tarjeta Sip</h1><h2>DATOS DEL CLIENTE</h2><p>Tipo Documento: ${escapeHtml(documentoSeleccionado.TipoDocumento || "")} &nbsp;&nbsp; Nro. Documento: ${escapeHtml(documentoSeleccionado.NumDocumento)}</p><p>Nombres y Apellidos: ${escapeHtml(documentoSeleccionado.NomCliente)}</p><p>Producto: TARJETA SIP(OH) &nbsp;&nbsp; Nro. Tarjeta: ${escapeHtml(documentoSeleccionado.Operacion)}</p><table><tbody><tr><th>Fecha Solicitud</th><td>${escapeHtml(fechaCortaDesdeFecha(parseDateInput(document.getElementById("fechaPagoMibanco")?.value || "")))}</td><th>Deuda total</th><td>${money(documentoSeleccionado.DeudaTotal)}</td></tr><tr><th>Monto Convenio</th><td>${money(document.getElementById("cancelacion")?.value || 0)}</td><th>Nro. Cuotas</th><td>${escapeHtml(document.getElementById("cuotasCastigo")?.value || "1")}</td></tr></tbody></table><p>El saldo del convenio se pagará de acuerdo al siguiente cronograma</p><table><thead><tr><th>NUM CUOTA</th><th>CUOTA</th><th>MES</th><th>AÑO</th><th>DIA</th><th>MONTO</th><th>PAGO CUMPLIDO</th><th>MONTO PAGADO</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}


function pintarPreviewMibanco() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;
    const operaciones = operacionesMibancoSeleccionadas();
    const pagos = Array.from(document.querySelectorAll(".monto-mibanco")).map((input, index) => ({
        nombre: index === 0 ? "Inicial" : `Cuota ${index}`,
        monto: Number(input.value || 0), fecha: document.querySelectorAll(".fecha-mibanco")[index]?.value || "",
    }));
    const fechaInput = document.getElementById("fechaPagoMibanco")?.value || "";
    const fechaPago = fechaInput ? fechaCortaDesdeFecha(parseDateInput(fechaInput)) : fechaCortaHoy();
    const esCuotas = esDocumentoMibancoCuotas();
    const inicial = pagos[0] || { monto: 0, fecha: fechaInput };
    const cuotas = pagos.slice(1).length ? pagos.slice(1) : pagos;
    const totalPlan = pagos.reduce((sum, item) => sum + Number(item.monto || 0), 0);
    const saldoPlan = Math.max(totalPlan - Number(inicial.monto || 0), 0);
    const cuotaRows = cuotas.map((item, index) => `<tr>
        <td>${index === 0 ? escapeHtml(String(operaciones[0]?.Operacion || "").replace(/\.0$/, "")) : ""}</td>
        <td>${index === 0 ? money(operaciones[0]?.DeudaTotal) : ""}</td>
        <td class="mibanco-payment">${index === 0 ? money(operaciones[0]?.MtoCancelacionCliente) : ""}</td>
        <td>${index === 0 ? money(inicial.monto) : ""}</td>
        <td>${index === 0 ? money(saldoPlan) : ""}</td>
        <td>${index + 1}</td><td>${money(item.monto)}</td><td>${escapeHtml(item.fecha || "")}</td>
    </tr>`).join("");
    panel.classList.remove("hidden");
    panel.classList.add("mibanco-preview");
    preview.classList.toggle("mibanco-format-pdf", (document.getElementById("formatoDocumento")?.value || "docx") === "pdf");
    preview.classList.toggle("mibanco-format-word", (document.getElementById("formatoDocumento")?.value || "docx") !== "pdf");
    document.querySelector(".documentos-mail-preview")?.classList.add("hidden");
    preview.innerHTML = `<div class="mibanco-document-preview">
        <img class="mibanco-preview-logo" src="/frontend/images/logo_mibanco.png" alt="Mibanco">
        <div class="mibanco-client-data"><span>Señor(a)/(ita):</span><strong>${escapeHtml(documentoSeleccionado.NomCliente)}</strong><span>DNI:</span><strong>${escapeHtml(documentoSeleccionado.NumDocumento)}</strong></div>
        <div class="mibanco-client-data address"><span>Dirección:</span><span>${escapeHtml(documentoSeleccionado.DireccionPrincipal || "")}</span></div>
        <h1 class="mibanco-title-bar">ACUERDO DE CANCELACION DE DEUDA</h1>
        <p class="mibanco-intro">En MIBANCO estamos comprometidos con nuestros clientes. Este documento busca generar un convenio entre MIBANCO, representado por nuestro proveedor BIZNESCOB y el cliente ${escapeHtml(documentoSeleccionado.NomCliente)}, con DNI: ${escapeHtml(documentoSeleccionado.NumDocumento)} con el fin de que pueda realizar la cancelación de su deuda bajo las siguientes condiciones:</p>
        ${esCuotas ? `<p>EL CLIENTE contrató con MIBANCO el siguiente préstamo, siendo que a la fecha mantiene un saldo deudor a favor de MIBANCO, monto que RECONOCE EN SU TOTALIDAD.</p><p>El CLIENTE reconoce deber y adeudar, dando estricto cumplimiento al siguiente convenio de pago. Se establecen las siguientes condiciones:</p><table class="mibanco-preview-table cuotas"><thead><tr><th>N° de préstamo</th><th>Deuda total</th><th>Campaña</th><th>Cuota inicial</th><th>Saldo</th><th>N° cuotas</th><th>Monto cuota</th><th>Fecha de pago</th></tr></thead><tbody>${cuotaRows}<tr class="mibanco-total-row"><td>TOTAL</td><td>${money(operaciones.reduce((sum, item) => sum + Number(item.DeudaTotal || 0), 0))}</td><td class="mibanco-payment">${money(operaciones.reduce((sum, item) => sum + Number(item.MtoCancelacionCliente || 0), 0))}</td><td></td><td></td><td></td><td>${money(totalPlan)}</td><td></td></tr></tbody></table><p>El descuento es sobre el capital.</p><p>Los pagos se realizarán los siguientes días y por los siguientes montos respectivamente, a través de nuestra red de agencias a nivel nacional.</p><p>Las cuotas no incluyen I.T.F.</p>` : `<table class="mibanco-preview-table"><thead><tr><th>PRODUCTO</th><th>N°<br>PRÉSTAMO</th><th>MONEDA</th><th>DEUDA</th><th>DEUDA<br>CAPITAL</th><th>DÍAS<br>MORA</th><th>CANCELACIÓN</th><th>FECHA DE<br>PAGO</th></tr></thead><tbody>${operaciones.map(item => `<tr><td>${escapeHtml(item.Producto || "PRODUCTOS PROPIOS")}</td><td>${escapeHtml(String(item.Operacion).replace(/\.0$/, ""))}</td><td>${escapeHtml(String(item.Moneda || "S") === "1" ? "S" : item.Moneda || "S")}</td><td>${money(item.DeudaTotal)}</td><td>${money(item.SdoCapital)}</td><td>${escapeHtml(item.DiasAtraso)}</td><td class="mibanco-payment">${money(pagoMibancoOperacion(item.Operacion))}</td><td>${escapeHtml(fechaPago)}</td></tr>`).join("")}</tbody></table><p>El descuento es sobre el capital.</p><p class="mibanco-payment-line">La operación detallada corresponde a la CANCELACIÓN TOTAL CON DESCUENTO de los préstamos indicados. Pago único: S/ ${money(operaciones.reduce((sum, item) => sum + pagoMibancoOperacion(item.Operacion), 0))} el ${escapeHtml(fechaPago)}.</p><p>Las cuotas no incluyen I.T.F.</p>`}
        <p class="mibanco-warning">Este documento carece de valor si no se realiza el pago respectivo en la fecha pactada.</p>
        <p>Nuestro cliente, ${escapeHtml(documentoSeleccionado.NomCliente)} y MIBANCO, dejamos constancia de la conformidad y pleno conocimiento del contenido, reafirmando todas y cada una de las condiciones presentes en este Acuerdo de Cancelación de Deuda. En señal de lo mencionado, se suscriben al documento.</p>
        <p class="mibanco-area">Área de Recuperaciones</p><div class="mibanco-signatures"><div><i></i><strong>ROSARIO RODRIGUEZ MOSCOSO</strong><span>REPRESENTANTE<br>MIBANCO</span></div><div><i></i><strong>${escapeHtml(documentoSeleccionado.NomCliente)}</strong><span>DNI: ${escapeHtml(documentoSeleccionado.NumDocumento)}<br>CLIENTE</span></div></div>
    </div>`;
}


function pintarPreviewPagoDirecto() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;

    const correoAgencia = correoPagoDirectoAgencia();
    const correoSectorista = correoPagoDirectoSectorista();
    panel.classList.remove("hidden");
    correosPreviewActuales = {};
    preview.innerHTML = `
        <div class="correo-dual-preview">
            ${renderCorreoDirectoCard("Correo agencia", "agencia", correoAgencia)}
            ${renderCorreoDirectoCard("Correo sectorista", "sectorista", correoSectorista)}
        </div>
    `;
}


function renderCorreoDirectoCard(titulo, key, correo) {
    correosPreviewActuales[key] = correo;
    return `
        <section class="correo-directo-card">
            <div class="correo-directo-head">
                <div>
                    <h2>${escapeHtml(titulo)}</h2>
                    <p>Formato listo para copiar con tabla y estilos.</p>
                </div>
                <button class="documentos-mini-btn" type="button" data-copy-mail-card="${escapeAttr(key)}">Copiar</button>
            </div>
            <label>Asunto<input type="text" value="${escapeAttr(correo.asunto)}" readonly></label>
            <label>Cuerpo<div class="documentos-mail-body correo-directo-body">${correo.html}</div></label>
            <label>Para<textarea readonly>${escapeHtml(correo.destinatarios)}</textarea></label>
            ${correo.cc ? `<label>CC<textarea readonly>${escapeHtml(correo.cc)}</textarea></label>` : ""}
        </section>
    `;
}


function pintarPreviewCastigoCorreo() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;

    panel.classList.remove("hidden");
    correosPreviewActuales = {};

    if (montoCastigoBajoSinExcepcion()) {
        preview.innerHTML = `
            <div class="documentos-mail-warning">
                <strong>Excepción requerida</strong>
                <p>${escapeHtml(mensajeExcepcionCastigo())}</p>
            </div>
        `;
        return;
    }

    if (esDocumentoCastigoFormatos()) {
        preview.innerHTML = `
            <div class="correo-dual-preview">
                ${renderCorreoDirectoCard("Pago a cuenta", "castigo_pago_cuenta", correoCastigoPagoCuenta())}
                ${renderCorreoDirectoCard("Pago sobre deuda total", "castigo_deuda_total", correoCastigoDeudaTotal())}
            </div>
        `;
        return;
    }

    const destino = agenciaDestinoCastigo();
    const correo = correoCastigoConvenioCompromiso(destino, "destino");
    preview.innerHTML = `
        <div class="correo-dual-preview single">
            ${renderCorreoDirectoCard("Convenio / compromiso de pago", "castigo_acuerdo", correo)}
        </div>
    `;
}


function pintarPreviewIndividual() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;

    const cancelacion = Number(document.getElementById("cancelacion")?.value || 0);
    const deuda = Number(documentoSeleccionado.DeudaTotal || 0);
    const condonacion = Math.max(deuda - cancelacion, 0);
    const fecha = fechaLargaHoy();
    const fechaCorta = fechaCortaHoy();
    const distrito = documentoSeleccionado.DistritoPrincipal || documentoSeleccionado.Distrito_Principal || documentoSeleccionado.Distrito || "";

    panel.classList.remove("hidden");
    preview.innerHTML = `
        <h1>${document.getElementById("documentoTipo")?.value === "transaccion_cancelacion" ? "Convenio de Cancelación" : "Transaccion extrajudicial y Cancelacion de Deuda"}</h1>
        <p>Conste por el presente documento una Transaccion Extrajudicial y Cancelacion de Deuda, que celebran de una parte la Empresa de cobranza BIZNESCOB, con RUC 20602593640, con domicilio en Enrique Encinas 284 la victoria y representado por el sr(a) LUIS PORTUGUEZ BERROCAL identificado con DNI 10416012, por encargo de COMPARTAMOS BANCO S.A.,  en adelante COMPARTAMOS, con domicilio en Av. Paseo de la Republica N° 5895 - Interior 1301, distrito de Mira flores, provincia y departamento de Lima, inscrita en la Partida Nro. 13777030 del Registro de Personas Juridicas de la Zona Registral Nro. IX - Sede Lima y de otra parte el/la Sr (a) <strong>${escapeHtml(documentoSeleccionado.NomCliente)}</strong> identificado con DNI N°.<strong>${escapeHtml(documentoSeleccionado.NumDocumento)}</strong>, con domicilio en ${escapeHtml(documentoSeleccionado.DireccionPrincipal || "")}, distrito de ${escapeHtml(distrito)}, a quien en adelante se le denominara  EL/LA/DEUDOR/A, en los terminos y condiciones siguientes:</p>
        <p><strong><u>PRIMERA.-</u></strong> EL DEUDOR reconoce adeudar a COMPARTAMOS BANCO el credito <strong>${escapeHtml(documentoSeleccionado.Operacion)}</strong>, cuyo  importe asciende  a la suma total de S/  <strong>${moneyNumber(documentoSeleccionado.DeudaTotal)}</strong>,  segun liquidacion a la fecha.</p>
        <p><strong><u>SEGUNDA-</u></strong> De conformidad con lo senalado en la clausula anterior EL DEUDOR se obliga a cancelar a   COMPARTAMOS BANCO la deuda antes descrita de la siguiente manera:</p>
        <table>
            <thead><tr><th>Monto</th><th>Fecha de Pago/ Cancelacion</th></tr></thead>
            <tbody><tr><td>S/ ${moneyNumber(cancelacion)}</td><td>${fechaCorta}</td></tr></tbody>
        </table>
        <p>La cancelacion de la suma antes detallada esta sujeta al pago acordado en el parrafo que antecede.</p>
        <p><strong><u>TERCERA .-</u></strong> Sin perjuicio de lo senalado, COMPARTAMOS se reserva el derecho de iniciar, interponer o continuar con las acciones administrativas, legales o judiciales en caso de que el EL/LA/DEUDOR/A incumpla las obligaciones que por el presente documento asume; COMPARTAMOS quedara expedito para su cobro de conformidad con lo estipulado por inciso 8 del articulo 688 del Codigo Proceso Civil.</p>
        <p><strong><u>CUARTA .-</u></strong> Las garantias y/o fianzas solidarias constituidas en respaldo de la obligacion antes senalada subsisten en tanto no se cancele totalmente la misma por el monto acordado, por cuanto la suscripcion de presente convenio no constituye una novacion de la obligacion</p>
        <p><strong><u>QUINTA .-</u></strong> El incumplimiento o retraso en el pago del monto senalado en la clausula segunda, a criterio de COMPARTAMOS, quedaran sin efecto los beneficios (descuentos u otros) otorgados a EL/LA/DEUDOR/A, recalculando los intereses y mora que se hayan generado posteriormente.</p>
        <p><strong><u>SEXTA :</u></strong>  EL/LA/DEUDOR/A ratifica su voluntad expresada en el presente instrumento, dejando constancia que no ha mediado vicio capaz de invalidarlo.</p>
        <p class="preview-date">${fecha}</p>
        ${previewFirmas(documentoSeleccionado.NumDocumento)}
        <hr>
        <h2>NOTA DE ABONO</h2>
        <p>Por el presente documento COMPARTAMOS, concede condonacion sobre la deuda de EL/LA/DEUDOR/A, segun las condiciones ofrecidas en la en el presente documento.</p>
        <p class="preview-highlight">Sr(a):${escapeHtml(documentoSeleccionado.NomCliente)} con DNI Nº ${escapeHtml(documentoSeleccionado.NumDocumento)} por la suma de S/ ${moneyNumber(condonacion)}</p>
        <p>EL/LA/DEUDOR/A, acepta el descuento indicado, reduciendo la deuda vigente que se detalla en la presente transaccion, la misma que mantiene su validez, si EL/LA/DEUDOR/A cumple todas las condiciones descritas en el documento.</p>
        <p>El descuento esta sujeto al cumplimiento del pago de: S/ ${moneyNumber(cancelacion)} en las fechas y formas acordadas en la clausula segunda.</p>
        ${previewFirmas(documentoSeleccionado.NumDocumento)}
    `;
}


function pintarPreviewCuotaIndividual() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;

    const pago = Number(document.getElementById("cancelacion")?.value || 0);
    const cuota = cuotaDocumento(documentoSeleccionado);
    const deuda = cuota;
    const condonacion = Math.max(cuota - pago, 0);
    const fecha = fechaLargaHoy();
    const fechaCorta = fechaCortaHoy();
    const distrito = documentoSeleccionado.DistritoPrincipal || documentoSeleccionado.Distrito_Principal || documentoSeleccionado.Distrito || "";

    panel.classList.remove("hidden");
    preview.innerHTML = `
        <h1>${esDocumentoCuotaIndividualGrupal() ? "Convenio cuota individual grupal" : "COMPROMISO DE PAGO"}</h1>
        <p>Conste por el presente documento una Transaccion Extrajudicial y Cancelacion de Deuda, que celebran de una parte la Empresa de cobranza BIZNESCOB, con RUC 20602593640, con domicilio en Enrique Encinas 284 la victoria y representado por el sr(a) LUIS PORTUGUEZ BERROCAL identificado con DNI 10416012, por encargo de COMPARTAMOS BANCO S.A., en adelante COMPARTAMOS, con domicilio en Av. Paseo de la Republica Nro. 5895 - Interior 1301, distrito de Miraflores, provincia y departamento de Lima, inscrita en la Partida Nro. 13777030 del Registro de Personas Juridicas de la Zona Registral Nro. IX - Sede Lima y de otra parte el/la Sr(a) <strong>${escapeHtml(documentoSeleccionado.NomCliente)}</strong> identificado con DNI Nro. <strong>${escapeHtml(documentoSeleccionado.NumDocumento)}</strong>, con domicilio en ${escapeHtml(documentoSeleccionado.DireccionPrincipal || "")}, distrito de ${escapeHtml(distrito)}, a quien en adelante se le denominara EL/LA/DEUDOR/A, en los terminos y condiciones siguientes:</p>
        <p><strong><u>PRIMERA.-</u></strong> EL DEUDOR reconoce adeudar a COMPARTAMOS BANCO el(los) credito(s) <strong>${escapeHtml(documentoSeleccionado.Operacion)}</strong>, cuyo importe asciende a la suma total de S/ <strong>${moneyNumber(deuda)}</strong>. Segun liquidacion a la fecha.</p>
        <p>Asimismo, detallamos que el importe de las cuotas vencidas Nro. ${escapeHtml(nroCuotaDocumento(documentoSeleccionado))}, asciende a S/. ${moneyNumber(cuota)}.</p>
        <p><strong><u>SEGUNDA-</u></strong> De conformidad con lo senalado en la clausula primera EL/LA/DEUDOR/A se obliga a pagar las cuotas mencionadas en la clausula primera, a favor de COMPARTAMOS de la siguiente manera:</p>
        <table>
            <thead><tr><th>Monto</th><th>Fecha de Pago/ Cancelacion</th></tr></thead>
            <tbody><tr><td>S/ ${moneyNumber(pago)}</td><td>${fechaCorta}</td></tr></tbody>
        </table>
        <p>El descuento generado por el compromiso esta sujeto al pago acordado en el parrafo que antecede.</p>
        <p><strong><u>TERCERA .-</u></strong> Sin perjuicio de lo senalado, COMPARTAMOS se reserva el derecho de iniciar, interponer o continuar con las acciones administrativas, legales o judiciales, para lograr el recupero total de la deuda, en caso de que EL/LA/DEUDOR/A incumpla las obligaciones que por el presente documento asume. El pago acordado en el presente no significa cancelacion total de la deuda.</p>
        <p><strong><u>CUARTA .-</u></strong> El incumplimiento o retraso en el pago del monto senalado en la clausula segunda, a criterio de COMPARTAMOS, quedaran sin efecto los beneficios otorgados a EL/LA/DEUDOR/A, recalculando los intereses y moras que se hayan generado posteriormente.</p>
        <p><strong><u>QUINTA .-</u></strong> EL/LA/DEUDOR/A ratifica su voluntad expresada en el presente instrumento, dejando constancia que no ha mediado vicio capaz de invalidarlo.</p>
        <p class="preview-date">${fecha}</p>
        ${previewFirmas(documentoSeleccionado.NumDocumento)}
        <hr>
        <h2>NOTA DE ABONO</h2>
        <p>Por el presente documento COMPARTAMOS, concede condonacion sobre la deuda de EL/LA/DEUDOR/A, segun las condiciones ofrecidas en la en el presente documento.</p>
        <p class="preview-highlight">Sr(a): ${escapeHtml(documentoSeleccionado.NomCliente)} con DNI Nro. ${escapeHtml(documentoSeleccionado.NumDocumento)} por la suma de S/ ${moneyNumber(condonacion)}</p>
        <p>EL/LA/DEUDOR/A, acepta el descuento indicado, reduciendo la deuda vigente que se detalla en la presente transaccion, la misma que mantiene su validez, si EL/LA/DEUDOR/A cumple todas las condiciones descritas en el documento. El descuento esta sujeto al cumplimiento del pago de: S/ ${moneyNumber(pago)} en las fechas y formas acordadas en la clausula segunda.</p>
        ${previewFirmas(documentoSeleccionado.NumDocumento)}
    `;
}


function pintarPreviewGrupal() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;

    const encargado = obtenerEncargadoPreview();
    const deudaTotal = totalDeudaGrupo();
    const totalPago = totalPagoGrupo();
    const totalCondonacion = Math.max(deudaTotal - totalPago, 0);
    const fecha = fechaLargaHoy(true);
    const fechaCorta = fechaCortaHoy();
    const credito = documentoSeleccionado.CodCreGrupal || documentoSeleccionado.CodigoGrupo || "";
    const pagoRows = documentosResultadosActivos().map(item => {
        const pago = obtenerPagoPorOperacion(item.Operacion);
        return `<tr><td>${escapeHtml(cuentaDocumento(item))}</td><td>${escapeHtml(item.Operacion)}</td><td>${escapeHtml(item.NomCliente)}</td><td>${moneyNumber(pago)}</td></tr>`;
    }).join("");
    const abonoRows = documentosResultadosActivos().map(item => {
        const pago = obtenerPagoPorOperacion(item.Operacion);
        const condonacion = Math.max(Number(item.DeudaTotal || 0) - pago, 0);
        return `<tr><td>${escapeHtml(cuentaDocumento(item))}</td><td>${escapeHtml(item.Operacion)}</td><td>${escapeHtml(item.NomCliente)}</td><td>${moneyNumber(condonacion)}</td></tr>`;
    }).join("");

    panel.classList.remove("hidden");
    preview.innerHTML = `
        <h1>Convenio de Pago y Cancelacion de Deuda</h1>
        <p>Conste por el presente documento una Transaccion Extrajudicial y Cancelacion de Deuda, que celebran de una parte la Empresa de cobranza BIZNESCOB, con RUC 20602593640, con domicilio en Enrique Encinas 284 la victoria y representado por el sr(a) LUIS PORTUGUEZ BERROCAL identificado con DNI 10416012, por encargo de COMPARTAMOS BANCO S.A.,  en adelante COMPARTAMOS, con domicilio en Av. Paseo de la Republica N° 5895 - Interior 1301, distrito de Miraflores, provincia y departamento de Lima, inscrita en la Partida Nro. 13777030 del Registro de Personas Juridicas de la Zona Registral Nro. IX - Sede Lima Y de otra parte en representacion del grupo <strong>${escapeHtml(documentoSeleccionado.NomGrupo)}</strong>  el Sr/Sra. <strong>${escapeHtml(encargado.nombre)}</strong>  identificado con DNI N° <strong>${escapeHtml(encargado.dni)}</strong>, con domicilio ${escapeHtml(encargado.direccion)}, distrito de ${escapeHtml(encargado.distrito)}  y provincia ${escapeHtml(encargado.provincia)}, en adelante se denominara EL/LA/DEUDOR/A, en los terminos y condiciones siguientes:</p>
        <p><strong><u>Primera:</u></strong> EL/LA/DEUDOR/A, reconoce adeudar a COMPARTAMOS BANCO, el credito N° ${escapeHtml(credito)}, cuyo importe asciende a la suma total de S/${moneyNumber(deudaTotal)}, segun liquidacion a la fecha.</p>
        <p><strong><u>Segunda:</u></strong> De conformidad con lo senalado en la clausula anterior EL DEUDOR se obliga a cancelar a COMPARTAMOS BANCO la deuda antes descrita de la siguiente manera:</p>
        <table class="preview-wide-table">
            <thead><tr><th>Cuenta</th><th>Operacion</th><th>Nombre de cliente</th><th>Monto</th></tr></thead>
            <tbody>${pagoRows}</tbody>
        </table>
        <p class="preview-total">MONTO TOTAL A PAGAR ${money(totalPago)}</p>
        <p>Fecha de pago / cancelacion: ${fechaCorta}</p>
        <p>La cancelacion de la suma antes detallada esta sujeta al pago acordado en el parrafo que antecede.</p>
        <p><strong><u>Tercera:</u></strong> Sin perjuicio de lo senalado, COMPARTAMOS se reserva el derecho de iniciar, interponer o continuar con las acciones administrativas, legales o judiciales en caso de que EL/LA/DEUDOR/A incumpla las obligaciones que por el presente documento asume; COMPARTAMOS quedara expedito para su cobro de conformidad con lo estipulado por inciso 8 del articulo 688 del Codigo Procesal Civil</p>
        <p><strong><u>Cuarta:</u></strong> Las garantias y/o fianzas solidarias constituidas en respaldo de la obligacion antes senalada subsisten en tanto no se cancele totalmente la misma por el monto acordado, por cuanto la suscripcion de presente convenio no constituye una novacion de la obligacion.</p>
        <p><strong><u>Quinta:</u></strong> El incumplimiento o retraso en el pago del monto senalado en la clausula segunda, a criterio de COMPARTAMOS, quedaran sin efecto los beneficios (descuentos u otros) otorgados a EL/LA/DEUDOR/A, recalculando los intereses y mora que se hayan generado posteriormente.</p>
        <p><strong><u>Sexta:</u></strong> EL/LA/DEUDOR/A ratifica su voluntad expresada en el presente instrumento, dejando constancia que no ha mediado vicio capaz de invalidarlo.</p>
        <p class="preview-date">Lima, ${fecha}</p>
        ${previewFirmas(encargado.dni)}
        <hr>
        <h2>NOTA DE ABONO</h2>
        <p>Por el presente documento COMPARTAMOS, concede condonacion sobre la deuda de EL/LA/DEUDOR/A, segun las condiciones ofrecidas en la en el presente documento.</p>
        <p>Sr(a):  ${escapeHtml(encargado.nombre)}  con DNI Nº  ${escapeHtml(encargado.dni)}</p>
        <table class="preview-wide-table">
            <thead><tr><th>Cuenta</th><th>Operacion</th><th>Nombre de cliente</th><th>Monto</th></tr></thead>
            <tbody>${abonoRows}</tbody>
        </table>
        <p><strong>POR LA SUMA DE: S/ ${moneyNumber(totalCondonacion)}</strong></p>
        <p>EL/LA/DEUDOR/A, acepta el descuento indicado, reduciendo la deuda vigente que se detalla en la presente transaccion, la misma que mantiene su validez, si EL/LA/DEUDOR/A cumple todas las condiciones descritas en el documento. El descuento esta sujeto al cumplimiento del pago de</p>
        <p>S/ ${moneyNumber(totalPago)} en las fechas y formas acordadas en la clausula segunda.</p>
        ${previewFirmas(encargado.dni)}
    `;
}


function pintarPreviewCuotaGrupal() {
    const panel = document.getElementById("panelPreview");
    const preview = document.getElementById("documentoPreview");
    if (!panel || !preview || !documentoSeleccionado) return;

    const fiador = obtenerEncargadoPreview();
    const deudaTotal = totalDeudaGrupo();
    const totalCuota = totalCuotaGrupo();
    const totalPago = totalPagoGrupo();
    const totalCondonacion = Math.max(deudaTotal - totalPago, 0);
    const fecha = fechaLargaHoy(true);
    const fechaCorta = fechaCortaHoy();
    const credito = documentoSeleccionado.CodCreGrupal || documentoSeleccionado.CodigoGrupo || "";
    const pagoRows = documentosResultadosActivos().map(item => {
        const pago = obtenerPagoPorOperacion(item.Operacion);
        return `<tr><td>${escapeHtml(cuentaDocumento(item))}</td><td>${escapeHtml(item.Operacion)}</td><td>${escapeHtml(nroCuotaDocumento(item))}</td><td>${escapeHtml(item.NomCliente)}</td><td>${moneyNumber(pago)}</td></tr>`;
    }).join("");
    const abonoRows = documentosResultadosActivos().map(item => {
        const pago = obtenerPagoPorOperacion(item.Operacion);
        const condonacion = Math.max(Number(item.DeudaTotal || 0) - pago, 0);
        return `<tr><td>${escapeHtml(cuentaDocumento(item))}</td><td>${escapeHtml(item.Operacion)}</td><td>${escapeHtml(nroCuotaDocumento(item))}</td><td>${escapeHtml(item.NomCliente)}</td><td>${moneyNumber(condonacion)}</td></tr>`;
    }).join("");

    panel.classList.remove("hidden");
    preview.innerHTML = `
        <h1>Convenio de cancelación cuota grupo</h1>
        <p>Conste por el presente documento una Transaccion Extrajudicial y Cancelacion de Deuda, que celebran de una parte la Empresa de cobranza BIZNESCOB, con RUC 20602593640, con domicilio en Enrique Encinas 284 la victoria y representado por el sr(a) LUIS PORTUGUEZ BERROCAL identificado con DNI 10416012, por encargo de COMPARTAMOS BANCO S.A.,  en adelante COMPARTAMOS, con domicilio en Av. Paseo de la Republica N° 5895 - Interior 1301, distrito de Miraflores, provincia y departamento de Lima, inscrita en la Partida Nro. 13777030 del Registro de Personas Juridicas de la Zona Registral Nro. IX - Sede Lima y de otra parte en representacion del grupo <strong>${escapeHtml(documentoSeleccionado.NomGrupo)}</strong>  el Sr/Sra. <strong>${escapeHtml(fiador.nombre)}</strong>  identificado con DNI N° <strong>${escapeHtml(fiador.dni)}</strong>, con domicilio ${escapeHtml(fiador.direccion)}, distrito de ${escapeHtml(fiador.distrito)}  y provincia ${escapeHtml(fiador.provincia)}, en adelante se denominara EL/LA/DEUDOR/A, en los terminos y condiciones siguientes:</p>
        <p><strong><u>Primera:</u></strong> EL/LA/DEUDOR/A, reconoce adeudar a COMPARTAMOS, el(los) credito(s) N° ${escapeHtml(credito)}, cuyo importe asciende a la suma total de S/${moneyNumber(deudaTotal)}, segun liquidacion a la fecha.</p>
        <p>Asimismo, detallamos que el importe de las cuotas vencidas a pagar asciende a S/.${moneyNumber(totalCuota)}.</p>
        <p><strong><u>Segunda:</u></strong> De conformidad con lo senalado en la clausula primera EL/LA/DEUDOR/A se obliga a pagar las cuotas mencionadas en la clausula primera, a favor de COMPARTAMOS de la siguiente manera:</p>
        <table class="preview-wide-table">
            <thead><tr><th>Cuenta</th><th>Operacion</th><th>N° Cuota</th><th>Nombre de cliente</th><th>Monto</th></tr></thead>
            <tbody>${pagoRows}</tbody>
        </table>
        <p class="preview-total">MONTO TOTAL A PAGAR ${money(totalPago)}</p>
        <p>Fecha de pago / cancelacion: ${fechaCorta}</p>
        <p>El descuento generado por el compromiso esta sujeto al pago acordado en el parrafo que antecede.</p>
        <p><strong><u>TERCERA. -</u></strong> Sin perjuicio de lo senalado, COMPARTAMOS se reserva el derecho de iniciar, interponer o continuar con las acciones administrativas, legales o judiciales, para lograr el recupero total de la deuda, en caso de que EL/LA/DEUDOR/A incumpla las obligaciones que por el presente documento asume. El pago acordado en el presente no significa cancelacion total de la deuda.</p>
        <p><strong><u>CUARTA. -</u></strong> El incumplimiento o retraso en el pago del monto senalado en la clausula segunda, a criterio de COMPARTAMOS, quedaran sin efecto los beneficios (descuentos u otros) otorgados a EL/LA/DEUDOR/A, recalculando los intereses y moras que se hayan generado posteriormente.</p>
        <p><strong><u>QUINTA. -</u></strong> EL/LA/DEUDOR/A ratifica su voluntad expresada en el presente instrumento, dejando constancia que no ha mediado vicio capaz de invalidarlo.</p>
        <p class="preview-date">Lima, ${fecha}</p>
        ${previewFirmas(fiador.dni)}
        <hr>
        <h2>NOTA DE ABONO</h2>
        <p>Por el presente documento COMPARTAMOS, concede condonacion sobre la deuda de EL/LA/DEUDOR/A, segun las condiciones ofrecidas en la en el presente documento.</p>
        <p>Sr(a):  ${escapeHtml(fiador.nombre)}  con DNI Nº  ${escapeHtml(fiador.dni)}</p>
        <table class="preview-wide-table">
            <thead><tr><th>Cuenta</th><th>Operacion</th><th>N° Cuota</th><th>Nombre de cliente</th><th>Monto</th></tr></thead>
            <tbody>${abonoRows}</tbody>
        </table>
        <p><strong>POR LA SUMA DE: S/ ${moneyNumber(totalCondonacion)}</strong></p>
        <p>EL/LA/DEUDOR/A, acepta el descuento indicado, reduciendo la deuda vigente que se detalla en la presente transaccion, la misma que mantiene su validez, si EL/LA/DEUDOR/A cumple todas las condiciones descritas en el documento. El descuento esta sujeto al cumplimiento del pago de</p>
        <p>S/ ${moneyNumber(totalPago)} en las fechas y formas acordadas en la clausula segunda.</p>
        ${previewFirmas(fiador.dni)}
    `;
}


function previewFirmas(dni) {
    return `
        <div class="preview-signatures">
            <div>
                <div class="preview-line"></div>
                <strong>EL/LA DEUDOR/A</strong>
                <span>D.N.I. ${escapeHtml(dni)}</span>
            </div>
            <div>
                <img src="firma_luis_portuguez.png" alt="Firma Luis Portuguez Berrocal">
            </div>
        </div>
    `;
}


function pintarPreviewCorreo() {
    const asunto = document.getElementById("correoAsunto");
    const cuerpo = document.getElementById("correoCuerpo");
    const cuerpoHtml = document.getElementById("correoCuerpoHtml");
    const destinatarios = document.getElementById("correoDestinatarios");
    const cc = document.getElementById("correoCc");
    if (esDocumentoSoloCorreo()) return;
    if (!asunto || !cuerpo || !cuerpoHtml || !destinatarios || !documentoSeleccionado) return;

    const correo = construirCorreoPreview();
    asunto.value = correo.asunto;
    cuerpo.value = correo.texto;
    cuerpoHtml.innerHTML = correo.html;
    destinatarios.value = correo.destinatarios;
    if (cc) cc.value = correo.cc || "";
}


function construirCorreoPreview() {
    const formato = document.getElementById("correoFormato")?.value || "carta";
    if (formato === "agencia") return correoPagoDirectoAgencia();
    if (formato === "sectorista") return correoPagoDirectoSectorista();
    if (esDocumentoCuotaGrupal()) return correoCuotaGrupal();
    if (esDocumentoGrupal()) return correoCancelacionGrupal();
    if (esDocumentoCuotaIndividual()) return correoCuotaIndividual();
    return correoCancelacionIndividual();
}


function correoBase() {
    return {
        destinatarios: [
            "Evelyn Vanessa Tello Rosales <etello@compartamos.pe>",
            "Jhoslyl Venales Martinez <supervisor2.compartamos@biznescob.pe>",
            "Maryoreth Alisson Avalos Inciso <mavalosi@compartamos.pe>",
            "normalizacion <normalizacion@compartamos.pe>",
            "administrativo@biznescob.pe",
        ].join(", "),
    };
}


function correoBaseCastigo(agencia = null, incluirOrigenCc = false) {
    return {
        destinatarios: destinatariosCastigo(agencia),
        cc: incluirOrigenCc ? ccAgenciaOrigenCastigo(agencia) : "",
    };
}


function correoBaseAgenciaDestino(agencia = null) {
    return {
        destinatarios: destinatariosVigente(agencia),
        cc: ccAgenciaOrigenCastigo(agencia),
    };
}


function esDocumentoCastigoCompromiso() {
    return (document.getElementById("documentoTipo")?.value || "").includes("_compromiso");
}


function modalidadCastigo() {
    if (!esDocumentoCastigoAcuerdo()) return "un_pago";
    return document.getElementById("modalidadCastigo")?.value || "un_pago";
}


function cuotasCastigo() {
    if (modalidadCastigo() === "un_pago") return 1;
    return Math.max(1, Number.parseInt(document.getElementById("cuotasCastigo")?.value || "1", 10) || 1);
}


function inicialCastigoActual() {
    if (modalidadCastigo() !== "armadas") return 0;
    return montoCuotaCastigo(1);
}


function cuotaPagoCastigoActual() {
    const cuotas = cuotasCastigo();
    const monto = montoCastigoActual();
    if (modalidadCastigo() === "un_pago") return monto;
    const defaultCuota = cuotas > 1 ? Math.max(monto / cuotas, 0) : monto;
    return Number(document.getElementById("cuotaPagoCastigo")?.value || defaultCuota || 0);
}


function autocompletarPagosCastigo(forzar = false) {
    if (!esDocumentoCastigoAcuerdo()) return;
    const cuotas = cuotasCastigo();
    const monto = montoCastigoActual();
    const modalidad = modalidadCastigo();
    const inicialInput = document.getElementById("inicialCastigo");
    const cuotaInput = document.getElementById("cuotaPagoCastigo");
    if (!inicialInput || !cuotaInput) return;

    if (modalidad === "un_pago") {
        inicialInput.value = "";
        cuotaInput.value = "";
        return;
    }

    inicialInput.value = "";
    const defaultCuota = moneyNumber(Math.max(monto / cuotas, 0));
    if (forzar || !cuotaInput.value) cuotaInput.value = defaultCuota;
}


function autocompletarCuotaCastigoDesdeInicial() {
    if (!esDocumentoCastigoAcuerdo() || modalidadCastigo() !== "armadas") return;
    const cuotaInput = document.getElementById("cuotaPagoCastigo");
    if (!cuotaInput) return;
    const cuota = Math.max((montoCastigoActual() - inicialCastigoActual()) / cuotasCastigo(), 0);
    cuotaInput.value = moneyNumber(cuota);
}


function sincronizarFechasCuotasCastigo(forzar = false) {
    const box = document.getElementById("fechasCuotasCastigo");
    if (!box) return;

    const modalidad = modalidadCastigo();
    if (!esDocumentoCastigoAcuerdo() || !["armadas", "cuotas"].includes(modalidad)) {
        box.innerHTML = "";
        return;
    }

    const cuotas = cuotasCastigo();
    const etiqueta = modalidad === "armadas" ? "Armada" : "Cuota";
    const actuales = Array.from(box.querySelectorAll(".fecha-cuota-castigo")).map(input => input.value);
    const montosActuales = Array.from(box.querySelectorAll(".monto-cuota-castigo")).map(input => input.value);
    if (!forzar && actuales.length === cuotas && montosActuales.length === cuotas && actuales.every(Boolean) && montosActuales.every(Boolean)) return;

    const filas = Array.from({ length: cuotas }, (_, index) => {
        const numero = index + 1;
        const etiquetaFila = modalidad === "armadas" && numero === 1 ? "Inicial" : `${etiqueta} ${modalidad === "armadas" ? numero - 1 : numero}`;
        const value = !forzar && actuales[index] ? actuales[index] : fechaInputValue(defaultFechaPagoCastigo(numero));
        const montoValue = !forzar && montosActuales[index] ? montosActuales[index] : numeroInputValue(cuotaPagoCastigoActual());
        return `
            <tr>
                <td><strong>${etiquetaFila}</strong></td>
                <td><input class="monto-cuota-castigo" type="number" step="0.01" min="0" data-cuota="${numero}" value="${escapeAttr(montoValue)}"></td>
                <td><input class="fecha-cuota-castigo" type="date" data-cuota="${numero}" value="${escapeAttr(value)}"></td>
            </tr>
        `;
    }).join("");

    box.innerHTML = `
        <div class="documentos-installments-table-wrap">
            <table class="documentos-installments-table">
                <thead><tr><th>${modalidad === "armadas" ? "Pago" : etiqueta}</th><th>Monto</th><th>Fecha</th></tr></thead>
                <tbody>${filas}</tbody>
            </table>
        </div>
    `;
}


function montoCuotaCastigo(numero) {
    const input = document.querySelector(`.monto-cuota-castigo[data-cuota="${numero}"]`);
    return Number(input?.value || cuotaPagoCastigoActual() || 0);
}


function recalcularCuotasPosterioresCastigo(numeroEditado) {
    if (!["armadas", "cuotas"].includes(modalidadCastigo()) || !numeroEditado) return;
    const cuotas = cuotasCastigo();
    if (numeroEditado >= cuotas) return;

    const totalCentimos = montoEnCentimos(montoCastigoActual());
    let usadoCentimos = 0;
    for (let index = 1; index <= numeroEditado; index += 1) {
        usadoCentimos += montoEnCentimos(montoCuotaCastigo(index));
    }

    const restantes = cuotas - numeroEditado;
    const saldoCentimos = Math.max(totalCentimos - usadoCentimos, 0);
    const baseCentimos = Math.floor(saldoCentimos / restantes);
    let residuo = saldoCentimos - (baseCentimos * restantes);

    for (let index = numeroEditado + 1; index <= cuotas; index += 1) {
        const input = document.querySelector(`.monto-cuota-castigo[data-cuota="${index}"]`);
        if (!input) continue;
        const extra = residuo > 0 ? 1 : 0;
        if (residuo > 0) residuo -= 1;
        input.value = numeroInputValue((baseCentimos + extra) / 100);
    }
}


function fechaCuotaCastigo(numero) {
    const input = document.querySelector(`.fecha-cuota-castigo[data-cuota="${numero}"]`);
    return parseDateInput(input?.value) || defaultFechaPagoCastigo(numero);
}


function defaultFechaPagoCastigo(numero) {
    if (modalidadCastigo() === "armadas") {
        return fechaArmadaCastigo(new Date(), numero, cuotasCastigo(), false);
    }
    return ajustarFechaPagoCastigo(sumarMeses(new Date(), Math.max(numero - 1, 0)));
}


function tipoAcuerdoCastigo() {
    return modalidadCastigo() === "un_pago" ? "MITIGACION" : "ACUERDO DE PAGO";
}


function montoCastigoActual() {
    return Number(document.getElementById("cancelacion")?.value || documentoSeleccionado?.MtoCancelacionCliente || 0);
}


function cronogramaCastigo() {
    const cuotas = cuotasCastigo();
    const monto = montoCastigoActual();
    const modalidad = modalidadCastigo();

    if (modalidad === "un_pago") {
        return [{ numero: 1, monto, fecha: new Date() }];
    }

    const pagos = [];
    for (let index = 1; index <= cuotas; index += 1) {
        pagos.push({ numero: index, monto: montoCuotaCastigo(index), fecha: fechaCuotaCastigo(index) });
    }
    return pagos;
}


function cronogramaCastigoHtml() {
    const pagos = cronogramaCastigo();
    if (!pagos.length) return "";
    const total = totalCronogramaCastigo();
    const modalidad = modalidadCastigo();
    return `
        <div class="castigo-payment-plan">
            <p><strong>IMPORTE: S/. ${moneyNumber(total)} Soles.</strong></p>
            ${pagos.map((item, index) => {
                const etiqueta = modalidad === "armadas"
                    ? index === 0 ? "Inicial" : `Armada ${index}`
                    : `${item.numero}°`;
                return `<p><strong>${etiqueta}: ${moneyNumber(item.monto)} - ${fechaCortaDesdeFecha(item.fecha)}</strong></p>`;
            }).join("")}
        </div>
    `;
}


function totalCronogramaCastigo() {
    return cronogramaCastigo().reduce((sum, item) => sum + Number(item.monto || 0), 0);
}


function sustentoCronogramaCastigo() {
    const modalidad = modalidadCastigo();
    const pagos = cronogramaCastigo();
    if (modalidad === "un_pago") return "Cancelacion en un solo pago.";
    const cuotas = pagos.filter(item => !item.inicial);
    const fechasMontos = cuotas.map(item => `${fechaCortaDesdeFecha(item.fecha)} por S/. ${moneyNumber(item.monto)}`).join("; ");
    if (modalidad === "armadas") {
        const inicial = pagos[0];
        const armadas = pagos.slice(1);
        const armadasTexto = armadas.map(item => `${fechaCortaDesdeFecha(item.fecha)} por S/. ${moneyNumber(item.monto)}`).join("; ");
        const inicialTexto = inicial ? `inicial de S/. ${moneyNumber(inicial.monto)} el ${fechaCortaDesdeFecha(inicial.fecha)}` : "";
        if (!armadas.length) return `El pago se realizará con ${inicialTexto}.`;
        return `El pago se realizará con ${inicialTexto} y ${armadas.length} armada${armadas.length === 1 ? "" : "s"} dentro del mes: ${armadasTexto}.`;
    }
    return `El pago se realizará en ${cuotas.length} cuotas mensuales. Las cuotas se pagarán de la siguiente manera: ${fechasMontos}.`;
}


const MONTO_MINIMO_ITF = 1000;


// Se aplica sobre el total negociado, aunque se pague en partes menores a S/ 1000.
// El redondeo es a décimas (S/ 0.10).
function tablaItfCorreo(pago) {
    const monto = Number(pago || 0);
    if (monto < MONTO_MINIMO_ITF) return "";
    const itf = monto * 0.00005;
    const itfRedondeado = Math.round(montoEnCentimos(monto) / 200000) / 10;
    return `
        <p><strong><em>ITF APLICADO:</em></strong></p>
        <table class="documentos-mail-table castigo-itf-table">
            <tr><th></th><th>FORMULA</th><th>REDONDEO</th></tr>
            <tr><td class="mail-label">NEGOCIACION</td><td>${moneyNumber(monto)}</td><td>${moneyNumber(monto)}</td></tr>
            <tr><td class="mail-label">ITF</td><td>${itf.toFixed(3)}</td><td>${itfRedondeado.toFixed(2)}</td></tr>
            <tr><td class="mail-label">TOTAL A PAGAR</td><td>${(monto + itf).toFixed(3)}</td><td>${(monto + itfRedondeado).toFixed(2)}</td></tr>
        </table>
    `;
}


function resumenMontoArmadaCuotas() {
    const cronograma = cronogramaCastigo().filter(item => !item.inicial);
    const pagos = modalidadCastigo() === "armadas" ? cronograma.slice(1) : cronograma;
    if (!pagos.length) return moneyNumber(0);
    const primero = pagos[0];
    const todosIguales = pagos.every(item => montoEnCentimos(item.monto) === montoEnCentimos(primero.monto));
    if (todosIguales) return moneyNumber(primero.monto);
    const montos = [];
    pagos.forEach(item => {
        const monto = moneyNumber(item.monto);
        if (montos[montos.length - 1] !== monto) montos.push(monto);
    });
    return montos.join("...");
}


function productoDocumento(item) {
    if (Number(item?.CarteraId || document.getElementById("documentoCartera")?.value || 0) === 144) return "PRODUCTO GRUPAL";
    if (Number(item?.CarteraId || document.getElementById("documentoCartera")?.value || 0) === 124) return "PRODUCTO INDIVIDUAL";
    return item?.Producto || item?.PRODUCTO || "Prestamo";
}


function asuntoCastigo(prefijo = "CAMPAÑA_CASTIGO", agencia = null) {
    const tipo = tipoAcuerdoCastigo();
    const cliente = valueOrDash(documentoSeleccionado?.NomCliente);
    const agenciaAsunto = agenciaAsuntoCastigo((agencia || agenciaDestinoCastigo()).nombre);
    const operacion = valueOrDash(documentoSeleccionado?.Operacion);
    return `${prefijo}_${tipo} CANCELACION_${cliente}_${agenciaAsunto}_OPERACION_${operacion}`;
}


function correoCastigoConvenioCompromiso(agenciaCorreo = null) {
    const cliente = valueOrDash(documentoSeleccionado?.NomCliente);
    const dni = valueOrDash(documentoSeleccionado?.NumDocumento);
    const destino = agenciaDestinoCastigo();
    const receptor = agenciaCorreo || destino;
    const agencia = destino.nombre || "AGENCIA";
    const monto = montoCastigoActual();
    const cuotas = cuotasCastigo();
    const totalPago = modalidadCastigo() === "un_pago" ? monto : totalCronogramaCastigo();
    const tipo = tipoAcuerdoCastigo();
    const etiqueta = "PARA CONVENIOS Y COMPROMISOS:";
    const mostrarCronograma = modalidadCastigo() !== "un_pago";
    const html = [
        parrafoCorreo("Buen Día."),
        parrafoCorreo(`Estimado(a) ${receptor.gerente || ""}`.trim()),
        parrafoCorreo(`Agradeceré tu apoyo en atender el pago de ${cliente} DNI: ${dni}. Indica titular que tuvo problemas económicos, pero ahora desea saldar su deuda.`),
        parrafoCorreo(`Realizará la CANCELACIÓN DE CRÉDITO, con una campaña, pagando el importe de S/ ${moneyNumber(totalPago)}. El pago se realizará en ${agenciaConPrefijo(agencia)}.`),
        mostrarCronograma ? parrafoCorreo("De la siguiente forma:") : "",
        mostrarCronograma ? cronogramaCastigoHtml() : "",
        parrafoCorreo("Por ello agradeceré su apoyo en la toma de firma y direccionamiento del pago en Saldo por Aplicar; luego te agradecería proceder a registrar en el sistema y ejecutar la solicitud de acuerdo a instrucción para cancelar el crédito, así evitaremos reclamos por no procesar en el sistema la cancelación programada."),
        tablaCastigoAcuerdoCorreo({ etiqueta, tipo, cuotas, monto, destino }),
        tablaItfCorreo(totalPago),
    ].join("");

    return correoConHtml({
        ...correoBaseCastigo(receptor, true),
        asunto: asuntoCastigo("CAMPAÑA_CASTIGO", receptor),
    }, html);
}


function tablaCastigoAcuerdoCorreo({ etiqueta, tipo, cuotas, monto, destino = null }) {
    const cliente = valueOrDash(documentoSeleccionado?.NomCliente);
    const operacion = valueOrDash(documentoSeleccionado?.Operacion);
    const agenciaDestino = destino || agenciaDestinoCastigo();
    const agencia = agenciaDestino.nombre || "AGENCIA";
    const agenciaOrigen = agenciaDestino.origen || "AGENCIA";
    const cuenta = cuentaDocumento(documentoSeleccionado);
    const producto = productoDocumento(documentoSeleccionado);
    const deuda = Number(documentoSeleccionado?.DeudaTotal || 0);
    const capital = Number(documentoSeleccionado?.SdoCapital || documentoSeleccionado?.CapitalActual || 0);
    const modalidad = modalidadCastigo();
    const inicial = modalidad === "armadas" ? inicialCastigoActual() : 0;
    const nroArmadas = modalidad === "armadas" ? Math.max(cuotas - 1, 0) : modalidad === "cuotas" ? cuotas : 0;
    const montoArmada = ["armadas", "cuotas"].includes(modalidad)
        ? resumenMontoArmadaCuotas()
        : moneyNumber(0);
    const sustento = sustentoCronogramaCastigo();

    return `
        <table class="documentos-mail-table castigo-mail-table">
            <tr><th colspan="4">FORMATOS DE CONVENIOS Y COMPROMISOS DE PAGO</th></tr>
            <tr><td class="mail-label" colspan="4">${escapeHtml(etiqueta)}</td></tr>
            <tr><td class="mail-label">CLIENTE:</td><td colspan="3"><strong>${escapeHtml(cliente)}</strong></td></tr>
            <tr><td class="mail-label">Código Cliente</td><td>${escapeHtml(cuenta)}</td><td class="mail-label">Agencia de origen</td><td>${escapeHtml(agenciaOrigen)}</td></tr>
            <tr><td class="mail-label">Agencia de pago</td><td colspan="3">${escapeHtml(agencia)}</td></tr>
            <tr><td class="mail-label">Tipo de Acuerdo</td><td colspan="3"><strong>${escapeHtml(tipo)}</strong></td></tr>
            <tr><td class="mail-label">Moneda</td><td colspan="3">Soles</td></tr>
            <tr><td class="mail-label">PRODUCTO</td><td colspan="3">${escapeHtml(producto)}</td></tr>
            <tr><td class="mail-label">Monto Campaña</td><td colspan="3">${moneyNumber(monto)}</td></tr>
            <tr><td class="mail-label">Inicial</td><td colspan="3">${moneyNumber(inicial)}</td></tr>
            <tr><td class="mail-label">Fecha de pago</td><td colspan="3">${escapeHtml(fechaCortaHoy())}</td></tr>
            <tr><td class="mail-label">Nro. De Armadas</td><td colspan="3">${escapeHtml(nroArmadas)}</td></tr>
            <tr><td class="mail-label">Monto de Armada</td><td colspan="3">${escapeHtml(montoArmada)}</td></tr>
            <tr><td class="mail-label">Intervinientes del Acuerdo</td><td colspan="3">0</td></tr>
            <tr><td class="mail-label">Créditos que participan en la negociación</td><td><strong>Operación</strong></td><td><strong>Deuda Total</strong></td><td><strong>Saldo Capital</strong></td></tr>
            <tr><td></td><td>${escapeHtml(operacion)}</td><td>${moneyNumber(deuda)}</td><td>${moneyNumber(capital)}</td></tr>
            <tr><td class="mail-label">Total</td><td></td><td>${moneyNumber(deuda)}</td><td>${moneyNumber(capital)}</td></tr>
            <tr><td class="mail-label">SUSTENTO:</td><td colspan="3">${escapeHtml(sustento)}</td></tr>
        </table>
    `;
}


function correoCastigoPagoCuenta() {
    const cliente = valueOrDash(documentoSeleccionado?.NomCliente);
    const dni = valueOrDash(documentoSeleccionado?.NumDocumento);
    const operacion = valueOrDash(documentoSeleccionado?.Operacion);
    const destino = agenciaDestinoCastigo();
    const agencia = destino.nombre || "AGENCIA";
    const monto = montoCastigoActual();
    const html = [
        parrafoCorreo(`Estimado(a) ${destino.gerente || ""}`.trim()),
        parrafoCorreo(`Agradeceré su apoyo en la atención del cliente ${cliente} con DNI ${dni}, quien realizará un pago a cuenta de S/ ${moneyNumber(monto)}.`),
        parrafoCorreo(`Operación N°. ${operacion}.`),
        parrafoCorreo("Adjuntar pantallazo del SAC y resaltar número de operación."),
    ].join("");

    return correoConHtml({
        ...correoBaseCastigo(),
        asunto: `PAGO A CUENTA_${cliente}_${agenciaAsuntoCastigo(agencia)}_OPERACION_${operacion}`,
    }, html);
}


function correoCastigoDeudaTotal() {
    const cliente = valueOrDash(documentoSeleccionado?.NomCliente);
    const operacion = valueOrDash(documentoSeleccionado?.Operacion);
    const destino = agenciaDestinoCastigo();
    const agencia = destino.nombre || "AGENCIA";
    const monto = Number(documentoSeleccionado?.DeudaTotal || 0);
    const html = [
        parrafoCorreo("Buen día,"),
        parrafoCorreo(`Estimado(a) ${destino.gerente || ""}`.trim()),
        parrafoCorreo("Reciban un cordial saludo."),
        parrafoCorreo(`Mediante la presente, informo que el(la) Sr.(a) ${cliente} realizará el pago para CANCELAR LA DEUDA TOTAL / PARCIAL de la deuda total con el monto de S/ ${moneyNumber(monto)}.`),
        parrafoCorreo("Agradeceré se le brinde la orientación correspondiente para:"),
        bulletCorreo([
            `El pago ingrese desde caja a la operación N°. ${escapeHtml(operacion)}.`,
            "No requiere firmar ningún convenio.",
            "Adjuntar pantalla WSAC, resaltar saldo deudor.",
        ]),
    ].join("");

    return correoConHtml({
        ...correoBaseCastigo(),
        asunto: asuntoCastigo("CAMPAÑA_CASTIGO"),
    }, html);
}

function montoCorreoActual() {
    if (esDocumentoGrupal()) return totalPagoGrupo();
    return Number(document.getElementById("cancelacion")?.value || 0);
}


function esCorreoCuota() {
    return esDocumentoCuotaGrupal() || esDocumentoCuotaIndividual() || esDocumentoCorreoPagoDirectoCuota();
}


function nombreClienteCorreo() {
    if (esDocumentoGrupal()) {
        const persona = obtenerEncargadoPreview();
        return persona.nombre || documentoSeleccionado?.NomCliente || "";
    }
    return documentoSeleccionado?.NomCliente || "";
}


function dniClienteCorreo() {
    if (esDocumentoGrupal()) {
        const persona = obtenerEncargadoPreview();
        return persona.dni || documentoSeleccionado?.NumDocumento || "";
    }
    return documentoSeleccionado?.NumDocumento || "";
}


function cuentaClienteCorreo() {
    return cuentaDocumento(documentoSeleccionado);
}


function creditoGrupoCorreo() {
    return documentoSeleccionado?.CodCreGrupal || documentoSeleccionado?.CodigoGrupo || "";
}


function correoPagoDirectoAgencia() {
    const pago = montoCorreoActual();
    const cuota = nroCuotaDocumento(documentoSeleccionado);
    const agencia = agenciaDocumento(documentoSeleccionado);
    const destino = agenciaDestinoCastigo();
    const agenciaPago = agenciaSinPrefijo(destino.nombre);
    const cliente = nombreClienteCorreo();
    const dni = dniClienteCorreo();
    const tipo = esCorreoCuota() ? "CUOTA" : "CANCELACIÓN";
    const asunto = `APLICACIÓN PAGOS PARCIALES_${tipo}_${cliente}_${agencia}`;
    const cuerpo = esCorreoCuota()
        ? [
            parrafoCorreo("Buen día"),
            parrafoCorreo("Estimad@"),
            parrafoCorreo(`Agradeceré su apoyo en la atención del cliente ${cliente} con DNI ${dni}, quien cancelará como pago directo su cuota N° ${cuota} que tiene como monto de S/ ${moneyNumber(pago)}.`),
            parrafoCorreo(`a. Recepcionar pago e ingresarlo al código del grupo N° ${creditoGrupoCorreo()}.`),
            parrafoCorreo(`b. Luego Auxiliar de operaciones, abonar a la cuenta del cliente N° ${cuentaClienteCorreo()}.`),
            parrafoCorreo(`El pago lo realizará en la AGENCIA DE ORIGEN ${agencia}.`),
            parrafoCorreo(`El pago lo realizará en la agencia ${agenciaPago}.`),
            parrafoCorreo(`* Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco. * (${fechaCortaHoy()})`),
            parrafoCorreo("- FOTO SAC"),
        ]
        : [
            parrafoCorreo("Buen día"),
            parrafoCorreo("Estimad@"),
            parrafoCorreo(`Agradeceré su apoyo en la atención del cliente ${cliente} con DNI ${dni}, quien cancelará como pago directo para liquidar su deuda el monto de S/ ${moneyNumber(pago)}.`),
            parrafoCorreo(`a. Ingresarlo al código del grupo N° ${creditoGrupoCorreo()}.`),
            parrafoCorreo(`b. Auxiliar de operaciones, abonar a la cuenta del cliente N° ${cuentaClienteCorreo()}.`),
            parrafoCorreo(`AGENCIA DE ORIGEN ${agencia}.`),
            parrafoCorreo(`El pago lo realizará en la agencia ${agenciaPago}.`),
            parrafoCorreo(`* Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco. * (${fechaCortaHoy()})`),
            parrafoCorreo("- FOTO SAC"),
        ];

    return correoConHtml({
        ...correoBaseAgenciaDestino(destino),
        asunto,
    }, cuerpo.join(""));
}


function correoPagoDirectoSectorista() {
    const pago = montoCorreoActual();
    const cuota = nroCuotaDocumento(documentoSeleccionado);
    const agencia = agenciaDocumento(documentoSeleccionado);
    const agenciaPago = agenciaSinPrefijo(agenciaDestinoCastigo().nombre);
    const cliente = nombreClienteCorreo();
    const dni = dniClienteCorreo();
    const grupo = documentoSeleccionado?.NomGrupo || "GRUPO";
    const atraso = documentoSeleccionado?.DiasAtraso || "";
    const tipo = esCorreoCuota() ? "CUOTA" : "CANCELACIÓN";
    const asunto = `APLICACIÓN PAGOS PARCIALES_${tipo}_${cliente}_${agencia}`;
    const cuerpo = esCorreoCuota()
        ? [
            parrafoCorreo("Buen día"),
            parrafoCorreo("Estimados Compartamos:"),
            parrafoCorreo(`Por favor su apoyo con su VB° para realizar aplicación de pago del cliente ${cliente} con DNI ${dni}, quien canceló como pago directo su cuota N° ${cuota} que tiene como monto de S/ ${moneyNumber(pago)}.`),
            parrafoCorreo(`Operación ${valueOrDash(documentoSeleccionado?.Operacion)}${atraso ? ` cuenta con ${atraso} días de atraso` : ""}.`),
            parrafoCorreo(`a. Recepcionar pago e ingresarlo al código del grupo N° ${creditoGrupoCorreo()}.`),
            parrafoCorreo(`b. Luego Auxiliar de operaciones, abonar a la cuenta del cliente N° ${cuentaClienteCorreo()}.`),
            parrafoCorreo(`AGENCIA DE ORIGEN ${agencia}.`),
            parrafoCorreo(`El pago lo realizó en la agencia ${agenciaPago}.`),
            parrafoCorreo(`* Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco. * (${fechaCortaHoy()})`),
            parrafoCorreo("- FOTO SAC"),
        ]
        : [
            parrafoCorreo("Estimados Compartamos:"),
            parrafoCorreo(`Por favor su apoyo con su VB° para realizar aplicación de pago del cliente ${cliente} con DNI ${dni}, que pertenece al grupo ${grupo} con código ${creditoGrupoCorreo()} por el monto de S/ ${moneyNumber(pago)}.`),
            parrafoCorreo(`Operación ${valueOrDash(documentoSeleccionado?.Operacion)}${atraso ? ` cuenta con ${atraso} días de atraso` : ""}.`),
            parrafoCorreo(`a. Ingresarlo al código del grupo N° ${valueOrDash(documentoSeleccionado?.CodigoGrupo)}.`),
            parrafoCorreo(`b. Auxiliar de operaciones, abonar a la cuenta del cliente N° ${cuentaClienteCorreo()}.`),
            parrafoCorreo(`Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco. * (${fechaCortaHoy()})`),
        ];

    return correoConHtml({
        ...correoBase(),
        asunto,
    }, cuerpo.join(""));
}


function parrafoCorreo(texto) {
    return `<p>${escapeHtml(texto)}</p>`;
}


function bulletCorreo(items) {
    return `<ul>${items.map(item => `<li>${item}</li>`).join("")}</ul>`;
}


function textoDesdeHtml(html) {
    const div = document.createElement("div");
    div.innerHTML = html.replace(/<br\s*\/?>/gi, "\n");
    return (div.innerText || div.textContent || "").trim();
}


function tablaMitigacionCorreo({ cliente, codigoCliente, operacion, tipo = "Liquidación", cuota = "", agencia = "AGENCIA", monto = 0, fecha = "", sustento = "" }) {
    const esCuota = tipo.toLowerCase().includes("cuota");
    return `
        <table class="documentos-mail-table">
            <tr><th colspan="3">Mitigación Cuota / Liquidación</th></tr>
            <tr><td class="mail-label">Nombre de Cliente:</td><td class="mail-value" colspan="2">${escapeHtml(cliente)}</td></tr>
            <tr><td class="mail-label">Código de cliente</td><td class="mail-value" colspan="2">${escapeHtml(codigoCliente)}</td></tr>
            <tr><td class="mail-label">Operación</td><td colspan="2">${escapeHtml(operacion)}</td></tr>
            <tr><td class="mail-label" rowspan="2">Mitigación</td><td><strong>Cuotas</strong></td><td><strong>Liquidación</strong></td></tr>
            <tr><td>${esCuota ? "x" : ""}</td><td>${esCuota ? "" : "x"}</td></tr>
            <tr><td class="mail-label"># de cuota a condonar</td><td colspan="2">${escapeHtml(cuota)}</td></tr>
            <tr><td class="mail-label">Agencia</td><td colspan="2"><strong>${escapeHtml(agencia)}</strong></td></tr>
            <tr><td class="mail-label">Monto total a cancelar s/</td><td colspan="2">${moneyNumber(monto)}</td></tr>
            <tr><td class="mail-label">Fecha de pago</td><td colspan="2">${escapeHtml(fecha)}</td></tr>
            <tr><td class="mail-label">Sustento</td><td class="mail-sustento" colspan="2">${escapeHtml(sustento)}</td></tr>
        </table>
    `;
}


function correoConHtml(base, html) {
    return {
        ...base,
        html,
        texto: textoDesdeHtml(html),
    };
}


function correoCancelacionIndividual() {
    const pago = Number(document.getElementById("cancelacion")?.value || 0);
    const destino = agenciaDestinoCastigo();
    const agencia = destino.nombre;
    const cliente = valueOrDash(documentoSeleccionado.NomCliente);
    const operacion = valueOrDash(documentoSeleccionado.Operacion);
    const agenciaNombre = agenciaSinPrefijo(agencia) || agencia || "AGENCIA";
    const saludo = destino.gerente ? `Estimado (a) ${destino.gerente}` : "Estimado (a)";
    const html = [
        parrafoCorreo("Buen Día"),
        parrafoCorreo(saludo),
        parrafoCorreo(`Agradeceré su apoyo en la atención del cliente ${cliente}, realizará la CANCELACIÓN DE CRÉDITO Nro. ${operacion}, con campaña del mes por S/. ${moneyNumber(pago)}.`),
        parrafoCorreo(`Por ello, agradeceré su apoyo en la toma de firma y direccionamiento del pago en Saldo por Aplicar. En caso de ser necesario, enviar por esta misma vía el documento escaneado a la Agencia Origen para proceder con el registro en el sistema y ejecutar la solicitud de acuerdo a instrucción para cancelar el crédito. El pago se realizará en la AGENCIA ${agenciaNombre}.`),
        parrafoCorreo("Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco."),
        tablaMitigacionCorreo({
            cliente,
            codigoCliente: cuentaDocumento(documentoSeleccionado),
            operacion,
            tipo: "Liquidación",
            agencia,
            monto: pago,
            fecha: fechaCortaHoy(),
            sustento: "Cliente, este mes cancelará todo su crédito con la campaña ofrecida, ha estado reuniendo este monto para pagar ya que quiere solucionar deuda con el banco.",
        }),
        tablaItfCorreo(pago),
    ].join("");
    return correoConHtml({
        ...correoBaseAgenciaDestino(destino),
        asunto: `${esCarteraVigenteGrupal() ? "MITIGACION_CSM_CANCELACION" : "MITIGACION_VIG_CANCELACION"}_${cliente}_${agenciaNombre}_OPERACION_${operacion}`,
    }, html);
}


function correoCuotaIndividual() {
    const pago = Number(document.getElementById("cancelacion")?.value || 0);
    const cuota = nroCuotaDocumento(documentoSeleccionado);
    const destino = agenciaDestinoCastigo();
    const agencia = destino.nombre;
    const cliente = valueOrDash(documentoSeleccionado.NomCliente);
    const operacion = valueOrDash(documentoSeleccionado.Operacion);
    const agenciaNombre = agenciaSinPrefijo(agencia) || agencia || "AGENCIA";
    const saludo = destino.gerente ? `Estimado (a) ${destino.gerente}` : "Estimado (a)";
    const html = [
        parrafoCorreo("Buen día,"),
        parrafoCorreo(saludo),
        parrafoCorreo(`CLIENTE ${cliente} realizará PAGO DE LA CUOTA del Crédito Nro. ${operacion}; realizará el pago en la AGENCIA ${agenciaNombre}.`),
        parrafoCorreo("Por ello, agradeceré su apoyo en la toma de firma y direccionamiento del pago en Saldo por Aplicar."),
        parrafoCorreo("En caso de ser necesario, enviar por esta misma vía el convenio firmado a la Agencia de Origen para que pueda proceder con el registro del pago en el sistema y ejecutar la solicitud de acuerdo a la instrucción."),
        parrafoCorreo(`En relación al cliente, pagará su cuota N° ${cuota}, cancelará con monto de S/ ${moneyNumber(pago)}.`),
        parrafoCorreo("Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco."),
        tablaMitigacionCorreo({
            cliente,
            codigoCliente: cuentaDocumento(documentoSeleccionado),
            operacion,
            tipo: "Cuotas",
            cuota,
            agencia,
            monto: pago,
            fecha: fechaCortaHoy(),
            sustento: "Titular, a la fecha ha podido reunir el monto para cancelar su cuota más vencida; indica que ha tenido inconvenientes personales que no le han permitido pagar a tiempo su crédito.",
        }),
        tablaItfCorreo(pago),
    ].join("");
    return correoConHtml({
        ...correoBaseAgenciaDestino(destino),
        asunto: `${esCarteraVigenteGrupal() ? "CSM" : "IND"}_VIGENTE_CAMPAÑA_CUOTAS_${cliente}_${agenciaNombre}_OPERACION_${operacion}`,
    }, html);
}


function correoCancelacionGrupal() {
    const encargado = obtenerEncargadoPreview();
    const totalPago = totalPagoGrupo();
    const grupo = documentoSeleccionado.NomGrupo || "GRUPO";
    const credito = documentoSeleccionado.CodCreGrupal || documentoSeleccionado.CodigoGrupo || "";
    const destino = agenciaDestinoCastigo();
    const html = [
        parrafoCorreo("Buen Día"),
        parrafoCorreo(`Estimado (a) ${destino.gerente || ""}`.trim()),
        parrafoCorreo("Se reporta clientes de cartera Vigente - CSM que se acogen a campaña de cancelación."),
        parrafoCorreo("Una vez concluida la operación los clientes solicitarán su constancia de cancelación de crédito."),
        parrafoCorreo(`Agradeceré tu apoyo en atender el pago del grupo ${grupo}, que realizará la CANCELACIÓN DE SU CRÉDITO GRUPAL ${credito}.`),
        parrafoCorreo(`La persona encargada del pago y firma de convenio es ${encargado.nombre}, con el importe de S/. ${moneyNumber(totalPago)}.`),
        parrafoCorreo(`El pago se realizará en la AGENCIA ${agenciaSinPrefijo(destino.nombre)}.`),
        parrafoCorreo("Agradeceré que, una vez realizada la firma, se envíen los documentos escaneados a la agencia de origen para cumplir con el procedimiento correspondiente."),
        parrafoCorreo("Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco."),
        tablaItfCorreo(totalPago),
    ].join("");
    return correoConHtml({
        ...correoBaseAgenciaDestino(destino),
        asunto: `MITIGACION_CSM_CANCELACION_VIGENTE GRUPAL_${grupo}_${credito}`,
    }, html);
}


function correoCuotaGrupal() {
    const fiador = obtenerEncargadoPreview();
    const totalPago = totalPagoGrupo();
    const grupo = documentoSeleccionado.NomGrupo || "GRUPO";
    const credito = documentoSeleccionado.CodCreGrupal || documentoSeleccionado.CodigoGrupo || "";
    const destino = agenciaDestinoCastigo();
    const html = [
        parrafoCorreo("Buen Día"),
        parrafoCorreo(`Estimado (a) ${destino.gerente || ""}`.trim()),
        parrafoCorreo(`Se reporta clientes de cartera Vigente - CSM que se acogen a campaña de cuota. Agradeceré tu apoyo en atender el pago del grupo ${grupo}.`),
        parrafoCorreo(`Realizarán el pago de su cuota del crédito ${credito} según lo detallado en el cuadro.`),
        parrafoCorreo(`La persona encargada del pago y firma de convenio es ${fiador.nombre}, con el importe de S/. ${moneyNumber(totalPago)}, el cual deberá abonarse al crédito individual de cada integrante según lo detallado.`),
        parrafoCorreo(`El pago se realizará en la AGENCIA ${agenciaSinPrefijo(destino.nombre)}.`),
        parrafoCorreo("Luego direccionar al cliente a ventanilla y depositar el pago por aplicar."),
        tablaDetalleGrupoCorreo(true),
        parrafoCorreo("Nota: Los saldos colocados en el contenido del cliente son a lo indicado en WSAC, dicha información es facilitada por Compartamos Banco."),
        tablaItfCorreo(totalPago),
    ].join("");
    return correoConHtml({
        ...correoBaseAgenciaDestino(destino),
        asunto: `MITIGACION CUOTA_CSM_VIGENTE GRUPAL_${grupo}_${credito}_${valueOrDash(documentoSeleccionado.CodigoGrupo)}`,
    }, html);
}


function tablaDetalleGrupoCorreo(incluirCuota = false) {
    const headers = incluirCuota
        ? ["Cuenta", "Operación", "Nro. Cuota", "Nombre de cliente", "Monto"]
        : ["Cuenta", "Operación", "Nombre de cliente", "Monto"];
    const rows = documentosResultadosActivos().map(item => {
        const pago = obtenerPagoPorOperacion(item.Operacion);
        const cells = [
            cuentaDocumento(item),
            item.Operacion,
        ];
        if (incluirCuota) cells.push(nroCuotaDocumento(item));
        cells.push(item.NomCliente, moneyNumber(pago));
        return cells;
    });

    return `
        <table class="documentos-mail-table">
            <tr>${headers.map(header => `<th>${escapeHtml(header)}</th>`).join("")}</tr>
            ${rows.map(row => `<tr>${row.map(cell => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("")}
        </table>
    `;
}


function agenciaDocumento(item) {
    return item?.NomOficina || "";
}


function normalizarAgencia(value) {
    return String(value || "")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/\bAGENCIA\b/gi, "")
        .replace(/[^A-Z0-9]+/gi, " ")
        .trim()
        .toUpperCase();
}


function agenciaSinPrefijo(value) {
    return String(value || "").replace(/^AGENCIA\s+/i, "").trim();
}


function agenciaConPrefijo(value) {
    const agencia = String(value || "").trim();
    if (!agencia) return "AGENCIA";
    return /^AGENCIA\b/i.test(agencia) ? agencia : `AGENCIA ${agencia}`;
}


function agenciaAsuntoCastigo(value) {
    const agencia = agenciaSinPrefijo(value) || "AGENCIA";
    return `AGENCIA_${agencia}`;
}


async function cargarAgenciasDestinoCastigo() {
    const select = document.getElementById("agenciaDestinoCastigo");
    if (!select) return;

    try {
        if (!agenciasDestinoCastigo.length) {
            const params = new URLSearchParams({ limit: "1000" });
            const response = await fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/agencias?${params.toString()}`, { cache: "no-store" });
            const result = await response.json();
            if (!response.ok) throw new Error(result.detail || "No se pudo cargar el directorio.");
            agenciasDestinoCastigo = result.data || [];
        }

        const origen = agenciaDocumento(documentoSeleccionado);
        const origenNormalizado = normalizarAgencia(origen);
        select.innerHTML = [
            `<option value="">Misma agencia (${escapeHtml(origen || "sin oficina")})</option>`,
            ...agenciasDestinoCastigo.map((row, index) => (
                `<option value="${index}">${escapeHtml(row.agencia || "")}${row.gerente_agencia ? ` - ${escapeHtml(row.gerente_agencia)}` : ""}</option>`
            )),
        ].join("");

        const matchIndex = agenciasDestinoCastigo.findIndex(row => normalizarAgencia(row.agencia) === origenNormalizado);
        select.value = matchIndex >= 0 ? String(matchIndex) : "";
        pintarPreviewDocumento();
    } catch (error) {
        select.innerHTML = `<option value="">Misma agencia (${escapeHtml(agenciaDocumento(documentoSeleccionado) || "sin oficina")})</option>`;
    }
}


function agenciaDestinoCastigo() {
    const select = document.getElementById("agenciaDestinoCastigo");
    const index = select?.value;
    const origen = agenciaDocumento(documentoSeleccionado);
    const row = index !== "" && index !== undefined ? agenciasDestinoCastigo[Number(index)] : buscarAgenciaDirectorio(origen);
    return {
        nombre: row?.agencia || origen || "AGENCIA",
        gerente: row?.gerente_agencia || "",
        correoGa: row?.correo_ga || "",
        correoAgencia: row?.correo_agencia || "",
        origen: origen || "AGENCIA",
    };
}


function buscarAgenciaDirectorio(nombre) {
    const normalizada = normalizarAgencia(nombre);
    if (!normalizada) return null;
    return agenciasDestinoCastigo.find(row => normalizarAgencia(row.agencia) === normalizada) || null;
}


function agenciaOrigenCastigo() {
    const origen = agenciaDocumento(documentoSeleccionado);
    const row = buscarAgenciaDirectorio(origen);
    return {
        nombre: row?.agencia || origen || "AGENCIA",
        gerente: row?.gerente_agencia || "",
        correoGa: row?.correo_ga || "",
        correoAgencia: row?.correo_agencia || "",
        origen: origen || "AGENCIA",
    };
}


function agenciasCastigoDiferentes(origen = null, destino = null) {
    const agenciaOrigen = origen || agenciaOrigenCastigo();
    const agenciaDestino = destino || agenciaDestinoCastigo();
    return normalizarAgencia(agenciaOrigen.nombre) !== normalizarAgencia(agenciaDestino.nombre);
}


function esCarteraCastigoIndividual() {
    return Number(document.getElementById("documentoCartera")?.value) === 124;
}


function destinatariosCastigo(agencia = null) {
    const supervisor = esCarteraCastigoIndividual()
        ? "supervisor.compartamos@biznescob.pe"
        : "Cesar Eloy Surichaqui Chirinos <supervisor4.compartamos@biznescob.com.pe>";
    return destinatariosCompartamosConAgencia(agencia, supervisor);
}


function esCarteraVigenteGrupal() {
    return Number(document.getElementById("documentoCartera")?.value) === 133;
}


function destinatariosVigente(agencia = null) {
    const supervisor = esCarteraVigenteGrupal()
        ? "Jhoslyl Venales Martinez <supervisor2.compartamos@biznescob.pe>"
        : "María de los Angeles Perez Castro <supervisor3.compartamos@biznescob.pe>";
    return destinatariosCompartamosConAgencia(agencia, supervisor);
}


function destinatariosCompartamosConAgencia(agencia = null, supervisor) {
    const destino = agencia || agenciaDestinoCastigo();
    const correosAgencia = [destino.correoGa, destino.correoAgencia].filter(Boolean);
    return correosUnicos([
        ...correosAgencia,
        "Evelyn Vanessa Tello Rosales <etello@compartamos.pe>",
        "Maryoreth Alisson Avalos Inciso <mavalosi@compartamos.pe>",
        "normalizacion <normalizacion@compartamos.pe>",
        supervisor,
        "administrativo@biznescob.pe",
    ]).join("; ");
}


function ccAgenciaOrigenCastigo(agenciaPago = null) {
    const origen = agenciaOrigenCastigo();
    const destino = agenciaPago || agenciaDestinoCastigo();
    if (!agenciasCastigoDiferentes(origen, destino)) return "";
    return correosUnicos([origen.correoGa, origen.correoAgencia].filter(Boolean)).join("; ");
}


function correosUnicos(correos) {
    const vistos = new Set();
    return correos.filter(correo => {
        const key = String(correo || "").trim().toLowerCase();
        if (!key || vistos.has(key)) return false;
        vistos.add(key);
        return true;
    });
}


async function copiarCorreoPreview() {
    const asunto = document.getElementById("correoAsunto")?.value || "";
    const cuerpoHtml = document.getElementById("correoCuerpoHtml")?.innerHTML || "";
    const cuerpo = document.getElementById("correoCuerpoHtml")?.innerText || document.getElementById("correoCuerpo")?.value || "";
    const destinatarios = document.getElementById("correoDestinatarios")?.value || "";
    const cc = document.getElementById("correoCc")?.value || "";
    await copiarCorreoRich({ destinatarios, cc, asunto, cuerpoHtml, cuerpo });
}


async function copiarCorreoPagoDirecto(tipo) {
    if (!documentoSeleccionado) return;
    const correo = tipo === "sectorista" ? correoPagoDirectoSectorista() : correoPagoDirectoAgencia();
    await copiarCorreoRich({
        destinatarios: correo.destinatarios,
        cc: correo.cc,
        asunto: correo.asunto,
        cuerpoHtml: correo.html,
        cuerpo: correo.texto,
    });
}


async function copiarCorreoTarjeta(key) {
    if (montoCastigoBajoSinExcepcion()) {
        mostrarEstado(mensajeExcepcionCastigo(), "warning");
        return;
    }

    const correo = correosPreviewActuales[key];
    if (!correo) {
        mostrarEstado("No se encontro el correo para copiar. Actualiza el preview e intenta nuevamente.", "warning");
        return;
    }
    await copiarCorreoRich({
        destinatarios: correo.destinatarios,
        cc: correo.cc,
        asunto: correo.asunto,
        cuerpoHtml: correo.html,
        cuerpo: correo.texto,
    });
}


async function copiarCorreoRich({ destinatarios, cc = "", asunto, cuerpoHtml, cuerpo }) {
    const texto = [`Para: ${destinatarios}`, cc ? `CC: ${cc}` : "", `Asunto: ${asunto}`, "", cuerpo].filter(line => line !== "").join("\n");
    const html = correoHtmlParaCopiar(destinatarios, asunto, prepararHtmlCorreoParaCopiar(cuerpoHtml), cc);

    try {
        if (window.ClipboardItem && navigator.clipboard?.write) {
            await navigator.clipboard.write([
                new ClipboardItem({
                    "text/html": new Blob([html], { type: "text/html" }),
                    "text/plain": new Blob([texto], { type: "text/plain" }),
                }),
            ]);
        } else {
            await navigator.clipboard.writeText(texto);
        }
        mostrarEstado("Correo copiado al portapapeles.", "success");
    } catch (error) {
        copiarCorreoFallbackHtml(html, texto);
    }
}


function prepararHtmlCorreoParaCopiar(cuerpoHtml) {
    const wrapper = document.createElement("div");
    wrapper.innerHTML = cuerpoHtml;

    wrapper.querySelectorAll("p").forEach(p => {
        p.setAttribute("style", "margin:0 0 13px;font-family:Arial,sans-serif;font-size:14px;line-height:1.24;color:#000000;");
    });
    wrapper.querySelectorAll("ul").forEach(ul => {
        ul.setAttribute("style", "margin:0 0 13px 28px;padding:0;font-family:Arial,sans-serif;font-size:14px;line-height:1.24;color:#000000;");
    });
    wrapper.querySelectorAll("li").forEach(li => {
        li.setAttribute("style", "margin:0 0 10px;padding-left:8px;");
    });
    wrapper.querySelectorAll("table.documentos-mail-table").forEach(table => {
        table.setAttribute("style", "width:468px;margin:22px 0 18px;border-collapse:collapse;table-layout:fixed;font-family:Arial,sans-serif;font-size:12px;line-height:1.22;color:#000000;");
    });
    wrapper.querySelectorAll("table.castigo-mail-table").forEach(table => {
        table.setAttribute("style", "width:680px;margin:22px 0 18px;border-collapse:collapse;table-layout:auto;font-family:Arial,sans-serif;font-size:12px;line-height:1.22;color:#000000;");
    });
    wrapper.querySelectorAll("table.castigo-itf-table").forEach(table => {
        table.setAttribute("style", "width:520px;margin:10px 0 18px;border-collapse:collapse;table-layout:fixed;font-family:Arial,sans-serif;font-size:12px;line-height:1.22;color:#000000;");
    });
    wrapper.querySelectorAll("table.documentos-mail-table th").forEach(th => {
        th.setAttribute("style", "border:1px solid #000000;padding:5px 7px;text-align:center;vertical-align:middle;background:#ffff00;font-weight:700;");
    });
    wrapper.querySelectorAll("table.documentos-mail-table td").forEach(td => {
        const fontWeight = td.classList.contains("mail-label") || td.classList.contains("mail-value") ? "700" : "400";
        td.setAttribute("style", `border:1px solid #000000;padding:5px 7px;text-align:center;vertical-align:middle;font-weight:${fontWeight};`);
    });
    wrapper.querySelectorAll(".castigo-payment-plan").forEach(div => {
        div.setAttribute("style", "display:inline-block;margin:8px 0 18px;background:#ffff00;color:#000000;font-family:Arial,sans-serif;font-size:14px;line-height:1.35;");
    });
    wrapper.querySelectorAll(".castigo-payment-plan p").forEach(p => {
        p.setAttribute("style", "margin:0 0 4px;font-family:Arial,sans-serif;font-size:14px;line-height:1.35;color:#000000;background:#ffff00;");
    });

    return wrapper.innerHTML;
}


function copiarCorreoFallbackHtml(html, texto) {
    const container = document.createElement("div");
    container.innerHTML = html;
    container.style.position = "fixed";
    container.style.left = "-9999px";
    container.style.top = "0";
    container.style.width = "760px";
    container.style.background = "#ffffff";
    document.body.appendChild(container);

    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(container);
    selection.removeAllRanges();
    selection.addRange(range);

    try {
        const ok = document.execCommand("copy");
        selection.removeAllRanges();
        container.remove();
        if (ok) {
            mostrarEstado("Correo copiado con formato.", "success");
            return;
        }
    } catch (fallbackError) {
        selection.removeAllRanges();
        container.remove();
    }

    copiarCorreoFallbackTexto(texto);
}


function copiarCorreoFallbackTexto(texto) {
    const area = document.createElement("textarea");
    area.value = texto;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.left = "-9999px";
    document.body.appendChild(area);
    area.select();

    try {
        const ok = document.execCommand("copy");
        mostrarEstado(ok ? "Correo copiado al portapapeles." : "No se pudo copiar automaticamente. Selecciona el texto del correo y copialo manualmente.", ok ? "success" : "warning");
    } catch (fallbackError) {
        mostrarEstado("No se pudo copiar automaticamente. Selecciona el texto del correo y copialo manualmente.", "warning");
    } finally {
        area.remove();
    }
}


function abrirDirectorioAgencias() {
    document.getElementById("modalDirectorioAgencias")?.classList.remove("hidden");
    cargarDirectorioAgencias();
}


function cerrarDirectorioAgencias() {
    document.getElementById("modalDirectorioAgencias")?.classList.add("hidden");
}


async function cargarDirectorioAgencias() {
    const tbody = document.getElementById("tbodyDirectorioAgencias");
    const estado = document.getElementById("estadoDirectorioAgencias");
    if (!tbody || !estado) return;

    const q = document.getElementById("buscarAgencia")?.value.trim() || "";
    estado.textContent = "Consultando directorio...";

    try {
        const params = new URLSearchParams();
        if (q) params.set("q", q);
        params.set("limit", "500");
        const response = await fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/agencias?${params.toString()}`, { cache: "no-store" });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "No se pudo cargar el directorio.");

        const rows = result.data || [];
        tbody.innerHTML = rows.length ? rows.map(row => `
            <tr>
                <td><strong>${escapeHtml(row.agencia || "")}</strong><small>${escapeHtml(row.cod || "")} ${escapeHtml(row.estado || "")}</small></td>
                <td>${escapeHtml(row.gerente_agencia || "")}</td>
                <td>${escapeHtml(row.celular_ga || "")}<small>Anexo ${escapeHtml(row.anexo || "")}</small></td>
                <td><strong>${escapeHtml(row.correo_ga || "")}</strong><small>${escapeHtml(row.correo_agencia || "")}</small></td>
                <td>${escapeHtml(row.region || "")}</td>
                <td>${escapeHtml([row.departamento, row.provincia, row.distrito].filter(Boolean).join(" / "))}<small>${escapeHtml(row.direccion || "")}</small></td>
                <td>L-V ${escapeHtml(row.apertura_lv || "")} - ${escapeHtml(row.cierre_lv || "")}<small>SAB ${escapeHtml(row.apertura_sab || "")} - ${escapeHtml(row.cierre_sab || "")}</small></td>
            </tr>
        `).join("") : `<tr><td colspan="7">No hay registros cargados.</td></tr>`;
        estado.textContent = `${rows.length} agencia${rows.length === 1 ? "" : "s"} encontrada${rows.length === 1 ? "" : "s"}.`;
    } catch (error) {
        estado.textContent = error.message || "No se pudo cargar el directorio.";
        tbody.innerHTML = "";
    }
}


async function importarDirectorioAgencias(event) {
    const input = event.target;
    const file = input.files?.[0];
    const estado = document.getElementById("estadoDirectorioAgencias");
    if (!file || !estado) return;

    const confirmar = typeof window.crmConfirm === "function"
        ? await window.crmConfirm({
            title: "Reemplazar directorio",
            message: "Se eliminará el directorio actual y se cargará el Excel seleccionado. ¿Deseas continuar?",
            acceptText: "Importar",
            cancelText: "Cancelar",
            tone: "primary",
        })
        : window.confirm("Se reemplazará el directorio actual. ¿Deseas continuar?");
    if (!confirmar) {
        input.value = "";
        return;
    }

    const formData = new FormData();
    formData.append("file", file);
    estado.textContent = "Importando directorio. Esto puede tardar unos segundos...";

    try {
        const response = await fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/agencias/importar`, {
            method: "POST",
            body: formData,
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "No se pudo importar el directorio.");
        estado.textContent = `Directorio reemplazado correctamente: ${result.data?.total || 0} registros.`;
        input.value = "";
        await cargarDirectorioAgencias();
    } catch (error) {
        estado.textContent = error.message || "No se pudo importar el directorio.";
    }
}


function correoHtmlParaCopiar(destinatarios, asunto, cuerpoHtml, cc = "") {
    return `
        <html>
        <head>
            <style>
                body { font-family: Arial, sans-serif; font-size: 14px; color: #000000; }
                p { margin: 0 0 13px; }
                ul { margin: 0 0 13px 28px; padding: 0; }
                li { margin: 0 0 10px; padding-left: 8px; }
                table.documentos-mail-table { width: 468px; margin: 22px 0 18px; border-collapse: collapse; table-layout: fixed; font: 12px Arial, sans-serif; color: #000000; }
                table.documentos-mail-table th, table.documentos-mail-table td { border: 1px solid #000000; padding: 5px 7px; text-align: center; vertical-align: middle; }
                table.documentos-mail-table th { background: #ffff00; font-weight: 700; }
                table.documentos-mail-table .mail-label { width: 180px; font-weight: 700; }
                table.documentos-mail-table .mail-value { width: 270px; font-weight: 700; }
                table.documentos-mail-table .mail-sustento { min-height: 96px; font-weight: 400; }
            </style>
        </head>
        <body>
            <p><strong>Para:</strong> ${escapeHtml(destinatarios)}</p>
            ${cc ? `<p><strong>CC:</strong> ${escapeHtml(cc)}</p>` : ""}
            <p><strong>Asunto:</strong> ${escapeHtml(asunto)}</p>
            <br>
            ${cuerpoHtml}
        </body>
        </html>
    `;
}


async function generarDocumento() {
    if (!documentoSeleccionado) {
        mostrarEstado("Selecciona una operacion antes de generar.", "warning");
        return;
    }

    if (esDocumentoCorreoPagoDirecto()) {
        mostrarEstado("Este tipo solo muestra los correos de pago directo para copiar.", "info");
        return;
    }

    const formato = document.getElementById("formatoDocumento")?.value || "docx";
    const payload = construirPayloadGeneracion(formato);
    if (!payload) return;
    payload.usuario = localStorage.getItem("dni") || localStorage.getItem("usuario") || "SIN_USUARIO";
    payload.nombre_usuario = localStorage.getItem("agente") || localStorage.getItem("nombre") || "";
    payload.perfil_usuario = localStorage.getItem("tipo") || localStorage.getItem("perfil") || "";

    mostrarEstado(`Generando documento ${formato.toUpperCase()}...`, "info");

    try {
        const response = await fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/generar`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });

        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.detail || "Error generando documento.");
        }

        const blob = await response.blob();
        const filename = obtenerNombreArchivo(response.headers.get("content-disposition"), formato);
        descargarBlob(blob, filename);
        actualizarUltimaGeneracion();
        mostrarEstado("Documento generado correctamente.", "success");
    } catch (error) {
        mostrarEstado(error.message || "No se pudo generar el documento.", "error");
    }
}


function programarPreviewReal() {
    clearTimeout(previewRealTimer);
    ++previewRealRequest;
    if (!documentoSeleccionado || esDocumentoSoloCorreo()) return;
    if (esDocumentoPropia() && datosAcuerdoPropia().errorPreview) return;
    previewRealTimer = setTimeout(() => previsualizarDocumentoReal(true), 650);
}


async function previsualizarDocumentoReal(silencioso = false) {
    if (!documentoSeleccionado) return;

    const payload = construirPayloadGeneracion("pdf", silencioso, esDocumentoPropia());
    if (!payload) {
        if (esDocumentoPropia()) mostrarMensajePreviewPropia(datosAcuerdoPropia().errorPreview || "No se pudo preparar el acuerdo.");
        return;
    }

    const preview = document.getElementById("documentoPreview");
    if (!preview) return;
    const requestId = ++previewRealRequest;

    try {
        const response = await fetchConSesion(`${BASE_URL_DOCUMENTOS}/documentos/preview`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw new Error(error.detail || "No se pudo generar la vista previa real.");
        }
        if (!response.headers.get("content-type")?.includes("application/pdf")) {
            throw new Error("El servidor no devolvió el PDF del acuerdo.");
        }

        const pdf = await response.blob();
        if (!pdf.size) throw new Error("El PDF del acuerdo llegó vacío.");
        if (requestId !== previewRealRequest) return;
        if (previewRealUrl) URL.revokeObjectURL(previewRealUrl);
        previewRealUrl = URL.createObjectURL(pdf);
        previewRealContext = esDocumentoPropia() ? contextoPreviewPropia() : null;
        preview.className = "documentos-preview-page documentos-preview-real";
        preview.innerHTML = `<iframe title="Vista previa real del PDF" src="${previewRealUrl}"></iframe>`;
        document.getElementById("panelPreview")?.classList.remove("hidden");
    } catch (error) {
        if (requestId !== previewRealRequest) return;
        if (esDocumentoPropia()) mostrarMensajePreviewPropia(error.message || "No se pudo cargar el acuerdo.");
        else if (!silencioso) mostrarEstado(error.message || "No se pudo generar la vista previa real.", "error");
    }
}


function construirPayloadGeneracion(formato, silencioso = false, permitirBorrador = false) {
    const avisar = (mensaje, tipo) => {
        if (!silencioso) mostrarEstado(mensaje, tipo);
    };
    if (esDocumentoCorreoPagoDirecto()) {
        avisar("Este tipo solo muestra los correos de pago directo para copiar.", "info");
        return null;
    }
    if (esDocumentoPropia()) {
        const { cancelacion, cantidad, pagos, creditos, error, errorPreview } = datosAcuerdoPropia();
        if (errorPreview || error && !permitirBorrador) { avisar(errorPreview || error, "warning"); return null; }
        return {documento_tipo: document.getElementById("documentoTipo")?.value,
            dni: String(documentoSeleccionado.NumDocumento || ""),
            operacion: String(creditos[0]?.operacion || documentoSeleccionado.Operacion || ""),
            cancelacion, fecha_pago: document.getElementById("fechaPagoMibanco")?.value || fechaInputLimaHoy(),
            formato, cantidad_cuotas: cantidad, pagos_mibanco: pagos,
            creditos_propia: esDocumentoPropiaCuotas()
                ? creditos.map(({operacion}) => ({operacion}))
                : creditos.map(({operacion, monto, fecha}) => ({operacion, monto: monto > 0 ? monto : null, fecha})),
            excepcion: esDocumentoPropiaSip() && tieneExcepcion()};
    }

    if (esDocumentoGrupal()) {
        const pagos = obtenerPagosGrupales();
        const activos = pagos.filter(item => item.activo);
        if (!activos.length) {
            avisar("Selecciona al menos un integrante activo para generar el documento grupal.", "warning");
            return null;
        }
        const incompletos = activos.filter(item => !item.monto || item.monto <= 0);
        if (incompletos.length) {
            avisar("Ingresa un monto manual mayor a cero para cada operacion del grupo.", "warning");
            return null;
        }
        if (!tieneExcepcion()) {
            const pagosBajos = activos.filter(item => {
                const row = documentosResultados.find(resultado => String(resultado.Operacion) === String(item.operacion));
                const minimo = esDocumentoCuotaGrupal() ? cuotaDocumento(row) : Number(row?.MtoCancelacionCliente || 0);
                return row && montoEnCentimos(item.monto) < montoEnCentimos(minimo);
            });
            if (pagosBajos.length) {
                const row = documentosResultados.find(resultado => String(resultado.Operacion) === String(pagosBajos[0].operacion));
                const minimo = esDocumentoCuotaGrupal() ? cuotaDocumento(row) : Number(row?.MtoCancelacionCliente || 0);
                const base = esDocumentoCuotaGrupal() ? "la cuota calculada" : "Mto CancelacionCliente";
                avisar(`El monto de la operacion ${pagosBajos[0].operacion} debe ser igual o mayor a ${money(minimo)} (${base}). Marca Excepcion si se permitira un monto menor.`, "warning");
                return null;
            }
        }

        const encargado = obtenerEncargadoPayload(silencioso);
        if (!encargado) return null;

        return {
            documento_tipo: esDocumentoCuotaGrupal() ? "compromiso_cuota_grupal" : "cancelacion_grupal",
            dni: "",
            operacion: "",
            codigo_grupo: documentoSeleccionado.CodigoGrupo ? String(documentoSeleccionado.CodigoGrupo) : "",
            cod_cre_grupal: documentoSeleccionado.CodCreGrupal ? String(documentoSeleccionado.CodCreGrupal) : "",
            fecha_pago: new Date().toISOString().slice(0, 10),
            formato: formato,
            excepcion: tieneExcepcion(),
            encargado: encargado,
            pagos_grupales: pagos,
        };
    }

    if (esDocumentoSipConstancia()) {
        const montoPagado = Number(document.getElementById("cancelacion")?.value || 0);
        if (montoPagado <= 0 && !silencioso) {
            avisar("Ingresa un monto pagado mayor a cero para generar la constancia.", "warning");
            return null;
        }
        return {
            documento_tipo: "sip_constancia_pago",
            dni: String(documentoSeleccionado.NumDocumento || ""),
            operacion: String(documentoSeleccionado.Operacion || ""),
            cancelacion: montoPagado,
            fecha_pago: document.getElementById("fechaPagoMibanco")?.value || new Date().toISOString().slice(0, 10),
            formato,
        };
    }

    if (esDocumentoSipAtencion()) {
        return {
            documento_tipo: "sip_constancia_atencion",
            dni: String(documentoSeleccionado.NumDocumento || ""),
            operacion: String(documentoSeleccionado.Operacion || ""),
            fecha_pago: document.getElementById("fechaPagoMibanco")?.value || fechaInputLimaHoy(),
            formato,
        };
    }

    if (esDocumentoSip()) {
        const pagos = Array.from(document.querySelectorAll(".monto-mibanco")).map((input, index) => ({
            numero: index + 1,
            monto: Number(input.value || 0),
            fecha: document.querySelectorAll(".fecha-mibanco")[index]?.value || "",
        }));
        const cuotasRegulares = pagos.slice(1);
        const montoConvenio = pagos.reduce((total, pago) => total + pago.monto, 0);
        const campania = Number(documentoSeleccionado.MtoCancelacionCliente || 0);
        if (!cuotasRegulares.length || cuotasRegulares.some(pago => pago.monto <= 0)) {
            avisar("Ingresa un monto mayor a cero para cada cuota regular SIP.", "warning");
            return null;
        }
        if (campania > 0 && montoConvenio < campania && !tieneExcepcion()) {
            avisar(`El monto del convenio ${money(montoConvenio)} es menor que la campaña MEJOR_LTD ${money(campania)}. Marca Excepción para permitirlo.`, "warning");
            return null;
        }
        return {
            documento_tipo: "sip_convenio_pagos_mes",
            dni: String(documentoSeleccionado.NumDocumento || ""),
            operacion: String(documentoSeleccionado.Operacion || ""),
            cancelacion: montoConvenio,
            fecha_pago: document.getElementById("fechaPagoMibanco")?.value || new Date().toISOString().slice(0, 10),
            formato,
            excepcion: tieneExcepcion(),
            pagos_mibanco: pagos,
        };
    }

    if (esDocumentoMibanco()) {
        const seleccionadas = operacionesMibancoSeleccionadas();
        const operaciones = seleccionadas.map(item => String(item.Operacion));
        if (!operaciones.length) {
            avisar("Selecciona al menos una operación para el acuerdo.", "warning");
            return null;
        }
        const pagosContado = seleccionadas.map((item, index) => ({
            numero: index + 1,
            operacion: String(item.Operacion),
            monto: pagoMibancoOperacion(item.Operacion),
            fecha: document.getElementById("fechaPagoMibanco")?.value || new Date().toISOString().slice(0, 10),
        }));
        if (!esDocumentoMibancoCuotas() && !tieneExcepcion()) {
            const pagoBajo = seleccionadas.find(item => pagoMibancoOperacion(item.Operacion) < Number(item.MtoCancelacionCliente || 0));
            if (pagoBajo) {
                avisar(`El pago de la operación ${pagoBajo.Operacion} es menor que su campaña ${money(pagoBajo.MtoCancelacionCliente)}. Marca Excepción para permitirlo.`, "warning");
                return null;
            }
        }
        const cancelacion = esDocumentoMibancoCuotas()
            ? Number(document.getElementById("cancelacion")?.value || 0)
            : pagosContado.reduce((total, item) => total + Number(item.monto || 0), 0);
        if (!cancelacion || cancelacion <= 0) {
            avisar("Ingresa el monto total de cancelación acordado.", "warning");
            return null;
        }
        const pagos = esDocumentoMibancoCuotas()
            ? Array.from(document.querySelectorAll(".monto-mibanco")).map((input, index) => ({
                numero: index + 1,
                monto: Number(input.value || 0),
                fecha: document.querySelectorAll(".fecha-mibanco")[index]?.value || "",
            }))
            : pagosContado;
        return {
            documento_tipo: document.getElementById("documentoTipo")?.value || "mibanco_castigo_contado",
            dni: String(documentoSeleccionado.NumDocumento || ""),
            operacion: "",
            cancelacion,
            fecha_pago: document.getElementById("fechaPagoMibanco")?.value || new Date().toISOString().slice(0, 10),
            formato,
            excepcion: tieneExcepcion(),
            operaciones_mibanco: operaciones,
            pagos_mibanco: pagos,
        };
    }

    const cancelacion = Number(document.getElementById("cancelacion")?.value || 0);
    const minimo = Number(esDocumentoCuotaIndividual() ? minimoCuotaDocumento(documentoSeleccionado) : documentoSeleccionado.MtoCancelacionCliente || 0);

    if (!cancelacion || cancelacion <= 0) {
        avisar("Ingresa un monto de cancelacion valido.", "warning");
        return null;
    }

    if (!tieneExcepcion() && montoEnCentimos(cancelacion) < montoEnCentimos(minimo)) {
        const base = esDocumentoCuotaIndividual() ? "el monto que corresponde a esas cuotas" : "Mto CancelacionCliente";
        avisar(`El monto debe ser igual o mayor a ${money(minimo)} (${base}). Marca Excepcion si se permitira un monto menor.`, "warning");
        return null;
    }

    return {
        documento_tipo: document.getElementById("documentoTipo")?.value || "transaccion_cancelacion",
        dni: documentoSeleccionado.NumDocumento ? String(documentoSeleccionado.NumDocumento) : "",
        operacion: documentoSeleccionado.Operacion ? String(documentoSeleccionado.Operacion) : "",
        cancelacion: cancelacion,
        fecha_pago: new Date().toISOString().slice(0, 10),
        formato: formato,
        excepcion: tieneExcepcion(),
        cuotas_individual: esDocumentoCuotaIndividual() ? cantidadCuotasIndividual() : null,
    };
}


function obtenerEncargadoPayload(silencioso = false) {
    const modo = document.querySelector("input[name='encargadoModo']:checked")?.value || "participante";

    if (modo === "libre") {
        const encargado = {
            modo: "libre",
            nombre: document.getElementById("encargadoNombreLibre")?.value.trim() || "",
            dni: document.getElementById("encargadoDniLibre")?.value.trim() || "",
            direccion: document.getElementById("encargadoDireccionLibre")?.value.trim() || "",
            distrito: document.getElementById("encargadoDistritoLibre")?.value.trim() || "",
            provincia: document.getElementById("encargadoProvinciaLibre")?.value.trim() || "",
        };
        if (!encargado.nombre || !encargado.dni || !encargado.direccion || !encargado.distrito || !encargado.provincia) {
            if (!silencioso) mostrarEstado("Completa nombre, DNI, direccion, distrito y provincia del encargado libre.", "warning");
            return null;
        }
        return encargado;
    }

    const select = document.getElementById("encargadoParticipante");
    const option = select?.selectedOptions?.[0];
    return {
        modo: "participante",
        operacion: select?.value || "",
        dni: option?.dataset?.dni || "",
        provincia: document.getElementById("encargadoProvinciaParticipante")?.value.trim() || "",
    };
}


function obtenerEncargadoPreview() {
    const modo = document.querySelector("input[name='encargadoModo']:checked")?.value || "participante";

    if (modo === "libre") {
        return {
            nombre: document.getElementById("encargadoNombreLibre")?.value.trim() || "NOMBRE DEL ENCARGADO",
            dni: document.getElementById("encargadoDniLibre")?.value.trim() || "DNI",
            direccion: document.getElementById("encargadoDireccionLibre")?.value.trim() || "DIRECCION",
            distrito: document.getElementById("encargadoDistritoLibre")?.value.trim() || "DISTRITO",
            provincia: document.getElementById("encargadoProvinciaLibre")?.value.trim() || "PROVINCIA",
        };
    }

    const selected = documentosResultados.find(item => String(item.Operacion) === String(document.getElementById("encargadoParticipante")?.value)) || documentosResultados[0] || {};
    return {
        nombre: selected.NomCliente || "NOMBRE DEL ENCARGADO",
        dni: selected.NumDocumento || "DNI",
        direccion: selected.DireccionPrincipal || "DIRECCION",
        distrito: selected.DistritoPrincipal || selected.Distrito_Principal || selected.Distrito || "DISTRITO",
        provincia: document.getElementById("encargadoProvinciaParticipante")?.value.trim() || "PROVINCIA",
    };
}


function obtenerPagoPorOperacion(operacion) {
    const input = document.querySelector(`.monto-grupal-input[data-operacion="${cssEscape(String(operacion))}"]`);
    return Number(input?.value || 0);
}


function cuentaDocumento(item) {
    return item?.CtaCliente || item?.CodigoGrupo || "";
}


function cssEscape(value) {
    if (window.CSS && typeof window.CSS.escape === "function") return window.CSS.escape(value);
    return value.replace(/"/g, "\\\"");
}


function obtenerNombreArchivo(disposition, formato = "docx") {
    const fallback = nombreArchivoLocal(formato);
    if (!disposition) return fallback;

    const utfMatch = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (utfMatch) return decodeURIComponent(utfMatch[1].replace(/"/g, ""));

    const quotedMatch = disposition.match(/filename="([^"]+)"/i);
    if (quotedMatch) return quotedMatch[1];

    const plainMatch = disposition.match(/filename=([^;]+)/i);
    return plainMatch ? plainMatch[1].trim().replace(/"/g, "") : fallback;
}


function nombreArchivoLocal(formato = "docx") {
    const tipoSelect = document.getElementById("documentoTipo");
    const tipoTexto = tipoSelect?.selectedOptions?.[0]?.textContent || "documento";
    const persona = esDocumentoGrupal()
        ? (documentoSeleccionado?.NomGrupo || "grupo")
        : (documentoSeleccionado?.NomCliente || "cliente");
    return `${slugArchivo(tipoTexto)}_${slugArchivo(persona)}.${formato}`;
}


function slugArchivo(value) {
    return valueOrDash(value)
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/[^A-Za-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "")
        .slice(0, 140) || "documento";
}


function descargarBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
}


function limpiarVista() {
    [
        "dni",
        "operacion",
        "codigoGrupo",
        "codCreGrupal",
        "codigoClienteMibanco",
        "nombreClienteMibanco",
        "cancelacion",
        "excepcionDocumento",
        "encargadoProvinciaParticipante",
        "encargadoNombreLibre",
        "encargadoDniLibre",
        "encargadoDireccionLibre",
        "encargadoDistritoLibre",
        "encargadoProvinciaLibre",
    ].forEach(id => {
        const input = document.getElementById(id);
        if (input?.type === "checkbox") input.checked = false;
        else if (input) input.value = "";
    });
    pintarFechaDocumentoHoy();
    documentosResultados = [];
    limpiarResultados();
    limpiarSeleccion();
    ocultarEstado();
}


function limpiarResultados() {
    document.getElementById("panelResultados")?.classList.add("hidden");
    const tbody = document.getElementById("tbodyResultados");
    if (tbody) tbody.innerHTML = "";
    const contador = document.getElementById("contadorResultados");
    if (contador) contador.textContent = "0 registros";
}


function limpiarSeleccion() {
    clearTimeout(previewRealTimer);
    ++previewRealRequest;
    if (previewRealUrl) URL.revokeObjectURL(previewRealUrl);
    previewRealUrl = null;
    previewRealContext = null;
    documentoSeleccionado = null;
    document.getElementById("panelGeneracion")?.classList.add("hidden");
    document.getElementById("panelPreview")?.classList.add("hidden");
    document.getElementById("panelGrupal")?.classList.add("hidden");
    document.getElementById("panelOperacionesMibanco")?.classList.add("hidden");
    document.querySelector(".documentos-mail-preview")?.classList.remove("hidden");
    ["correoAsunto", "correoCuerpo", "correoDestinatarios", "correoCc"].forEach(id => {
        const input = document.getElementById(id);
        if (input) input.value = "";
    });
    const correoHtml = document.getElementById("correoCuerpoHtml");
    if (correoHtml) correoHtml.innerHTML = "";
    document.getElementById("condonacionEstimada").textContent = "S/ --";
    document.getElementById("montoMinimo").textContent = "S/ --";
    document.getElementById("deudaTotal").textContent = "S/ --";
    const tbodyMontos = document.getElementById("tbodyMontosGrupales");
    if (tbodyMontos) tbodyMontos.innerHTML = "";
    const total = document.getElementById("totalGrupalPreview");
    if (total) total.textContent = "S/ 0.00";
    actualizarModoDocumento();
}


function limpiarCamposGeneracion() {
    [
        "cancelacion",
        "encargadoProvinciaParticipante",
        "encargadoNombreLibre",
        "encargadoDniLibre",
        "encargadoDireccionLibre",
        "encargadoDistritoLibre",
        "encargadoProvinciaLibre",
        "modalidadCastigo",
        "cuotasCastigo",
        "cuotasIndividual",
        "inicialCastigo",
        "cuotaPagoCastigo",
    ].forEach(id => {
        const input = document.getElementById(id);
        if (input) input.value = id === "cuotasCastigo" || id === "cuotasIndividual" ? "1" : id === "modalidadCastigo" ? "un_pago" : "";
    });

    const excepcion = document.getElementById("excepcionDocumento");
    if (excepcion) excepcion.checked = false;
    const agenciaDestino = document.getElementById("agenciaDestinoCastigo");
    if (agenciaDestino) agenciaDestino.value = "";
    const fechasCuotas = document.getElementById("fechasCuotasCastigo");
    if (fechasCuotas) fechasCuotas.innerHTML = "";

    const modoParticipante = document.querySelector("input[name='encargadoModo'][value='participante']");
    if (modoParticipante) modoParticipante.checked = true;
    actualizarModoEncargado();

    document.querySelectorAll(".monto-grupal-input").forEach(input => {
        input.value = "";
    });
    document.querySelectorAll(".integrante-activo-input").forEach(input => {
        input.checked = true;
    });
}


function actualizarUltimaGeneracion() {
    const target = document.getElementById("ultimaGeneracion");
    if (!target) return;

    target.textContent = new Date().toLocaleString("es-PE", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
    });
}


function mostrarEstado(message, type) {
    const box = document.getElementById("estadoDocumento");
    if (!box) return;

    box.className = `documentos-estado ${type}`;
    box.textContent = message;
    box.classList.remove("hidden");

    if (["warning", "error"].includes(type) && typeof window.crmAlert === "function") {
        window.crmAlert({
            title: type === "error" ? "No se pudo completar la acción" : "Revisa la información",
            message,
            tone: "danger",
        });
    }

    if (type === "success") {
        setTimeout(ocultarEstado, 3000);
    }
}


function ocultarEstado() {
    const box = document.getElementById("estadoDocumento");
    if (!box) return;

    box.className = "documentos-estado hidden";
    box.textContent = "";
}


function money(value) {
    const number = Number(value || 0);
    return `S/ ${number.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}


function moneyNumber(value) {
    const number = Number(value || 0);
    return number.toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}


function montoEnCentimos(value) {
    return Math.round(Number(value || 0) * 100);
}


function numeroInputValue(value) {
    return Number(value || 0).toFixed(2);
}


function fechaCortaHoy() {
    return new Date().toLocaleDateString("es-PE", {
        timeZone: "America/Lima",
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
    });
}


function fechaInputLimaHoy() {
    const parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: "America/Lima",
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
    }).formatToParts(new Date());
    const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
    return `${values.year}-${values.month}-${values.day}`;
}


function fechaCortaDesdeFecha(fecha) {
    return fecha.toLocaleDateString("es-PE", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
    });
}


function fechaInputValue(fecha) {
    const year = fecha.getFullYear();
    const month = String(fecha.getMonth() + 1).padStart(2, "0");
    const day = String(fecha.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
}


function parseDateInput(value) {
    if (!value) return null;
    const [year, month, day] = value.split("-").map(Number);
    if (!year || !month || !day) return null;
    return new Date(year, month - 1, day);
}


function sumarMeses(fecha, meses) {
    const nueva = new Date(fecha.getFullYear(), fecha.getMonth() + meses, fecha.getDate());
    if (nueva.getDate() !== fecha.getDate()) {
        nueva.setDate(0);
    }
    return nueva;
}


function sumarDias(fecha, dias) {
    const nueva = new Date(fecha);
    nueva.setDate(nueva.getDate() + dias);
    return nueva;
}


function fechaArmadaCastigo(fecha, indice, total, tieneInicial = false) {
    const ultimoDiaMes = new Date(fecha.getFullYear(), fecha.getMonth() + 1, 0);
    const diasDisponibles = Math.max(ultimoDiaMes.getDate() - fecha.getDate(), 0);
    const espacios = Math.max((tieneInicial ? total + 1 : total) - 1, 1);
    const posicion = tieneInicial ? indice : indice - 1;
    const offset = Math.round((diasDisponibles / espacios) * posicion);
    return ajustarFechaPagoCastigo(sumarDias(fecha, offset));
}


function ajustarFechaPagoCastigo(fecha) {
    const ajustada = new Date(fecha);
    if (ajustada.getDay() === 0) {
        ajustada.setDate(ajustada.getDate() - 1);
    }
    return ajustada;
}


function fechaLargaHoy(capitalizarMes = false) {
    const partes = new Date().toLocaleDateString("es-PE", {
        day: "numeric",
        month: "long",
        year: "numeric",
    }).split(" de ");
    if (capitalizarMes && partes.length === 3) {
        partes[1] = partes[1].charAt(0).toUpperCase() + partes[1].slice(1);
    }
    return partes.join(" de ");
}


function valueOrDash(value) {
    if (value === null || value === undefined || value === "") return "--";
    return String(value);
}


function escapeHtml(value) {
    return valueOrDash(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#039;");
}


function escapeAttr(value) {
    return escapeHtml(value).replace(/`/g, "&#096;");
}
