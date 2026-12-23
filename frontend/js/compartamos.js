function renderCliente(payload) {
    if (!payload || !Array.isArray(payload.operaciones) || payload.operaciones.length === 0) {
        mostrarMensajeCliente("No se encontraron clientes u operaciones con ese dato.", "empty");
        return;
    }

    const resultado = document.getElementById("resultado");
    if (!resultado) return;

    window._consultaCompartamosCRM = payload;
    window._clientes = payload.operaciones;
    window._modoConsulta = payload.tipo_resultado;
    window._indiceOperacionSeleccionada = 0;
    // Castigo no tiene calificación por días: se oculta esa ayuda.
    document.body.classList.toggle("crm-solo-castigo", payload.situacion?.es_castigo === true);

    resultado.innerHTML = `
        ${renderRegresoContextual()}
        ${renderAvisoOtraCartera(payload)}
        ${renderActualizacionSaldosCRM(payload.actualizacion_saldos)}
        ${payload.tipo_resultado === "GRUPO" ? renderCRMGrupo(payload) : renderCRMCliente(payload)}
        ${renderAdvertenciasFuentes(payload)}
    `;
}

// Fecha de los saldos (11/12): día al que corresponden los saldos y días de atraso (UltFecVen + DiasAtraso)
// y cuándo se subió la carga SAC. Si los saldos no son de hoy, se resalta cuántos días tienen.
function renderActualizacionSaldosCRM(act, hoy = new Date()) {
    if (!act || !act.disponible) return "";
    const hora = valor => { const m = /T(\d{2}):(\d{2})/.exec(String(valor || "")); return m && `${m[1]}:${m[2]}` !== "00:00" ? ` ${m[1]}:${m[2]}` : ""; };
    const situacion = tieneValor(act.situacion_al)
        ? (tieneValor(act.situacion_desde) ? `${formatFecha(act.situacion_desde)} al ${formatFecha(act.situacion_al)}` : formatFecha(act.situacion_al))
        : null;
    let antiguedad = null;
    if (tieneValor(act.situacion_al)) {
        const [y, m, d] = String(act.situacion_al).slice(0, 10).split("-").map(Number);
        const dias = Math.round((Date.UTC(hoy.getFullYear(), hoy.getMonth(), hoy.getDate()) - Date.UTC(y, m - 1, d)) / 86400000);
        antiguedad = dias > 0 ? dias : 0;
    }
    const carga = tieneValor(act.fecha_carga) ? `Carga SAC del ${formatFecha(act.fecha_carga)}${hora(act.fecha_carga)}` : null;
    const atrasado = antiguedad !== null && antiguedad > 0;
    return `<aside class="crm-saldos-fecha${atrasado ? " is-desfasado" : ""}" aria-label="Fecha de actualización de los saldos">
        <strong>Saldos al ${h(situacion || "—")}</strong>
        ${atrasado ? `<span class="crm-saldos-antiguedad">hace ${h(format(antiguedad))} día${antiguedad === 1 ? "" : "s"}</span>` : ""}
        ${carga ? `<span>${h(carga)}</span>` : ""}
        <span class="crm-saldos-nota">Saldos, cuotas y días de atraso corresponden a esa fecha; no incluyen pagos posteriores.</span>
    </aside>`;
}

function renderAvisoOtraCartera(data) {
    const otras = Array.isArray(data?.otras_carteras_compartamos) ? data.otras_carteras_compartamos : [];
    if (!otras.length) return "";
    const nombres = otras.map(cartera => `${cartera.nombre} (${cartera.id})`).join(", ");
    return `<aside class="crm-other-portfolio"><strong>Consulta entre carteras Compartamos</strong><span>El resultado incluye carteras fuera de tu asignación: ${h(nombres)}. Puedes consultarlas desde Radar; tu asignación operativa no cambia.</span></aside>`;
}

function renderCRMClienteAnterior(data) {
    const operacion = data.operaciones[0];
    return `
        ${renderCabeceraClienteCRM(data)}
        ${renderKpisClienteCRM(data)}
        <div class="crm-operativo-grid">
            ${renderAlternativasCobro(data.operaciones)}
            ${renderGestionCRM(data)}
            ${renderPagosPdpCRM(data)}
            ${renderContactoCRM(data.contacto)}
            ${renderContencionCRM(data.contencion)}
            ${renderContextoGrupoCRM(data.grupo)}
        </div>
        ${renderTablaOperacionesCRM(data.operaciones)}
        <div id="detalleOperacionSeleccionada" class="detalle-operacion-host is-visible" aria-live="polite">
            ${renderDetalleOperacionCRM(operacion)}
        </div>
        ${renderMasInformacionCRM(data.informacion_adicional)}
    `;
}

// ---------------------------------------------------------------------------
// Vista de cliente ordenada por lo que se necesita al llamar (2026-10).
// Mismos datos que antes; lo secundario queda plegado. La anterior sigue en renderCRMClienteAnterior.
// ---------------------------------------------------------------------------
function renderCRMCliente(data) {
    const operacion = data.operaciones[0];
    return `
        ${renderCabeceraClienteV2(data)}
        ${renderSituacionClienteV2(data)}
        <div class="crm-v2-grid">
            ${renderAlternativasCobro(data.operaciones).replace("crm-span-2", "")}
            ${renderContactoCRM(data.contacto)}
        </div>
        <div class="crm-v2-grid">
            ${renderUltimaGestionV2(data.gestion)}
            ${renderCompromisosPagosV2(data.pagos_pdp)}
        </div>
        ${renderTablaOperacionesCRM(data.operaciones)}
        <details class="crm-v2-plegable" id="detalleOperacionWrap">
            <summary id="detalleOperacionResumen">Detalle de la operación ${h(operacion.operacion)}</summary>
            <div id="detalleOperacionSeleccionada" class="detalle-operacion-host is-visible" aria-live="polite">
                ${renderDetalleOperacionCRM(operacion)}
            </div>
        </details>
        ${renderMasDatosClienteV2(data)}
        ${renderEstadoCuentaModalCRM(data)}
    `;
}

function renderCabeceraClienteV2(data) {
    const cliente = data.cliente || {};
    const grupo = data.grupo || {};
    const buscarGrupo = grupo.codigo_grupo || grupo.credito_grupal;
    const metadatos = [
        ["DNI", cliente.dni], ["Código cliente", cliente.codigo_cliente],
        ["Oficina", cliente.oficina], ["Producto", cliente.producto_principal]
    ].filter(([, value]) => tieneValor(value));
    return `
        <section class="crm-entidad-header crm-cliente-header" aria-labelledby="tituloClienteCRM">
            <div class="crm-entidad-principal">
                <div class="avatar avatar-entidad" aria-hidden="true">${initials(cliente.nombre)}</div>
                <div>
                    <div class="crm-titulo-linea"><h2 id="tituloClienteCRM">${h(cliente.nombre)}</h2><span class="crm-tipo">Cliente</span></div>
                    <div class="crm-identidad-linea">${metadatos.map(([label, value]) => `<span><b>${h(label)}</b>${h(value)}</span>`).join("")}</div>
                    ${grupo.disponible && tieneValor(grupo.nombre) ? `<div class="crm-v2-grupo"><span>Grupo</span><strong>${h(grupo.nombre)}</strong>${buscarGrupo ? `<button class="crm-link-button" type="button" data-buscar-entidad="${attr(buscarGrupo)}">Ver grupo</button>` : ""}</div>` : ""}
                </div>
            </div>
            <div class="crm-estado-destacado" aria-label="Estado contractual de asignacion">
                ${estadoCalificacionCRM(cliente)}
                ${estadoDestacado("Condición", cliente.condicion)}
            </div>
        </section>
    `;
}

function cifraV2(etiqueta, valor, sub, alerta = false) {
    return `<div class="crm-v2-cifra${alerta ? " is-alerta" : ""}"><span>${h(etiqueta)}</span><b>${h(valor)}</b>${tieneValor(sub) ? `<small>${h(sub)}</small>` : ""}</div>`;
}

function renderSituacionClienteV2(data) {
    const s = data.situacion || {};
    const ops = numeroValido(s.cantidad_operaciones);
    // Castigo (Hardy, 23/12/2026): no hay cuotas ni capital vencido; lo que se cobra es el saldo capital.
    const castigado = numeroValido(s.capital_castigado);
    return `<section class="crm-v2-situacion" aria-label="Situación consolidada del cliente">
        ${s.es_castigo ? `
        ${cifraV2("Saldo capital", money(s.capital), null, true)}
        ${cifraV2("Deuda total", money(s.deuda_actual), null)}` : `
        ${cifraV2("Deuda total", money(s.deuda_actual), tieneValor(s.capital) ? `Capital ${money(s.capital)}` : null)}
        ${cifraV2("Capital vencido", money(s.capital_vencido), castigado ? `Aparte, castigado: ${money(castigado)}` : null, true)}`}
        ${cifraV2("Mora máxima", tieneValor(s.mora_maxima) ? `${format(s.mora_maxima)} días` : "—", ops !== null ? `Entre ${format(ops)} operación${ops === 1 ? "" : "es"}` : null, true)}
        ${cifraV2("Último pago", formatFecha(s.ultimo_pago_asignacion), "Según asignación")}
    </section>`;
}

function renderUltimaGestionV2(gestion = {}) {
    if (!gestion.disponible) return "";
    const u = gestion.ultima_gestion || {};
    const detalle = [["Contacto", u.contacto], ["Agente", u.agente], ["Canal", u.canal]].filter(([, v]) => tieneValor(v));
    return `<section class="crm-operativo-card crm-v2-card" aria-labelledby="tituloGestionCRM">
        ${encabezadoBloque("Actividad de cobranza", "Última gestión", "tituloGestionCRM")}
        ${tieneValor(u.fecha) || tieneValor(u.resultado) ? `
            <p class="crm-v2-principal"><b>${h(fechaDato(u.fecha))}</b>${tieneValor(u.resultado) ? ` · ${h(u.resultado)}` : ""}</p>
            <p class="crm-v2-linea">${detalle.map(([l, v]) => `<span>${h(l)} <b>${h(v)}</b></span>`).join("")}</p>`
            : `<p class="crm-v2-vacio">Sin gestiones registradas.</p>`}
        <p class="crm-v2-linea crm-v2-linea-suave"><span>Gestionado hoy <b>${gestion.gestionado_hoy ? "Sí" : "No"}</b></span><span>Gestiones del mes <b>${h(gestion.gestionado_mes ?? 0)}</b></span></p>
        ${gestion.historial?.length ? `<details class="crm-details"><summary>Ver historial</summary>${renderHistorialGestion(gestion.historial)}</details>` : ""}
    </section>`;
}

function renderCompromisosPagosV2(pagosPdp = {}) {
    const pagos = pagosPdp.pagos || {};
    const pdp = pagosPdp.pdp || {};
    if (!pagos.disponible && !pdp.disponible) return "";
    const bloquePdp = !pdp.disponible ? "" : pdp.tiene_datos ? `
        <p class="crm-v2-principal"><b>PDP ${pdp.pdp_vigente ? "vigente" : "no vigente"}</b>${tieneValor(pdp.monto_pdp) ? ` · ${h(money(pdp.monto_pdp))}` : ""}${tieneValor(pdp.fecha_compromiso) ? ` · para el ${h(formatFecha(pdp.fecha_compromiso))}` : ""}</p>
        <p class="crm-v2-linea">${[["Estado", pdp.estado_pdp], ["Agente", pdp.agente_pdp]].filter(([, v]) => tieneValor(v)).map(([l, v]) => `<span>${h(l)} <b>${h(v)}</b></span>`).join("")}</p>`
        : `<p class="crm-v2-vacio">Sin PDP registrado.</p>`;
    const bloquePagos = !pagos.disponible ? "" : pagos.tiene_datos ? `
        <p class="crm-v2-linea crm-v2-linea-suave"><span>Último pago real <b>${h(fechaDato(pagos.ultimo_pago_real))}${tieneValor(pagos.monto_ultimo_pago) ? ` · ${h(money(pagos.monto_ultimo_pago))}` : ""}</b></span><span>Acumulado del mes <b>${h(money(pagos.pago_acumulado_mes ?? 0))}</b></span></p>`
        : `<p class="crm-v2-linea crm-v2-linea-suave"><span>Pagos reales <b>Sin registros</b></span></p>`;
    return `<section class="crm-operativo-card crm-v2-card" aria-labelledby="tituloPagosPdpCRM">
        ${encabezadoBloque("Fuente operativa", "Compromiso y pagos", "tituloPagosPdpCRM")}
        ${bloquePdp}${bloquePagos}
    </section>`;
}

function renderMasDatosClienteV2(data) {
    const c = data.cliente || {};
    const s = data.situacion || {};
    const ident = itemsDisponibles([
        ["Edad", tieneValor(c.edad) ? `${format(c.edad)} años` : null], ["Sexo", c.sexo], ["Territorio", c.territorio],
        ["Segmento", c.segmento], ["Línea", c.linea_negocio], ["Desembolso total", moneyDato(s.monto_desembolso)]
    ]);
    const contencion = s.es_castigo ? "" : renderContencionCRM(data.contencion);
    const grupo = renderContextoGrupoCRM(data.grupo);
    const mas = renderMasInformacionCRM(data.informacion_adicional);
    const complementario = renderComplementarioCRM(data.complementario);
    if (!ident.length && !contencion && !grupo && !mas && !complementario) return "";
    return `<details class="crm-v2-plegable crm-v2-mas">
        <summary>Más datos del cliente <small>situación laboral, sistema financiero, bienes, ubicación, contención y asignación</small></summary>
        <div class="crm-v2-mas-cuerpo">
            ${ident.length ? renderGrupoDetalle("Perfil", ident) : ""}
            ${complementario}
            ${contencion || grupo ? `<div class="crm-v2-grid">${contencion}${grupo}</div>` : ""}
            ${mas}
        </div>
    </details>`;
}

// Información complementaria de Search (Hardy, 09/12/2026): la búsqueda más reciente del DNI.
// Laboral, sistema financiero (con las entidades cuando la carga trae SBS DETALLE), bienes y ubicación.
const SITUACION_RUC_CRM = { A: "Activo", C: "Cesado", P: "Pensionista", I: "Independiente", D: "Cesado" };
function periodoTextoCRM(valor) {
    const raw = String(valor ?? "").trim().replace(/\.0+$/, "");
    if (!/^\d{6}$/.test(raw)) return tieneValor(valor) ? String(valor) : null;
    const meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
    return `${meses[Number(raw.slice(4)) - 1] || raw.slice(4)} ${raw.slice(0, 4)}`;
}
function renderComplementarioCRM(comp = {}) {
    if (!comp?.disponible) {
        return comp?.motivo ? `<section class="crm-detalle-grupo crm-comp"><header><h4>Información complementaria</h4></header><p class="crm-v2-vacio">${h(comp.motivo)}</p></section>` : "";
    }
    const pct = v => tieneValor(v) ? `${new Intl.NumberFormat("es-PE", { maximumFractionDigits: 1 }).format(Number(v))} %` : null;
    const l = comp.laboral || {};
    const estadoRuc = tieneValor(l.estado_ruc) ? (SITUACION_RUC_CRM[String(l.estado_ruc).trim().toUpperCase()] || l.estado_ruc) : null;
    const laboral = itemsDisponibles([
        ["Situación laboral", l.situacion], ["Estado en planilla", estadoRuc], ["Empresa", l.empresa], ["RUC empleador", l.ruc],
        ["Último mes con aporte", periodoTextoCRM(l.ultimo_mes_aporte)], ["Sueldo reportado", moneyDato(l.sueldo)],
    ]);
    const f = comp.financiero || {};
    const cal = f.calificacion || {};
    const barras = [["normal", "Normal", "n"], ["cpp", "CPP", "c"], ["deficiente", "Deficiente", "d"], ["dudoso", "Dudoso", "u"], ["perdida", "Pérdida", "p"]]
        .filter(([k]) => tieneValor(cal[k]));
    const distribucion = barras.length ? `<div class="crm-comp-cal" role="img" aria-label="${attr(barras.map(([k, n]) => `${n} ${pct(cal[k])}`).join(", "))}">
            <div class="crm-comp-barra">${barras.map(([k, , c]) => Number(cal[k]) > 0 ? `<i class="crm-comp-${c}" style="width:${Math.min(Number(cal[k]), 100)}%"></i>` : "").join("")}</div>
            <div class="crm-comp-leyenda">${barras.map(([k, n, c]) => `<span><i class="crm-comp-${c}"></i>${h(n)} <b>${h(pct(cal[k]))}</b></span>`).join("")}</div>
        </div>` : "";
    const filasSbs = (f.detalle || []).map(d => `<tr><td>${h(d.entidad)}${d.castigado ? ' <span class="crm-comp-marca">castigada</span>' : ""}${d.judicial ? ' <span class="crm-comp-marca">judicial</span>' : ""}</td>
            <td>${h(d.calificacion || "—")}</td><td class="numero">${h(money(d.deuda))}</td>
            <td class="numero">${tieneValor(d.dias_atraso) ? h(format(d.dias_atraso)) : "—"}</td></tr>`).join("");
    const periodoSbs = (f.detalle || []).find(d => tieneValor(d.periodo))?.periodo;
    const entidades = filasSbs
        ? `<table class="crm-comp-tabla"><caption>Deuda directa por entidad${periodoSbs ? ` · reporte SBS ${h(periodoTextoCRM(periodoSbs))}` : ""} (sin provisiones, avales, garantías ni líneas no usadas)</caption>
            <thead><tr><th>Entidad</th><th>Peor calificación</th><th class="numero">Deuda directa</th><th class="numero">Máx. días de atraso</th></tr></thead><tbody>${filasSbs}</tbody></table>`
        : `<p class="crm-v2-vacio">${f.detalle_instalado ? "La búsqueda de este DNI no trajo el detalle por entidad (hoja SBS DETALLE)." : "El detalle por entidad (a qué bancos debe) aparecerá cuando se instale la fase 25 y se vuelva a importar el Search."}</p>`;
    const b = comp.bienes || {};
    const vehiculo = [b.clase, b.marca, tieneValor(b.anio_fabricacion) ? `fabricado ${b.anio_fabricacion}` : null, tieneValor(b.anio_compra) ? `comprado ${b.anio_compra}` : null].filter(tieneValor).join(" · ");
    const bienes = itemsDisponibles([
        ["Vehículos", tieneValor(b.vehiculos) ? format(b.vehiculos) : null], ["En copropiedad", tieneValor(b.copropiedad) ? format(b.copropiedad) : null],
        ["Vehículo", vehiculo || null], ["Placa", b.placa],
    ]);
    const u = comp.ubicacion || {};
    const ubicacion = itemsDisponibles([
        ["Departamento", u.departamento], ["Provincia", u.provincia], ["Distrito", u.distrito], ["Dirección", u.direccion], ["Fuente del dato", u.procedencia],
    ]);
    const nota = `Search ${tieneValor(comp.codmes) ? periodoTextoCRM(comp.codmes) : ""}${tieneValor(comp.fecha_carga) ? ` · cargado el ${formatFecha(comp.fecha_carga)}` : ""}`;
    const bloque = (titulo, cuerpo) => `<section class="crm-detalle-grupo crm-comp"><header><h4>${h(titulo)}</h4><small>${h(nota)}</small></header>${cuerpo}</section>`;
    const grilla = items => `<div class="detalle-operacion-grid">${items.map(([label, value]) => detalleDato(label, value)).join("")}</div>`;
    const financiero = itemsDisponibles([["Entidades que le reportan", tieneValor(f.entidades) ? format(f.entidades) : null]]);
    return [
        laboral.length ? bloque("Situación laboral", grilla(laboral)) : "",
        bloque("Sistema financiero", `${financiero.length ? grilla(financiero) : ""}${distribucion}${entidades}`),
        bienes.length ? bloque("Bienes", grilla(bienes)) : bloque("Bienes", `<p class="crm-v2-vacio">Sin vehículos registrados en la búsqueda.</p>`),
        ubicacion.length ? bloque("Ubicación según Search", grilla(ubicacion)) : "",
    ].join("");
}


