"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.resolve(__dirname, "../../frontend/js/search.js"), "utf8");
const html = fs.readFileSync(path.resolve(__dirname, "../../frontend/views/search.html"), "utf8");

function elemento() {
    return {
        value: "", textContent: "", innerHTML: "", hidden: false, disabled: false,
        files: [], eventos: {},
        classList: { toggle() {} },
        addEventListener(nombre, fn) { this.eventos[nombre] = fn; },
        querySelectorAll() { return [{ value: "126" }]; },
    };
}

async function probar() {
    const elementos = new Map();
    const e = id => {
        if (!elementos.has(id)) elementos.set(id, elemento());
        return elementos.get(id);
    };
    const llamadas = [];
    const contexto = {
        console, location: { protocol: "http:", hostname: "localhost" },
        document: {
            getElementById: e,
            addEventListener(nombre, fn) { this.eventos[nombre] = fn; },
            eventos: {},
        },
        asegurarSesionBackend: async () => true,
        fetchConSesion: async (_url, opciones) => {
            llamadas.push(opciones || {});
            return { ok: true, json: async () => opciones?.method === "POST"
                ? { Codmes: 202612, Dni: 1, Insertados: 1, Reemplazados: 0,
                    Archivos: [{ Archivo: "ibk_202612primero_exc.xlsx", Filas: 1 }],
                    CrucePorCartera: [{ IdCartera: 126, EnLaCarga: 1, ClientesCartera: 3916 }], Avisos: [] }
                : { carteras: [126], cargas: [] } };
        },
        mensajeErrorRespuesta: async () => "Error",
        SesionInvalidaError: class extends Error {},
        FormData: class {
            constructor() { this.valores = []; }
            append(...valores) { this.valores.push(valores); }
        },
    };
    vm.runInNewContext(script, contexto, { filename: "search.js" });
    await contexto.document.eventos.DOMContentLoaded();
    e("archivos").files = [{ name: "ibk_202612primero_exc.xlsx" }];
    e("archivos").eventos.change();
    assert.equal(e("codmes").value, "202612");
    await e("formComplementarios").eventos.submit({ preventDefault() {} });
    const envio = llamadas.find(opciones => opciones.method === "POST");
    assert.ok(envio);
    assert.deepEqual(envio.body.valores.map(v => v[0]), ["archivos", "codmes", "carteras"]);
    assert.equal(e("resultado").hidden, false);
    assert.match(e("resumen").textContent, /1 DNI cargados/);
    assert.match(e("cruceResultado").innerHTML, /126: 1 de 3[.,]916 clientes/);
    assert.match(html, /El generador lo toma en el siguiente Actualizar de la cartera o en el job diario/);
}

probar().catch(error => { console.error(error); process.exitCode = 1; });
