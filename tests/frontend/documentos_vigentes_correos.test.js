"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "..", "..", "frontend", "js", "documentos.js"), "utf8");
let cartera = "133";
let tipo = "compromiso_cuota_individual";
const elementos = {cancelacion: {value: "450"}, cuotasIndividual: {value: "1"}};
const context = vm.createContext({
    window: {location: {protocol: "http:", hostname: "localhost"}},
    document: {
        addEventListener() {},
        getElementById(id) {
            if (id === "documentoCartera") return {value: cartera};
            if (id === "documentoTipo") return {value: tipo};
            return elementos[id] || null;
        },
    },
});
vm.runInContext(source, context);
vm.runInContext(`
    documentoSeleccionado = {
        NomCliente: "CLIENTE PRUEBA", Operacion: "21201555", CodigoGrupo: "341738",
        CodCreGrupal: "21201544", NomGrupo: "GRUPO PRUEBA", UltCuotaAtrasada: 8,
    };
    agenciaDestinoCastigo = () => ({nombre: "PUENTE PIEDRA", gerente: "", correoGa: "agencia@compartamos.pe", correoAgencia: ""});
    var ccOriginal = ccAgenciaOrigenCastigo;
    ccAgenciaOrigenCastigo = () => "";
    textoDesdeHtml = () => "";
    obtenerEncargadoPreview = () => ({nombre: "ENCARGADO"});
    totalPagoGrupo = () => 450;
    tablaDetalleGrupoCorreo = () => "";
`, context);

const correo = funcion => vm.runInContext(`${funcion}()`, context);
const supervisorCastigo = "supervisor4.compartamos@biznescob.com.pe";
const supervisorGrupal = "supervisor2.compartamos@biznescob.pe";
const supervisorIndividual = "supervisor3.compartamos@biznescob.pe";

let resultado = correo("correoCuotaIndividual");
assert.match(resultado.asunto, /^CSM_VIGENTE_CAMPAÑA_CUOTAS_/);
assert.match(resultado.destinatarios, new RegExp(supervisorGrupal));
assert.doesNotMatch(resultado.destinatarios, new RegExp(supervisorCastigo));

tipo = "transaccion_cancelacion";
resultado = correo("correoCancelacionIndividual");
assert.match(resultado.asunto, /^MITIGACION_CSM_CANCELACION_/);
assert.match(resultado.destinatarios, new RegExp(supervisorGrupal));

tipo = "cancelacion_grupal";
resultado = correo("correoCancelacionGrupal");
assert.match(resultado.asunto, /_CSM_/);
assert.match(resultado.destinatarios, new RegExp(supervisorGrupal));

tipo = "compromiso_cuota_grupal";
resultado = correo("correoCuotaGrupal");
assert.match(resultado.asunto, /_CSM_/);
assert.match(resultado.destinatarios, new RegExp(supervisorGrupal));

for (const id of ["126", "128"]) {
    cartera = id;
    tipo = "vigente_individual_cuota";
    resultado = correo("correoCuotaIndividual");
    assert.match(resultado.asunto, /^IND_VIGENTE_CAMPAÑA_CUOTAS_/);
    assert.match(resultado.destinatarios, new RegExp(supervisorIndividual));
    assert.doesNotMatch(resultado.destinatarios, new RegExp(supervisorCastigo));
    tipo = "vigente_individual_cancelacion";
    resultado = correo("correoCancelacionIndividual");
    assert.match(resultado.destinatarios, new RegExp(supervisorIndividual));
}

const destinatariosCastigo = () => vm.runInContext("destinatariosCastigo({correoGa: '', correoAgencia: ''})", context);
const supervisorCastigoIndividual = /supervisor\.compartamos@biznescob\.pe/;

cartera = "124";
assert.match(destinatariosCastigo(), supervisorCastigoIndividual);
assert.doesNotMatch(destinatariosCastigo(), new RegExp(supervisorCastigo));

