"use strict";

// Pantalla Search (05/12/2026): período por defecto, carteras agrupadas, previa, carteras sugeridas,
// confirmación y corrección de carteras de referencia.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const script = fs.readFileSync(path.resolve(__dirname, "../../frontend/js/search.js"), "utf8");
const html = fs.readFileSync(path.resolve(__dirname, "../../frontend/views/search.html"), "utf8");

function elemento(id) {
    return {
        id, value: "", textContent: "", innerHTML: "", hidden: false, disabled: false, checked: false,
        files: [], eventos: {}, dataset: {}, seleccion: [],
        classList: { toggle() {}, add() {}, remove() {} },
        addEventListener(nombre, fn) { (this.eventos[nombre] ||= []).push(fn); },
        querySelector() { return { textContent: "", innerHTML: "", remove() {} }; },
        querySelectorAll() { return this.seleccion; },
        scrollIntoView() {},
    };
}

const CARTERAS = [
    { IdCartera: 126, Nombre: "COMPARTAMOS VIGENTE IND", Grupo: "COMPARTAMOS VIGENTE" },
    { IdCartera: 128, Nombre: "COMPARTAMOS VIGENTE CCM", Grupo: "COMPARTAMOS VIGENTE" },
    { IdCartera: 132, Nombre: "SIP (FINANCIERA OH)", Grupo: "SIP" },
    { IdCartera: 133, Nombre: "COMPARTAMOS GRUPAL VIGENTE", Grupo: "COMPARTAMOS VIGENTE" },
];

const PREVIA = {
    Token: "t".repeat(24), Codmes: 202612,
    Archivos: [{ Archivo: "Busqueda_60496705.xlsx", Formato: "SEARCH", Filas: 19394 }], Avisos: ["aviso"],
    Calidad: { Dni: 19394, ConDepartamento: 18000, ConEntidades: 15000, EnZonaRestringida: 812,
               PeriodoCobroMasReciente: 202607, SituacionLaboral: { DEPENDIENTE: 5000, CESADO: 3000, INDEPENDIENTE: 11394 } },
    CrucePorCartera: [
        { IdCartera: 126, ClientesCartera: 5155, EnLaCarga: 2779, NuevosConDato: 2500 },
        { IdCartera: 132, ClientesCartera: 19619, EnLaCarga: 12, NuevosConDato: 0 },
        { IdCartera: 133, ClientesCartera: 33156, EnLaCarga: 11567, NuevosConDato: 11000 },
    ],
    YaTenianDato: 3000, SeReemplazanEnElPeriodo: 19394,
    Telefonos: { RECIENTES_24: { telefonos: 50000, dni: 15000 }, RECIENTES_36: { telefonos: 80000, dni: 17000 },
                 ANTIGUOS_36: { telefonos: 70000, dni: 9000 } },
    TelefonosDescartados: 3000, VenceEnHoras: 24,
};

