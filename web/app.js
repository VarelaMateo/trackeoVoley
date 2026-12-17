/* Armados: página del analizador de armados de vóley.
 *
 * Flujo: elegir video -> marcar la red y opciones -> análisis en el servidor -> resultado.
 * El video nunca vuelve del servidor: se reproduce el archivo local y encima se dibuja
 * el JSON del resultado (ver "Contrato" en PLAN.md).
 *
 * Con ?demo en la URL no se usa el servidor: se carga ejemplos/IMG2.resultado.json
 * y se simula el progreso.
 */
"use strict";

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const API = "/api/analisis";
const ES_DEMO = new URLSearchParams(location.search).has("demo");
const RUTAS_DEMO = ["../ejemplos/IMG2.resultado.json", "/ejemplos/IMG2.resultado.json", "ejemplos/IMG2.resultado.json"];
const FPS_PREVIO = 30; // para el deslizador de la red, antes de saber los fps reales

const COLORES = { rapido: "#e5484d", medio: "#f0b429", alto: "#2fb36d" };
const NOMBRE_CLASE = { rapido: "rápido", medio: "medio", alto: "alto" };
const COLOR_GOLPE = "#9cc0ff";
const ETAPAS = ["deteccion", "movimiento", "seguimiento", "analisis"];
const PANTALLAS = ["elegir", "red", "progreso", "resultado"];

const CLAVE_FILTROS = "armados.filtros";
const FILTROS_INICIALES = {
  red: true,
  todosVuelos: true,
  todasLineas: false,
  altura: true,
  tiempo: true,
  tercerToque: true,
};

const estado = {
  archivo: null,
  url: null,
  resultadoDemo: null,
  puntos: [],          // [{x, y}] en px del video: izq, der, piso (opcional)
  id: null,
  resultado: null,
  armados: new Set(),
  filtros: cargarFiltros(),
  tMedia: null,        // mediaTime del último cuadro presentado (requestVideoFrameCallback)
  activoLista: -1,
  voto: null,
  votoEnviado: false,
};

/* ---------------- utilidades ---------------- */

