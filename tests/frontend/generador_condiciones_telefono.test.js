"use strict";
// Generador (08/12/2026, Hardy): condiciones de teléfono en «Gestión teléfono», «Teléfono nuevo» como 0/1,
// «Gestionado hoy» fuera de las bases usuales y botón de seguimientos caídos (mes + históricos).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const js = fs.readFileSync(path.resolve(__dirname, "../../frontend/js/score_telefonico.js"), "utf8");

const contexto = vm.createContext({
    location: { protocol: "http:", hostname: "localhost" },
    document: { getElementById: () => ({ classList: { add() {}, remove() {}, contains() { return false; } } }),
                addEventListener() {}, body: { classList: { add() {}, remove() {} } } },
    console, Set, Map, Date, setTimeout() {}, clearTimeout() {},
});
vm.runInContext(js, contexto);
const ver = expr => JSON.parse(JSON.stringify(vm.runInContext(expr, contexto)) ?? "null");

// Pestañas: la de teléfono recibe las condiciones de nivel teléfono
assert.ok(ver(`PESTANAS.find(p => p.clave === "GESTION_TELEFONO").grupos.includes("CONDICION_TELEFONO")`));
ver(`estado.catalogo = { condiciones: [
    { Codigo: "CEF_HOY", nivel: "CLIENTE", etiqueta: "Contacto directo hoy" },
    { Codigo: "GESTIONADO_HOY", nivel: "CLIENTE", etiqueta: "Gestionado hoy" },
    { Codigo: "EQUIVOCADO_HOY", nivel: "TELEFONO", etiqueta: "Equivocado hoy" },
    { Codigo: "ENVIADO_HOY", nivel: "TELEFONO", etiqueta: "Ya enviado hoy" },
    { Codigo: "TELEFONO_NUEVO_MES", nivel: "TELEFONO", etiqueta: "Teléfono nuevo en el mes" },
] }`);
assert.deepEqual(ver(`condicionesDe("GESTION_CLIENTE", false).map(c => c.Codigo)`), ["CEF_HOY", "GESTIONADO_HOY"]);
assert.deepEqual(ver(`condicionesDe("GESTION_TELEFONO", false).map(c => c.Codigo)`), ["EQUIVOCADO_HOY", "ENVIADO_HOY"]);
assert.deepEqual(ver(`condicionesDe("GESTION_TELEFONO", true).map(c => c.Codigo)`), ["TELEFONO_NUEVO_MES"]);
assert.deepEqual(ver(`condicionesDe("GESTION_CLIENTE", true).map(c => c.Codigo)`), []);

// 0/1: 1 = solo nuevos, 0 = sin nuevos, los dos = no filtra
assert.deepEqual(ver("MODO_BINARIO.SOLO"), ["1"]);
assert.deepEqual(ver("MODO_BINARIO.QUITAR"), ["0"]);
assert.deepEqual(ver("MODO_BINARIO.INDIFERENTE"), ["1", "0"]);
const tile = ver(`htmlTileBinaria(estado.catalogo.condiciones[4])`);
assert.match(tile, /data-bin="1"/);
assert.match(tile, /data-bin="0"/);
assert.doesNotMatch(tile, /data-condicion=/);   // sin botones Quitar/Solo/Indiferente

// «Gestionado hoy» no lo activa ninguna base usual
assert.equal(ver(`"GESTIONADO_HOY" in CONDICIONES_USUALES`), false);
assert.equal(ver(`PLANTILLAS.some(p => p.condiciones && "GESTIONADO_HOY" in p.condiciones)`), false);

// Seguimientos caídos (mes + históricos) = unión exacta: CAÍDO sin filtrar el mes del seguimiento
const seg = ver(`PLANTILLAS.find(p => p.id === "SEG_CAIDO_TODOS")`);
assert.ok(seg);
assert.deepEqual(seg.filtros.find(f => f.campo === "SEGUIMIENTO_ACTUAL").solo, ["CAÍDO"]);
assert.equal(seg.filtros.some(f => f.campo === "SEGUIMIENTO_MES"), false);
const hist = ver(`PLANTILLAS.find(p => p.id === "SEG_CAIDO_HIST")`);
assert.deepEqual(seg.filtros.filter(f => f.campo !== "SEGUIMIENTO_MES").map(f => f.campo),
                 hist.filtros.filter(f => f.campo !== "SEGUIMIENTO_MES").map(f => f.campo));
console.log("Condiciones de teléfono y bases usuales: OK");

// PDP caídas (mes + históricas) = unión exacta, con el campo PDP_CAIDA de la fase 24
const pdp = ver(`PLANTILLAS.find(p => p.id === "PDP_CAIDA_TODAS")`);
assert.ok(pdp);
assert.deepEqual(pdp.filtros.find(f => f.campo === "PDP_CAIDA").solo, ["DEL MES", "HISTÓRICA"]);
assert.equal(pdp.filtros.some(f => f.campo === "ESTADO_PDP" || f.campo === "PDP_ANTERIOR"), false);
const pdpHist = ver(`PLANTILLAS.find(p => p.id === "PDP_CAIDA_HIST")`);
assert.deepEqual(pdp.filtros.slice(1).map(f => f.campo), pdpHist.filtros.slice(2).map(f => f.campo));
console.log("PDP caídas (mes + hist.): OK");