function renderCabeceraClienteCRM(data) {
    const cliente = data.cliente || {};
    const situacion = data.situacion || {};
    const metadatos = [
        ["DNI", cliente.dni],
        ["Código cliente", cliente.codigo_cliente],
        ["Edad", tieneValor(cliente.edad) ? `${format(cliente.edad)} años` : null],
        ["Sexo", cliente.sexo],
        ["Oficina", cliente.oficina],
        ["Territorio", cliente.territorio],
        ["Segmento", cliente.segmento],
        ["Línea", cliente.linea_negocio],
        ["Producto principal", cliente.producto_principal]
    ].filter(([, value]) => tieneValor(value));
    return `
        <section class="crm-entidad-header crm-cliente-header" aria-labelledby="tituloClienteCRM">
            <div class="crm-entidad-principal">
                <div class="avatar avatar-entidad" aria-hidden="true">${initials(cliente.nombre)}</div>
                <div>
                    <div class="crm-titulo-linea"><h2 id="tituloClienteCRM">${h(cliente.nombre)}</h2><span class="crm-tipo">Cliente</span></div>
                    <div class="crm-identidad-linea">${metadatos.map(([label, value]) => `<span><b>${h(label)}</b>${h(value)}</span>`).join("")}</div>
                </div>
            </div>
            <div class="crm-estado-destacado" aria-label="Estado contractual de asignacion">
                ${estadoCalificacionCRM(cliente)}
                ${estadoDestacado("Condición", cliente.condicion)}
                ${estadoDestacado("Mora máxima", tieneValor(situacion.mora_maxima) ? `${format(situacion.mora_maxima)} días` : null)}
            </div>
        </section>
    `;
}

function renderKpisClienteCRM(data) {
    const situacion = data.situacion || {};
    return `<section class="cliente-kpis-consolidados crm-kpis-cliente" aria-label="Situacion consolidada del cliente">
        ${kpi("Operaciones", format(situacion.cantidad_operaciones))}
        ${kpi("Deuda total", money(situacion.deuda_actual))}
        ${kpi("Capital", money(situacion.capital))}
        ${kpi("Capital vencido", money(situacion.capital_vencido), "alerta")}
        ${kpi("Desembolso", money(situacion.monto_desembolso))}
        ${kpi("Mora máxima", tieneValor(situacion.mora_maxima) ? `${format(situacion.mora_maxima)} días` : null, "alerta")}
        ${kpi("Último pago", formatFecha(situacion.ultimo_pago_asignacion))}
    </section>`;
}

function renderAlternativasCobro(operaciones) {
    const items = operaciones.filter(item => item.alternativas_cobro?.length);
    if (!items.length) return "";
    return `<section class="crm-operativo-card crm-alternativas-card crm-span-2" aria-labelledby="tituloAlternativasCRM">
        ${encabezadoBloque("Alternativas disponibles", "Qué puedo cobrar", "tituloAlternativasCRM")}
        <div class="crm-alternativas-lista">${items.map(item => `
            <div class="crm-alternativa-operacion">
                <strong>${h(item.operacion)}</strong>
                <div>${item.alternativas_cobro.map(alt => `<span><small>${h(alt.nombre)}</small><b>${money(alt.monto)}</b></span>`).join("")}</div>
            </div>`).join("")}
        </div>
        <p class="crm-card-note">${items.every(item => item.es_castigo) ? "Castigo: campaña de la asignación sobre el saldo capital." : "Valores de asignación y cálculos CT visibles, sin recomendación automática."}</p>
    </section>`;
}

function renderGestionCRM(data) {
    const gestion = data.gestion || {};
    if (!gestion.disponible) return "";
    const ultima = gestion.ultima_gestion || {};
    return `<section class="crm-operativo-card" aria-labelledby="tituloGestionCRM">
        ${encabezadoBloque("Actividad de cobranza", "Gestión", "tituloGestionCRM")}
        <div class="crm-mini-grid">
            ${miniDato("Gestionado hoy", gestion.gestionado_hoy ? "Sí" : "No")}
            ${miniDato("Gestiones del mes", gestion.gestionado_mes)}
            ${miniDato("Última gestión", fechaDato(ultima.fecha))}
            ${miniDato("Resultado", ultima.resultado)}
            ${miniDato("Contacto", ultima.contacto)}
            ${miniDato("Agente", ultima.agente)}
            ${miniDato("Canal", ultima.canal)}
        </div>
        ${gestion.historial?.length ? `<details class="crm-details"><summary>Ver historial</summary>${renderHistorialGestion(gestion.historial)}</details>` : ""}
    </section>`;
}

function renderPagosPdpCRM(data) {
    const pagos = data.pagos_pdp?.pagos || {};
    const pdp = data.pagos_pdp?.pdp || {};
    if (!pagos.disponible && !pdp.disponible) return "";
    return `<section class="crm-operativo-card" aria-labelledby="tituloPagosPdpCRM">
        ${encabezadoBloque("Fuente operativa", "Pagos y PDP", "tituloPagosPdpCRM")}
        <div class="crm-mini-grid">
            ${pagos.disponible && !pagos.tiene_datos ? miniDato("Pagos reales", "Sin registros") : ""}
            ${pdp.disponible && !pdp.tiene_datos ? miniDato("PDP", "Sin registros") : ""}
            ${pagos.disponible && pagos.tiene_datos ? miniDato("Último pago real", fechaDato(pagos.ultimo_pago_real)) : ""}
            ${pagos.disponible && pagos.tiene_datos ? miniDato("Monto último pago", moneyDato(pagos.monto_ultimo_pago)) : ""}
            ${pagos.disponible && pagos.tiene_datos ? miniDato("Pago acumulado mes", moneyDato(pagos.pago_acumulado_mes)) : ""}
            ${pdp.disponible && pdp.tiene_datos ? miniDato("PDP vigente", pdp.pdp_vigente ? "Sí" : "No") : ""}
            ${pdp.disponible && pdp.tiene_datos ? miniDato("Monto PDP", moneyDato(pdp.monto_pdp)) : ""}
            ${pdp.disponible && pdp.tiene_datos ? miniDato("Fecha compromiso", fechaDato(pdp.fecha_compromiso)) : ""}
            ${pdp.disponible && pdp.tiene_datos ? miniDato("Estado PDP", pdp.estado_pdp) : ""}
            ${pdp.disponible && pdp.tiene_datos ? miniDato("Agente PDP", pdp.agente_pdp) : ""}
        </div>
    </section>`;
}

function renderContactoCRM(contacto = {}) {
    const telefonos = [contacto.telefono_principal, ...(contacto.telefonos_adicionales || [])].filter(tieneValor);
    if (!telefonos.length && !tieneValor(contacto.direccion_principal) && !tieneValor(contacto.distrito)) return "";
    return `<section class="crm-operativo-card" aria-labelledby="tituloContactoCRM">
        ${encabezadoBloque("Datos operativos", "Contacto", "tituloContactoCRM")}
        ${telefonos.length ? `<div class="crm-telefonos">${telefonos.map((telefono, index) => `<span><small>${index ? "Adicional" : "Principal"}</small><b>${h(telefono)}</b><a href="tel:${attr(telefono)}">Llamar</a></span>`).join("")}</div>` : ""}
        <div class="crm-mini-grid">
            ${miniDato("Dirección principal", contacto.direccion_principal)}
            ${miniDato("Distrito", contacto.distrito)}
            ${miniDato("Dirección vivienda", contacto.direccion_vivienda)}
            ${miniDato("Dirección negocio", contacto.direccion_negocio)}
        </div>
    </section>`;
}

function renderContencionCRM(contencion = {}) {
    if (!contencion.disponible) return "";
    return `<section class="crm-operativo-card crm-contencion-card" aria-labelledby="tituloContencionCRM">
        ${encabezadoBloque("Impacto operativo", "Contención", "tituloContencionCRM")}
        <div class="crm-mini-grid">
            ${miniDato("Capital evaluado", moneyDato(contencion.capital_evaluado))}
            ${miniDato("Monto requerido", moneyDato(contencion.monto_requerido))}
            ${miniDato("Capital contenido por pago", moneyDato(contencion.capital_contenido_pago))}
            ${miniDato("Capital contenido por PDP", moneyDato(contencion.capital_contenido_pdp))}
            ${miniDato("Cumple pago", booleanoTexto(contencion.cumple_pago))}
            ${miniDato("Cumple PDP", booleanoTexto(contencion.cumple_pdp))}
            ${miniDato("Operación contenedora", contencion.operacion_contenedora)}
            ${miniDato("Cliente contenedor", booleanoTexto(contencion.cliente_contenedor))}
        </div>
    </section>`;
}

function renderContextoGrupoCRM(grupo = {}) {
    if (!grupo.disponible) return "";
    const buscar = grupo.codigo_grupo || grupo.credito_grupal;
    return `<section class="crm-operativo-card crm-grupo-contexto" aria-labelledby="tituloContextoGrupoCRM">
        ${encabezadoBloque("Vínculo contractual", "Contexto grupal", "tituloContextoGrupoCRM")}
        <div class="crm-mini-grid">
            ${miniDato("Nombre grupo", grupo.nombre)}
            ${miniDato("Código grupo", grupo.codigo_grupo)}
            ${miniDato("Crédito grupal", grupo.credito_grupal)}
            ${miniDato("Oficina", grupo.oficina)}
        </div>
        ${buscar ? `<button class="crm-link-button" type="button" data-buscar-entidad="${attr(buscar)}">Ver grupo</button>` : ""}
    </section>`;
}

function renderTablaOperacionesCRM(operaciones) {
    const castigo = operaciones.length > 0 && operaciones.every(item => item.es_castigo);
    return `<section class="cuentas-tabla-panel crm-operaciones-panel" aria-labelledby="tituloTablaOperaciones">
        ${cabeceraTabla("Operaciones del cliente", operaciones.length, "Selecciona una operación para revisar su detalle contractual y alternativas.", "tituloTablaOperaciones")}
        <div class="cuentas-tabla-scroll"><table class="cuentas-tabla cuentas-tabla-individual crm-tabla-operaciones">
            <thead><tr><th>Operación</th><th>Producto</th><th>Estado</th><th>Calificación / cartera</th><th class="numero">Mora</th><th class="numero">${castigo ? "Saldo capital" : "Capital"}</th><th>Qué cobrar</th>${castigo ? "" : "<th>Contención</th>"}<th>Acción</th></tr></thead>
            <tbody>${operaciones.map((item, index) => renderFilaOperacionCRM(item, index, castigo)).join("")}</tbody>
        </table></div>
    </section>`;
}

function renderFilaOperacionCRM(item, index, soloCastigo = false) {
    const seleccionada = index === 0;
    const alternativas = item.alternativas_cobro || [];
    return `<tr class="cuenta-fila${seleccionada ? " is-selected" : ""}" data-cuenta-index="${index}">
        <td data-label="Operación"><button class="cuenta-operacion" type="button" data-seleccionar-operacion="${index}" aria-current="${seleccionada}"><strong>${h(item.operacion)}</strong><span aria-hidden="true">›</span></button></td>
        <td data-label="Producto"><strong>${h(item.producto)}</strong><span class="cuenta-secundario">${h(item.linea_negocio)}</span></td>
        <td data-label="Estado">${h(item.condicion)}</td>
        <td data-label="Calificación / cartera">${celdaCalificacionOperacionCRM(item)}</td>
        <td data-label="Mora" class="numero">${tieneValor(item.dias_atraso) ? `${format(item.dias_atraso)} días` : "—"}</td>
        <td data-label="Capital" class="numero">${money(item.capital)}</td>
        <td data-label="Qué cobrar">${item.contencion?.disponible ? `<span class="crm-count-pill">${h(resumenCobroGrupalCRM(item.contencion))}</span>` : item.campana_castigo ? `<span class="crm-count-pill">Cancelar: ${money(item.campana_castigo.monto)}</span>` : alternativas.length ? `<span class="crm-count-pill">${alternativas.length} alternativa${alternativas.length === 1 ? "" : "s"}</span>` : "—"}</td>
        ${soloCastigo ? "" : `<td data-label="Contención">${montoContenerCRM(item.contencion) !== null ? `<strong>${money(montoContenerCRM(item.contencion))}</strong>` : item.contencion?.estado === "YA_PAGO" ? "Ya pagó cuotas" : "—"}</td>`}
        <td data-label="Acción" class="cuenta-accion-celda"><div class="crm-ec-acciones"><button class="cuenta-ver-detalle" type="button" data-seleccionar-operacion="${index}" aria-current="${seleccionada}">Ver detalle</button>${renderBotonEstadoCuentaCRM(item)}</div></td>
    </tr>`;
}

// Detalle de la operación (Hardy, 09/12/2026): arriba solo lo que se usa en la llamada; el resto en
// "Ficha completa de la operación", plegada y sin repetir lo que ya está en la franja, la cabecera del cliente
// o en las alternativas (las "Cuotas calculadas" eran los mismos montos que las alternativas).
function renderFranjaOperacionCRM(item = {}) {
    const ec = item.estado_cuenta || {};
    const desde = ec.disponible && ec.cuotas?.[0]?.fecha_vencimiento ? `Desde ${formatFecha(ec.cuotas[0].fecha_vencimiento)}` : null;
    const vencidas = tieneValor(item.cuotas_vencidas) ? `${format(item.cuotas_vencidas)}${tieneValor(item.cuotas_aprobadas) ? ` de ${format(item.cuotas_aprobadas)}` : ""}` : "—";
    const alternativas = item.alternativas_cobro || [];
    const cifra = (etiqueta, valor, sub, clase = "") => `<div class="crm-ec-cifra${clase ? ` ${clase}` : ""}"><span>${h(etiqueta)}</span><b>${h(valor)}</b>${tieneValor(sub) ? `<small>${h(sub)}</small>` : ""}</div>`;
    const cobrar = item.contencion?.disponible ? cifraCobroGrupalCRM(item.contencion) : alternativas.length
        ? `<div class="crm-ec-cifra is-cobrar"><span>Qué cobrar</span>${alternativas.map(alt => `<small><b>${h(money(alt.monto))}</b> ${h(alt.nombre)}</small>`).join("")}</div>`
        : cifra("Qué cobrar", "—", "Sin alternativas en la asignación", "is-cobrar");
    if (item.es_castigo) {
        const campana = item.campana_castigo;
        return `<div class="crm-ec-resumen crm-op-franja" aria-label="Lo principal de la operación castigada">
        ${cifra("Saldo capital", tieneValor(item.capital) ? money(item.capital) : "—", "Base de la campaña", "is-minimo")}
        ${cifra("Deuda total", tieneValor(item.deuda_total) ? money(item.deuda_total) : "—", null)}
        ${cifra("Días de atraso", tieneValor(item.dias_atraso) ? `${format(item.dias_atraso)} días` : "—", tieneValor(item.fecha_castigo) ? `Castigado el ${formatFecha(item.fecha_castigo)}` : null, "is-alerta")}
        ${cifra("Último pago", tieneValor(item.fecha_ultimo_pago_asignacion) ? formatFecha(item.fecha_ultimo_pago_asignacion) : "—", "Según la asignación")}
        ${campana ? cifra("Cancela con campaña", money(campana.monto), `Saldo capital ${money(campana.saldo_capital)} − ${format(campana.descuento)}%`, "is-cobrar") : cifra("Cancela con campaña", "—", "Sin campaña en la asignación", "is-cobrar")}
    </div>`;
    }
    return `<div class="crm-ec-resumen crm-op-franja" aria-label="Lo principal de la operación">
        ${cifra("Mora", tieneValor(item.dias_atraso) ? `${format(item.dias_atraso)} días` : "—", desde, "is-alerta")}
        ${cifra("Cuotas vencidas", vencidas, tieneValor(item.ultima_cuota_atrasada) ? `Más antigua: N.° ${format(item.ultima_cuota_atrasada)}` : null)}
        ${cifra("Capital vencido", tieneValor(item.capital_vencido) ? money(item.capital_vencido) : "—", tieneValor(item.capital) ? `Capital total ${money(item.capital)}` : null, "is-minimo")}
        ${cifra("Último pago", tieneValor(item.fecha_ultimo_pago_asignacion) ? formatFecha(item.fecha_ultimo_pago_asignacion) : "—", "Según la asignación")}
        ${cobrar}
    </div>`;
}

// --- Desglose por cuota de una operación grupal vigente (Hardy, 23/12/2026) ---------------------------------
// Cuotas del SAC del día + campaña de la asignación. Todo el cálculo viene del servidor
// (app/services/contencion_grupal.py), el mismo que usan los documentos.
function montoContenerCRM(c) {
    return c?.disponible && ["CAMPANA", "CANCELACION"].includes(c.estado) ? numeroValido(c.monto) : null;
}

function resumenCobroGrupalCRM(c) {
    const monto = montoContenerCRM(c);
    const primera = c.desglose?.[0];
    if (monto !== null) return `${c.estado === "CANCELACION" ? "Cancelar" : c.cuotas > 1 ? `${c.cuotas} cuotas` : "1 cuota"}: ${money(monto)}`;
    return primera && numeroValido(primera.cobrar_sola) !== null ? `Cuota ${primera.numero}: ${money(primera.cobrar_sola)}` : "Ver desglose";
}

// La cancelación se ofrece cuando el SAC detalla todas las cuotas que faltan, o cuando es el monto del banco.
function cancelacionGrupalCRM(c) {
    const cancela = c?.cancelacion;
    return cancela && (cancela.numeros?.length || c.estado === "CANCELACION") ? cancela : null;
}

function cifraCobroGrupalCRM(c) {
    const cancela = cancelacionGrupalCRM(c);
    const monto = c.estado === "CAMPANA" ? montoContenerCRM(c) : null;
    const primera = c.desglose?.[0] || {};
    const lineas = [];
    if (monto !== null) lineas.push([monto, c.cuotas > 1 ? `Contener: cuotas ${c.numeros.join(" y ")}` : `Contener: cuota ${c.numeros[0]}`]);
    if (numeroValido(primera.cobrar_sola) !== null && !(monto !== null && c.cuotas === 1)) lineas.push([primera.cobrar_sola, primera.regla === "CANCELACION" ? `Cancela: última cuota, ${primera.numero}` : `Si paga solo la ${primera.numero}`]);
    if (cancela && primera.regla !== "CANCELACION") lineas.push([cancela.monto, cancela.numeros?.length > 1 ? `Cancela: cuotas ${cancela.numeros.join(" y ")}` : "Cancela el crédito"]);
    return `<div class="crm-ec-cifra is-cobrar"><span>Qué cobrar</span>${lineas.map(([valor, nombre]) => `<small><b>${h(money(valor))}</b> ${h(nombre)}</small>`).join("") || "<small>Ver desglose</small>"}</div>`;
}