async function probar() {
    const elementos = new Map();
    const e = id => {
        if (!elementos.has(id)) elementos.set(id, elemento(id));
        return elementos.get(id);
    };
    const llamadas = [];
    const contexto = {
        console, location: { protocol: "http:", hostname: "localhost" }, Date, URLSearchParams,
        setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {}, confirm: () => true,
        document: {
            getElementById: e, eventos: {},
            addEventListener(nombre, fn) { this.eventos[nombre] = fn; },
            createElement: () => elemento("nuevo"), body: { appendChild() {} },
        },
        asegurarSesionBackend: async () => true,
        fetchConSesion: async (url, opciones = {}) => {
            llamadas.push({ url, opciones });
            let cuerpo;
            if (url.endsWith("/previa")) cuerpo = PREVIA;
            else if (url.endsWith("/confirmar")) cuerpo = { Dni: 19394, Insertados: 19394, Reemplazados: 0, Codmes: 202612, Carteras: "126,133" };
            else if (url.endsWith("/aplicacion")) cuerpo = { en_curso: true };
            else if (url.endsWith("/cobertura")) cuerpo = { carteras: [{ IdCartera: 133, Clientes: 33156, ConDato: 14000, SinDato: 19156, UltimaBusqueda: 202612 }] };
            else if (url.endsWith("/etiqueta")) cuerpo = { Filas: 19394 };
            else if (url.endsWith("/bi/telefonos")) cuerpo = { Token: "b".repeat(24), DniBuscados: 40874, DniConTelefonoBI: 30000,
                TelefonosBI: 120000, SegundosBI: 6.2, VenceEnHoras: 24,
                Opciones: { TODO: { telefonos: 90000, dni: 28000, ya_en_siscob: 30000 }, RECIENTES_24: { telefonos: 40000, dni: 20000 },
                            RECIENTES_36: { telefonos: 60000, dni: 24000 }, ANTIGUOS_36: { telefonos: 30000, dni: 15000 } } };
            else cuerpo = { carteras_detalle: CARTERAS, periodo_actual: 202612, bi_configurado: true,
                            cargas: [{ Codmes: 202612, Carteras: "126,128,132", Archivo: "Busqueda_60496705.xlsx", Dni: 19394, Usuario: "71333556",
                                       TokenTelefonos: "h".repeat(24) },
                                     { Codmes: 202612, Carteras: "117", Archivo: "ibk_202612primero_exc.xlsx", Dni: 4817, Usuario: "71333556",
                                       TokenTelefonos: null }] };
            return { ok: true, json: async () => cuerpo };
        },
        mensajeErrorRespuesta: async () => "Error",
        SesionInvalidaError: class extends Error {},
        FormData: class { constructor() { this.valores = []; } append(...v) { this.valores.push(v); } },
    };
    vm.runInNewContext(script, contexto, { filename: "search.js" });
    await contexto.document.eventos.DOMContentLoaded();

    // Período del mes en curso por defecto y en texto
    assert.equal(e("codmes").value, "202612");
    assert.equal(e("codmesTexto").textContent, "Búsqueda de dic 2026");
    assert.equal(contexto.periodoTexto(202601), "ene 2026");
    // Cobertura agrupada
    assert.match(e("cobertura").innerHTML, /se-fila-grupo[\s\S]*COMPARTAMOS VIGENTE/);
    assert.match(e("cobertura").innerHTML, /14,000 · 42\.2%|14\.000 · 42\.2%/);
    // Historial con su período en texto y botón para corregir carteras
    assert.match(e("cargas").innerHTML, /dic 2026[\s\S]*126,128,132[\s\S]*Corregir carteras/);
    // Teléfonos desde el historial: 24, 36 y más de 36 meses; sin token (exe o carga antigua) no hay botones
    assert.match(e("cargas").innerHTML, /data-token="h{24}" data-opcion="RECIENTES" data-meses="24">24 meses[\s\S]*data-opcion="ANTIGUOS" data-meses="36">\+36 meses/);
    assert.equal((e("cargas").innerHTML.match(/se-mini/g) || []).length, 3);

    // Archivo sin período en el nombre: se mantiene el mes en curso
    e("archivos").files = [{ name: "Busqueda_60496705.xlsx", size: 20 * 1048576 }];
    e("archivos").eventos.change[0]();
    assert.equal(e("codmes").value, "202612");
    assert.match(e("listaArchivos").innerHTML, /Busqueda_60496705\.xlsx/);

    // Previa: no guarda; muestra calidad, alertas, teléfonos y sugiere 126 y 133 (no 132)
    await e("formRevisar").eventos.submit[0]({ preventDefault() {} });
    const previa = llamadas.find(l => l.url.endsWith("/previa"));
    assert.deepEqual(previa.opciones.body.valores.map(v => v[0]), ["archivos", "codmes"]);
    assert.ok(!llamadas.some(l => l.url.endsWith("/confirmar")));
    assert.equal(e("revision").hidden, false);
    assert.match(e("tiles").innerHTML, /En zona restringida[\s\S]*812/);
    assert.match(e("alertas").innerHTML, /se reemplazarán/);
    assert.equal(e("bloqueTelefonos").hidden, false);
    assert.match(e("opcionesTelefonos").innerHTML, /Últimos 24 meses[\s\S]*Últimos 36 meses[\s\S]*Más de 36 meses[\s\S]*descartados/);
    assert.doesNotMatch(e("opcionesTelefonos").innerHTML, />Todo</);
    const rev = e("carterasRevision").innerHTML;
    assert.match(rev, /value="126" data-grupo-de="rev-0" checked/);
    assert.match(rev, /value="133" data-grupo-de="rev-0" checked/);
    assert.doesNotMatch(rev, /value="132"[^>]*checked/);
    assert.doesNotMatch(rev, /value="128"[^>]*checked/);

    // Guardar: confirma con las carteras marcadas y empieza a seguir la aplicación al generador
    e("carterasRevision").seleccion = [{ value: "126" }, { value: "133" }];
    await e("btnGuardar").eventos.click[0]();
    const confirmar = llamadas.find(l => l.url.endsWith("/confirmar"));
    assert.ok(confirmar.url.includes("t".repeat(24)));
    assert.deepEqual(confirmar.opciones.body.valores, [["codmes", "202612"], ["carteras", "126,133"]]);
    assert.equal(e("revision").hidden, true);
    assert.match(e("resultadoResumen").textContent, /referencia 126,133/);
    await new Promise(r => setImmediate(r));
    assert.match(e("aplicacion").textContent, /Aplicando al generador/);
    // Después de guardar, los teléfonos siguen descargables en "Carga guardada" con el mismo token
    assert.equal(e("resultadoTelefonos").hidden, false);
    assert.match(e("opcionesTelefonosResultado").innerHTML, /data-token="t{24}"[\s\S]*Últimos 24 meses/);
    e("quitarFicticiosResultado").checked = false;
    const botonTel = { dataset: { token: "t".repeat(24), opcion: "RECIENTES", meses: "24" }, disabled: false };
    contexto.URL = { createObjectURL: () => "blob:x", revokeObjectURL() {} };
    await e("opcionesTelefonosResultado").eventos.click[0]({ target: { closest: () => botonTel } });
    const descargaTel = llamadas.find(l => l.url.includes("/telefonos.xlsx"));
    assert.ok(descargaTel, "debe pedir el Excel de teléfonos");
    assert.match(descargaTel.url, /t{24}\/telefonos\.xlsx\?opcion=RECIENTES&meses=24&excluir_ficticios=false/);

    // Corregir carteras de una carga (132 → 133)
    const editor = elemento("editor");
    editor.seleccion = [{ value: "126" }, { value: "128" }, { value: "133" }];
    await contexto.seGuardarCarteras(0, editor);
    const etiqueta = llamadas.find(l => l.url.endsWith("/etiqueta"));
    assert.deepEqual(JSON.parse(etiqueta.opciones.body), {
        codmes: 202612, archivo: "Busqueda_60496705.xlsx", carteras_anterior: "126,128,132", carteras: [126, 128, 133] });

    // Descarga desde el historial, con su casilla de ficticios
    const botonHist = { dataset: { token: "h".repeat(24), opcion: "ANTIGUOS", meses: "36" }, disabled: false };
    e("quitarFicticiosHistorial").checked = true;
    e("cargas").eventos.click[0]({ target: { closest: () => botonHist, dataset: {} } });
    await new Promise(r => setImmediate(r));
    assert.ok(llamadas.some(l => /h{24}\/telefonos\.xlsx\?opcion=ANTIGUOS&meses=36&excluir_ficticios=true/.test(l.url)));
    // Descartes aparte
    const botonDesc = { dataset: { token: "h".repeat(24), descartes: "1" }, disabled: false };
    e("cargas").eventos.click[0]({ target: { closest: () => botonDesc, dataset: {} } });
    await new Promise(r => setImmediate(r));
    assert.ok(llamadas.some(l => /h{24}\/descartes\.xlsx\?excluir_ficticios=true/.test(l.url)));

    // Teléfonos de bases internas: cartera agrupada, búsqueda y descarga (Todo, 24, 36, +36)
    assert.match(e("biCartera").innerHTML, /<optgroup label="COMPARTAMOS VIGENTE">[\s\S]*value="133"/);
    assert.equal(e("btnBuscarBI").disabled, false);
    e("biCartera").value = "133";
    await e("btnBuscarBI").eventos.click[0]();
    const busquedaBI = llamadas.find(l => l.url.endsWith("/bi/telefonos"));
    assert.deepEqual(JSON.parse(busquedaBI.opciones.body), { idcartera: 133 });
    assert.equal(e("biResultado").hidden, false);
    assert.match(e("biResumen").textContent, /120[,.]000 teléfonos encontrados: 30[,.]000 ya están en SISCOB y 90[,.]000 son nuevos para cargar/);
    assert.match(e("biOpciones").innerHTML, />Todo<[\s\S]*Últimos 24 meses[\s\S]*Últimos 36 meses[\s\S]*Más de 36 meses/);
    const botonBI = { dataset: { biToken: "b".repeat(24), opcion: "TODO", meses: "36" }, disabled: false };
    await e("biOpciones").eventos.click[0]({ target: { closest: () => botonBI } });
    assert.ok(llamadas.some(l => /\/bi\/b{24}\/telefonos\.xlsx\?opcion=TODO&meses=36/.test(l.url)));

    assert.match(html, /Revisar archivos/);
    assert.match(html, /quitarFicticiosHistorial/);
    assert.match(html, /Guardar y aplicar al generador/);
}

probar().catch(error => { console.error(error); process.exitCode = 1; });
