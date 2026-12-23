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
        assert.match(html, /0\.175<\/td><td>0\.18/);
        assert.match(html, /3500\.175<\/td><td>3500\.18/);
    }
}

// Tras un PDF real, volver al borrador debe restaurar los márgenes de la hoja (propias conserva su PDF).
const clases = new Set();
elementos.documentoPreview = {
    classList: {remove: (...nombres) => nombres.forEach(nombre => clases.delete(nombre)), add: nombre => clases.add(nombre)},
    querySelector: () => null,
};
context.document.querySelector = () => null;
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

console.log("Correos de carteras vigentes y asuntos CSM/IND: OK");