function renderDesgloseCuotasCRM(item = {}) {
    const c = item.contencion;
    if (!c) return "";
    if (!c.disponible) return c.motivo ? `<p class="crm-pagar-nota">${h(c.motivo)}</p>` : "";
    const cuotas = c.desglose || [];
    const contener = c.estado === "CAMPANA" ? montoContenerCRM(c) : null;
    const cancela = cancelacionGrupalCRM(c);
    const listaCancela = cancela?.numeros?.length > 1 ? `las cuotas <b>${h(cancela.numeros.join(" y "))}</b>` : cancela?.numeros?.length === 1 ? `la cuota <b>${h(cancela.numeros[0])}</b>` : "todo lo pendiente";
    const pct = valor => `${format(valor)}%`;
    const mensajes = {
        CAMPANA: c.cuotas > 1
            ? `La contención del banco es <b>${money(c.monto)}</b> por las cuotas <b>${h(c.numeros.join(" y "))} juntas</b>. No es por una sola cuota.`
            : `La contención del banco es <b>${money(c.monto)}</b> y cubre solo la cuota <b>${h(c.numeros[0])}</b>.`,
        CANCELACION: {
            ULTIMAS_CUOTAS: `Son las últimas: si paga ${listaCancela}, <b>cancela el crédito</b> y se cobra <b>${money(c.monto)}</b>, no la campaña de cuota (${money(c.monto_banco)}).`,
            RECALCULADA: `Si paga ${listaCancela}, <b>cancela el crédito</b> con <b>${money(c.monto)}</b>. El monto del banco (${money(c.monto_banco)}) cambió porque hubo pagos después de la asignación.`,
        }[c.motivo_cancelacion] || `El monto del banco, <b>${money(c.monto)}</b>, <b>cancela el crédito completo</b> (${listaCancela}). No es la campaña de una cuota.`,
        YA_PAGO: `El cliente pagó cuotas después de la asignación: pasó de la cuota ${h(c.cuotas_pagadas_asignacion + 1)} a la ${h(cuotas[0].numero)}. El monto del banco (${money(c.monto)}) <b>ya no aplica</b>.`,
        NO_CUADRA: `El monto del banco (${money(c.monto)}) no cuadra con las cuotas de hoy; pudo haber un pago parcial. <b>Valídalo antes de cobrarlo.</b>`,
        SIN_DATO: "La asignación no trae monto para contener en esta operación.",
    };
    const regla = q => ({
        COMPLETA: "Completa: debe menos de S/ 100",
        CANCELACION: "Es la última: cancelación",
        DESCUENTO: `Capital − ${pct(q.descuento)}`,
        SIN_CAMPANA: "Capital completo, sin campaña",
        SIN_REGLA: "Sin campaña legible",
    }[q.regla] || "—");
    const suma = campo => cuotas.reduce((acc, q) => acc + (numeroValido(q[campo]) || 0), 0);
    const filas = cuotas.map(q => `<tr>
        <th scope="row">N.° ${h(q.numero)}<small>${tieneValor(q.fecha_vencimiento) ? `Vence ${h(formatFecha(q.fecha_vencimiento))}${q.fecha_calculada ? " (calc.)" : ""}` : "Sin fecha"}</small></th>
        <td>${money(q.capital)}</td>
        <td>${money(q.seguro)}</td>
        <td>${money(q.otros_cargos)}</td>
        <td><b>${money(q.total)}</b></td>
        <td class="crm-desglose-sola"><b>${numeroValido(q.cobrar_sola) !== null ? money(q.cobrar_sola) : "—"}</b><small>${h(regla(q))}</small></td>
        ${contener !== null ? `<td class="crm-desglose-contener">${numeroValido(q.contener) !== null ? `<b>${money(q.contener)}</b>` : "—"}</td>` : ""}
        ${cancela ? `<td class="crm-desglose-cancelar">${numeroValido(q.cancelar) !== null ? money(q.cancelar) : "—"}</td>` : ""}
    </tr>`).join("");
    const faltan = (numeroValido(c.cuotas_vencidas) || 0) - cuotas.length;
    const notas = [
        faltan > 0 ? `Debe ${format(c.cuotas_vencidas)} cuotas; el SAC solo detalla las ${cuotas.length} más atrasadas.` : "",
        cuotas.some(q => q.fecha_calculada) ? "(calc.): fecha calculada según los días del producto." : "",
    ].filter(Boolean).join(" ");
    return `<section class="crm-desglose" aria-label="Cuánto cobrar por cuota">
        <h4>Cuánto cobrar por cuota</h4>
        <p class="crm-desglose-mensaje is-${attr(String(c.estado).toLowerCase())}">${mensajes[c.estado] || ""}</p>
        <div class="crm-desglose-scroll"><table class="crm-ec-tabla crm-desglose-tabla">
            <thead><tr><th scope="col">Cuota</th><th scope="col">Capital</th><th scope="col">Seguro</th><th scope="col">Intereses y otros</th><th scope="col">Total que debe</th><th scope="col">Si paga solo esa cuota</th>${contener !== null ? `<th scope="col">Para contener</th>` : ""}${cancela ? `<th scope="col">Si cancela todo${tieneValor(cancela.descuento) ? `<small>Capital − ${pct(cancela.descuento)}</small>` : ""}</th>` : ""}</tr></thead>
            <tbody>${filas}</tbody>
            <tfoot><tr><th scope="row">Total</th><td>${money(suma("capital"))}</td><td>${money(suma("seguro"))}</td><td>${money(suma("otros_cargos"))}</td><td><b>${money(suma("total"))}</b></td><td></td>${contener !== null ? `<td class="crm-desglose-contener"><b>${money(contener)}</b></td>` : ""}${cancela ? `<td class="crm-desglose-cancelar"><b>${money(cancela.monto)}</b></td>` : ""}</tr></tfoot>
        </table></div>
        ${notas ? `<p class="crm-desglose-nota">${h(notas)}</p>` : ""}
    </section>`;
}

function renderDetalleOperacionCRM(item = {}, cliente = window._consultaCompartamosCRM?.cliente || {}) {
    const distinto = (valor, delCliente) => (tieneValor(valor) && String(valor) !== String(delCliente ?? "") ? valor : null);
    const contrato = itemsDisponibles([
        ["Producto", item.producto], ["Línea", item.linea_negocio], ["Oficina", distinto(item.oficina, cliente.oficina)],
        ["Territorio", distinto(item.territorio, cliente.territorio)], ["Segmento", distinto(item.segmento, cliente.segmento)], ["Condición", item.condicion],
        [item.tipo_calificacion || "Calificación", item.calificacion], ["Cartera de la calificación", item.cartera_calificacion], ["Score", item.score], ["Tramo", item.tramo]
    ]);
    const credito = itemsDisponibles([
        ["Desembolso", moneyDato(item.monto_desembolso)], ["Fecha desembolso", fechaDato(item.fecha_desembolso)],
        ...(item.es_castigo ? [] : [["Cuotas atrasadas", item.cuotas_atrasadas], ["Monto cuota", moneyDato(item.monto_cuota)]])
    ]);
    const saldos = itemsDisponibles([
        ["Deuda", moneyDato(item.deuda_total)], ["Último vencimiento", fechaDato(item.ultimo_vencimiento)],
        ["Fecha castigo", fechaDato(item.fecha_castigo)]
    ]);
    const ficha = [renderGrupoDetalle("Situación contractual", contrato), renderGrupoDetalle("Crédito", credito), renderGrupoDetalle("Saldos y fechas", saldos)].join("");
    return `<section class="detalle-operacion-panel crm-detalle-operacion" aria-labelledby="tituloDetalleOperacion">
        <header class="detalle-operacion-header"><div><span class="section-kicker">Operación seleccionada</span><h3 id="tituloDetalleOperacion">Detalle de operación seleccionada</h3><p>${h(item.operacion)}</p></div><div class="crm-ec-acciones">${renderBotonEstadoCuentaCRM(item, true)}<span class="detalle-operacion-indicador">Activa</span></div></header>
        ${renderFranjaOperacionCRM(item)}
        ${item.es_castigo ? "" : renderDesgloseCuotasCRM(item)}
        ${ficha ? `<details class="crm-mas-informacion crm-op-ficha"><summary>Ficha completa de la operación</summary>${ficha}</details>` : ""}
    </section>`;
}

function renderMasInformacionCRM(informacion = {}) {
    const items = Object.entries(informacion).filter(([, value]) => tieneValor(value));
    if (!items.length) return "";
    const labels = { fecha_nacimiento: "Fecha nacimiento", edad: "Edad", sexo: "Sexo", actividad_economica: "Actividad económica", rubro: "Rubro", vivienda: "Vivienda", direccion_negocio: "Dirección negocio", conyuge: "Cónyuge", avales: "Avales", rcc: "RCC", score: "Score", fecha_carga: "Fecha carga", mes_asignacion: "Mes asignación" };
    return `<details class="crm-mas-informacion"><summary>Más información</summary><div class="detalle-operacion-grid">${items.map(([key, value]) => detalleDato(labels[key] || key, key.includes("fecha") ? formatFecha(value) : value)).join("")}</div></details>`;
}

function renderCRMGrupo(data) {
    const grupo = data.grupo || {};
    const situacion = data.situacion || {};
    const integrantes = data.integrantes || [];
    const castigo = situacion.es_castigo === true;
    const campanas = integrantes.map(item => numeroValido(item.campana_castigo)).filter(value => value !== null);
    const gestionDisponible = data.gestion?.disponible === true;
    const gestionados = gestionDisponible ? integrantes.filter(item => item.gestion?.gestionado_mes).length : null;
    const sinGestion = gestionDisponible ? integrantes.length - gestionados : null;
    const cuotasVencidas = integrantes.map(item => numeroValido(item.cuotas_vencidas)).filter(value => value !== null);
    const maxCuotasVencidas = cuotasVencidas.length ? Math.max(...cuotasVencidas) : null;
    return `
        <section class="crm-entidad-header crm-grupo-header" aria-labelledby="tituloGrupoCRM">
            <div class="crm-entidad-principal"><div class="avatar avatar-entidad" aria-hidden="true">${initials(grupo.nombre || grupo.codigo_grupo)}</div><div><div class="crm-titulo-linea"><h2 id="tituloGrupoCRM">${h(grupo.nombre || "Grupo Compartamos")}</h2><span class="crm-tipo">Grupo</span></div><div class="crm-identidad-linea">${datoLinea("Código grupo", grupo.codigo_grupo)}${datoLinea("Crédito grupal", grupo.credito_grupal)}${datoLinea("Oficina", grupo.oficina)}${datoLinea("Territorio", grupo.territorio)}${datoLinea("Producto", grupo.producto)}</div></div></div>
        </section>
        <section class="cliente-kpis-consolidados grupo-kpis-consolidados" aria-label="Situacion grupal">
            ${kpi("Integrantes", integrantes.length)}${kpi("Deuda total", money(situacion.deuda_actual))}${castigo ? kpi("Saldo capital", money(situacion.capital), "alerta") + (campanas.length ? kpi(campanas.length === integrantes.length ? "Cancela con campaña" : `Cancela con campaña (${campanas.length} de ${integrantes.length})`, money(campanas.reduce((a, b) => a + b, 0))) : "") : kpi("Capital", money(situacion.capital)) + kpi("Capital vencido", money(situacion.capital_vencido), "alerta")}${kpi("Mora máxima", tieneValor(situacion.mora_maxima) ? `${format(situacion.mora_maxima)} días` : null, "alerta")}${castigo ? "" : kpi("Cuotas vencidas máx.", format(maxCuotasVencidas))}${gestionDisponible ? kpi("Gestionados", gestionados) + kpi("Sin gestión", sinGestion, sinGestion > 0 ? "alerta" : "") : ""}
        </section>
        <section class="crm-insight-grupo"><p>${integrantes.length} integrante${integrantes.length === 1 ? "" : "s"} y ${data.operaciones.length} ${data.operaciones.length === 1 ? "operación" : "operaciones"} identificadas. ${!gestionDisponible ? "La gestión por integrante no está conectada." : gestionados ? `${gestionados} con gestión registrada en el mes.` : "No se registran gestiones en el mes."}</p></section>
        ${castigo ? "" : renderCronogramaCuotasCRM(data.cronograma_cuotas)}
        ${renderTablaIntegrantesCRM(integrantes, gestionDisponible, castigo)}
        ${castigo ? "" : renderContencionCRM(data.contencion)}
        <div class="crm-operativo-grid">${renderGestionCRM(data)}${renderPagosPdpCRM(data)}${castigo ? "" : renderCampanasGrupoCRM(data.campanas)}</div>
    `;
}

function renderTablaIntegrantesCRM(integrantes, gestionDisponible, castigo = false) {
    // La mora más alta del grupo se resalta; el resto queda neutro (sin umbrales inventados).
    const moras = integrantes.map(item => numeroValido(item.mora)).filter(value => value !== null);
    const moraMax = moras.length ? Math.max(...moras) : null;
    const pillMora = value => tieneValor(value) ? `<span class="crm-pill ${moraMax !== null && numeroValido(value) === moraMax ? "crm-pill-alerta" : "crm-pill-neutra"}">${format(value)} días</span>` : "—";
    const pillGestion = item => !gestionDisponible ? `<span class="crm-pill crm-pill-neutra">No conectado</span>` : item.gestion?.gestionado_mes ? `<span class="crm-pill crm-pill-ok">Gestionado</span>` : `<span class="crm-pill crm-pill-alerta">Sin gestión</span>`;
    return `<section class="cuentas-tabla-panel crm-integrantes-panel" aria-labelledby="tituloIntegrantesCRM">${cabeceraTabla("Integrantes", integrantes.length, "Abre el CRM del cliente sin perder el contexto del grupo.", "tituloIntegrantesCRM")}
        <div class="cuentas-tabla-scroll"><table class="cuentas-tabla crm-tabla-integrantes"><thead><tr><th>Integrante</th><th>DNI</th><th>Rol</th><th>Operación</th><th class="numero">Deuda</th><th class="numero">${castigo ? "Saldo capital" : "Capital"}</th><th class="numero">Mora</th><th class="numero">${castigo ? "Cancela con campaña" : "Cuotas vencidas"}</th><th>Último pago</th><th>Gestión</th><th>Calificación / segmentación</th>${castigo ? "" : "<th>Contención</th>"}<th>Acción</th></tr></thead><tbody>
            ${integrantes.map(item => `<tr class="cuenta-fila"><td data-label="Integrante"><strong>${h(item.nombre)}</strong></td><td data-label="DNI">${h(item.dni)}</td><td data-label="Rol"${tieneValor(item.rol) ? "" : ' class="sin-dato"'}>${h(item.rol)}</td><td data-label="Operación" class="crm-operacion-larga">${h(item.operaciones?.[0]?.operacion)}</td><td data-label="Deuda" class="numero">${money(item.deuda)}</td><td data-label="Capital" class="numero">${money(item.capital)}</td><td data-label="Mora" class="numero">${pillMora(item.mora)}</td>${castigo ? `<td data-label="Cancela con campaña" class="numero">${tieneValor(item.campana_castigo) ? money(item.campana_castigo) : "—"}</td>` : `<td data-label="Cuotas vencidas" class="numero">${h(item.cuotas_vencidas)}</td>`}<td data-label="Último pago"${tieneValor(item.ultimo_pago_asignacion) ? "" : ' class="sin-dato"'}>${formatFecha(item.ultimo_pago_asignacion)}</td><td data-label="Gestión">${pillGestion(item)}</td><td data-label="Calificación / segmentación">${pildoraCalificacionCRM(item)}</td>${castigo ? "" : `<td data-label="Contención"${item.contencion?.disponible ? "" : ' class="sin-dato"'}>${item.contencion?.disponible ? "Disponible" : "—"}</td>`}<td data-label="Acción"><button class="cuenta-ver-detalle" type="button" data-buscar-entidad="${attr(item.dni || item.codigo_cliente)}">Ver cliente</button></td></tr>`).join("")}
        </tbody></table></div></section>`;
}

function renderCronogramaCuotasCRM(cronograma = {}) {
    if (!cronograma.disponible) return "";
    return `<div class="crm-cronograma-accion">
            <button class="crm-cronograma-toggle" type="button" data-abrir-cronograma aria-haspopup="dialog" aria-controls="cronogramaModalCRM"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M2.5 3.5h11v9h-11zM2.5 6.5h11M6.2 6.5v6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg><span class="crm-cronograma-toggle-texto">Cronograma de cuotas atrasadas</span></button>
        </div>
        <dialog id="cronogramaModalCRM" class="crm-modal" aria-labelledby="tituloCronogramaCRM">
            <div class="crm-modal-caja">
                <header class="crm-modal-cabecera">
                    <div><h3 id="tituloCronogramaCRM">Cronograma de cuotas atrasadas</h3><p id="subtituloCronogramaCRM"></p></div>
                    <button class="crm-modal-cerrar" type="button" data-cerrar-cronograma aria-label="Cerrar cronograma"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></button>
                </header>
                <nav class="crm-modal-tabs" role="tablist" aria-label="Secciones del cronograma">
                    <button type="button" role="tab" data-crono-tab="cronograma">Cronograma</button>
                    <button type="button" role="tab" data-crono-tab="pagar">Cuotas a pagar</button>
                    <button type="button" role="tab" data-crono-tab="cuadros">Cuadros</button>
                </nav>
                <div class="crm-modal-barra" id="cronogramaBarraCRM"></div>
                <div class="crm-modal-cuerpo" id="cronogramaCuerpoCRM" role="tabpanel"></div>
            </div>
            ${ayudaCalificacionesCRM()}
        </dialog>`;
}

function abrirCronogramaCRM(boton) {
    const dialogo = document.getElementById("cronogramaModalCRM");
    if (!dialogo || typeof dialogo.showModal !== "function") return;
    window._cronogramaEstado = { tab: "cronograma", modo: "capital", animar: true, propuestas: {} };
    window._cronogramaOrigen = boton;
    pintarCronogramaCRM();
    dialogo.showModal();
    dialogo.querySelector(".crm-modal-cuerpo")?.scrollTo?.(0, 0);
}

function cerrarCronogramaCRM() {
    const dialogo = document.getElementById("cronogramaModalCRM");
    if (dialogo?.open) dialogo.close();
}

function cambiarCronogramaCRM(cambio) {
    window._cronogramaEstado = { ...(window._cronogramaEstado || { tab: "cronograma", modo: "capital" }), ...cambio, animar: !!cambio.tab };
    pintarCronogramaCRM();
}

