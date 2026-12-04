"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const codigo = fs.readFileSync(path.resolve(__dirname, "../../frontend/js/respuestas_mowa.js"), "utf8");

function entorno() {
    const elementos = new Map();
    const obtener = id => {
        if (!elementos.has(id)) elementos.set(id, {
            value: "", textContent: "", innerHTML: "", disabled: false,
        });
        return elementos.get(id);
    };
    obtener("mowaTamano").value = "20";
    obtener("mowaOrden").value = "antiguo";
    const contexto = vm.createContext({
        window: { location: { protocol: "http:", hostname: "localhost" } },
        document: { addEventListener() {}, getElementById: obtener },
        URLSearchParams, Date,
    });
    vm.runInContext(codigo, contexto);
    vm.runInContext("mowaModoBandeja = true", contexto);
    return { contexto, obtener };
}

function fila(id, estado, extra = {}) {
    return {
        id: String(id), mensaje_id: String(id + 100), campana_id: 7,
        campana_creacion: "2026-12-04", cuenta: "PRUEBA", idcartera: 126,
        idcliente: id, dni: String(id).padStart(8, "0"), cliente: `Cliente ${id}`,
        telefono: "912345678", texto: "Quiero información", recibido: `2026-12-04T10:0${id}:00`,
        estado, ...extra,
    };
}

async function probar() {
    const { contexto, obtener } = entorno();
    const filas = [
        fila(1, "PENDIENTE"),
        fila(2, "INTENTADA", { intentos_noc: 2, gestion_posterior: "2026-12-04T10:30:00" }),
        fila(3, "RESPONDIDA_SMS", { respuesta_crm: "2026-12-04T10:40:00" }),
        fila(4, "ATENDIDA", { gestion_posterior: "2026-12-04T10:50:00",
            gestion_posterior_tipo: "CEF", gestion_posterior_indicador: "Contacto efectivo",
            gestion_posterior_texto: "Confirmó fecha de pago" }),
        fila(5, "ATENDIDA", { gestion_posterior: "2026-12-04T10:55:00" }),
        fila(6, "PENDIENTE", { idcliente: 5, dni: "00000005", cliente: "Cliente 5",
            recibido: "2026-12-04T11:05:00" }),
    ];
    contexto.agregarFilasMowa(filas);
    contexto.pintarMowa();
    const grupos = contexto.agruparMowa();
    assert.equal(grupos.length, 5);
    assert.equal(grupos.find(g => g.ultimo.idcliente === 2).estado, "INTENTADA");
    assert.equal(grupos.find(g => g.ultimo.idcliente === 5).estado, "PENDIENTE");
    assert.equal(contexto.filtrarOrdenarMowa().length, 4);
    assert.match(obtener("mowaTabla").innerHTML, /Sin gestión/);
    assert.match(obtener("mowaTabla").innerHTML, /Intentado · NOC.*2 intentos sin contacto.*10:30/s);
    assert.match(obtener("mowaTabla").innerHTML, /Respondido por SMS · falta registrar gestión.*10:40/s);
    assert.doesNotMatch(obtener("mowaTabla").innerHTML, /Cliente 4/);
    assert.equal(obtener("mowaBandejaAtendidosCuenta").textContent, "1");
    assert.match(obtener("mowaAtendidosLista").innerHTML, /Cliente 4.*CEF.*Contacto efectivo.*Confirmó fecha de pago/s);
    assert.match(obtener("mowaAtendidosLista").innerHTML, /data-chat-atendido="0"/);
    assert.equal(contexto.rotuloMowa("INTENTADA"), "Intentada (NOC)");
    assert.equal(contexto.rotuloMowa("RESPONDIDA_SMS"), "Respondida por SMS");

    let recargas = 0;
    contexto.cargarBandejaMowa = async () => { recargas++; };
    contexto.fetchConSesion = async () => ({ ok: true, json: async () => ({
        mensaje_id: "901", texto: "Te llamamos", telefono: "912345678", cuenta: "PRUEBA",
        campana_id: 7, fecha: "2026-12-04T11:00:00", registrado: true,
    }) });
    obtener("mowaChatDestino").value = "912345678";
    obtener("mowaChatTexto").value = "Te llamamos";
    vm.runInContext('mowaChatClave = agruparMowa()[0].clave', contexto);
    await contexto.enviarChatMowa({ preventDefault() {} });
    assert.equal(recargas, 1);

    obtener("mowaChatTexto").value = "Te llamamos";
    contexto.fetchConSesion = async () => ({ ok: true, json: async () => ({
        mensaje_id: "902", texto: "Te llamamos", telefono: "912345678", cuenta: "PRUEBA",
        campana_id: 7, fecha: "2026-12-04T11:02:00", registrado: false,
    }) });
    await contexto.enviarChatMowa({ preventDefault() {} });
    assert.equal(recargas, 2);
    assert.match(obtener("mowaChatAviso").textContent, /El SMS se envió, pero no quedó registrado en el CRM/);
}

probar().then(() => console.log("Bandeja SMS con estados: OK"))
    .catch(error => { console.error(error); process.exitCode = 1; });
