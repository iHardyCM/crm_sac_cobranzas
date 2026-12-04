// Importación del formato del exe desde la pantalla Search. El backend valida el permiso.
const SEARCH_API = `${location.protocol}//${location.hostname}:8000/search/complementarios`;
const se = id => document.getElementById(id);
const seEsc = valor => String(valor ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[c]));
const seNum = valor => Number(valor || 0).toLocaleString("es-PE");

function periodoDeNombre(nombre) {
    const candidatos = String(nombre || "").matchAll(/(20\d{2})(0[1-9]|1[0-2])/g);
    const primero = candidatos.next();
    return primero.done ? "" : primero.value[0];
}

function seMensaje(texto, error = false) {
    const caja = se("mensaje");
    caja.textContent = texto;
    caja.classList.toggle("error", error);
    caja.hidden = !texto;
}

async function sePedir(url, opciones) {
    const respuesta = await fetchConSesion(url, opciones);
    if (!respuesta.ok) {
        throw new Error(await mensajeErrorRespuesta(respuesta, "No se pudo completar la operación."));
    }
    return respuesta.json();
}

async function seCargarLista() {
    const datos = await sePedir(SEARCH_API);
    se("carteras").innerHTML = (datos.carteras || []).length
        ? datos.carteras.map(id => `<label><input type="checkbox" value="${Number(id)}"> ${Number(id)}</label>`).join("")
        : '<span class="se-vacio">No hay carteras de trabajo disponibles.</span>';
    se("cargas").innerHTML = (datos.cargas || []).length
        ? datos.cargas.map(fila => `<tr><td>${seEsc(fila.Codmes)}</td><td>${seEsc(fila.Carteras || "—")}</td>`
            + `<td>${seEsc(fila.Archivo || "—")}</td><td>${seNum(fila.Dni)}</td><td>${seEsc(fila.Usuario)}</td>`
            + `<td>${seEsc(fila.UltimaCarga || "—")}</td></tr>`).join("")
        : '<tr><td colspan="6" class="se-vacio">Aún no hay datos complementarios cargados.</td></tr>';
}

function seMostrarResultado(datos) {
    se("resultado").hidden = false;
    se("resumen").textContent = `${seNum(datos.Dni)} DNI cargados · ${seNum(datos.Insertados)} insertados · ${seNum(datos.Reemplazados)} reemplazados · período ${datos.Codmes}`;
    se("archivosResultado").innerHTML = (datos.Archivos || []).map(f =>
        `<li>${seEsc(f.Archivo)}: ${seNum(f.Filas)} filas</li>`).join("");
    se("cruceResultado").innerHTML = (datos.CrucePorCartera || []).length
        ? `<ul>${datos.CrucePorCartera.map(f => `<li>${seEsc(f.IdCartera)}: ${seNum(f.EnLaCarga)} de ${seNum(f.ClientesCartera)} clientes</li>`).join("")}</ul>`
        : '<span class="se-vacio">Sin cruces con las carteras de trabajo actuales.</span>';
    se("avisosResultado").innerHTML = (datos.Avisos || []).length
        ? `<h3>Avisos</h3><ul>${datos.Avisos.map(a => `<li>${seEsc(a)}</li>`).join("")}</ul>` : "";
}

async function seCargar(evento) {
    evento.preventDefault();
    const boton = se("btnCargar");
    const archivos = Array.from(se("archivos").files || []);
    const codmes = se("codmes").value.trim();
    if (!archivos.length) { seMensaje("Selecciona al menos un archivo.", true); return; }
    if (!/^20\d{2}(0[1-9]|1[0-2])$/.test(codmes)) {
        seMensaje("Indica un período válido con formato AAAAMM.", true); return;
    }
    const datos = new FormData();
    archivos.forEach(archivo => datos.append("archivos", archivo, archivo.name));
    datos.append("codmes", codmes);
    const carteras = Array.from(se("carteras").querySelectorAll("input:checked"), c => c.value);
    if (carteras.length) datos.append("carteras", carteras.join(","));
    boton.disabled = true;
    seMensaje("Cargando archivos…");
    try {
        const resultado = await sePedir(SEARCH_API, { method: "POST", body: datos });
        seMostrarResultado(resultado);
        seMensaje("Carga terminada.");
        await seCargarLista();
    } catch (error) {
        if (!(error instanceof SesionInvalidaError)) seMensaje(error.message || "No se pudo cargar.", true);
    } finally {
        boton.disabled = false;
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    if (typeof asegurarSesionBackend !== "function" || !(await asegurarSesionBackend())) return;
    se("archivos").addEventListener("change", () => {
        se("codmes").value = periodoDeNombre(se("archivos").files?.[0]?.name);
    });
    se("formComplementarios").addEventListener("submit", seCargar);
    se("btnRefrescar").addEventListener("click", () => seCargarLista().catch(error => {
        if (!(error instanceof SesionInvalidaError)) seMensaje(error.message, true);
    }));
    try { await seCargarLista(); }
    catch (error) { if (!(error instanceof SesionInvalidaError)) seMensaje(error.message, true); }
});