function pintarCronogramaCRM() {
    const data = window._consultaCompartamosCRM;
    const cronograma = data?.cronograma_cuotas;
    const dialogo = document.getElementById("cronogramaModalCRM");
    if (!cronograma || !dialogo) return;
    const estado = window._cronogramaEstado || { tab: "cronograma", modo: "capital" };
    const plan = cronograma.plan || {};
    const hayTotal = (cronograma.integrantes || []).some(item => item.cuotas_total && Object.keys(item.cuotas_total).length);
    const modo = estado.modo === "total" && hayTotal ? "total" : "capital";
    dialogo.querySelectorAll("[data-crono-tab]").forEach(boton => {
        const activo = boton.dataset.cronoTab === estado.tab;
        boton.setAttribute("aria-selected", String(activo));
        boton.tabIndex = activo ? 0 : -1;
    });
    const sub = document.getElementById("subtituloCronogramaCRM");
    if (sub) sub.textContent = `${data.grupo?.nombre || "Grupo"} · ${data.grupo?.codigo_grupo || ""}`.replace(/ · $/, "");

    const parametros = cronograma.parametros || {};
    const chip = (etiqueta, valor, resaltar = false) => `<span class="crm-chip${resaltar ? " crm-chip-resalta" : ""}"><i>${h(etiqueta)}</i><b>${h(valor)}</b></span>`;
    const pct = value => tieneValor(value) ? (String(value).includes("%") ? value : `${value}%`) : null;
    const textoPlan = plan.disponible ? textoCuotasPlanCRM(plan) : null;
    const chips = [
        chip("Producto", parametros.producto_camp),
        chip("Cuotas a pagar", textoPlan ? `${plan.cuotas_por_pagar} (${textoPlan})` : null, !!textoPlan),
        chip("Campaña cliente", pct(parametros.pct_campana)),
        chip("Cuota grupo", pct(parametros.pct_campana_100)),
        chip("Cancelación grupo", pct(parametros.pct_cancelacion))
    ].join("");
    const segmento = estado.tab === "cuadros" ? "" : `<div class="crm-segmento" role="group" aria-label="Qué monto mostrar">
            <button type="button" data-crono-modo="capital" aria-pressed="${modo === "capital"}">Solo capital <small>CT 1, 2, 3</small></button>
            <button type="button" data-crono-modo="total" aria-pressed="${modo === "total"}"${hayTotal ? "" : " disabled"}>Total de la cuota <small>con cargos</small></button>
        </div>`;
    document.getElementById("cronogramaBarraCRM").innerHTML = `<div class="crm-chips">${chips}</div>${segmento}`;

    let cuerpo;
    if (estado.tab === "pagar") cuerpo = renderCronogramaPagarCRM(cronograma, modo);
    else if (estado.tab === "cuadros") cuerpo = renderCronogramaCuadrosCRM(data, cronograma);
    else cuerpo = renderEscenariosPagoCRM(cronograma, modo) + renderMatrizCronogramaCRM(cronograma, modo, null) + renderLeyendaCronogramaCRM(cronograma, modo);
    const host = document.getElementById("cronogramaCuerpoCRM");
    host.classList.toggle("sin-animacion", estado.animar === false);
    host.innerHTML = cuerpo;
}

function renderLeyendaCronogramaCRM(cronograma, modo) {
    return `<footer class="crm-cronograma-leyenda">
        <span class="crm-leyenda-item"><i class="rango-0"></i>Cuota más antigua</span>
        <span class="crm-leyenda-item"><i class="rango-1"></i>Siguiente</span>
        <span class="crm-leyenda-item"><i class="rango-2"></i>Subsiguiente</span>
        <span class="crm-leyenda-item"><i class="marca-pagar"></i>Cuota a pagar</span>
        <span class="crm-leyenda-nota">${modo === "total" ? "Total de la cuota = capital + otros cargos por atraso (CT k, k1…k5)." : "Solo cuota capital (CT 1, CT 2, CT 3); no incluye otros cargos."} Montos redondeados hacia arriba al sol; el exacto aparece al pasar el cursor. Inicio: compartamos_grupal · Hoy: carga SAC${tieneValor(cronograma.fecha_corte) ? ` (situación al ${h(formatFecha(cronograma.fecha_corte))})` : ""} · Proyectado = días de la cuota más antigua al ${tieneValor(cronograma.fecha_cierre) ? h(formatFecha(cronograma.fecha_cierre)) : "cierre del mes"} si no paga (≈ inicio + ${h(cronograma.dias_proyeccion)} días cuando SAC no trae la fecha de vencimiento).</span>
    </footer>`;
}

// Matriz integrantes x cuota. `soloCuotas` limita las columnas (pestaña "Cuotas a pagar").
function renderMatrizCronogramaCRM(cronograma, modo, soloCuotas) {
    const plan = cronograma.plan || {};
    const cuotas = (soloCuotas || cronograma.cuotas || []).map(String);
    const integrantes = cronograma.integrantes || [];
    const montos = item => (modo === "total" ? item.cuotas_total : item.cuotas) || {};
    // La matriz sigue por número de cuota; lo que se paga se marca celda por celda (por fecha de
    // vencimiento: un integrante puede pagar su N.° 2 y otro su N.° 3 si vencen el mismo día).
    const aPagar = (item, numero) => plan.disponible && Object.prototype.hasOwnProperty.call(item.a_pagar || {}, numero);
    const marcadas = new Set(cuotas.filter(numero => integrantes.some(item => aPagar(item, numero))));
    const diasTexto = value => tieneValor(value) ? `${format(value)} d` : "—";
    // Redondeo siempre hacia arriba; los totales suman lo que se ve en pantalla para que la tabla cuadre.
    const celda = (item, numero) => numeroValido(montos(item)[numero]) === null ? 0 : montoArriba(montos(item)[numero]);
    const totalesPorFila = integrantes.map(item => cuotas.reduce((acc, numero) => acc + celda(item, numero), 0));
    const totalColumna = numero => integrantes.reduce((acc, item) => acc + celda(item, numero), 0);
    const maximoFila = Math.max(0, ...totalesPorFila);
    const totalGrupo = totalesPorFila.reduce((acc, value) => acc + value, 0);
    const clasePagar = numero => marcadas.has(numero) && !soloCuotas ? " col-pagar" : "";
    const clasePagarCelda = (item, numero) => aPagar(item, numero) && !soloCuotas ? " col-pagar" : "";
    // Vencimiento por cuota (11/12): solo en el title y la etiqueta móvil; la vista de fechas es el calendario.
    const vence = (item, numero) => (item.vencimientos || {})[numero] || null;
    // Fecha bajo el número de cuota: la de la columna si todos la comparten; si no, "varias fechas".
    const fechaEncabezado = numero => {
        const fechas = [...new Set(integrantes.map(item => vence(item, numero)?.fecha).filter(Boolean))];
        if (!fechas.length) return "";
        if (fechas.length > 1) return `<span class="crm-crono-vence" title="${attr(fechas.sort().map(formatFecha).join(", "))}">varias fechas</span>`;
        const calculada = integrantes.every(item => !vence(item, numero) || vence(item, numero).calculada);
        return `<span class="crm-crono-vence">${h(fechaCortaCRM(fechas[0]))}${calculada ? "≈" : ""}</span>`;
    };
    const filas = integrantes.map((item, index) => {
        const total = totalesPorFila[index];
        const ancho = maximoFila > 0 && total > 0 ? Math.max(6, Math.round(total / maximoFila * 100)) : 0;
        const rol = tieneValor(item.rol) && String(item.rol).toLowerCase() !== "integrante" ? `<em class="crm-rol">${h(item.rol)}</em>` : "";
        return `<tr style="--i:${index}">
        <th scope="row" data-label="Integrante"><strong>${h(item.nombre)}</strong><span>${h(item.dni)}${rol}</span></th>
        ${cuotas.map(numero => {
            const monto = montos(item)[numero];
            const rango = tieneValor(monto) && tieneValor(item.cuota_mas_atrasada) ? Math.min(Math.max(Number(numero) - Number(item.cuota_mas_atrasada), 0), 2) : null;
            const v = vence(item, numero);
            const etiqueta = `Cuota ${numero}${v ? ` · vence ${formatFecha(v.fecha)}${v.calculada ? " ≈" : ""}` : ""}`;
            const titulo = [money(monto), aPagar(item, numero) ? "a pagar" : null, textoVenceCRM(v)].filter(Boolean).join(" · ");
            return `<td data-label="${attr(etiqueta)}" class="numero ${rango === null ? "sin-monto" : `rango-${rango}`}${clasePagarCelda(item, numero)}${v?.por_vencer ? " por-vencer" : ""}"${rango === null ? "" : ` title="${attr(titulo)}"`}>${rango === null ? "—" : montoEntero(monto)}</td>`;
        }).join("")}
        <td data-label="Total" class="numero crm-cronograma-total"><b>${total > 0 ? montoEntero(total) : "—"}</b><i style="--w:${ancho}%"></i></td>
        ${soloCuotas ? "" : `<td data-label="Atraso inicio" class="numero crm-cronograma-corte">${diasTexto(item.dias_atraso_inicio)}</td>
        <td data-label="Atraso hoy" class="numero">${diasTexto(item.dias_atraso_hoy)}</td>
        <td data-label="Proyectado" class="numero crm-cronograma-proyectado"${item.proyeccion_fuente === "INICIO_MAS_31" ? ` title="Estimado: atraso al inicio + ${attr(cronograma.dias_proyeccion)} días (SAC no trae la fecha de vencimiento)"` : ""}>${diasTexto(item.dias_atraso_proyectado)}${item.proyeccion_fuente === "INICIO_MAS_31" ? '<span class="crm-ec-estimada">≈</span>' : ""}</td>
        <td data-label="Pagadas" class="numero">${tieneValor(item.cuotas_pagadas) && tieneValor(item.cuotas_aprobadas) ? `${format(item.cuotas_pagadas)}/${format(item.cuotas_aprobadas)}` : "—"}</td>`}
    </tr>`;
    }).join("");
    const colsDatos = cuotas.length + 1;
    const titulo = modo === "total" ? "Total de la cuota (S/)" : "Cuota capital (S/)";
    return `<section class="crm-cronograma-panel" aria-label="${attr(titulo)}">
        <table class="crm-cronograma-tabla">
            <thead>
                <tr><th scope="col" rowspan="2" class="crm-col-nombre">Integrante</th><th scope="colgroup" colspan="${colsDatos}" class="numero">${h(titulo)}</th>${soloCuotas ? "" : `<th scope="colgroup" colspan="3" class="numero crm-cronograma-corte">Días de atraso</th><th scope="col" rowspan="2" class="numero">Pagadas</th>`}</tr>
                <tr>${cuotas.map(numero => `<th scope="col" class="numero${clasePagar(numero)}">N.° ${h(numero)}${fechaEncabezado(numero)}${marcadas.has(numero) && !soloCuotas ? "<small>a pagar</small>" : ""}</th>`).join("")}<th scope="col" class="numero">Total</th>${soloCuotas ? "" : `<th scope="col" class="numero crm-cronograma-corte">Inicio</th><th scope="col" class="numero">Hoy</th><th scope="col" class="numero" title="Días de atraso de la cuota más antigua al cierre del mes si no paga">${tieneValor(cronograma.fecha_cierre) ? `Al ${h(fechaCortaCRM(cronograma.fecha_cierre))}` : "Proyect."}<small>si no paga</small></th>`}</tr>
            </thead>
            <tbody>${filas}</tbody>
            <tfoot><tr><th scope="row" data-label="Total">Total</th>${cuotas.map(numero => `<td data-label="Cuota ${h(numero)}" class="numero${clasePagar(numero)}">${montoEntero(totalColumna(numero))}</td>`).join("")}<td data-label="Total" class="numero">${montoEntero(totalGrupo)}</td>${soloCuotas ? "" : `<td class="crm-cronograma-corte crm-cronograma-vacio" colspan="4"></td>`}</tr></tfoot>
        </table>
    </section>`;
}

// Escenarios de pago del grupo (11/12). Pregunta del supervisor: "si el grupo paga hasta tal cuota,
// ¿con cuántos días de atraso cierra el mes?". Pagar hasta una fecha = todas las cuotas de todos los
// integrantes que vencen hasta esa fecha. El atraso que queda lo define la cuota pendiente más antigua.
// El CRM no recomienda ni decide el tramo: muestra monto y días de cada opción.
function escenariosPagoCRM(cronograma, modo) {
    const cal = cronograma.calendario || {};
    if (!cal.disponible) return null;
    const integrantes = cronograma.integrantes || [];
    const montos = item => (modo === "total" ? item.cuotas_total : item.cuotas) || {};
    // Solo cuotas vencidas al cierre: pagar una que vence después no cambia el atraso del mes.
    const filas = (cal.cuotas || []).filter(c => Number(c.dias_cierre) > 0);
    const siguiente = k => filas[k + 1] || null;
    const escenario = (hasta, k) => {
        let monto = 0;
        let incompleto = false;
        if (hasta) {
            integrantes.forEach(item => Object.entries(item.vencimientos || {}).forEach(([numero, v]) => {
                if (v.fecha <= hasta.fecha_vencimiento && numeroValido(montos(item)[numero]) !== null) monto += montoArriba(montos(item)[numero]);
            }));
            incompleto = filas.slice(0, k + 1).some(c => Number(c.integrantes_sin_monto) > 0);
        }
        const queda = hasta ? siguiente(k) : filas[0];
        return { hasta, monto: hasta ? monto : null, incompleto, queda, dias: queda ? Number(queda.dias_cierre) : 0 };
    };
    // Solo escenarios con monto completo: si SAC no trae el monto de alguna cuota, la columna no se muestra.
    return { cal, lista: [escenario(null, -1), ...filas.map((c, k) => escenario(c, k)).filter(e => !e.incompleto)] };
}

function renderEscenariosPagoCRM(cronograma, modo) {
    const datos = escenariosPagoCRM(cronograma, modo);
    const cal = cronograma.calendario || {};
    if (!datos) return cal.motivo ? `<p class="crm-pagar-nota">Escenarios de pago: ${h(cal.motivo)}</p>` : "";
    const { lista } = datos;
    const plan = cronograma.plan || {};
    // Hasta dónde llega la regla actual (14 días → 2 cuotas, 28 → 1): solo como referencia visual.
    const fechasRegla = plan.disponible ? (plan.vencimientos || []).map(v => v.fecha_vencimiento).sort() : [];
    const finRegla = fechasRegla.length ? fechasRegla[fechasRegla.length - 1] : null;
    const esRegla = e => e.hasta && e.hasta.fecha_vencimiento === finRegla;
    const col = e => esRegla(e) ? " crm-esc-regla" : "";
    const primera = lista[1]?.hasta?.cuota;
    // Encabezado acumulado: "Solo la N.° 3", "N.° 3 y 4", "N.° 3 a 5".
    const titulo = (e, k) => {
        if (!e.hasta) return "No paga";
        if (k === 1) return `Paga la N.° ${h(format(e.hasta.cuota))}`;
        return `Paga N.° ${h(format(primera))} ${k === 2 ? "y" : "a"} ${h(format(e.hasta.cuota))}`;
    };
    const fecha = c => `${h(fechaCortaCRM(c.fecha_vencimiento))}${c.calculada ? "≈" : ""}`;
    const encabezado = (e, k) => `<th scope="col" class="numero${e.hasta ? "" : " crm-esc-nopaga"}${col(e)}"${e.hasta ? ` title="${attr(`Paga todas las cuotas que vencen hasta el ${formatFecha(e.hasta.fecha_vencimiento)}`)}"` : ""}>${titulo(e, k)}${e.hasta ? `<small>vencen hasta ${fecha(e.hasta)}</small>` : "<small>&nbsp;</small>"}${esRegla(e) ? `<em>regla: ${h(fechasRegla.length)} cuota${fechasRegla.length === 1 ? "" : "s"}</em>` : ""}</th>`;
    // Cada columna se lee de arriba abajo: lo que paga → la cuota que queda pendiente → días y
    // calificación AL CIERRE de esa cuota pendiente (no de la que se pagó).
    const monto = e => !e.hasta ? "S/ 0"
        : `S/ ${montoEntero(e.monto)}${e.incompleto ? '<span class="crm-esc-inc" title="SAC solo trae el monto de las 3 cuotas más antiguas de cada integrante: falta el monto de alguna cuota">incompleto</span>' : ""}`;
    const queda = e => e.queda
        ? `<b>N.° ${h(format(e.queda.cuota))}</b><small>vence ${fecha(e.queda)}</small>`
        : `<b>Ninguna</b><small>queda al día</small>`;
    const dias = e => `<b>${h(format(e.dias))} d</b>`;
    const etiquetaModo = modo === "total" ? "Paga (total de cuotas)" : "Paga (capital)";
    const cierre = h(fechaCortaCRM(cal.fecha_cierre));
    return `<section class="crm-cronograma-panel crm-esc" aria-label="Escenarios de pago del grupo">
        <header class="crm-esc-cabecera"><b>¿Qué pasa si el grupo paga…?</b><span>Lo que paga, la cuota que queda pendiente y con cuántos días llega esa cuota al ${h(formatFecha(cal.fecha_cierre))}.</span></header>
        <div class="crm-esc-scroll"><table class="crm-cronograma-tabla crm-esc-tabla">
            <thead><tr><th scope="col"></th>${lista.map(encabezado).join("")}</tr></thead>
            <tbody>
                <tr class="crm-esc-paga"><th scope="row">${h(etiquetaModo)}</th>${lista.map(e => `<td class="numero${col(e)}">${monto(e)}</td>`).join("")}</tr>
                <tr class="crm-esc-queda"><th scope="row">Queda pendiente desde</th>${lista.map(e => `<td class="numero${col(e)}">${queda(e)}</td>`).join("")}</tr>
                <tr class="crm-esc-dias"><th scope="row">Días de atraso al ${cierre}<small>de la cuota pendiente</small></th>${lista.map(e => `<td class="numero${col(e)}">${dias(e)}</td>`).join("")}</tr>
                <tr class="crm-esc-calif"><th scope="row">Calificación al ${cierre}</th>${lista.map(e => `<td class="numero${col(e)}">${pildoraCalificacionDiasCRM(e.dias)}</td>`).join("")}</tr>
            </tbody>
        </table></div>
        <footer class="crm-esc-nota">Pagar = todas las cuotas de todos los integrantes que vencen hasta esa fecha. Los días son los de la cuota más antigua que queda sin pagar, en días calendario al cierre. La calificación se estima solo por días de atraso: el banco puede asignar otra por alineamiento con otras entidades. Montos redondeados hacia arriba por integrante, como en la matriz.${cal.aviso ? ` ${h(cal.aviso)}` : ""}</footer>
    </section>`;
}

// Calificación por días de atraso (crédito a microempresa, Res. SBS 11356-2008). Compartamos divide
// Dudoso en 1 (61 a 90) y 2 (91 a 120), Cal_PROV 3 y 4: confirmado por Hardy el 13/12/2026.
const CALIFICACIONES_DIAS_CRM = [
    { codigo: 0, nombre: "Normal", desde: 0, hasta: 8 },
    { codigo: 1, nombre: "CPP", desde: 9, hasta: 30 },
    { codigo: 2, nombre: "Deficiente", desde: 31, hasta: 60 },
    { codigo: 3, nombre: "Dudoso 1", desde: 61, hasta: 90 },
    { codigo: 4, nombre: "Dudoso 2", desde: 91, hasta: 120 },
    { codigo: 5, nombre: "Pérdida", desde: 121, hasta: null },
];

function calificacionPorDiasCRM(dias) {
    if (!tieneValor(dias)) return null;
    const n = Math.max(0, Number(dias));
    return CALIFICACIONES_DIAS_CRM.find(c => n >= c.desde && (c.hasta === null || n <= c.hasta)) || null;
}

