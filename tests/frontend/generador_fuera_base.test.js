"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const js = fs.readFileSync(path.resolve(__dirname, "../../frontend/js/score_telefonico.js"), "utf8");
const html = fs.readFileSync(path.resolve(__dirname, "../../frontend/views/score_telefonico.html"), "utf8");

async function probar() {
    const nodos = new Map();
    function nodo(id) {
        if (!nodos.has(id)) {
            const clases = new Set(id === "modalFueraBase" || id === "fueraBaseAviso" ? ["hidden"] : []);
            nodos.set(id, {
                textContent: "", innerHTML: "", disabled: false,
                classList: { add: x => clases.add(x), remove: x => clases.delete(x),
                             contains: x => clases.has(x) },
                replaceChildren() { this.innerHTML = ""; },
            });
        }
        return nodos.get(id);
    }
    const llamadas = [];
    const contexto = vm.createContext({
        location: { protocol: "http:", hostname: "localhost" },
        document: { getElementById: nodo, addEventListener() {},
                    body: { classList: { add() {}, remove() {} } } },
        fetchConSesion: async url => {
            llamadas.push(url);
            return { ok: true, json: async () => ({ total_activos: 10, fuera: 3, dni_search: 2,
                resumen: [
                    { Motivo: "Sin celular en SISCOB", Clientes: 1, Porcentaje: 10 },
                    { Motivo: "Sin score", Clientes: 1, Porcentaje: 10 },
                    { Motivo: "En el generador", Clientes: 7, Porcentaje: 70 },
                ] }) };
        },
        console, Set, Map, Date, setTimeout() {}, clearTimeout() {},
    });
    vm.runInContext(js, contexto);
    vm.runInContext("estado.idcartera = 112", contexto);
    await contexto.abrirFueraBase();
    assert.match(html, /id="btnFueraBase"[^>]*>Fuera de la base/);
    assert.match(nodo("fueraBaseFilas").innerHTML, /Sin celular en SISCOB/);
    assert.match(nodo("fueraBaseFilas").innerHTML, /En el generador/);
    assert.match(nodo("fueraBaseAviso").textContent, /Hay 1 cliente nuevo sin score: actualiza la cartera/);
    assert.equal(nodo("btnDescargarFueraBaseExcel").disabled, false);
    assert.equal(nodo("btnDescargarFueraBaseSearch").disabled, false);
    assert.ok(llamadas[0].endsWith("/generador-bases/112/fuera-base"));

    contexto.fetchConSesion = async () => ({ ok: true, json: async () => ({
        total_activos: 10, fuera: 1, dni_search: 0,
        resumen: [{ Motivo: "Sin score", Clientes: 1, Porcentaje: 10 }],
    }) });
    await contexto.abrirFueraBase();
    assert.equal(nodo("btnDescargarFueraBaseSearch").disabled, true);
    assert.match(nodo("fueraBaseSearchNota").textContent, /No hay DNI/);
}

probar().then(() => console.log("Fuera de la base: OK"))
    .catch(error => { console.error(error); process.exitCode = 1; });