cartera = "144";
assert.match(destinatariosCastigo(), new RegExp(supervisorCastigo));
assert.doesNotMatch(destinatariosCastigo(), supervisorCastigoIndividual);
// ITF: cuadro al final del correo en vigente individual, CCM y convenios por integrante del grupal, desde S/ 1000.
const casosItf = [
    ["126", "vigente_individual_cancelacion", "correoCancelacionIndividual", true],
    ["126", "vigente_individual_cuota", "correoCuotaIndividual", true],
    ["128", "ccm_cancelacion", "correoCancelacionIndividual", true],
    ["128", "ccm_cuota", "correoCuotaIndividual", true],
    ["133", "transaccion_cancelacion", "correoCancelacionIndividual", true],
    ["133", "compromiso_cuota_individual", "correoCuotaIndividual", true],
];
for (const [id, documento, funcion, llevaItf] of casosItf) {
    cartera = id;
    tipo = documento;
    elementos.cancelacion.value = "999.99";
    assert.doesNotMatch(correo(funcion).html, /ITF APLICADO/);
    elementos.cancelacion.value = "3500";
    const html = correo(funcion).html;
    assert.equal(html.includes("ITF APLICADO"), llevaItf);
    if (llevaItf) {
        assert.ok(html.indexOf("ITF APLICADO") > html.indexOf("Sustento"));
        assert.match(html, /0\.175<\/td><td>0\.20/);
        assert.match(html, /3500\.175<\/td><td>3500\.20/);
    }
}

// ITF del grupo completo: sobre el total. Redondeo a décimas.
vm.runInContext("totalPagoGrupo = () => 1300", context);
for (const funcion of ["correoCancelacionGrupal", "correoCuotaGrupal"]) {
    assert.match(correo(funcion).html, /0\.065<\/td><td>0\.10</);
    assert.match(correo(funcion).html, /1300\.065<\/td><td>1300\.10</);
}
const itf = monto => vm.runInContext(`tablaItfCorreo(${monto})`, context);
assert.match(itf(3000), /0\.150<\/td><td>0\.20</);
assert.equal(itf(999.99), "");

// Castigo fraccionado: 2000 en 4 pagos de 500 lleva ITF por el total.
elementos.modalidadCastigo = {value: "cuotas"};
elementos.cuotasCastigo = {value: "4"};
elementos.cancelacion.value = "2000";
elementos.cuotaPagoCastigo = {value: "500"};
context.document.querySelector = () => null;
cartera = "124";
tipo = "castigo_individual_compromiso";
assert.match(correo("correoCastigoConvenioCompromiso").html, /2000\.100<\/td><td>2000\.10</);

// Campaña: el monto exacto se acepta, uno menor exige Excepción.
elementos.excepcionDocumento = {checked: false};
cartera = "133";
tipo = "transaccion_cancelacion";
const payload = () => vm.runInContext('construirPayloadGeneracion("pdf", true)', context);
vm.runInContext("documentoSeleccionado.MtoCancelacionCliente = 1299.996", context);
elementos.cancelacion.value = vm.runInContext("montoCampaniaSugerido(1299.996)", context);
assert.equal(elementos.cancelacion.value, "1300.00");
assert.equal(payload().cancelacion, 1300);
elementos.cancelacion.value = "1299.99";
assert.equal(payload(), null);
elementos.excepcionDocumento.checked = true;
assert.equal(payload().cancelacion, 1299.99);
assert.equal(vm.runInContext("montoCampaniaSugerido(0)", context), "");

// Grupal vigente: la agencia destino define destinatarios y la de origen va en copia.
cartera = "133";
elementos.cancelacion.value = "450";
vm.runInContext(`
    documentoSeleccionado.NomOficina = "CHULUCANAS";
    agenciasDestinoCastigo = [{agencia: "AGENCIA CHULUCANAS", correo_ga: "ga.origen@compartamos.pe", correo_agencia: "origen@compartamos.pe"}];
    agenciaDestinoCastigo = () => ({nombre: "AGENCIA PIURA", gerente: "GERENTE PIURA", correoGa: "ga.destino@compartamos.pe", correoAgencia: "destino@compartamos.pe"});
    ccAgenciaOrigenCastigo = ccOriginal;
`, context);
for (const [documento, funcion] of [
    ["transaccion_cancelacion", "correoCancelacionIndividual"],
    ["compromiso_cuota_individual", "correoCuotaIndividual"],
    ["cancelacion_grupal", "correoCancelacionGrupal"],
    ["compromiso_cuota_grupal", "correoCuotaGrupal"],
    ["correo_pago_directo_cancelacion", "correoPagoDirectoAgencia"],
    ["correo_pago_directo_cuota", "correoPagoDirectoAgencia"],
]) {
    tipo = documento;
    assert.ok(vm.runInContext("requiereAgenciaDestino()", context), documento);
    const enviado = correo(funcion);
    assert.match(enviado.destinatarios, /ga\.destino@.*destino@.*supervisor2\.compartamos@biznescob\.pe/, documento);
    assert.doesNotMatch(enviado.destinatarios, /origen@/, documento);
    assert.match(enviado.cc, /ga\.origen@.*origen@/, documento);
    assert.match(enviado.html, /agencia PIURA/i, documento);
}