function pildoraCalificacionDiasCRM(dias) {
    const c = calificacionPorDiasCRM(dias);
    return c ? `<span class="crm-calif crm-calif-${c.codigo}">${h(c.codigo)}-${h(c.nombre)}</span>` : "—";
}

// Ayuda flotante (botón a la derecha de la pantalla). Va una en la página y una dentro de cada modal,
// porque un <dialog> abierto deja inerte todo lo que está fuera de él.
function ayudaCalificacionesCRM() {
    const rango = c => c.hasta === null ? `más de ${c.desde - 1}` : `${c.desde} a ${c.hasta}`;
    return `<div class="crm-ayuda-calif">
        <button type="button" class="crm-ayuda-calif-boton" data-ayuda-calif aria-expanded="false" title="Calificación según días de atraso">Calificaciones</button>
        <aside class="crm-ayuda-calif-panel" hidden aria-label="Calificación según días de atraso">
            <header><b>Calificación según días de atraso</b><button type="button" class="crm-ayuda-calif-cerrar" data-ayuda-calif aria-label="Cerrar">×</button></header>
            <table>
                <thead><tr><th scope="col">Calificación</th><th scope="col" class="numero">Días de atraso</th></tr></thead>
                <tbody>${CALIFICACIONES_DIAS_CRM.map(c => `<tr><td><span class="crm-calif crm-calif-${c.codigo}">${h(c.codigo)}-${h(c.nombre)}</span></td><td class="numero">${h(rango(c))}</td></tr>`).join("")}</tbody>
            </table>
            <p>Crédito a microempresa (Res. SBS 11356-2008). El banco puede calificar distinto por alineamiento con otras entidades.</p>
        </aside>
    </div>`;
}

function alternarAyudaCalificacionesCRM(boton) {
    const caja = boton.closest(".crm-ayuda-calif");
    const panel = caja?.querySelector(".crm-ayuda-calif-panel");
    if (!panel) return;
    panel.hidden = !panel.hidden;
    caja.querySelector(".crm-ayuda-calif-boton")?.setAttribute("aria-expanded", String(!panel.hidden));
}

// dd/mm/aa para columnas angostas; la fecha completa va en el title.
function fechaCortaCRM(value) { const f = formatFecha(value); return /^\d{2}\/\d{2}\/\d{4}$/.test(f) ? f.slice(0, 6) + f.slice(8) : f; }

// Vencimiento de una cuota del cronograma grupal: "101 d vencida" o "vence en 4 d".
function diasVenceCRM(v) {
    if (!v || !tieneValor(v.dias_vencida)) return "—";
    if (Number(v.dias_vencida) < 0) return `vence en ${format(-Number(v.dias_vencida))} d`;
    return Number(v.dias_vencida) === 0 ? "vence hoy" : `${format(v.dias_vencida)} d vencida`;
}

function textoVenceCRM(v) {
    if (!v) return "";
    const origen = v.calculada ? " (≈ calculada: vencimiento de la cuota más antigua + periodo del producto)" : "";
    const dias = diasVenceCRM(v);
    return `vence ${formatFecha(v.fecha)}${origen}${dias === "—" ? "" : ` · ${dias}`}`;
}

// Texto corto de una cuota exigida: "N.° 3 · vence 12/08/2026" o, si los números difieren
// entre integrantes, "N.° 2 y 3 · vence 12/08/2026".
function etiquetaVencimientoCRM(venc) {
    const numeros = (venc.numeros && venc.numeros.length ? venc.numeros : [venc.cuota]).map(n => format(n));
    return `N.° ${numeros.join(" y ")} · vence ${formatFecha(venc.fecha_vencimiento)}`;
}

function textoCuotasPlanCRM(plan) {
    const vencimientos = plan.vencimientos || [];
    if (vencimientos.length) return vencimientos.map(etiquetaVencimientoCRM).join(" · ");
    return (plan.cuotas || []).length ? plan.cuotas.join(" y ") : null;
}

// Cuotas a pagar del grupo por FECHA DE VENCIMIENTO (regla 2026-10-13): una columna por cuota
// exigida; cada integrante paga su cuota de esa fecha, aunque su número sea otro.
// Contención del banco por integrante: qué cuotas cubre el monto asignado y cuánto cobrar si paga solo una.
// El cálculo viene del servidor (app/services/contencion_grupal.py), el mismo que usan los documentos.
function renderContencionIntegrantesCRM(cronograma) {
    const integrantes = (cronograma.integrantes || []).filter(item => item.contencion && item.contencion.estado !== "SIN_DATO");
    if (!integrantes.length) return "";
    const filas = integrantes.map(item => {
        const c = item.contencion;
        const numeros = (c.numeros || []).join(" y ");
        const cubre = {
            CAMPANA: c.cuotas > 1 ? `Cuotas ${numeros} juntas` : `Solo la cuota ${numeros}`,
            CANCELACION: "Es la cancelación del crédito",
            YA_PAGO: "Ya pagó cuotas: este monto no aplica",
            NO_CUADRA: "No cuadra con el SAC: validar",
        }[c.estado];
        const detalle = (c.detalle || []).filter(d => numeroValido(d.pago) !== null).map(d => `N.° ${format(d.numero)}: ${money(d.pago)}`).join(" + ");
        const una = (c.propuestas || [])[0];
        const reglaUna = una ? { COMPLETA: "completa, sin descuento", CAMPANA: "contención", CANCELACION: "cancela el crédito", DESCUENTO: "con descuento", SIN_CAMPANA: "capital, sin campaña" }[una.regla] || "" : "";
        return `<tr>
        <th scope="row" data-label="Integrante"><strong>${h(item.nombre)}</strong><span>${h(item.dni)}</span></th>
        <td data-label="Contención del banco" class="numero"><b>${money(c.monto)}</b></td>
        <td data-label="Qué cubre">${h(cubre)}${detalle ? `<br><small class="crm-cuota-numero">${h(detalle)}</small>` : ""}</td>
        <td data-label="Si paga solo la más atrasada" class="numero">${una && numeroValido(una.monto) !== null ? `<b>${money(una.monto)}</b><br><small class="crm-cuota-numero">N.° ${h(format(item.cuota_mas_atrasada))} · ${h(reglaUna)}</small>` : "—"}</td>
    </tr>`;
    }).join("");
    return `<section class="crm-cronograma-panel crm-contencion-panel" aria-label="Contención del banco por integrante">
            <table class="crm-cronograma-tabla">
                <thead><tr><th scope="col" class="crm-col-nombre">Contención por integrante</th><th scope="col" class="numero">Monto del banco</th><th scope="col">Qué cubre</th><th scope="col" class="numero">Si paga solo la más atrasada</th></tr></thead>
                <tbody>${filas}</tbody>
            </table>
        </section>
        <p class="crm-pagar-nota">El monto del banco no es por una sola cuota, salvo que aquí lo indique. Una cuota menor a S/ 100 con cargos se cobra completa si el cliente paga solo esa.</p>`;
}

function renderCronogramaPagarCRM(cronograma, modo) {
    const plan = cronograma.plan || {};
    if (!plan.disponible) return `<div class="crm-modal-aviso"><strong>No se puede determinar las cuotas a pagar.</strong><span>${h(plan.motivo || "Sin información suficiente.")}</span></div>${renderContencionIntegrantesCRM(cronograma)}`;
    const vencimientos = plan.vencimientos || [];
    const integrantes = cronograma.integrantes || [];
    const detalle = (item, venc) => (item.a_pagar_detalle || []).find(d => d.fecha_vencimiento === venc.fecha_vencimiento) || null;
    const monto = (item, venc) => { const d = detalle(item, venc); return d ? numeroValido(modo === "total" ? d.total : d.capital) : null; };
    const celda = (item, venc) => { const m = monto(item, venc); return m === null ? 0 : montoArriba(m); };
    const totalesFila = integrantes.map(item => vencimientos.reduce((acc, venc) => acc + celda(item, venc), 0));
    const totalVenc = venc => integrantes.reduce((acc, item) => acc + celda(item, venc), 0);
    const total = totalesFila.reduce((acc, value) => acc + value, 0);
    const maximo = Math.max(0, ...totalesFila);
    const pagan = venc => integrantes.filter(item => monto(item, venc) !== null).length;
    const resumen = vencimientos.map(venc => `<div class="crm-resumen-cuota"><span>${h(etiquetaVencimientoCRM(venc))}</span><b>${montoEntero(totalVenc(venc))}</b><small>${h(format(pagan(venc)))} de ${h(format(integrantes.length))} integrantes</small></div>`).join("");
    const filas = integrantes.map((item, index) => {
        const totalFila = totalesFila[index];
        const ancho = maximo > 0 && totalFila > 0 ? Math.max(6, Math.round(totalFila / maximo * 100)) : 0;
        const rol = tieneValor(item.rol) && String(item.rol).toLowerCase() !== "integrante" ? `<em class="crm-rol">${h(item.rol)}</em>` : "";
        return `<tr style="--i:${index}">
        <th scope="row" data-label="Integrante"><strong>${h(item.nombre)}</strong><span>${h(item.dni)}${rol}</span></th>
        ${vencimientos.map(venc => {
            const d = detalle(item, venc);
            const m = monto(item, venc);
            return m === null
                ? `<td data-label="${attr(etiquetaVencimientoCRM(venc))}" class="numero sin-monto">—</td>`
                : `<td data-label="${attr(etiquetaVencimientoCRM(venc))}" class="numero col-pagar" title="${attr(`${money(m)} · cuota N.° ${d.cuota}`)}">${montoEntero(m)}<small class="crm-cuota-numero">N.° ${h(format(d.cuota))}</small></td>`;
        }).join("")}
        <td data-label="Total" class="numero crm-cronograma-total"><b>${totalFila > 0 ? montoEntero(totalFila) : "—"}</b><i style="--w:${ancho}%"></i></td>
    </tr>`;
    }).join("");
    const titulo = modo === "total" ? "A pagar · total de la cuota (S/)" : "A pagar · cuota capital (S/)";
    const aviso = plan.alineado === false ? `<p class="crm-pagar-nota">Los integrantes tienen cronogramas desplazados: en una misma fecha vencen cuotas de distinto número. Pagan todos los que tienen cuota en esa fecha.</p>` : "";
    return `<div class="crm-pagar-resumen">
            <p><b>${h(plan.cuotas_por_pagar)} cuota${plan.cuotas_por_pagar === 1 ? "" : "s"} por pagar</b> · producto ${h(plan.producto)} · las más atrasadas del grupo por fecha de vencimiento</p>
            ${aviso}
            <div class="crm-resumen-fila">${resumen}<div class="crm-resumen-cuota crm-resumen-total"><span>A cobrar al grupo</span><b>${montoEntero(total)}</b></div></div>
        </div>
        <section class="crm-cronograma-panel" aria-label="${attr(titulo)}">
            <table class="crm-cronograma-tabla">
                <thead>
                    <tr><th scope="col" rowspan="2" class="crm-col-nombre">Integrante</th><th scope="colgroup" colspan="${vencimientos.length + 1}" class="numero">${h(titulo)}</th></tr>
                    <tr>${vencimientos.map(venc => `<th scope="col" class="numero">Vence ${h(formatFecha(venc.fecha_vencimiento))}<small>N.° ${h(((venc.numeros && venc.numeros.length) ? venc.numeros : [venc.cuota]).join(" y "))}${tieneValor(venc.dias_vencida) ? ` · ${h(diasVenceCRM(venc))}` : ""}</small></th>`).join("")}<th scope="col" class="numero">Total</th></tr>
                </thead>
                <tbody>${filas}</tbody>
                <tfoot><tr><th scope="row" data-label="Total">Total</th>${vencimientos.map(venc => `<td data-label="${attr(etiquetaVencimientoCRM(venc))}" class="numero">${montoEntero(totalVenc(venc))}</td>`).join("")}<td data-label="Total" class="numero">${montoEntero(total)}</td></tr></tfoot>
            </table>
        </section>
        ${renderContencionIntegrantesCRM(cronograma)}
        <footer class="crm-cronograma-leyenda"><span class="crm-leyenda-nota">${modo === "total" ? "Incluye capital y otros cargos por atraso de cada cuota." : "Solo cuota capital."} Debajo de cada monto, el número de la cuota de ese integrante. Redondeado hacia arriba al sol por integrante; el exacto aparece al pasar el cursor.</span></footer>`;
}

// Primer número de un texto como "45% Capital" -> 45. Sin número legible no se calcula nada.
function porcentajeCampana(value) {
    const m = String(value ?? "").match(/\d+(?:[.,]\d+)?/);
    return m ? Number(m[0].replace(",", ".")) : null;
}

function solCuadro(value) {
    const n = numeroValido(value);
    return n === null ? "—" : `<span class="crm-monto">${money(n)}</span>`;
}

// Cuadros del correo de campaña.
//  Base de cancelación = capital × (100 − % campaña) / 100.
//  Excepción: el agente ingresa un monto propuesto; % propuesta = (1 − propuesta / capital) × 100
//  (misma convención que la campaña) y el monto por cuota se reparte en proporción al capital de cada cuota.
// Las celdas que aún no tienen regla quedan en "—".
function renderCronogramaCuadrosCRM(data, cronograma) {
    const grupo = data.grupo || {};
    const integrantes = data.integrantes || [];
    const plan = cronograma.plan || {};
    const parametros = cronograma.parametros || {};
    const propuestas = (window._cronogramaEstado || {}).propuestas || {};
    const pctCliente = porcentajeCampana(parametros.pct_campana);
    const pctCuota = porcentajeCampana(parametros.pct_campana_100);
    const pctCancel = porcentajeCampana(parametros.pct_cancelacion);
    const texto = value => tieneValor(value) ? h(value) : "—";
    const pct = value => value === null ? "—" : `${format(Math.round(value * 10) / 10)}%`;
    const base = (capital, porcentaje) => capital === null || porcentaje === null ? null : Math.round(capital * (100 - porcentaje)) / 100;
    const propuestaNumero = clave => { const n = numeroValido(propuestas[clave]); return n !== null && n >= 0 ? n : null; };
    const entrada = (clave, etiqueta, visible = false) => `<label class="crm-propuesta${visible ? "" : " crm-propuesta-compacta"}">${visible ? `<span>${h(etiqueta)}</span>` : ""}<input type="text" inputmode="decimal" autocomplete="off" aria-label="${attr(etiqueta)}" data-propuesta="${attr(clave)}" value="${tieneValor(propuestas[clave]) ? attr(propuestas[clave]) : ""}" placeholder="S/ monto"></label>`;
    const aviso = (propuesta, baseMonto) => propuesta !== null && baseMonto !== null && propuesta < baseMonto ? `<small class="crm-propuesta-nota">Por debajo de la campaña (excepción)</small>` : "";

    // % propuesta = lo que se paga sobre el capital (monto ÷ capital), subido al entero ("siempre buscamos cobrar más").
    const pctPagado = (monto, capital) => monto === null || !capital ? null : monto / capital * 100;
    const pctEntero = value => value === null ? "—" : `${new Intl.NumberFormat("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value)}%`;

    // La asignación trae el DESCUENTO (45%); para compararlo con la propuesta se muestra lo que se PAGA (55%).
    const pagaDeDescuento = d => d === null ? null : 100 - d;
    const celdaPct = (paga, descuento) => paga === null ? "—" : `${pctEntero(paga)}<span class="crm-pct-chico">Dscto ${pctEntero(descuento)}</span>`;
    const celdaCampana = descuento => descuento === null ? "—" : celdaPct(pagaDeDescuento(descuento), descuento);
    const celdaPropuesta = paga => paga === null ? "—" : celdaPct(paga, 100 - paga);

    // Detalle por cliente: porcentajes propios de cada integrante; el saldo es su capital.
    const saldoGrupo = integrantes.reduce((acc, item) => acc + (numeroValido(item.capital) || 0), 0);
    const hayCapital = integrantes.some(item => numeroValido(item.capital) !== null);
    const porDni = new Map((cronograma.integrantes || []).map(item => [String(item.dni || "").replace(/^0+/, ""), item]));
    const filasA = integrantes.map(item => {
        const par = porDni.get(String(item.dni || "").replace(/^0+/, "")) || {};
        return `<tr><td data-label="Cuenta cliente">${h(item.operaciones?.[0]?.operacion)}<span>${h(item.nombre)}</span></td><td data-label="Campaña cancelación" class="numero">${texto(par.pct_cancelacion)}</td><td data-label="Propuesta" class="sin-dato">—</td><td data-label="% Propuesta" class="sin-dato">—</td><td data-label="Rango atraso" class="numero">${texto(par.rango_atraso)}</td><td data-label="Campaña" class="numero">${texto(par.pct_campana)}</td><td data-label="Saldo capital" class="numero">${solCuadro(numeroValido(item.capital))}</td><td data-label="Top_NroGru" class="sin-dato">—</td><td data-label="N° integrantes" class="numero">${integrantes.length}</td><td data-label="Saldo grupo" class="numero">${hayCapital ? solCuadro(saldoGrupo) : "—"}</td><td data-label="Prioridad" class="sin-dato">—</td></tr>`;
    }).join("");

    // Cancelación grupo: se calcula sobre el capital (saldo capital) del grupo, mientras se confirma la base.
    const vencidoGrupo = hayCapital ? Math.round(saldoGrupo * 100) / 100 : null;
    const baseCancel = base(vencidoGrupo, pctCancel);
    const propCancel = propuestaNumero("cancelacion");
    const pctPropCancel = pctPagado(propCancel, vencidoGrupo);
    const montoPropCancel = propCancel;
    const filaB = `<tr><td data-label="Nombre grupo">${texto(grupo.nombre)}</td><td data-label="Cred. grupal">${texto(grupo.credito_grupal)}</td><td data-label="Saldo grupo" class="numero">${solCuadro(vencidoGrupo)}</td><td data-label="Rango atraso" class="numero">${texto(parametros.rango_atraso)}</td><td data-label="Camp. cancelación" class="numero">${solCuadro(baseCancel)}</td><td data-label="% Campaña" class="numero">${celdaCampana(pctCancel)}</td><td data-label="Propuesta" class="numero">${entrada("cancelacion", "Propuesta")}${aviso(propCancel, baseCancel)}</td><td data-label="% Propuesta" class="numero">${celdaPropuesta(pctPropCancel)}</td><td data-label="Top_NroGru" class="sin-dato">—</td></tr>`;

    const saldo = hayCapital ? Math.round(saldoGrupo * 100) / 100 : null;
    // Cuota grupo: por cada cuota a pagar (fecha de vencimiento), suma del capital de los integrantes
    // que tienen cuota en esa fecha, aunque su número de cuota sea distinto (regla 2026-10-13).
    const vencimientos = plan.disponible ? (plan.vencimientos || []) : [];
    const cuotas = vencimientos.map(etiquetaVencimientoCRM);
    const capitales = vencimientos.map(v => numeroValido(v.capital));
    const capitalTotal = capitales.reduce((acc, v) => acc + (v || 0), 0);
    const baseCuotas = capitales.map(v => base(v, pctCuota));
    const baseTotalCuota = pctCuota === null ? null : Math.round(baseCuotas.reduce((acc, v) => acc + (v || 0), 0) * 100) / 100;
    const propCuota = propuestaNumero("cuota");
    const pctPropCuota = pctPagado(propCuota, capitalTotal);
    const montoPropuesto = capital => pctPropCuota !== null && capital !== null ? capital * pctPropCuota / 100 : null;
    const filasC = cuotas.map((n, i) => {
        const capital = capitales[i];
        return `<tr><td data-label="Nombre grupo">${texto(grupo.nombre)}</td><td data-label="Cred. grupal">${texto(grupo.credito_grupal)}</td><td data-label="Saldo grupo" class="numero">${solCuadro(saldo)}</td><td data-label="Rango atraso" class="numero">${texto(parametros.rango_atraso)}</td><td data-label="N° cuota">${h(n)}</td><td data-label="Capital cuota" class="numero">${solCuadro(capital)}</td><td data-label="% campaña" class="numero">${celdaCampana(pctCuota)}</td><td data-label="Campaña cuota" class="numero">${solCuadro(baseCuotas[i])}</td><td data-label="Propuesta" class="numero">${solCuadro(montoPropuesto(capital))}</td><td data-label="% Propuesta" class="numero">${celdaPropuesta(pctPropCuota)}</td><td data-label="Top_NroGru" class="sin-dato">—</td></tr>`;
    }).join("");
    const sumaArriba = valores => Math.round(valores.reduce((acc, v) => acc + (v === null ? 0 : v), 0) * 100) / 100;
    const pieC = cuotas.length ? `<tfoot><tr><th scope="row" colspan="5">Total</th><td class="numero">${money(sumaArriba(capitales))}</td><td class="numero">${celdaCampana(pctCuota)}</td><td class="numero">${baseTotalCuota === null ? "—" : money(baseTotalCuota)}</td><td class="numero">${pctPropCuota === null ? "—" : money(sumaArriba(capitales.map(montoPropuesto)))}</td><td class="numero">${celdaPropuesta(pctPropCuota)}</td><td></td></tr></tfoot>` : "";
    const entradaCuota = cuotas.length ? `<div class="crm-propuesta-barra">${entrada("cuota", "Monto que ofrece el grupo", true)}${aviso(propCuota, baseTotalCuota)}<small>${pctPropCuota === null ? "Escribe el monto de negociación para calcular el % propuesta y lo que paga cada cuota." : `El grupo pagaría ${pctEntero(pctPropCuota)} del capital (descuento de ${pctEntero(100 - pctPropCuota)}); cada cuota paga su capital × ese %.`}</small></div>` : "";

    const cuadro = (titulo, cabeceras, filas, pie = "", extra = "", footer = "") => `<section class="crm-cuadro"><h4>${h(titulo)}</h4>${extra}<div class="cuentas-tabla-scroll"><table class="crm-cuadro-tabla"><thead><tr>${cabeceras.map(c => `<th scope="col"${/saldo|capital|integrantes|campaña|%|propuesta|camp\./i.test(c) ? ' class="numero"' : ""}>${h(c)}</th>`).join("")}</tr></thead><tbody>${filas}</tbody>${pie}</table></div>${footer}</section>`;
    const preparacion = prepararDocumentoCuotasCRM(data, cronograma, propCuota);
    const accionDocumento = cuotas.length && puedePrepararDocumentoGrupoCRM() ? `<div class="crm-documento-cuotas"><button type="button" data-abrir-documentos-grupo${preparacion ? "" : " disabled"}>Preparar compromiso grupal</button><small>${preparacion ? `${preparacion.pagos.length} integrante${preparacion.pagos.length === 1 ? "" : "s"} · ${cuotas.join(" y ")} · ${money(propCuota)}. Se abrirá en otra pestaña para revisar los montos antes de generar.` : "Ingresa una propuesta válida y verifica las cuotas para preparar el compromiso."}</small></div>` : "";
    const faltaPct = pctCuota === null || pctCancel === null || pctCliente === null ? `<p class="crm-modal-aviso crm-aviso-pct"><strong>No se pudo leer: ${[pctCliente === null ? "% Campaña Cliente" : "", pctCuota === null ? "% Campaña Cliente 100%" : "", pctCancel === null ? "% Cancelación Cliente" : ""].filter(Boolean).join(", ")}.</strong><span>La columna no existe, viene vacía o tiene valores distintos entre integrantes de compartamos_grupal. Sin ese % no se calcula la campaña.</span></p>` : "";
    return `<div class="crm-cuadros">
        ${faltaPct}<ul class="crm-cuadros-nota">
            <li><b>Campaña cuota</b>: capital de la cuota (suma de los integrantes) × (100 − % campaña) ÷ 100. Solo capital, sin intereses ni cargos.</li>
            <li><b>Cancelación grupo</b>: capital del grupo × (100 − % cancelación) ÷ 100 (base en confirmación).</li>
            <li><b>Porcentajes</b>: la asignación trae el descuento (45%); aquí se compara contra lo que se paga (55%) y el descuento queda debajo en letra chica.</li>
            <li><b>Excepción</b>: escribe el monto que ofrece el grupo. El % propuesta es monto ÷ capital, y cada cuota paga su capital × ese %; la suma es exactamente el monto ofrecido.</li>
            <li>Los montos de este cuadro se muestran con decimales, sin redondear. “—” = regla aún no definida.</li>
        </ul>
        ${cuadro("Detalle por cliente", ["Cuenta cliente", "Campaña cancelación", "Propuesta", "% Propuesta", "Rango atraso", "Campaña", "Saldo capital", "Top_NroGru", "N° integrantes", "Saldo grupo", "Prioridad"], filasA)}
        ${cuadro("Cancelación grupo", ["Nombre grupo", "Cred. grupal", "Saldo grupo", "Rango atraso", "Camp. cancelación", "% Campaña", "Propuesta", "% Propuesta", "Top_NroGru"], filaB)}
        ${cuadro("Cuota grupo", ["Nombre grupo", "Cred. grupal", "Saldo grupo", "Rango atraso", "N° cuota", "Capital cuota", "% campaña", "Campaña cuota", "Propuesta", "% Propuesta", "Top_NroGru"], filasC || `<tr><td colspan="11" class="sin-dato">${h(plan.motivo || "Sin cuotas a pagar determinadas.")}</td></tr>`, pieC, entradaCuota, accionDocumento)}
    </div>`;
}

