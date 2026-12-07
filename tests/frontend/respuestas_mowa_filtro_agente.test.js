const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

// Filtro «Agente asignado» de Respuestas SMS (07/12/2026): opciones por agente y coincidencia por cliente.
function probarFiltroAgente() {
    const elementos = new Map();
    function elemento(id) {
        if (!elementos.has(id)) elementos.set(id, {value: '', textContent: '', innerHTML: '', hidden: false});
        return elementos.get(id);
    }
    const contexto = vm.createContext({
        window: {location: {protocol: 'http:', hostname: 'localhost'}},
        document: {addEventListener() {}, getElementById: elemento},
        URLSearchParams, Date,
    });
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../frontend/js/respuestas_mowa.js'), 'utf8'), contexto);
    vm.runInContext(`mowaPuedeAsignar = true;
        mowaAsignaciones = new Map([
            ['124:1', {idcartera: 124, idcliente: 1, agente_usuario: '111', agente_nombre: 'Zoila Paz'}],
            ['124:2', {idcartera: 124, idcliente: 2, agente_usuario: '222', agente_nombre: 'Ana Ruiz'}],
            ['124:3', {idcartera: 124, idcliente: 3, agente_usuario: '222', agente_nombre: 'Ana Ruiz'}]]);`, contexto);
    contexto.pintarFiltroAgenteMowa();
    const html = elemento('mowaAsignacionFiltro').innerHTML;
    assert.match(html, /<optgroup label="Asignados a">/);
    assert.ok(html.indexOf('Ana Ruiz') < html.indexOf('Zoila Paz'), 'agentes en orden alfabético');
    assert.equal((html.match(/AGENTE:222/g) || []).length, 1, 'un agente aparece una sola vez');
    const grupo = idcliente => ({ultimo: {idcartera: 124, idcliente}});
    elemento('mowaAsignacionFiltro').value = 'AGENTE:222';
    assert.equal(contexto.coincideAsignacionMowa(grupo(2)), true);
    assert.equal(contexto.coincideAsignacionMowa(grupo(1)), false);
    assert.equal(contexto.coincideAsignacionMowa(grupo(9)), false);
    elemento('mowaAsignacionFiltro').value = 'SIN_ASIGNAR';
    assert.equal(contexto.coincideAsignacionMowa(grupo(9)), true);
    assert.equal(contexto.coincideAsignacionMowa(grupo(1)), false);
    elemento('mowaAsignacionFiltro').value = 'ASIGNADAS';
    assert.equal(contexto.coincideAsignacionMowa(grupo(3)), true);
    elemento('mowaAsignacionFiltro').value = '';
    assert.equal(contexto.coincideAsignacionMowa(grupo(9)), true);
}

function probarTarjetasPorEstado() {
    const elementos = new Map();
    function elemento(id) {
        if (!elementos.has(id)) elementos.set(id, {value: '', textContent: '', innerHTML: '', hidden: false,
            classList: {toggle() {}}});
        return elementos.get(id);
    }
    const contexto = vm.createContext({
        window: {location: {protocol: 'http:', hostname: 'localhost'}},
        document: {addEventListener() {}, getElementById: elemento},
        URLSearchParams, Date,
    });
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../../frontend/js/respuestas_mowa.js'), 'utf8'), contexto);
    const fila = (idcliente, estado) => ({idcartera: 133, idcliente, dni: String(idcliente), cliente: 'X',
        telefono: '999', cuenta: 'COMPGRUPAL', campana_id: 1, id: String(idcliente), estado,
        recibido: '2026-12-06T10:00:00', texto: 'Hola'});
    contexto.mowaFilas = [fila(1, 'PENDIENTE'), fila(2, 'INTENTADA'), fila(3, 'INTENTADA'),
        fila(4, 'RESPONDIDA_SMS'), fila(5, 'ATENDIDA')];
    vm.runInContext('mowaFilas = this.mowaFilas; mowaGruposCache = null;', contexto);
    contexto.actualizarResumenMowa(true, true);
    assert.equal(elemento('mowaPendientes').textContent, '1');      // solo sin gestión
    assert.equal(elemento('mowaIntentadas').textContent, '2');
    assert.equal(elemento('mowaRespondidasSms').textContent, '1');
    assert.equal(elemento('mowaAtendidas').textContent, '1');
}

probarFiltroAgente();
probarTarjetasPorEstado();
console.log('Filtro por agente asignado y tarjetas por estado: OK');