// Tras un PDF real, volver al borrador debe restaurar los márgenes de la hoja (propias conserva su PDF).
const clases = new Set();
elementos.documentoPreview = {
    classList: {remove: (...nombres) => nombres.forEach(nombre => clases.delete(nombre)), add: nombre => clases.add(nombre)},
    querySelector: () => null,
};
context.document.querySelector = () => null;
context.document.querySelectorAll = () => [];
vm.runInContext(`
    pintarPreviewIndividual = pintarPreviewCuotaIndividual = pintarPreviewGrupal = () => {};
    pintarPreviewCorreo = programarPreviewReal = () => {};
`, context);
for (const documento of ["transaccion_cancelacion", "compromiso_cuota_individual", "cancelacion_grupal"]) {
    tipo = documento;
    clases.add("documentos-preview-real");
    vm.runInContext("pintarPreviewDocumento()", context);
    assert.ok(!clases.has("documentos-preview-real"), documento);
}

// Monto a cancelar mayor a la deuda total: bloquea la cancelación; igual a la deuda se permite; las cuotas no aplican.
const excesos = () => vm.runInContext("excesosSobreDeuda().length", context);
vm.runInContext("documentoSeleccionado.DeudaTotal = 2000", context);
elementos.excepcionDocumento.checked = true;
elementos.modalidadCastigo.value = "un_pago";
for (const documento of ["transaccion_cancelacion", "vigente_individual_cancelacion", "ccm_cancelacion", "castigo_individual_convenio", "correo_pago_directo_cancelacion"]) {
    tipo = documento;
    elementos.cancelacion.value = "2000";
    assert.equal(excesos(), 0, documento);
    elementos.cancelacion.value = "2000.01";
    assert.equal(excesos(), 1, documento);
}
for (const documento of ["compromiso_cuota_individual", "vigente_individual_cuota", "ccm_cuota", "correo_pago_directo_cuota"]) {
    tipo = documento;
    assert.equal(excesos(), 0, documento);
}
tipo = "transaccion_cancelacion";
vm.runInContext("documentoSeleccionado.DeudaTotal = null", context);
assert.equal(excesos(), 0, "sin deuda total no se bloquea");

// Contención grupal: el monto del banco cubre 2 cuotas; no se puede cobrar completo por una sola.
const contencion = {"estado": "CAMPANA", "monto": 153.9, "cuotas": 2, "descuento": 45.0, "numeros": [5, 6], "detalle": [{"numero": 5, "capital": 10.56, "total": 12.99, "pago": 5.81}, {"numero": 6, "capital": 269.25, "total": 369.36, "pago": 148.09}], "propuestas": [{"cuotas": 1, "monto": 12.99, "total": 12.99, "regla": "COMPLETA"}, {"cuotas": 2, "monto": 153.9, "total": 382.35, "regla": "CAMPANA"}, {"cuotas": 3, "monto": 307.03, "total": 739.89, "regla": "DESCUENTO"}]};
vm.runInContext(`Object.assign(documentoSeleccionado, {DeudaTotal: 1094.85, UltCuotaAtrasada: "5", CT1: 10.56, CT14: 2.02, CT15: 0.41,
    CT2: 269.25, CT21: 3.38, CT23: 25.37, CT24: 60.96, CT25: 10.40, Contencion: ${JSON.stringify(contencion)}})`, context);
tipo = "compromiso_cuota_individual";
cartera = "133";
elementos.excepcionDocumento.checked = false;
const minimoCuota = () => vm.runInContext("minimoCuotaDocumento(documentoSeleccionado)", context);
elementos.cuotasIndividual.value = "1";
assert.equal(minimoCuota(), 12.99);
elementos.cancelacion.value = "153.90";
assert.equal(excesos(), 1, "153.90 por una cuota se bloquea");
elementos.cancelacion.value = "12.99";
assert.equal(excesos(), 0);
elementos.cuotasIndividual.value = "2";
assert.equal(minimoCuota(), 153.9);
elementos.cancelacion.value = "153.90";
assert.equal(excesos(), 0);
assert.equal(payload().cuotas_individual, 2);
elementos.cancelacion.value = "100";
assert.equal(payload(), null, "menos que la contención exige Excepción");

console.log("Correos de carteras vigentes y asuntos CSM/IND: OK");