function puedePrepararDocumentoGrupoCRM() {
    const permiso = typeof puedeUsarVista === "function" ? puedeUsarVista("documentos") : null;
    if (permiso !== null) return permiso;
    const tipo = typeof normalizarTipoUsuario === "function"
        ? normalizarTipoUsuario(localStorage.getItem("tipo"))
        : String(localStorage.getItem("tipo") || "").trim().toUpperCase();
    return (typeof esSupervisor === "function" && esSupervisor(tipo)) ||
        ["ADMINISTRADOR", "JEFE DE CARTERA", "JEFE DE CARTERAS", "JEFE CARTERA"].includes(tipo);
}

function prepararDocumentoCuotasCRM(data, cronograma, propuesta) {
    // Cuotas exigidas por fecha de vencimiento (regla 2026-10-13); cada integrante aporta el capital
    // de SU cuota en esas fechas (a_pagar), no el de un mismo número de cuota.
    const vencimientos = cronograma?.plan?.disponible ? (cronograma.plan.vencimientos || []) : [];
    const cuotas = vencimientos.map(etiquetaVencimientoCRM);
    const grupo = data?.grupo || {};
    const total = vencimientos.reduce((suma, venc) => suma + (numeroValido(venc.capital) || 0), 0);
    const totalCentimos = Math.round(total * 100);
    const propuestaCentimos = Math.round(Number(propuesta) * 100);
    if (!cuotas.length || !totalCentimos || !Number.isFinite(propuestaCentimos) || propuestaCentimos <= 0 ||
        Math.abs(Number(propuesta) * 100 - propuestaCentimos) > 1e-7 ||
        (!grupo.codigo_grupo && !grupo.credito_grupal)) return null;

    const integrantes = (cronograma.integrantes || []).map(item => ({
        operacion: String(item.operacion || "").trim(),
        dni: String(item.dni || "").trim(),
        capitalCentimos: Math.round(Object.values(item.a_pagar || {}).reduce((suma, monto) => suma + (numeroValido(monto) || 0), 0) * 100),
    })).filter(item => item.capitalCentimos > 0);
    if (!integrantes.length || integrantes.some(item => !item.operacion || !item.dni) ||
        new Set(integrantes.map(item => item.operacion)).size !== integrantes.length ||
        // Tolerancia de 1 céntimo por integrante: el total por fecha y el de cada integrante se redondean por separado.
        Math.abs(integrantes.reduce((suma, item) => suma + item.capitalCentimos, 0) - totalCentimos) > integrantes.length) return null;

    // Distribuye los centimos residuales por la mayor fraccion para conservar exactamente la oferta del grupo.
    const baseCentimos = integrantes.reduce((suma, item) => suma + item.capitalCentimos, 0);
    const pagos = integrantes.map(item => {
        const exacto = propuestaCentimos * item.capitalCentimos / baseCentimos;
        return { ...item, centimos: Math.floor(exacto), fraccion: exacto - Math.floor(exacto) };
    });
    let residuo = propuestaCentimos - pagos.reduce((suma, item) => suma + item.centimos, 0);
    pagos.sort((a, b) => b.fraccion - a.fraccion || a.operacion.localeCompare(b.operacion));
    for (let index = 0; index < residuo; index += 1) pagos[index].centimos += 1;
    const seleccionados = pagos.filter(item => item.centimos > 0).map(item => ({
        operacion: item.operacion, dni: item.dni, monto: (item.centimos / 100).toFixed(2),
    }));
    if (!seleccionados.length) return null;
    return {
        version: 1,
        creado: Date.now(),
        usuario: String(localStorage.getItem("dni") || ""),
        codigo_grupo: String(grupo.codigo_grupo || ""),
        cod_cre_grupal: String(grupo.credito_grupal || ""),
        cuotas,
        propuesta: (propuestaCentimos / 100).toFixed(2),
        pagos: seleccionados,
    };
}

function abrirDocumentosGrupoCRM() {
    if (!puedePrepararDocumentoGrupoCRM()) return;
    const data = window._consultaCompartamosCRM;
    const propuesta = numeroValido(window._cronogramaEstado?.propuestas?.cuota);
    const preparacion = prepararDocumentoCuotasCRM(data, data?.cronograma_cuotas, propuesta);
    if (!preparacion) return;
    const bytes = new Uint8Array(16);
    window.crypto.getRandomValues(bytes);
    const identificador = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
    const clave = `crm_documento_cuotas_grupo:${identificador}`;
    try {
        localStorage.setItem(clave, JSON.stringify(preparacion));
        // El fragmento lleva solo un identificador aleatorio; los datos quedan en el navegador.
        window.open(`documentos.html#radar_cuotas=${identificador}`, "_blank", "noopener");
    } catch (error) {
        try { localStorage.removeItem(clave); } catch (_) { /* almacenamiento no disponible */ }
        window.alert("No se pudo abrir el compromiso grupal. Revisa el almacenamiento del navegador e inténtalo otra vez.");
    }
}

function montoArriba(value) {
    const numero = numeroValido(value);
    // Se limpia el error de punto flotante antes (217.0000001 no debe subir a 218).
    return numero === null ? null : Math.ceil(Math.round(numero * 100) / 100);
}

function montoEntero(value) {
    const redondeado = typeof value === "number" && Number.isInteger(value) ? value : montoArriba(value);
    return redondeado === null ? "—" : new Intl.NumberFormat("es-PE", { maximumFractionDigits: 0 }).format(redondeado);
}

