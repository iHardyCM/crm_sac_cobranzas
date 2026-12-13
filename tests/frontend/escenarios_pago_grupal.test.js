"use strict";
// Escenarios "si el grupo paga hasta…" del cronograma grupal (11/12).
// Forma del grupo 340386 (14 días, cierre 31/12/2026), dos integrantes desplazadas una cuota.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const raiz = path.resolve(__dirname, "..", "..");
const ctx = vm.createContext({
    window: {addEventListener() {}, location: {href: "compartamos.html"}}, document: {},
    localStorage: {getItem: () => null, setItem() {}, removeItem() {}}, sessionStorage: {setItem() {}},
    esSupervisor: () => false, Intl, Date,
});
vm.runInContext(fs.readFileSync(path.join(raiz, "frontend", "js", "compartamos.js"), "utf8"), ctx);

const v = (fecha, calculada = true) => ({fecha, calculada});
const cal = (fecha, cuota, dias, sinMonto = 0) => ({fecha_vencimiento: fecha, cuota, numeros: [cuota], dias_cierre: dias, integrantes_sin_monto: sinMonto, calculada: true});
ctx.crono = {
    plan: {disponible: true, vencimientos: [{fecha_vencimiento: "2026-08-28"}, {fecha_vencimiento: "2026-09-11"}]},
    calendario: {
        disponible: true, fecha_cierre: "2026-12-31", fecha_corte: "2026-12-11",
        cuotas: [cal("2026-08-28", 3, 125), cal("2026-09-11", 4, 111), cal("2026-09-25", 5, 97),
                 cal("2026-10-09", 6, 83, 1), cal("2027-01-08", 10, -8)],
    },
    integrantes: [
        {cuotas: {"3": 43.93, "4": 189.27, "5": 195.72}, cuotas_total: {"3": 49.55},
         vencimientos: {"3": v("2026-08-28", false), "4": v("2026-09-11"), "5": v("2026-09-25")}},
        {cuotas: {"4": 189.27, "5": 195.72, "6": 202.38}, cuotas_total: {},
         vencimientos: {"4": v("2026-09-11", false), "5": v("2026-09-25"), "6": v("2026-10-09")}},
    ],
};

const {lista} = vm.runInContext('escenariosPagoCRM(crono, "capital")', ctx);
// "No paga" + una columna por cuota vencida al cierre (la que vence en enero no cuenta).
// La de "hasta N.° 6" no se muestra: falta el monto de una integrante (11/12).
assert.equal(lista.length, 4);
assert.equal(JSON.stringify(lista.map(e => e.dias)), "[125,111,97,83]");
assert.equal(lista[0].monto, null);
// Hasta la N.° 3: solo la integrante que la debe (43.93 → 44, redondeo hacia arriba por integrante).
assert.equal(lista[1].monto, 44);
// Hasta la N.° 4: 44 + 190 + 190.
assert.equal(lista[2].monto, 424);
assert.equal(lista[2].queda.cuota, 5);
assert.ok(lista.every(e => !e.incompleto));
assert.equal(lista[3].queda.cuota, 6);

const html = vm.runInContext('renderEscenariosPagoCRM(crono, "capital")', ctx);
assert.match(html, /Qué pasa si el grupo paga/);
assert.match(html, /Paga la N\.° 3/);
assert.match(html, /Paga N\.° 3 y 4/);
assert.match(html, /Queda pendiente desde/);
assert.match(html, /N\.° 3 a 5/);
assert.match(html, /regla: 2 cuotas/);
assert.doesNotMatch(html, /incompleto/);
// Calificación por días: 125 Pérdida, 111 y 97 Dudoso 2, 83 Dudoso 1 (61-90, confirmado 13/12), 0 Normal.
const calif = d => vm.runInContext(`calificacionPorDiasCRM(${d})`, ctx).nombre;
assert.equal(calif(125), "Pérdida");
assert.equal(calif(120), "Dudoso 2");
assert.equal(calif(111), "Dudoso 2");
assert.equal(calif(83), "Dudoso 1");
assert.equal(calif(90), "Dudoso 1");
assert.equal(calif(91), "Dudoso 2");
assert.equal(calif(121), "Pérdida");
assert.doesNotMatch(vm.runInContext("ayudaCalificacionesCRM()", ctx), /por confirmar/);
assert.equal(calif(60), "Deficiente");
assert.equal(calif(9), "CPP");
assert.equal(calif(0), "Normal");
assert.match(html, /crm-calif-5[^<]*>5-Pérdida/);

// Sin calendario no se inventa nada.
ctx.crono2 = {calendario: {disponible: false, motivo: "ProductoCamp no indica 14 ni 28 días."}};
assert.match(vm.runInContext('renderEscenariosPagoCRM(crono2, "capital")', ctx), /14 ni 28/);
// Fecha de los saldos: situación al 07/12, carga del 09/12 17:53, vista el 11/12 → "hace 4 días".
ctx.act = {disponible: true, fecha_carga: "2026-12-09T17:53:00", situacion_al: "2026-12-07"};
const banner = vm.runInContext('renderActualizacionSaldosCRM(act, new Date(2026, 11, 11))', ctx);
assert.match(banner, /Saldos al 07\/12\/2026/);
assert.match(banner, /hace 4 días/);
assert.match(banner, /Carga SAC del 09\/12\/2026 17:53/);
ctx.act2 = {disponible: true, fecha_carga: "2026-12-11T09:10:00", situacion_al: "2026-12-11"};
assert.doesNotMatch(vm.runInContext('renderActualizacionSaldosCRM(act2, new Date(2026, 11, 11))', ctx), /hace|is-desfasado/);
assert.equal(vm.runInContext('renderActualizacionSaldosCRM({disponible: false})', ctx), "");
console.log("escenarios_pago_grupal: ok");
