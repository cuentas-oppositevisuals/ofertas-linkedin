/** @OnlyCurrentDoc */
// Programa de la planilla "Ofertas LinkedIn - Registro de postulaciones".
// Se pega en la planilla: Extensiones > Apps Script.
// La clave NO va acá: se escribe en la pestaña "Clave" de la planilla, celda B1
// (12 caracteres o más).

var COLUMNAS = ['id', 'estado', 'cambiado', 'fecha', 'puesto', 'empresa',
  'ubicacion', 'zona', 'link', 'publicada', 'puntos', 'idioma'];
var ESTADOS = ['mandada', 'descartada', 'pendiente'];

function doPost(e) {
  var pedido;
  try { pedido = JSON.parse(e.postData.contents); } catch (x) { return responder({ error: 'pedido' }); }
  var clave = leerClave();
  if (clave.length < 12) return responder({ error: 'sin-clave' });
  if (pedido.clave !== clave) {
    Utilities.sleep(2000);               // frena a quien pruebe claves
    return responder({ error: 'clave' });
  }
  var candado = LockService.getScriptLock();
  candado.waitLock(20000);
  try {
    var hoja = obtenerHoja('Marcas');
    var marcas = leer(hoja);
    var cambio = false;
    (pedido.cambios || []).forEach(function (m) {
      if (!m || !/^\d{1,20}$/.test(m.id) || ESTADOS.indexOf(m.estado) < 0) return;
      var anterior = marcas[m.id];
      if (!anterior || Number(m.cambiado) > anterior.cambiado) {
        marcas[m.id] = limpiar(m);
        cambio = true;
      }
    });
    var lista = Object.keys(marcas).map(function (k) { return marcas[k]; });
    lista.sort(function (a, b) { return b.cambiado - a.cambiado; });
    if (cambio) {
      guardar(hoja, lista);
      resumir(lista);
    }
    return responder({ ok: true, marcas: lista });
  } finally {
    candado.releaseLock();
  }
}

function leerClave() {
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var hoja = libro.getSheetByName('Clave');
  if (!hoja) {
    obtenerHoja('Marcas');
    hoja = libro.insertSheet('Clave');
    hoja.getRange(1, 1, 1, 1).setValues([['Escribí la clave en B1 (12 caracteres o más):']]);
  }
  return String(hoja.getRange(1, 2, 1, 1).getValues()[0][0] || '').trim();
}

function responder(datos) {
  return ContentService.createTextOutput(JSON.stringify(datos))
    .setMimeType(ContentService.MimeType.JSON);
}

function obtenerHoja(nombre) {
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var hoja = libro.getSheetByName(nombre);
  if (hoja) return hoja;
  if (nombre === 'Marcas') {             // usa la primera pestaña si está vacía
    var primera = libro.getSheets()[0];
    if (primera.getLastRow() <= 1) return primera.setName(nombre);
  }
  return libro.insertSheet(nombre);
}

function limpiar(m) {
  var r = {};
  COLUMNAS.forEach(function (c) { r[c] = String(m[c] == null ? '' : m[c]).slice(0, 300); });
  r.cambiado = Number(m.cambiado) || 0;
  r.puntos = Number(m.puntos) || 0;
  r.fecha = Utilities.formatDate(new Date(r.cambiado), 'America/Argentina/Buenos_Aires', 'dd/MM/yyyy HH:mm');
  r.link = 'https://www.linkedin.com/jobs/view/' + r.id;
  return r;
}

function leer(hoja) {
  var marcas = {};
  if (hoja.getLastRow() < 2) return marcas;
  hoja.getRange(2, 1, hoja.getLastRow() - 1, COLUMNAS.length).getValues().forEach(function (fila) {
    var m = {};
    COLUMNAS.forEach(function (c, i) { m[c] = fila[i]; });
    m.id = String(m.id);
    if (!m.id) return;
    m.cambiado = Number(m.cambiado) || 0;
    m.puntos = Number(m.puntos) || 0;
    marcas[m.id] = m;
  });
  return marcas;
}

function guardar(hoja, lista) {
  var filas = [COLUMNAS].concat(lista.map(function (m) {
    return COLUMNAS.map(function (c) {
      // el apóstrofo guarda todo como texto: nada se interpreta como fórmula
      return typeof m[c] === 'number' ? m[c] : "'" + m[c];
    });
  }));
  hoja.clearContents();
  hoja.getRange(1, 1, filas.length, COLUMNAS.length).setValues(filas);
  hoja.setFrozenRows(1);
}

function resumir(lista) {
  var hoy = new Date().getTime();
  function contar(estado, dias) {
    return lista.filter(function (m) {
      return m.estado === estado && (!dias || hoy - m.cambiado < dias * 864e5);
    }).length;
  }
  var filas = [['Período', 'Mandadas', 'Descartadas'],
    ['Últimas 24 horas', contar('mandada', 1), contar('descartada', 1)],
    ['Últimos 7 días', contar('mandada', 7), contar('descartada', 7)],
    ['Últimos 30 días', contar('mandada', 30), contar('descartada', 30)],
    ['Total', contar('mandada'), contar('descartada')]];
  var hoja = obtenerHoja('Resumen');
  hoja.clearContents();
  hoja.getRange(1, 1, filas.length, 3).setValues(filas);
}