function montoPlano(value) {
    const numero = numeroValido(value);
    return numero === null ? "—" : new Intl.NumberFormat("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(numero);
}

// ---------------------------------------------------------------------------
// Estado de cuenta individual / CCM (2026-11-09)
// Reglas: docs/estado_cuenta_individual_compartamos.md · Referencia visual: docs/prototipos/estado_cuenta_individual.html
// El backend entrega montos exactos; aquí se suben al sol (capital y cargos por separado) y el total
// de la cuota es la suma de lo mostrado, para que cada fila cuadre a la vista. El exacto va en el tooltip.
// ---------------------------------------------------------------------------
// Montos de pantalla por cuota (Hardy, 24/11/2026). Mínimo a cobrar = capital + seguro (CT k + CT k1), ya sumado.
// Capital y cargos suben al sol por separado (R9) y el total es su suma; el mínimo es capital + seguro exacto subido al sol.
// En el desglose, seguro = mínimo − capital mostrado y "intereses, moras y gastos" = total − mínimo: cada fila cuadra.
function calcularEstadoCuentaCRM(ec = {}) {
    let acumuladoTotal = 0;
    let acumuladoMinimo = 0;
    let minimoExacto = 0;
    const filas = (ec.cuotas || []).map(cuota => {
        const capital = montoArriba(cuota.capital);
        const cargos = montoArriba(cuota.cargos);
        // cuota.seguro ya es el seguro completo (el mayor entre CT k1 y el que se despeja de la asignación).
        const seguroExacto = tieneValor(cuota.seguro) ? Number(cuota.seguro) : null;
        const minimo = !tieneValor(cuota.capital) && seguroExacto === null ? null : montoArriba((Number(cuota.capital) || 0) + (seguroExacto || 0));
        const totalCarga = capital === null && cargos === null ? null : (capital || 0) + (cargos || 0);
        // El total sale de la carga SAC; nunca se muestra por debajo del piso capital + seguro.
        const total = totalCarga === null ? minimo : (minimo !== null ? Math.max(totalCarga, minimo) : totalCarga);
        const seguro = seguroExacto === null || minimo === null ? null : minimo - (capital || 0);
        const otros = cargos === null || total === null || minimo === null ? null : Math.max(total - minimo, 0);
        acumuladoTotal += total || 0;
        // El acumulado del mínimo se redondea sobre la suma exacta, para que coincida con los montos del banco
        // (p. ej. "100% Intereses" de 2 cuotas 842.40 -> 843), aunque no sea la suma de las filas redondeadas.
        if (minimo !== null) minimoExacto += (Number(cuota.capital) || 0) + (seguroExacto || 0);
        acumuladoMinimo = minimo !== null ? montoArriba(minimoExacto) : acumuladoMinimo;
        return {
            ...cuota, capitalMostrado: capital, cargosMostrado: cargos, totalMostrado: total,
            minimoMostrado: minimo, seguroMostrado: seguro, otrosMostrado: otros,
            acumuladoTotal, acumuladoMinimo, acumulado: acumuladoTotal
        };
    });
    const sumar = clave => filas.some(f => f[clave] !== null) ? filas.reduce((acc, f) => acc + (f[clave] || 0), 0) : null;
    return {
        filas,
        totales: {
            capital: sumar("capitalMostrado"), seguro: sumar("seguroMostrado"), otros: sumar("otrosMostrado"),
            cargos: sumar("cargosMostrado"), total: sumar("totalMostrado"),
            minimo: filas.some(f => f.minimoMostrado !== null) ? filas[filas.length - 1].acumuladoMinimo : null
        }
    };
}

function operacionEstadoCuentaCRM(operacion) {
    const data = window._consultaCompartamosCRM;
    return (data?.operaciones || []).find(item => String(item.operacion) === String(operacion)) || null;
}

function renderBotonEstadoCuentaCRM(item, compacto = false) {
    if (!item?.estado_cuenta?.aplica) return "";
    return `<button class="crm-ec-boton${compacto ? " crm-ec-boton-compacto" : ""}" type="button" data-abrir-estado-cuenta="${attr(item.operacion)}" aria-haspopup="dialog" aria-controls="estadoCuentaModalCRM"><svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" focusable="false"><path d="M3 2.5h7l3 3v8H3zM5.5 7h5M5.5 9.5h5M5.5 12h3" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>Estado de cuenta</button>`;
}

function renderEstadoCuentaModalCRM(data) {
    if (!(data.operaciones || []).some(item => item.estado_cuenta?.aplica)) return "";
    return `<dialog id="estadoCuentaModalCRM" class="crm-modal crm-ec-modal" aria-labelledby="tituloEstadoCuentaCRM">
            <div class="crm-modal-caja">
                <header class="crm-modal-cabecera">
                    <div><h3 id="tituloEstadoCuentaCRM">Estado de cuenta</h3><p id="subtituloEstadoCuentaCRM"></p></div>
                    <button class="crm-modal-cerrar" type="button" data-cerrar-estado-cuenta aria-label="Cerrar estado de cuenta"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></button>
                </header>
                <nav class="crm-modal-tabs" role="tablist" aria-label="Secciones del estado de cuenta">
                    <button type="button" role="tab" data-ec-tab="cuotas">Cuotas vencidas</button>
                    <button type="button" role="tab" data-ec-tab="campanas">Campañas <span class="crm-ec-etiqueta">por validar</span></button>
                </nav>
                <div class="crm-modal-barra" id="estadoCuentaBarraCRM"></div>
                <div class="crm-modal-cuerpo" id="estadoCuentaCuerpoCRM" role="tabpanel"></div>
            </div>
            ${ayudaCalificacionesCRM()}
        </dialog>`;
}

function abrirEstadoCuentaCRM(operacion, boton) {
    const dialogo = document.getElementById("estadoCuentaModalCRM");
    if (!dialogo || typeof dialogo.showModal !== "function" || !operacionEstadoCuentaCRM(operacion)) return;
    window._estadoCuentaEstado = { operacion: String(operacion), tab: "cuotas", vista: "resumen", hasta: 0 };
    window._estadoCuentaOrigen = boton;
    pintarEstadoCuentaCRM();
    dialogo.showModal();
    dialogo.querySelector(".crm-modal-cuerpo")?.scrollTo?.(0, 0);
}

function cerrarEstadoCuentaCRM() {
    const dialogo = document.getElementById("estadoCuentaModalCRM");
    if (dialogo?.open) dialogo.close();
    window._estadoCuentaOrigen?.focus?.();
}

function cambiarEstadoCuentaCRM(cambio) {
    window._estadoCuentaEstado = { ...(window._estadoCuentaEstado || {}), ...cambio };
    pintarEstadoCuentaCRM();
}

function pintarEstadoCuentaCRM() {
    const estado = window._estadoCuentaEstado || {};
    const item = operacionEstadoCuentaCRM(estado.operacion);
    const dialogo = document.getElementById("estadoCuentaModalCRM");
    if (!item || !dialogo) return;
    const ec = item.estado_cuenta || {};
    const cliente = window._consultaCompartamosCRM?.cliente || {};
    document.getElementById("subtituloEstadoCuentaCRM").textContent =
        [cliente.nombre, `Op. ${item.operacion}`, ec.cartera ? `Vigente ${ec.cartera}` : null].filter(tieneValor).join(" · ");
    dialogo.querySelectorAll("[data-ec-tab]").forEach(boton => {
        const activo = boton.dataset.ecTab === estado.tab;
        boton.setAttribute("aria-selected", String(activo));
        boton.tabIndex = activo ? 0 : -1;
    });
    const chip = (etiqueta, valor) => tieneValor(valor) ? `<span class="crm-chip"><i>${h(etiqueta)}</i><b>${h(valor)}</b></span>` : "";
    const aprobadas = ec.cuotas_aprobadas_asignacion ?? item.cuotas_aprobadas;
    const desembolso = tieneValor(item.monto_desembolso) ? `${money(item.monto_desembolso)}${tieneValor(item.fecha_desembolso) ? ` · ${formatFecha(item.fecha_desembolso)}` : ""}` : null;
    const chips = [
        chip("Producto", item.producto), chip("Cartera", ec.cartera), chip(item.tipo_calificacion || "Calificación", item.calificacion),
        chip("Desembolso", desembolso),
        chip("Último pago", tieneValor(item.fecha_ultimo_pago_asignacion) ? `${formatFecha(item.fecha_ultimo_pago_asignacion)} · asignación` : null),
        tieneValor(ec.cuotas_pagadas_asignacion) && tieneValor(aprobadas) ? chip("Pagadas", `${format(ec.cuotas_pagadas_asignacion)} de ${format(aprobadas)}`) : chip("Cuotas aprobadas", aprobadas),
        chip("Carga SAC", tieneValor(ec.fecha_carga) ? formatFecha(ec.fecha_carga) : null)
    ].join("");
    const vista = estado.vista === "desglose" ? "desglose" : "resumen";
    const segmento = estado.tab === "cuotas" && ec.disponible ? `<div class="crm-segmento" role="group" aria-label="Cómo ver las cuotas">
            <button type="button" data-ec-vista="resumen" aria-pressed="${vista === "resumen"}">Resumen <small>capital + seguro</small></button>
            <button type="button" data-ec-vista="desglose" aria-pressed="${vista === "desglose"}">Desglose <small>capital, seguro, intereses</small></button>
        </div>` : "";
    document.getElementById("estadoCuentaBarraCRM").innerHTML = `<div class="crm-chips">${chips}</div>${segmento}`;
    const cuerpo = estado.tab === "campanas" ? renderEstadoCuentaCampanasCRM(item, ec) : renderEstadoCuentaCuotasCRM(item, ec, vista, estado.hasta || 0);
    document.getElementById("estadoCuentaCuerpoCRM").innerHTML = cuerpo;
}

function textoQuedaConCRM(fila) {
    if (!tieneValor(fila?.queda_con_dias)) return null;
    if (Number(fila.queda_con_dias) === 0) return fila.cobro?.es_cancelacion ? "Crédito cancelado" : "Queda al día";
    return `Queda con ${format(fila.queda_con_dias)} días de atraso${fila.queda_con_estimado ? " (aprox.)" : ""}${fila.queda_con_fuera_carga ? ", según el vencimiento proyectado de la siguiente cuota, que no viene en la carga" : ""}`;
}

// "11 y 12" · "10, 11 y 12"
function listaCuotasCRM(filas) {
    const numeros = filas.map(fila => format(fila.numero));
    return numeros.length < 2 ? numeros.join("") : `${numeros.slice(0, -1).join(", ")} y ${numeros[numeros.length - 1]}`;
}

function renderEstadoCuentaCuotasCRM(item, ec, vista = "resumen", hastaPedido = 0) {
    if (!ec.disponible) {
        return `<div class="crm-modal-aviso"><strong>No se puede mostrar el estado de cuenta.</strong><span>${h(ec.motivo || "Sin información suficiente en la carga SAC.")}</span></div>`;
    }
    const { filas, totales } = calcularEstadoCuentaCRM(ec);
    if (!filas.length) return `<div class="crm-modal-aviso"><strong>La carga SAC no trae cuotas atrasadas para esta operación.</strong></div>`;
    const desgloseVista = vista === "desglose";
    const conc = ec.conciliacion || {};
    const hasta = Math.min(Math.max(Number(hastaPedido) || 0, 0), filas.length - 1);
    const sel = filas[hasta];
    const aprobadas = ec.cuotas_aprobadas_asignacion ?? item.cuotas_aprobadas;
    const sol = valor => valor === null || valor === undefined ? "—" : `S/ ${montoEntero(valor)}`;
    const cifra = (etiqueta, valor, sub, clase = "") => `<div class="crm-ec-cifra${clase ? ` ${clase}` : ""}"><span>${h(etiqueta)}</span><b>${h(valor)}</b>${tieneValor(sub) ? `<small>${h(sub)}</small>` : ""}</div>`;
    const resumen = `<div class="crm-ec-resumen">
        ${cifra("Mínimo a cobrar · capital + seguro", sol(totales.minimo), `Piso de cobro: requiere aprobación de la sectorista; por debajo se escala. Total con intereses: ${sol(totales.total)} · ${filas.length} cuota${filas.length === 1 ? "" : "s"}`, "is-minimo")}
        ${cifra("Días de atraso hoy", tieneValor(ec.dias_atraso_hoy) ? format(ec.dias_atraso_hoy) : "—", tieneValor(filas[0].fecha_vencimiento) ? `Desde ${formatFecha(filas[0].fecha_vencimiento)}` : null, "is-alerta")}
        ${ec.cuotas_cierre_credito ? cifra("Cuotas que debe", `N.° ${listaCuotasCRM(filas)}`, `${filas.length === 1 ? "Es la última" : `Son las ${filas.length} últimas`} de ${format(aprobadas)}: no le queda ninguna otra`) : cifra("Cuotas vencidas", tieneValor(conc.cuotas_vencidas) ? `${format(conc.cuotas_vencidas)}${tieneValor(aprobadas) ? ` de ${format(aprobadas)}` : ""}` : "—", `Más antigua: N.° ${format(filas[0].numero)}`)}
        ${cifraCobroEstadoCuentaCRM(cifra, sel, ec, filas)}
    </div>`;
    const faltan = conc.completo === false && tieneValor(conc.cuotas_vencidas) ? Math.max(0, Number(conc.cuotas_vencidas) - Number(conc.cuotas_en_sac || 0)) : 0;
    const aviso = faltan ? `<div class="crm-modal-aviso crm-ec-aviso"><strong>La carga trae ${h(format(conc.cuotas_en_sac))} de ${h(format(conc.cuotas_vencidas))} cuotas vencidas.</strong><span>Faltan las ${h(format(faltan))} más recientes: lo que debe el cliente es mayor que lo que se ve aquí. Si paga hasta la última cuota de la carga, los días con que queda se estiman con el vencimiento proyectado de la siguiente (≈).</span></div>` : "";
    const rango = i => `rango-${Math.min(i, 2)}`;
    const desgloseCargos = fila => Object.entries(fila.componentes_cargos || {}).map(([nombre, valor]) => `${nombre}: ${tieneValor(valor) ? montoPlano(valor) : "—"}`).join(" · ");
    const sim = fila => !ec.simulacion_disponible || !tieneValor(fila.queda_con_dias) ? "—"
        : Number(fila.queda_con_dias) === 0 ? `<b class="crm-ec-aldia">${fila.cobro?.es_cancelacion ? "Crédito cancelado" : "Al día"}</b>`
        : `<b${fila.queda_con_fuera_carga ? ` title="${attr(`La cuota N.° ${format(Number(fila.numero) + 1)} no viene en la carga: su vencimiento se proyecta cada ${format(ec.meses_entre_cuotas_estimado)} mes`)}"` : ""}>${h(format(fila.queda_con_dias))}</b> días${fila.queda_con_estimado ? " ≈" : ""}`;
    const estimada = fila => fila.fecha_estimada ? ` <span class="crm-ec-estimada" title="Fecha estimada: la carga solo trae el vencimiento de la cuota más antigua">≈</span>` : "";
    const seguroAjustado = Boolean(ec.seguro_ajustado_por_asignacion);
    const fuenteSeguro = fila => fila.seguro_fuente === "ASIGNACION"
        ? ` (según asignación; la carga SAC trae ${tieneValor(fila.seguro_sac) ? money(fila.seguro_sac) : "—"})`
        : seguroAjustado ? " (según carga SAC; puede faltar seguro pendiente)" : "";
    const tituloMinimo = fila => `Capital ${money(fila.capital)} + seguro ${tieneValor(fila.seguro) ? money(fila.seguro) : "—"}${fuenteSeguro(fila)}`;
    const marcaSeguro = fila => seguroAjustado && fila.seguro_fuente !== "ASIGNACION" ? `<sup class="crm-ec-marca-seguro" title="Seguro según carga SAC; puede faltar seguro pendiente">*</sup>` : "";
    const celdas = fila => desgloseVista ? `
            <td data-label="Capital" title="${attr(money(fila.capital))}"><span>${sol(fila.capitalMostrado)}</span></td>
            <td data-label="Seguro" title="${attr(tieneValor(fila.seguro) ? `${money(fila.seguro)}${fuenteSeguro(fila)}` : "Sin seguro en la carga")}"><span>${sol(fila.seguroMostrado)}${fila.seguro_fuente === "ASIGNACION" ? `<small class="crm-ec-fuente">asignación</small>` : marcaSeguro(fila)}</span></td>
            <td data-label="Intereses, moras y gastos" title="${attr(desgloseCargos(fila))}"><span>${sol(fila.otrosMostrado)}</span></td>
            <td class="crm-ec-total" data-label="Total cuota" title="${attr(money(fila.total))}"><span>${sol(fila.totalMostrado)}</span></td>
            <td class="crm-ec-acumulado" data-label="Acumulado total"><span>${sol(fila.acumuladoTotal)}</span></td>` : `
            <td class="crm-ec-minimo" data-label="Capital + seguro" title="${attr(tituloMinimo(fila))}"><span>${sol(fila.minimoMostrado)}${marcaSeguro(fila)}</span></td>
            <td class="crm-ec-total" data-label="Total cuota" title="${attr(money(fila.total))}"><span>${sol(fila.totalMostrado)}</span></td>
            <td class="crm-ec-acumulado crm-ec-minimo" data-label="Acumulado capital + seguro"><span>${sol(fila.acumuladoMinimo)}</span></td>
            <td class="crm-ec-acumulado" data-label="Acumulado total"><span>${sol(fila.acumuladoTotal)}</span></td>`;
    const filasHtml = filas.map((fila, i) => `<tr class="${i <= hasta ? "is-incluida" : ""}" data-ec-hasta="${i}" tabindex="0" aria-label="Ver cuánto paga si cubre hasta la cuota ${attr(fila.numero)}">
            <td class="crm-ec-numero" data-label="Cuota"><span><i class="crm-ec-marca" aria-hidden="true"></i>N.° ${h(format(fila.numero))}</span></td>
            <td class="crm-ec-izq" data-label="Vence"><span>${tieneValor(fila.fecha_vencimiento) ? formatFecha(fila.fecha_vencimiento) : "—"}${estimada(fila)}</span></td>
            <td class="${fila.por_vencer ? "crm-ec-por-vencer" : rango(i)}" data-label="Días vencida"><span>${fila.por_vencer ? "Por vencer" : tieneValor(fila.dias_vencida) ? `${format(fila.dias_vencida)}${fila.fecha_estimada ? "≈" : ""}` : "—"}</span></td>${celdas(fila)}
            <td class="crm-ec-con-campana" data-label="Con campaña"><span>${celdaCobroCampanaCRM(fila.cobro, filas.slice(0, i + 1))}</span></td>
            <td data-label="Si paga hasta aquí"><span>${sim(fila)}</span></td>
        </tr>`).join("");
    const columnas = desgloseVista ? 10 : 9;
    const ultimo = filas[filas.length - 1].numero;
    const faltantesHtml = Array.from({ length: Math.min(faltan, 12) }, (_, k) => `<tr class="crm-ec-falta"><td class="crm-ec-numero" data-label="Cuota"><span>N.° ${h(format(Number(ultimo) + k + 1))}</span></td><td class="crm-ec-izq" colspan="${columnas - 1}"><span>No viene en la carga SAC (solo trae 3 cuotas)</span></td></tr>`).join("");
    const pie = desgloseVista
        ? `<tfoot><tr><th scope="row" colspan="3">Total en la carga</th><td>${sol(totales.capital)}</td><td>${sol(totales.seguro)}</td><td>${sol(totales.otros)}</td><td>${sol(totales.total)}</td><td colspan="3"></td></tr></tfoot>`
        : `<tfoot><tr><th scope="row" colspan="3">Total en la carga</th><td class="crm-ec-minimo">${sol(totales.minimo)}</td><td>${sol(totales.total)}</td><td colspan="4"></td></tr></tfoot>`;
    const encabezado = desgloseVista
        ? `<th scope="col">Capital</th><th scope="col">Seguro</th><th scope="col">Intereses, moras<small>y gastos</small></th><th scope="col">Total cuota</th><th scope="col">Acumulado<small>total</small></th>`
        : `<th scope="col" class="crm-ec-minimo">Capital + seguro<small>mínimo a cobrar</small></th><th scope="col">Total cuota<small>con intereses y gastos</small></th><th scope="col" class="crm-ec-minimo">Acumulado<small>capital + seguro</small></th><th scope="col">Acumulado<small>total</small></th>`;
    const ok = valor => valor ? "is-ok" : "is-no";
    const conciliacion = `<div class="crm-ec-conciliacion" aria-label="Conciliación con la asignación">
        ${tieneValor(conc.cuotas_vencidas) ? `<span class="${ok(conc.completo)}"><i aria-hidden="true">${conc.completo ? "✓" : "!"}</i>Cuotas en la carga: ${h(format(conc.cuotas_en_sac))} de ${h(format(conc.cuotas_vencidas))} vencidas</span>` : ""}
        ${tieneValor(conc.capital_vencido) ? `<span class="${ok(conc.cuadra_capital)}"><i aria-hidden="true">${conc.cuadra_capital ? "✓" : "!"}</i>Capital de estas cuotas ${h(money(conc.suma_capital_cuotas))} ${conc.cuadra_capital ? "=" : "vs."} capital vencido ${h(money(conc.capital_vencido))}${conc.cuadra_capital ? "" : ` (diferencia ${h(money(conc.diferencia_capital))})`}</span>` : ""}
    </div>`;
    const observaciones = (ec.advertencias || []).filter(texto => !faltan || !/cuotas vencidas: lo que debe/.test(texto));
    const leyenda = `<footer class="crm-cronograma-leyenda crm-ec-leyenda">
        <span class="crm-leyenda-item"><i class="rango-0"></i>Cuota más antigua</span>
        <span class="crm-leyenda-item"><i class="rango-1"></i>Siguiente</span>
        <span class="crm-leyenda-item"><i class="rango-2"></i>Subsiguiente</span>
        <span>Toca una fila para ver cuánto paga si cubre hasta esa cuota y con cuántos días de atraso queda.</span>
        ${filas.some(f => f.fecha_estimada) ? `<span>≈ Fecha estimada: la carga solo trae el vencimiento de la cuota más antigua; las siguientes se proyectan cada ${h(format(ec.meses_entre_cuotas_estimado))} mes (por confirmar).</span>` : ""}
        <span>Capital + seguro es el piso de cobro: el seguro va sí o sí; cobrar ese mínimo requiere aprobación de la sectorista y por debajo se escala. Intereses, moras y gastos = CT k2 a k5 (detalle en Desglose y al pasar el cursor). Montos redondeados hacia arriba al sol.</span>
        ${seguroAjustado ? `<span>El seguro se toma de la asignación cuando es mayor que el de la carga SAC (la carga no trae todo el seguro pendiente). * = seguro según la carga; puede faltar seguro pendiente.</span>` : ""}
    </footer>`;
    return `${resumen}${aviso}
        <section class="crm-ec-panel" aria-label="Cuotas vencidas">
            <table class="crm-ec-tabla">
                <thead><tr><th scope="col" class="crm-ec-izq">Cuota</th><th scope="col" class="crm-ec-izq">Vence</th><th scope="col">Días vencida</th>${encabezado}<th scope="col">Con campaña<small>pago total hasta esa cuota</small></th><th scope="col">Si paga hasta aquí<small>queda con</small></th></tr></thead>
                <tbody>${filasHtml}${faltantesHtml}</tbody>${pie}
            </table>
        </section>
        ${conciliacion}
        ${observaciones.length ? `<ul class="crm-ec-observaciones">${observaciones.map(texto => `<li>${h(texto)}</li>`).join("")}</ul>` : ""}
        ${leyenda}`;
}

// Campañas de la asignación (compartamos_individual / compartamos_ccm) y lo que se cobra en cada una.
// Regla (Hardy, 11/11/2026; verificada con el cronograma del banco), calculada en el backend:
//   "X% Capital" -> capital de las k cuotas x (100 - X)% (= Campaña Final k Cuota)
//   "100% Intereses" -> capital + seguro (CT k1) · "Sin Campania" -> cuota completa. Solo cuentan cuotas vencidas.
// El monto es por todas las cuotas hasta esa fila, no solo por la de la fila: con 2 o más se dice cuáles incluye.
function celdaCobroCampanaCRM(cobro, incluidas = []) {
    if (!cobro || !tieneValor(cobro.monto)) return "—";
    const juntas = incluidas.length > 1 ? `<small class="crm-ec-juntas">por las cuotas ${h(listaCuotasCRM(incluidas))} juntas</small>` : "";
    if (cobro.es_cancelacion) return `<b>S/ ${montoEntero(montoArriba(cobro.monto))}</b><small>Cancelación${tieneValor(cobro.porcentaje) ? ` ${h(cobro.porcentaje)}` : ""}</small>${juntas}`;
    const etiqueta = cobro.tipo === "SIN_CAMPANA" ? "Sin campaña" : (cobro.porcentaje || cobro.regla);
    return `<b>S/ ${montoEntero(montoArriba(cobro.monto))}</b><small>${h(etiqueta)}</small>${juntas}`;
}

function cifraCobroEstadoCuentaCRM(cifra, sel, ec, filas = []) {
    const queda = (ec.simulacion_disponible && textoQuedaConCRM(sel)) || `Días resultantes: no se pueden calcular. ${ec.simulacion_motivo || ""}`;
    const sol = valor => tieneValor(valor) ? `S/ ${montoEntero(valor)}` : "—";
    const referencias = `mínimo ${sol(sel.acumuladoMinimo)} · total ${sol(sel.acumuladoTotal)}`;
    const cobro = sel.cobro;
    const cancelacion = filas.find(fila => fila.cobro?.es_cancelacion && tieneValor(fila.cobro.monto));
    const paraCancelar = cancelacion && cancelacion !== sel
        ? `. Para cancelar todo el crédito (cuotas ${listaCuotasCRM(filas)}): S/ ${montoEntero(montoArriba(cancelacion.cobro.monto))}.` : "";
    // Paga todo lo que queda del crédito (Hardy, 22/12/2026): se cobra la cancelación, no la campaña de cuotas.
    if (cobro && cobro.es_cancelacion && tieneValor(cobro.monto)) {
        return cifra(`Cancelación del crédito${tieneValor(cobro.porcentaje) ? ` · ${cobro.porcentaje}` : ""}`, `S/ ${montoEntero(montoArriba(cobro.monto))}`, `${cobro.cuotas > 1 ? `Un solo pago por las cuotas ${listaCuotasCRM(filas)}` : "Es la última cuota"}: no aplica la campaña de cuota · sin campaña: ${referencias}. ${queda}`, "is-cobrar");
    }
    if (cobro && tieneValor(cobro.monto) && (cobro.tipo === "CAPITAL" || cobro.tipo === "INTERESES")) {
        return cifra(`A cobrar hasta la N.° ${format(sel.numero)} · ${cobro.porcentaje || cobro.regla}`, `S/ ${montoEntero(montoArriba(cobro.monto))}`, `${cobro.regla} · sin campaña: ${referencias}. ${queda}${paraCancelar}`, "is-cobrar");
    }
    return cifra(`Si paga hasta la N.° ${format(sel.numero)} · capital + seguro`, sol(sel.acumuladoMinimo), `Total con intereses: ${sol(sel.acumuladoTotal)}. ${queda}${paraCancelar}`, "is-cobrar");
}

function verificacionCampanaCRM(c) {
    if (c.coincide === true) return `<span class="crm-ec-verifica is-ok" title="Cálculo con la carga de hoy: ${attr(money(c.monto_calculado))}">✓ Coincide</span>`;
    if (c.coincide === false) {
        const otro = c.monto_fuente === "ASIGNACION" ? `Cálculo hoy: ${money(c.monto_calculado)}` : `Asignación: ${money(c.monto_asignacion)}`;
        const fuente = c.monto_fuente === "ASIGNACION" ? "asignación" : "cálculo de hoy";
        return `<span class="crm-ec-verifica is-no" title="Asignación ${attr(money(c.monto_asignacion))} · cálculo con la carga de hoy ${attr(money(c.monto_calculado))}. Se cobra el mayor.">! Se cobra el mayor (${h(fuente)})<small>${h(otro)}</small></span>`;
    }
    if (c.tipo === "SIN_CAMPANA" && tieneValor(c.monto_calculado)) return `<span class="crm-ec-verifica">Calculado con la carga de hoy</span>`;
    return "—";
}

function renderEstadoCuentaCampanasCRM(item, ec) {
    const campanas = ec.campanas || {};
    const sol = valor => valor === null || valor === undefined ? "—" : `S/ ${montoEntero(montoArriba(valor))}`;
    const montoCelda = c => tieneValor(c.monto) ? `<b>${sol(c.monto)}</b>` : "—";
    const filasHtml = (campanas.cuotas || []).map(c => {
        const noAplica = c.aplica === false;
        return `<tr class="${noAplica ? "crm-ec-no-aplica" : ""}"><td data-label="Campaña">Campaña ${h(c.cuotas)} cuota${c.cuotas === 1 ? "" : "s"}<span>Camp${h(c.cuotas)}Cuota%</span></td>
            <td data-label="Condición">${tieneValor(c.porcentaje) ? h(c.porcentaje) : "—"}</td>
            <td data-label="Qué se cobra">${h(c.regla || "—")}</td>
            <td class="numero" data-label="A cobrar"${tieneValor(c.monto) ? ` title="${attr(money(c.monto))}"` : ""}>${noAplica ? `<span class="crm-ec-motivo">${h(c.motivo)}</span>` : montoCelda(c)}</td>
            <td data-label="Verificación">${noAplica ? "—" : verificacionCampanaCRM(c)}</td></tr>`;
    }).join("");
    const cancel = campanas.cancelacion || {};
    const filaCancel = `<tr class="crm-ec-cancelacion"><td data-label="Campaña">Cancelación<span>Todo el crédito · Cancelación%</span></td>
        <td data-label="Condición">${tieneValor(cancel.porcentaje) ? h(cancel.porcentaje) : "—"}</td>
        <td data-label="Qué se cobra">${h(cancel.regla || "—")}${tieneValor(cancel.base_capital) ? `<span>Saldo capital ${h(money(cancel.base_capital))}</span>` : ""}</td>
        <td class="numero" data-label="A cobrar"${tieneValor(cancel.monto) ? ` title="${attr(money(cancel.monto))}"` : ""}>${montoCelda(cancel)}</td>
        <td data-label="Verificación">${verificacionCampanaCRM(cancel)}</td></tr>`;
    return `<ul class="crm-cuadros-nota">
            <li><b>X% Capital:</b> se cobra solo el capital de esas cuotas con el descuento (es el monto “Campaña Final” de la asignación).</li>
            <li><b>100% Intereses:</b> se cobra capital + seguro; se condonan intereses y moras. <b>Sin Campania:</b> se cobra la cuota completa.</li>
            <li>La campaña de k cuotas cuenta solo las cuotas <b>vencidas</b>, empezando por la más antigua.</li>
            <li><b>Cierre del crédito:</b> si paga todas las cuotas que le quedan (o solo debe la última), se cobra la <b>cancelación</b>. Si paga solo una parte, aplica la campaña de esas cuotas.</li>
            <li>Si el monto de la asignación no coincide con el cálculo sobre la carga de hoy, <b>se cobra el mayor</b> y se marca “!” (la asignación puede incluir seguros pendientes que la carga no trae). Montos redondeados hacia arriba al sol; el exacto aparece al pasar el cursor.</li>
            <li><b>Por confirmar con Compartamos:</b> condiciones de cada campaña (fecha límite, pago único).</li>
        </ul>
        ${campanas.disponible ? "" : `<div class="crm-modal-aviso crm-ec-aviso"><strong>Esta operación no tiene campañas en la asignación.</strong><span>Se cobra según el estado de cuenta.</span></div>`}
        <section class="crm-cuadro"><div class="cuentas-tabla-scroll"><table class="crm-cuadro-tabla crm-ec-campanas">
            <thead><tr><th scope="col">Campaña</th><th scope="col">Condición</th><th scope="col">Qué se cobra</th><th scope="col" class="numero">A cobrar</th><th scope="col">Verificación</th></tr></thead>
            <tbody>${filasHtml}${filaCancel}</tbody>
        </table></div></section>`;
}

function renderCampanasGrupoCRM(campanas = {}) {
    if (!campanas.disponible) return "";
    return `<section class="crm-operativo-card"><span class="section-kicker">Solo lectura</span><h3>Campañas y excepciones</h3><p class="crm-card-note">Valores entregados por la asignación. No se generan propuestas automáticas.</p></section>`;
}

function seleccionarOperacion(index) {
    const data = window._consultaCompartamosCRM;
    const item = data?.operaciones?.[Number(index)];
    const host = document.getElementById("detalleOperacionSeleccionada");
    if (!item || !host) return;
    window._indiceOperacionSeleccionada = Number(index);
    actualizarSeleccionTabla(Number(index));
    const envoltorio = document.getElementById("detalleOperacionWrap");
    if (envoltorio) {
        envoltorio.open = true;
        const resumen = document.getElementById("detalleOperacionResumen");
        if (resumen) resumen.textContent = `Detalle de la operación ${item.operacion ?? ""}`;
    }
    host.classList.remove("is-visible");
    host.innerHTML = renderDetalleOperacionCRM(item);
    requestAnimationFrame(() => host.classList.add("is-visible"));
    const rect = host.getBoundingClientRect();
    if (rect.top < 0 || rect.top > window.innerHeight * .82) host.scrollIntoView({ behavior: reducirMovimiento() ? "auto" : "smooth", block: "start" });
}

function actualizarSeleccionTabla(index) {
    document.querySelectorAll(".cuenta-fila[data-cuenta-index]").forEach(fila => {
        const seleccionada = Number(fila.dataset.cuentaIndex) === index;
        fila.classList.toggle("is-selected", seleccionada);
        fila.querySelectorAll("[data-seleccionar-operacion]").forEach(control => control.setAttribute("aria-current", String(seleccionada)));
    });
}

function navegarEntidadCRM(valor) {
    if (!tieneValor(valor)) return;
    window._historialConsultaCompartamos = window._historialConsultaCompartamos || [];
    const actual = document.getElementById("valor")?.value?.trim();
    if (actual && actual !== valor) window._historialConsultaCompartamos.push(actual);
    const input = document.getElementById("valor");
    if (input) input.value = valor;
    buscar();
}

function volverEntidadCRM() {
    const historial = window._historialConsultaCompartamos || [];
    const valor = historial.pop();
    if (!valor) return;
    const input = document.getElementById("valor");
    if (input) input.value = valor;
    buscar();
}

function renderRegresoContextual() {
    const historial = window._historialConsultaCompartamos || [];
    return historial.length ? `<button class="crm-back-button" type="button" data-volver-entidad>← Volver a la consulta anterior</button>` : "";
}

function renderAdvertenciasFuentes(data) {
    const advertencias = data.advertencias || [];
    return advertencias.length ? `<aside class="crm-source-warning"><strong>Fuentes parcialmente disponibles</strong><span>${advertencias.map(h).join(" ")}</span></aside>` : "";
}

function renderHistorialGestion(items) {
    return `<div class="crm-historial">${items.map(item => `<div><time>${h(formatFecha(item.fecha))}${item.hora ? ` · ${h(item.hora)}` : ""}</time><strong>${h(item.resultado || item.gestion)}</strong><span>${h(item.agente)}${item.canal ? ` · ${h(item.canal)}` : ""}</span></div>`).join("")}</div>`;
}

function renderGrupoDetalle(titulo, items, nota = "") {
    if (!items.length) return "";
    return `<section class="crm-detalle-grupo"><header><h4>${h(titulo)}</h4>${nota ? `<small>${h(nota)}</small>` : ""}</header><div class="detalle-operacion-grid">${items.map(([label, value]) => detalleDato(label, value)).join("")}</div></section>`;
}

function itemsDisponibles(items) { return items.filter(([, value]) => tieneValor(value)); }
function moneyDato(value) { return tieneValor(value) ? money(value) : null; }
function fechaDato(value) { return tieneValor(value) ? formatFecha(value) : null; }

function encabezadoBloque(kicker, titulo, id) { return `<header class="crm-card-header"><span class="section-kicker">${h(kicker)}</span><h3 id="${attr(id)}">${h(titulo)}</h3></header>`; }
function miniDato(label, value) { return tieneValor(value) ? `<div><span>${h(label)}</span><strong>${h(value)}</strong></div>` : ""; }
function claseSegmentacionCRM(valor) {
    const k = String(valor ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase();
    return ["verde", "ambar", "rojo"].includes(k) ? `crm-seg crm-seg-${k}` : "";
}
function pildoraCalificacionCRM(entidad) {
    const valor = entidad?.calificacion;
    if (!tieneValor(valor)) return `<span class="crm-pill crm-pill-neutra">${h(valor)}</span>`;
    const clase = entidad.tipo_calificacion === "Segmentación" ? claseSegmentacionCRM(valor) : "";
    return clase ? `<span class="${clase}">${h(valor)}</span>` : `<span class="crm-pill crm-pill-neutra">${h(valor)}</span>`;
}
function claseCarteraCRM(cartera) {
    const k = String(cartera ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z]+/g, "-").replace(/^-|-$/g, "");
    return k ? `crm-cartera crm-cartera-${k}` : "crm-cartera";
}
function celdaCalificacionOperacionCRM(item) {
    if (!tieneValor(item?.calificacion)) return "—";
    const cartera = tieneValor(item.cartera_calificacion) ? `<span class="${claseCarteraCRM(item.cartera_calificacion)}">${h(item.cartera_calificacion)}</span>` : "";
    return `<div class="crm-cal-celda">${pildoraCalificacionCRM(item)}${cartera}</div>`;
}
function carteraCalificacionTextoCRM(entidad) {
    return tieneValor(entidad?.cartera_calificacion) ? `<span class="${claseCarteraCRM(entidad.cartera_calificacion)}">${h(entidad.cartera_calificacion)}</span>` : "";
}
function estadoCalificacionCRM(entidad) {
    const tipo = entidad?.tipo_calificacion || "Calificación";
    if (tipo === "Segmentación" && tieneValor(entidad?.calificacion)) {
        return `<div><span>${h(tipo)}</span><strong>${pildoraCalificacionCRM(entidad)}</strong>${carteraCalificacionTextoCRM(entidad)}</div>`;
    }
    return tieneValor(entidad?.calificacion)
        ? `<div><span>${h(tipo)}</span><strong>${h(entidad.calificacion)}</strong>${carteraCalificacionTextoCRM(entidad)}</div>`
        : estadoDestacado(tipo, entidad?.calificacion);
}
function estadoDestacado(label, value) { return `<div><span>${h(label)}</span><strong>${h(value)}</strong></div>`; }
function datoLinea(label, value) { return tieneValor(value) ? `<span><b>${h(label)}</b>${h(value)}</span>` : ""; }
function detalleDato(label, value) { return `<div class="cuenta-detalle-item"><span>${h(label)}</span><strong>${h(value)}</strong></div>`; }
function booleanoTexto(value) { return value === true ? "Sí" : value === false ? "No" : null; }

function cabeceraTabla(titulo, cantidad, ayuda, id) {
    return `<header class="cuentas-tabla-cabecera"><div><span class="section-kicker">Vista operativa</span><h3 id="${attr(id)}">${h(titulo)} (${h(cantidad)})</h3><p>${h(ayuda)}</p></div></header>`;
}

function limpiarBusqueda() {
    window._consultaCompartamosCRM = null;
    window._clientes = [];
    window._modoConsulta = null;
    window._indiceOperacionSeleccionada = null;
    window._historialConsultaCompartamos = [];
    const valor = document.getElementById("valor");
    if (valor) { valor.value = ""; valor.focus(); }
    const loader = document.getElementById("loader");
    if (loader) loader.style.display = "none";
    const resultado = document.getElementById("resultado");
    if (resultado) resultado.innerHTML = `<div class="clientes-empty"><strong>Realiza una búsqueda para empezar.</strong><span>Los resultados aparecerán aquí con la información conectada de asignación y cobranza.</span></div>`;
}

function tieneValor(value) { return value !== undefined && value !== null && String(value).trim() !== ""; }
function numeroValido(value) { if (!tieneValor(value)) return null; const numero = Number(String(value).replace(/,/g, "")); return Number.isFinite(numero) ? numero : null; }
function format(value) { const numero = numeroValido(value); return numero === null ? "—" : new Intl.NumberFormat("es-PE").format(numero); }
function money(value) { const numero = numeroValido(value); return numero === null ? "—" : `S/ ${new Intl.NumberFormat("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(numero)}`; }
function formatFecha(value) { if (!tieneValor(value)) return "—"; const raw = String(value).trim().replace(/^(\d{8})\.0+$/, "$1"); if (/^\d{4}-\d{2}-\d{2}/.test(raw)) { const [year, month, day] = raw.slice(0, 10).split("-"); return `${day}/${month}/${year}`; } if (/^\d{8}$/.test(raw)) return `${raw.slice(6, 8)}/${raw.slice(4, 6)}/${raw.slice(0, 4)}`; return raw; }
function safe(value) { return tieneValor(value) ? value : "—"; }
function h(value) { return String(safe(value)).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;"); }
function attr(value) { return h(value); }
function initials(value) { const parts = String(tieneValor(value) ? value : "CRM").trim().split(/\s+/).filter(Boolean).slice(0, 2); return parts.map(part => part[0]).join("").toUpperCase() || "CR"; }
function kpi(label, value, tono = "") { return `<div class="kpi${tono ? ` kpi-${tono}` : ""}"><span>${h(label)}</span><b>${h(value)}</b></div>`; }
function reducirMovimiento() { return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches; }

function configurarConsultaCompartamos() {
    const resultado = document.getElementById("resultado");
    if (!resultado) return;
    document.body.insertAdjacentHTML("beforeend", ayudaCalificacionesCRM());
    document.addEventListener("click", event => {
        const ayuda = event.target.closest?.("[data-ayuda-calif]");
        if (ayuda) alternarAyudaCalificacionesCRM(ayuda);
    });
    resultado.addEventListener("input", event => {
        const campo = event.target.closest?.("[data-propuesta]");
        if (!campo) return;
        const clave = campo.dataset.propuesta;
        const posicion = campo.selectionStart;
        const estado = window._cronogramaEstado || {};
        cambiarCronogramaCRM({ propuestas: { ...(estado.propuestas || {}), [clave]: campo.value }, animar: false });
        const nuevo = document.querySelector(`[data-propuesta="${clave}"]`);
        if (nuevo) { nuevo.focus(); try { nuevo.setSelectionRange(posicion, posicion); } catch (e) { /* tipo sin selección */ } }
    });
    resultado.addEventListener("click", event => {
        const selector = event.target.closest("[data-seleccionar-operacion]");
        if (selector) { seleccionarOperacion(selector.dataset.seleccionarOperacion); return; }
        const buscarEntidad = event.target.closest("[data-buscar-entidad]");
        if (buscarEntidad) { navegarEntidadCRM(buscarEntidad.dataset.buscarEntidad); return; }
        if (event.target.closest("[data-volver-entidad]")) { volverEntidadCRM(); return; }
        const abrirCronograma = event.target.closest("[data-abrir-cronograma]");
        if (abrirCronograma) { abrirCronogramaCRM(abrirCronograma); return; }
        if (event.target.closest("[data-cerrar-cronograma]")) { cerrarCronogramaCRM(); return; }
        const tabCrono = event.target.closest("[data-crono-tab]");
        if (tabCrono) { cambiarCronogramaCRM({ tab: tabCrono.dataset.cronoTab }); return; }
        const modoCrono = event.target.closest("[data-crono-modo]");
        if (modoCrono && !modoCrono.disabled) { cambiarCronogramaCRM({ modo: modoCrono.dataset.cronoModo }); return; }
        if (event.target.closest("[data-abrir-documentos-grupo]:not([disabled])")) { abrirDocumentosGrupoCRM(); return; }
        if (event.target.id === "cronogramaModalCRM") { cerrarCronogramaCRM(); return; }
        const abrirEstadoCuenta = event.target.closest("[data-abrir-estado-cuenta]");
        if (abrirEstadoCuenta) { abrirEstadoCuentaCRM(abrirEstadoCuenta.dataset.abrirEstadoCuenta, abrirEstadoCuenta); return; }
        if (event.target.closest("[data-cerrar-estado-cuenta]") || event.target.id === "estadoCuentaModalCRM") { cerrarEstadoCuentaCRM(); return; }
        const tabEstadoCuenta = event.target.closest("[data-ec-tab]");
        if (tabEstadoCuenta) { cambiarEstadoCuentaCRM({ tab: tabEstadoCuenta.dataset.ecTab }); return; }
        const vistaEstadoCuenta = event.target.closest("[data-ec-vista]");
        if (vistaEstadoCuenta) { cambiarEstadoCuentaCRM({ vista: vistaEstadoCuenta.dataset.ecVista }); return; }
        const filaEstadoCuenta = event.target.closest("[data-ec-hasta]");
        if (filaEstadoCuenta) { cambiarEstadoCuentaCRM({ hasta: Number(filaEstadoCuenta.dataset.ecHasta) }); return; }
        const fila = event.target.closest("[data-cuenta-index]");
        if (fila && !event.target.closest("a, button, input, select, textarea")) seleccionarOperacion(fila.dataset.cuentaIndex);
    });
    // Estado de cuenta: Enter o espacio sobre una fila equivale a tocarla.
    resultado.addEventListener("keydown", event => {
        const fila = event.target.closest?.("[data-ec-hasta]");
        if (!fila || (event.key !== "Enter" && event.key !== " ")) return;
        event.preventDefault();
        const indice = fila.dataset.ecHasta;
        cambiarEstadoCuentaCRM({ hasta: Number(indice) });
        document.querySelector(`#estadoCuentaModalCRM [data-ec-hasta="${indice}"]`)?.focus();
    });
}

window.addEventListener("DOMContentLoaded", configurarConsultaCompartamos);