function num(x, dec = 2) {
  return x.toLocaleString("es-AR", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}
function conSigno(x, dec = 2) {
  const s = x > 0 ? "+" : x < 0 ? "−" : "";
  return s + num(Math.abs(x), dec);
}
const esNum = (x) => typeof x === "number" && Number.isFinite(x);
const ordinal = (t) => ({ 1: "1er", 2: "2º", 3: "3er" }[t] || `${t}º`);

function cargarFiltros() {
  try {
    const guardado = JSON.parse(localStorage.getItem(CLAVE_FILTROS) || "{}");
    return { ...FILTROS_INICIALES, ...guardado };
  } catch {
    return { ...FILTROS_INICIALES };
  }
}
function guardarFiltros() {
  try { localStorage.setItem(CLAVE_FILTROS, JSON.stringify(estado.filtros)); } catch { /* sin localStorage */ }
}

function mostrar(nombre) {
  for (const s of $$(".pantalla")) s.hidden = s.dataset.pantalla !== nombre;
  const i = PANTALLAS.indexOf(nombre);
  for (const li of $$(".pasos li")) {
    const j = PANTALLAS.indexOf(li.dataset.paso);
    li.classList.toggle("hecho", j < i);
    li.classList.toggle("actual", j === i);
    if (j === i) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
}

function reiniciar() {
  location.href = location.pathname + location.search;
}

/* ---------------- 1. elegir el video ---------------- */

const videoRed = document.createElement("video");
videoRed.muted = true;
videoRed.preload = "auto";
videoRed.playsInline = true;

function elegirArchivo(archivo) {
  if (!archivo) return;
  $("#errorElegir").hidden = true;
  // algunos sistemas no le ponen tipo a los .mov: se mira también la extensión
  const pareceVideo = (archivo.type || "").startsWith("video/") || /\.(mov|mp4|m4v|webm|mkv|avi|3gp)$/i.test(archivo.name);
  if (!pareceVideo) {
    errorElegir("Ese archivo no es un video. Elegí un MP4, MOV o WebM.");
    return;
  }
  if (estado.url) URL.revokeObjectURL(estado.url);
  estado.archivo = archivo;
  estado.url = URL.createObjectURL(archivo);
  videoRed.src = estado.url;
}

function errorElegir(texto) {
  const p = $("#errorElegir");
  p.textContent = texto;
  p.hidden = false;
}

videoRed.addEventListener("loadedmetadata", () => {
  if (!videoRed.videoWidth) {
    errorElegir("Este video no tiene imagen que el navegador pueda mostrar. Probá convertirlo a MP4 (H.264).");
    return;
  }
  prepararRed();
  mostrar("red");
});
videoRed.addEventListener("error", () => {
  if (!estado.archivo) return;
  errorElegir("Tu navegador no puede abrir este video. Probá convertirlo a MP4 (H.264) o abrir la página en Chrome.");
});

$("#entradaVideo").addEventListener("change", (e) => elegirArchivo(e.target.files[0]));

const zona = $("#zonaSoltar");
zona.addEventListener("dragover", (e) => { e.preventDefault(); zona.classList.add("encima"); });
zona.addEventListener("dragleave", () => zona.classList.remove("encima"));
zona.addEventListener("drop", (e) => {
  e.preventDefault();
  zona.classList.remove("encima");
  elegirArchivo(e.dataTransfer.files[0]);
});

/* ---------------- 2. marcar la red ---------------- */

const lienzoRed = $("#lienzoRed");
const ctxRed = lienzoRed.getContext("2d");
const deslizador = $("#cuadroRed");
let arrastrado = -1;

function prepararRed() {
  lienzoRed.width = videoRed.videoWidth;
  lienzoRed.height = videoRed.videoHeight;
  const n = Math.max(0, Math.floor((videoRed.duration || 0) * FPS_PREVIO) - 1);
  deslizador.max = String(n);
  deslizador.value = "0";
  if (ES_DEMO && estado.resultadoDemo && estado.puntos.length === 0) {
    const r = estado.resultadoDemo.red;
    estado.puntos = [{ x: r.x1, y: r.y1 }, { x: r.x2, y: r.y2 }];
    if (esNum(r.y_piso)) estado.puntos.push({ x: r.x1, y: r.y_piso });
  }
  irACuadroRed(0);
  actualizarPanelRed();
}

function irACuadroRed(i) {
  videoRed.currentTime = (i + 0.25) / FPS_PREVIO;
  $("#cuadroRedValor").textContent = `${num(i / FPS_PREVIO)} s`;
}

videoRed.addEventListener("seeked", dibujarRed);
deslizador.addEventListener("input", () => irACuadroRed(Number(deslizador.value)));

function escalaRed() {
  const r = lienzoRed.getBoundingClientRect();
  return r.width ? lienzoRed.width / r.width : 1;
}

function dibujarRed() {
  if (!videoRed.videoWidth) return;
  const c = ctxRed;
  c.drawImage(videoRed, 0, 0, lienzoRed.width, lienzoRed.height);
  const k = escalaRed();
  const [a, b, piso] = estado.puntos;

  c.lineCap = "round";
  if (a && b) {
    c.strokeStyle = "rgba(0,0,0,.6)";
    c.lineWidth = 6 * k;
    linea(c, a, b);
    c.strokeStyle = "#ffffff";
    c.lineWidth = 3 * k;
    linea(c, a, b);
  }
  if (a && piso) {
    c.setLineDash([8 * k, 6 * k]);
    c.strokeStyle = "#f0b429";
    c.lineWidth = 2.5 * k;
    linea(c, a, { x: a.x, y: piso.y });
    c.setLineDash([]);
  }
  estado.puntos.forEach((p, i) => {
    const x = i === 2 && a ? a.x : p.x;
    c.beginPath();
    c.arc(x, p.y, 8 * k, 0, Math.PI * 2);
    c.fillStyle = i === 2 ? "#f0b429" : "#2a62d6";
    c.fill();
    c.lineWidth = 2.5 * k;
    c.strokeStyle = "#ffffff";
    c.stroke();
  });
}

function linea(c, p, q) {
  c.beginPath();
  c.moveTo(p.x, p.y);
  c.lineTo(q.x, q.y);
  c.stroke();
}

function puntoEnVideo(e) {
  const r = lienzoRed.getBoundingClientRect();
  return {
    x: Math.round(((e.clientX - r.left) / r.width) * lienzoRed.width),
    y: Math.round(((e.clientY - r.top) / r.height) * lienzoRed.height),
  };
}

function puntoCercano(p) {
  const lim = 14 * escalaRed();
  let mejor = -1;
  let dMejor = lim;
  estado.puntos.forEach((q, i) => {
    const qx = i === 2 && estado.puntos[0] ? estado.puntos[0].x : q.x;
    const d = Math.hypot(qx - p.x, q.y - p.y);
    if (d < dMejor) { dMejor = d; mejor = i; }
  });
  return mejor;
}

lienzoRed.addEventListener("pointerdown", (e) => {
  const p = puntoEnVideo(e);
  const i = puntoCercano(p);
  if (i >= 0) {
    arrastrado = i;
    lienzoRed.setPointerCapture(e.pointerId);
    lienzoRed.classList.add("arrastrando");
    return;
  }
  if (estado.puntos.length < 3) {
    estado.puntos.push(p);
    actualizarPanelRed();
    dibujarRed();
  }
});
lienzoRed.addEventListener("pointermove", (e) => {
  const p = puntoEnVideo(e);
  if (arrastrado >= 0) {
    estado.puntos[arrastrado] = p;
    dibujarRed();
  } else {
    lienzoRed.classList.toggle("sobre-punto", puntoCercano(p) >= 0);
  }
});
function soltarPunto() {
  if (arrastrado < 0) return;
  arrastrado = -1;
  lienzoRed.classList.remove("arrastrando");
  actualizarPanelRed();
}
lienzoRed.addEventListener("pointerup", soltarPunto);
lienzoRed.addEventListener("pointercancel", soltarPunto);

$("#deshacerPunto").addEventListener("click", () => {
  estado.puntos.pop();
  actualizarPanelRed();
  dibujarRed();
});
$("#borrarPuntos").addEventListener("click", () => {
  estado.puntos = [];
  actualizarPanelRed();
  dibujarRed();
});

function actualizarPanelRed() {
  const n = estado.puntos.length;
  const textos = [
    "Hacé click en el extremo izquierdo de la faja blanca de arriba de la red.",
    "Ahora en el extremo derecho de la misma faja.",
    "Listo. Si querés más precisión, marcá el piso justo debajo del primer punto.",
    "Red marcada. Revisá las opciones y analizá el video.",
  ];
  $("#instruccionRed").textContent = textos[n];
  for (const li of $$("#listaPuntos li")) {
    const i = Number(li.dataset.i);
    li.classList.toggle("marcado", i < n);
    li.classList.toggle("siguiente", i === n);
  }
  $("#deshacerPunto").disabled = n === 0;
  $("#borrarPuntos").disabled = n === 0;
  $("#botonAnalizar").disabled = n < 2;
}

$("#otroVideo1").addEventListener("click", reiniciar);

/* ---------------- 3. análisis y progreso ---------------- */

function leerOpciones() {
  return {
    femenino: document.querySelector('input[name="genero"]:checked').value === "femenina",
    modo: document.querySelector('input[name="modo"]:checked').value,
    guardar_video_para_mejorar: $("#guardarVideo").checked,
  };
}

function leerRed() {
  const [a, b, piso] = estado.puntos;
  // el primer punto marcado es el izquierdo; si el usuario los marcó al revés, se ordenan
  const [izq, der] = a.x <= b.x ? [a, b] : [b, a];
  return { x1: izq.x, y1: izq.y, x2: der.x, y2: der.y, y_piso: piso ? piso.y : null };
}

$("#botonAnalizar").addEventListener("click", analizar);
$("#reintentar").addEventListener("click", () => mostrar("red"));

async function analizar() {
  mostrarProgreso({ estado: "en_cola", posicion_en_cola: 0, etapa: null, progreso: 0 });
  $("#errorProgreso").hidden = true;
  mostrar("progreso");

  if (ES_DEMO) {
    if (!estado.resultadoDemo) return errorProgreso("Falta el resultado de ejemplo. Volvé al inicio y elegí ejemplos/IMG2.resultado.json.");
    return simularAnalisis();
  }

  const datos = new FormData();
  datos.append("video", estado.archivo, estado.archivo.name);
  datos.append("red", JSON.stringify(leerRed()));
  datos.append("opciones", JSON.stringify(leerOpciones()));

  let resp;
  try {
    $("#tituloProgreso").textContent = "Subiendo el video";
    resp = await fetch(API, { method: "POST", body: datos });
  } catch {
    return errorProgreso("No pudimos conectarnos con el servidor. Revisá tu conexión y volvé a intentar.");
  }
  if (resp.status === 413) return errorProgreso("El video pesa más de 200 MB. Recortalo o bajale la calidad y volvé a intentar.");
  if (!resp.ok) return errorProgreso(await mensajeDe(resp, "El servidor no aceptó el video."));
  const { id } = await resp.json();
  estado.id = id;
  consultar();
}

async function mensajeDe(resp, porDefecto) {
  try {
    const j = await resp.json();
    if (typeof j.detail === "string") return j.detail;
    if (typeof j.error === "string") return j.error;
  } catch { /* sin cuerpo */ }
  return porDefecto;
}

async function consultar() {
  let resp;
  try {
    resp = await fetch(`${API}/${encodeURIComponent(estado.id)}`, { cache: "no-store" });
  } catch {
    setTimeout(consultar, 2000); // corte momentáneo: se vuelve a probar
    return;
  }
  if (resp.status === 404) return errorProgreso("El análisis ya no está en el servidor (pasaron más de 30 minutos). Volvé a enviar el video.");
  if (!resp.ok) return errorProgreso(await mensajeDe(resp, "El servidor tuvo un problema con este análisis."));
  const datos = await resp.json();
  if (datos.estado === "error") return errorProgreso(datos.error || "El análisis falló.");
  if (datos.estado === "listo" && datos.resultado) return mostrarResultado(datos.resultado);
  mostrarProgreso(datos);
  setTimeout(consultar, 1000);
}

function mostrarProgreso(d) {
  const cola = $("#textoCola");
  const iEtapa = d.etapa ? ETAPAS.indexOf(d.etapa) : -1;
  if (d.estado === "en_cola") {
    $("#tituloProgreso").textContent = "Esperando turno";
    const n = d.posicion_en_cola || 0;
    cola.textContent = n > 0
      ? `Hay ${n} ${n === 1 ? "análisis" : "análisis"} antes que el tuyo. Analizamos uno por vez.`
      : "Tu video es el próximo.";
    cola.hidden = false;
  } else {
    $("#tituloProgreso").textContent = "Analizando el video";
    cola.hidden = true;
  }
  const total = iEtapa < 0 ? 0 : (iEtapa + Math.min(1, Math.max(0, d.progreso || 0))) / ETAPAS.length;
  $("#rellenoProgreso").style.width = `${(total * 100).toFixed(1)}%`;
  $("#barraProgreso").setAttribute("aria-valuenow", String(Math.round(total * 100)));
  for (const li of $$("#listaEtapas li")) {
    const j = ETAPAS.indexOf(li.dataset.etapa);
    li.classList.toggle("hecha", j < iEtapa);
    li.classList.toggle("actual", j === iEtapa);
  }
}

function errorProgreso(texto) {
  $("#tituloProgreso").textContent = "No se pudo analizar";
  $("#textoCola").hidden = true;
  $("#errorProgresoTexto").textContent = texto;
  $("#errorProgreso").hidden = false;
  for (const li of $$("#listaEtapas li")) li.classList.remove("actual");
}

function simularAnalisis() {
  const pasos = 12;
  let i = 0;
  const avanzar = () => {
    const etapa = Math.min(ETAPAS.length - 1, Math.floor(i / pasos));
    mostrarProgreso({ estado: "procesando", etapa: ETAPAS[etapa], progreso: (i % pasos) / pasos });
    i++;
    if (i <= pasos * ETAPAS.length) setTimeout(avanzar, 90);
    else mostrarResultado(estado.resultadoDemo);
  };
  avanzar();
}

/* ---------------- 4. resultado ---------------- */

const video = $("#video");
const lienzo = $("#lienzo");
const ctx = lienzo.getContext("2d");
const reproductor = $("#reproductor");
let geom = { s: 1, ox: 0, oy: 0 };

function mostrarResultado(res) {
  estado.resultado = res;
  res.vuelos = res.vuelos || [];
  res.trayectoria = res.trayectoria || [];
  const marcados = Array.isArray(res.armados) ? res.armados : res.vuelos.flatMap((v, k) => (v.es_armado ? [k] : []));
  estado.armados = new Set(marcados);

  const hayGolpe = res.vuelos.some((v) => v.toque === 3 && esNum(v.inicio_sobre_red_m));
  $("#notaTercer").textContent = hayGolpe ? "" : "(este análisis no lo trae)";

  for (const c of $$("[data-filtro]")) c.checked = !!estado.filtros[c.dataset.filtro];

  if (video.src !== estado.url) video.src = estado.url;
  mostrar("resultado");
  renderLista();
  ajustarLienzo();
  dibujar();
}

function fps() {
  return (estado.resultado && estado.resultado.fps) || 30;
}

function cuadroActual() {
  const res = estado.resultado;
  const n = res.trayectoria.length || res.n_cuadros || 1;
  const f = estado.tMedia != null
    ? Math.round(estado.tMedia * fps())
    : Math.floor(video.currentTime * fps() + 1e-3);
  return Math.max(0, Math.min(n - 1, f));
}

function irACuadro(f) {
  video.pause();
  estado.tMedia = null;
  video.currentTime = Math.max(0, (f + 0.25) / fps());
}

/* tamaño del lienzo = caja del <video>; la imagen puede tener franjas (object-fit: contain) */
function ajustarLienzo() {
  const res = estado.resultado;
  if (!res) return;
  const caja = video.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  lienzo.style.width = `${caja.width}px`;
  lienzo.style.height = `${caja.height}px`;
  lienzo.width = Math.round(caja.width * dpr);
  lienzo.height = Math.round(caja.height * dpr);
  const W = res.ancho || video.videoWidth || caja.width;
  const H = res.alto || video.videoHeight || caja.height;
  const s = Math.min(caja.width / W, caja.height / H);
  geom = { s, ox: (caja.width - W * s) / 2, oy: (caja.height - H * s) / 2, dpr };
}

new ResizeObserver(() => { ajustarLienzo(); dibujar(); }).observe(reproductor);
video.addEventListener("loadedmetadata", () => { ajustarLienzo(); dibujar(); });

/* sincronización con el video */
if ("requestVideoFrameCallback" in HTMLVideoElement.prototype) {
  const alCuadro = (_ahora, meta) => {
    estado.tMedia = meta.mediaTime;
    dibujar();
    video.requestVideoFrameCallback(alCuadro);
  };
  video.requestVideoFrameCallback(alCuadro);
} else {
  const bucle = () => {
    if (!video.paused) dibujar();
    requestAnimationFrame(bucle);
  };
  requestAnimationFrame(bucle);
}
video.addEventListener("seeking", () => { estado.tMedia = null; });
for (const ev of ["seeked", "pause", "loadeddata"]) video.addEventListener(ev, dibujar);

/* ---- dibujo ---- */

function yRed(x) {
  const r = estado.resultado.red;
  if (r.x2 === r.x1) return r.y1;
  return r.y1 + ((r.y2 - r.y1) * (x - r.x1)) / (r.x2 - r.x1);
}

function trazo(c, ini, fin) {
  const t = estado.resultado.trayectoria;
  c.beginPath();
  let abierto = false;
  for (let f = Math.max(0, ini); f <= Math.min(fin, t.length - 1); f++) {
    const p = t[f];
    if (!p || p[0] == null || p[1] == null) { abierto = false; continue; }
    if (abierto) c.lineTo(p[0], p[1]); else c.moveTo(p[0], p[1]);
    abierto = true;
  }
  c.stroke();
}

function etiqueta(c, u, texto, x, y, color, lado = "der") {
  c.font = `600 ${15 * u}px "Barlow Condensed", "Arial Narrow", sans-serif`;
  const w = c.measureText(texto).width;
  const padX = 6 * u;
  const alto = 21 * u;
  const x0 = lado === "der" ? x + 8 * u : lado === "izq" ? x - 8 * u - w - 2 * padX : x - w / 2 - padX;
  const y0 = y - alto / 2;
  c.fillStyle = "rgba(16, 28, 48, .82)";
  c.beginPath();
  if (c.roundRect) c.roundRect(x0, y0, w + 2 * padX, alto, 4 * u); else c.rect(x0, y0, w + 2 * padX, alto);
  c.fill();
  c.fillStyle = color;
  c.textBaseline = "middle";
  c.fillText(texto, x0 + padX, y + 0.5 * u);
}

function dibujar() {
  const res = estado.resultado;
  if (!res || $(".pantalla-resultado").hidden) return;
  const c = ctx;
  const { s, ox, oy, dpr } = geom;
  c.setTransform(1, 0, 0, 1, 0, 0);
  c.clearRect(0, 0, lienzo.width, lienzo.height);
  c.setTransform(dpr * s, 0, 0, dpr * s, dpr * ox, dpr * oy);
  const u = 1 / s; // 1 px de pantalla en unidades del video
  c.lineCap = "round";
  c.lineJoin = "round";

  const f = cuadroActual();
  const F = fps();
  const filtros = estado.filtros;
  const red = res.red;

  // la red
  if (filtros.red && red) {
    c.strokeStyle = "rgba(0,0,0,.45)";
    c.lineWidth = 5 * u;
    linea(c, { x: red.x1, y: red.y1 }, { x: red.x2, y: red.y2 });
    c.strokeStyle = "#ffffff";
    c.lineWidth = 2.5 * u;
    linea(c, { x: red.x1, y: red.y1 }, { x: red.x2, y: red.y2 });
    etiqueta(c, u, "red", red.x1, red.y1 - 16 * u, "#ffffff", "centro");
  }

  // vuelos que no son armados: línea fina mientras ocurren
  if (filtros.todosVuelos) {
    res.vuelos.forEach((v, k) => {
      if (estado.armados.has(k) || f < v.ini || f > v.fin + 0.5 * F) return;
      c.strokeStyle = "rgba(255,255,255,.6)";
      c.lineWidth = 2 * u;
      trazo(c, v.ini, Math.min(f, v.fin));
    });
  }

  // golpe del 3er toque
  if (filtros.tercerToque) {
    res.vuelos.forEach((v) => {
      if (v.toque !== 3 || !Array.isArray(v.inicio_xy) || !esNum(v.inicio_sobre_red_m)) return;
      const visible = filtros.todasLineas || (f >= v.ini && f <= v.fin + F);
      if (!visible) return;
      const [x, y] = v.inicio_xy;
      c.setLineDash([5 * u, 5 * u]);
      c.strokeStyle = COLOR_GOLPE;
      c.lineWidth = 1.5 * u;
      linea(c, { x, y }, { x, y: yRed(x) });
      c.setLineDash([]);
      c.beginPath();
      c.moveTo(x, y - 7 * u); c.lineTo(x + 7 * u, y); c.lineTo(x, y + 7 * u); c.lineTo(x - 7 * u, y); c.closePath();
      c.fillStyle = COLOR_GOLPE;
      c.fill();
      etiqueta(c, u, `golpe ${conSigno(v.inicio_sobre_red_m)} m`, x, y, COLOR_GOLPE, "izq");
    });
  }

  // armados
  let panel = null;
  [...estado.armados].sort((a, b) => a - b).forEach((k) => {
    const v = res.vuelos[k];
    if (!v) return;
    const activo = f >= v.ini && f <= v.fin + 2 * F;
    if (!activo && !filtros.todasLineas) return;
    const col = COLORES[v.clase] || "#ffffff";
    const hasta = activo ? Math.min(f, v.fin) : v.fin;
    const enCurso = activo && f >= v.ini;
    if (enCurso) panel = { k, v };

    c.globalAlpha = activo ? 1 : 0.55;
    c.strokeStyle = "rgba(0,0,0,.4)";
    c.lineWidth = 7 * u;
    trazo(c, v.ini, hasta);
    c.strokeStyle = col;
    c.lineWidth = 4.5 * u;
    trazo(c, v.ini, hasta);

    const apiceVisto = !activo || f >= (v.apice_frame ?? v.ini);
    if (apiceVisto && Array.isArray(v.apice_xy)) {
      const [xa, ya] = v.apice_xy;
      const yr = yRed(xa);
      if (filtros.altura) {
        c.setLineDash([6 * u, 5 * u]);
        c.strokeStyle = col;
        c.lineWidth = 2 * u;
        linea(c, { x: xa, y: ya }, { x: xa, y: yr });
        c.setLineDash([]);
        if (esNum(v.sobre_red_m)) etiqueta(c, u, `${conSigno(v.sobre_red_m)} m`, xa, (ya + yr) / 2, col, "der");
      }
      c.beginPath();
      c.arc(xa, ya, 6 * u, 0, Math.PI * 2);
      c.fillStyle = col;
      c.fill();
      if (filtros.tiempo && esNum(v.tiempo_s)) etiqueta(c, u, `${num(v.tiempo_s)} s`, xa, ya - 20 * u, col, "centro");
    }
    c.globalAlpha = 1;
  });

  // la pelota y su estela corta
  const t = res.trayectoria;
  c.strokeStyle = "rgba(255,255,255,.75)";
  c.lineWidth = 2 * u;
  trazo(c, f - 8, f);
  const p = t[f];
  if (p && p[0] != null) {
    c.beginPath();
    c.arc(p[0], p[1], 11 * u, 0, Math.PI * 2);
    c.lineWidth = 4.5 * u;
    c.strokeStyle = "rgba(0,0,0,.5)";
    c.stroke();
    c.lineWidth = 2.5 * u;
    c.strokeStyle = "#ffffff";
    c.stroke();
  }

  actualizarPanel(panel);
  actualizarLectura(f);
  marcarActivo(f);
}

/* recuadro arriba a la izquierda con el armado en curso */
let panelPrevio = "";
function actualizarPanel(panel) {
  const div = $("#panelActivo");
  const clave = panel ? `${panel.k}|${estado.filtros.altura}|${estado.filtros.tiempo}` : "";
  if (clave === panelPrevio) return;
  panelPrevio = clave;
  if (!panel) { div.hidden = true; return; }
  const { k, v } = panel;
  const datos = [];
  if (estado.filtros.altura && esNum(v.sobre_red_m)) {
    datos.push(`<div class="pa-dato"><b>${conSigno(v.sobre_red_m)} m</b><span>sobre la red</span></div>`);
  }
  if (estado.filtros.tiempo && esNum(v.tiempo_s)) {
    datos.push(`<div class="pa-dato"><b>${num(v.tiempo_s)} s</b><span>tiempo</span></div>`);
  }
  div.style.setProperty("--color", COLORES[v.clase] || "#fff");
  div.innerHTML = `<div class="pa-titulo">Armado ${NOMBRE_CLASE[v.clase] || ""}</div>`
    + `<div class="pa-vuelo"><small style="color:inherit;opacity:.75">vuelo ${k}</small></div>`
    + (datos.length ? `<div class="pa-datos">${datos.join("")}</div>` : "");
  div.hidden = false;
}

let lecturaPrevia = -1;
function actualizarLectura(f) {
  if (f === lecturaPrevia) return;
  lecturaPrevia = f;
  const n = estado.resultado.trayectoria.length || estado.resultado.n_cuadros || 0;
  $("#lectura").textContent = `Cuadro ${f} de ${Math.max(0, n - 1)}   ${num(f / fps())} s`;
}

/* ---- lista de vuelos ---- */

function renderLista() {
  const res = estado.resultado;
  const ul = $("#listaVuelos");
  const mostrarTodos = estado.filtros.todosVuelos;
  const indices = res.vuelos.map((_, k) => k).filter((k) => mostrarTodos || estado.armados.has(k));
  $("#cuentaVuelos").textContent = mostrarTodos
    ? `(${res.vuelos.length})`
    : `(${indices.length} de ${res.vuelos.length})`;

  ul.replaceChildren();
  if (indices.length === 0) {
    const li = document.createElement("li");
    li.className = "lista-vacia";
    li.textContent = mostrarTodos
      ? "No se encontraron vuelos de la pelota en este video."
      : "Ningún vuelo está marcado como armado. Activá \"Todos los vuelos\" para marcar uno.";
    ul.append(li);
    estado.activoLista = -1;
    return;
  }
  for (const k of indices) ul.append(filaVuelo(k, res.vuelos[k]));
  estado.activoLista = -1;
  marcarActivo(cuadroActual());
}

function filaVuelo(k, v) {
  const armado = estado.armados.has(k);
  const li = document.createElement("li");
  li.className = `vuelo clase-${v.clase || "ninguna"}${armado ? " armado" : ""}`;
  li.dataset.k = String(k);

  const titulo = armado
    ? `Armado ${NOMBRE_CLASE[v.clase] || ""}`
    : v.toque ? `${ordinal(v.toque)} toque` : "Vuelo";
  const partes = [];
  if (armado && v.toque) partes.push(`${ordinal(v.toque)} toque`);
  if (esNum(v.t_ini) && esNum(v.t_fin)) partes.push(`${num(v.t_ini, 1)}–${num(v.t_fin, 1)} s`);
  if (v.toque === 3 && esNum(v.inicio_sobre_red_m)) partes.push(`golpe ${conSigno(v.inicio_sobre_red_m)} m`);

  const altura = esNum(v.sobre_red_m) ? conSigno(v.sobre_red_m) : "?";
  const tiempo = esNum(v.tiempo_s) ? num(v.tiempo_s) : "?";

  const saltar = document.createElement("button");
  saltar.type = "button";
  saltar.className = "vuelo-saltar";
  saltar.setAttribute("aria-label", `Ir al vuelo ${k}: ${titulo}, ${altura} metros sobre la red, ${tiempo} segundos`);
  saltar.innerHTML = `
    <span class="vuelo-num">${k}</span>
    <span class="vuelo-info"><strong>${titulo}</strong><span>${partes.join(", ")}</span></span>
    <span class="vuelo-dato"><b>${altura}</b><i>m</i><span>sobre la red</span></span>
    <span class="vuelo-dato"><b>${tiempo}</b><i>s</i><span>tiempo</span></span>`;
  saltar.addEventListener("click", () => irACuadro(v.ini));

  const marcar = document.createElement("button");
  marcar.type = "button";
  marcar.className = "vuelo-marcar";
  marcar.setAttribute("aria-pressed", String(armado));
  marcar.textContent = armado ? "Quitar armado" : "Es armado";
  marcar.title = armado ? "Desmarcar este vuelo como armado" : "Marcar este vuelo como armado";
  marcar.addEventListener("click", () => {
    if (estado.armados.has(k)) estado.armados.delete(k); else estado.armados.add(k);
    panelPrevio = null;
    renderLista();
    const nuevo = $(`.vuelo[data-k="${k}"] .vuelo-marcar`);
    if (nuevo) nuevo.focus();
    dibujar();
  });

  li.append(saltar, marcar);
  return li;
}

function marcarActivo(f) {
  const vuelos = estado.resultado.vuelos;
  let k = -1;
  for (let i = 0; i < vuelos.length; i++) if (f >= vuelos[i].ini && f <= vuelos[i].fin) k = i;
  if (k === estado.activoLista) return;
  estado.activoLista = k;
  const ul = $("#listaVuelos");
  for (const li of ul.querySelectorAll(".vuelo")) li.classList.toggle("activo", Number(li.dataset.k) === k);
  const li = ul.querySelector(".vuelo.activo");
  if (li && ul.scrollHeight > ul.clientHeight) {
    const arriba = li.offsetTop - ul.offsetTop;
    if (arriba < ul.scrollTop || arriba + li.offsetHeight > ul.scrollTop + ul.clientHeight) {
      ul.scrollTo({ top: arriba - 8, behavior: "smooth" });
    }
  }
}

/* ---- filtros ---- */

for (const caja of $$("[data-filtro]")) {
  caja.addEventListener("change", () => {
    estado.filtros[caja.dataset.filtro] = caja.checked;
    guardarFiltros();
    panelPrevio = null;
    if (caja.dataset.filtro === "todosVuelos") renderLista();
    dibujar();
  });
}

/* ---- controles ---- */

$("#cuadroAnterior").addEventListener("click", () => irACuadro(cuadroActual() - 1));
$("#cuadroSiguiente").addEventListener("click", () => irACuadro(cuadroActual() + 1));
$("#velocidad").addEventListener("change", (e) => { video.playbackRate = Number(e.target.value); });

document.addEventListener("keydown", (e) => {
  if ($(".pantalla-resultado").hidden) return;
  if (e.target.closest("input, textarea, select")) return;
  if (e.key === ",") { e.preventDefault(); irACuadro(cuadroActual() - 1); }
  if (e.key === ".") { e.preventDefault(); irACuadro(cuadroActual() + 1); }
});

$("#otroVideo2").addEventListener("click", reiniciar);

/* ---------------- voto ---------------- */

for (const b of $$(".voto-boton")) {
  b.addEventListener("click", () => {
    if (estado.votoEnviado) return;
    estado.voto = b.dataset.bien === "true";
    for (const o of $$(".voto-boton")) o.setAttribute("aria-pressed", String(o === b));
    $("#enviarVoto").disabled = false;
  });
}

$("#enviarVoto").addEventListener("click", async () => {
  if (estado.voto == null || estado.votoEnviado) return;
  const salida = $("#estadoVoto");
  const cuerpo = { bien: estado.voto, comentario: $("#comentario").value.trim() };
  const terminar = (texto) => {
    estado.votoEnviado = true;
    $("#voto").classList.add("enviado");
    for (const el of $$("#voto button, #voto textarea")) el.disabled = true;
    salida.textContent = texto;
  };

  if (ES_DEMO || !estado.id) {
    terminar("Gracias. En el modo demo el voto no se envía a ningún lado.");
    return;
  }
  $("#enviarVoto").disabled = true;
  salida.textContent = "Enviando…";
  try {
    const resp = await fetch(`${API}/${encodeURIComponent(estado.id)}/voto`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cuerpo),
    });
    if (resp.ok) return terminar("¡Gracias! Tu voto quedó guardado.");
    if (resp.status === 404) return terminar("El análisis ya expiró (pasaron más de 30 minutos), así que el voto no se guardó.");
    salida.textContent = await mensajeDe(resp, "No se pudo guardar el voto. Probá de nuevo.");
  } catch {
    salida.textContent = "No pudimos conectarnos con el servidor. Probá de nuevo.";
  }
  $("#enviarVoto").disabled = false;
});

/* ---------------- modo demo ---------------- */

async function iniciarDemo() {
  $("#etiquetaDemo").hidden = false;
  const texto = document.querySelector(".elegir-texto .nota");
  texto.textContent = "Modo demo: elegí IMG2.mov. El resultado sale de ejemplos/IMG2.resultado.json, sin servidor.";
  for (const ruta of RUTAS_DEMO) {
    try {
      const r = await fetch(ruta, { cache: "no-store" });
      if (r.ok) { estado.resultadoDemo = await r.json(); return; }
    } catch { /* se prueba la siguiente */ }
  }
  $("#demoJson").hidden = false;
}

$("#entradaJson").addEventListener("change", async (e) => {
  const archivo = e.target.files[0];
  if (!archivo) return;
  try {
    estado.resultadoDemo = JSON.parse(await archivo.text());
    $("#demoJson").hidden = true;
  } catch {
    errorElegir("Ese archivo no es un JSON válido.");
  }
});

mostrar("elegir");
if (ES_DEMO) iniciarDemo();
