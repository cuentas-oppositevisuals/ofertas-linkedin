"""Busca en LinkedIn las ofertas de las ultimas 2 semanas que encajan con el perfil
y genera ofertas.html (y ofertas.json) en esta misma carpeta.

Uso:  python buscar_ofertas.py
Solo usa la libreria estandar de Python.
"""
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import portales
from filtros import idioma, normalizar, zona

CARPETA = Path(__file__).resolve().parent
ARCHIVO_JSON = CARPETA / "ofertas.json"
ARCHIVO_HTML = CARPETA / "ofertas.html"
ARCHIVO_LOG = CARPETA / "ultima_ejecucion.log"

# ---------------------------------------------------------------------- perfil
UBICACION = "Buenos Aires, Argentina"
DIAS = 14
PAGINAS_POR_BUSQUEDA = 4          # 10 ofertas por pagina
HORAS_ENTRE_ACTUALIZACIONES = 2

# Busquedas que se lanzan en LinkedIn
BUSQUEDAS = [
    "office manager",
    "asistente administrativa",
    "recepcionista",
    "asistente de gerencia",
    "asistente ejecutiva",
    "secretaria",
    "administrativa",
    "atencion al cliente",
    "asistente de compras",
    "agencia de viajes",
]

# Busquedas extra centradas en las zonas de interes
ZONAS_BUSQUEDA = ["Pilar, Buenos Aires, Argentina",
                  "Vicente López, Buenos Aires, Argentina"]   # incluye San Isidro
BUSQUEDAS_ZONA = ["administrativa", "recepcionista", "asistente", "secretaria"]

# Lectura de avisos completos (para detectar si piden ingles)
SEGUNDOS_MAX_DETALLE = 600
SEGUNDOS_MAX_PORTALES = 240
ORDEN_PORTALES = {"LinkedIn": 0, "Computrabajo": 1, "Talent.com": 2}
EMPRESAS_GENERICAS = ["importanteempresa", "confidencial", "reservado"]
URL_DETALLE = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/"

# Palabras en el titulo -> puntos. Coincidencia alta = puestos buscados.
TERMINOS = {
    "office manager": 10, "recepcion": 10, "receptionist": 10, "front desk": 9,
    "asistente administrativ": 10, "auxiliar administrativ": 9,
    "administrative assistant": 10, "asistente de gerencia": 10,
    "asistente ejecutiv": 9, "executive assistant": 9, "asistente de direccion": 9,
    "secretari": 9, "administrativ": 7, "admin assistant": 8,
    "atencion al cliente": 6, "atencion al publico": 6, "customer service": 4,
    "back office": 5, "gestion documental": 6, "documentacion": 5,
    "compras": 5, "proveedores": 5, "cuentas corrientes": 5,
    "turismo": 5, "viajes": 5, "travel": 4, "ventas online": 4,
    "encargad": 4, "office assistant": 8, "asistente de oficina": 9,
    "team assistant": 8, "office coordinator": 9, "asistente ceo": 9,
    "administracion": 6, "at. cliente": 6, "atencion telefonica": 5,
    "asistente": 4, "guest": 4, "mostrador": 4, "e-commerce": 4,
}
# Titulos que casi seguro no encajan con el perfil
DESCARTAR = [
    "desarrollador", "developer", "engineer", "ingenier", "programador",
    "data scien", "devops", "qa ", "abogad", "contador", "medic", "enfermer",
    "chofer", "arquitect", "software",
]

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"


def descargar(params, intentos=4):
    url = URL + "?" + urllib.parse.urlencode(params)
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept-Language": "es-AR,es;q=0.9"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 400:      # no hay mas paginas
                return ""
            time.sleep(4 * (i + 1))
        except Exception:
            time.sleep(4 * (i + 1))
    return None


def limpiar(fragmento):
    return html.unescape(re.sub(r"<[^>]+>", "", fragmento)).strip()


def extraer(pagina):
    ofertas = []
    for bloque in pagina.split("<li>")[1:]:
        m_id = re.search(r"urn:li:jobPosting:(\d+)", bloque)
        m_tit = re.search(r'base-search-card__title">(.*?)</h3>', bloque, re.S)
        if not (m_id and m_tit):
            continue
        m_emp = re.search(r'base-search-card__subtitle">(.*?)</h4>', bloque, re.S)
        m_ubi = re.search(r'job-search-card__location">(.*?)</span>', bloque, re.S)
        m_fec = re.search(r'<time[^>]*datetime="([\d-]+)"', bloque)
        ofertas.append({
            "id": m_id.group(1),
            "titulo": limpiar(m_tit.group(1)),
            "empresa": limpiar(m_emp.group(1)) if m_emp else "",
            "ubicacion": limpiar(m_ubi.group(1)) if m_ubi else "",
            "fecha": m_fec.group(1) if m_fec else "",
            "link": "https://www.linkedin.com/jobs/view/" + m_id.group(1),
            "portal": "LinkedIn",
        })
    return ofertas


def leer_aviso(id_):
    """Texto completo del aviso; None si LinkedIn pide esperar."""
    try:
        req = urllib.request.Request(URL_DETALLE + id_, headers={
            "User-Agent": UA, "Accept-Language": "es-AR,es;q=0.9"})
        with urllib.request.urlopen(req, timeout=30) as r:
            pagina = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return "" if e.code in (404, 410) else None
    except Exception:
        return None
    m = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', pagina, re.S)
    if not m:
        return ""
    return limpiar(re.sub(r"<br\s*/?>|</li>|</p>|</ul>", "\n", m.group(1)))


def completar_avisos(ofertas):
    """Lee los avisos que faltan, primero los de mejor encaje, sin saturar al portal."""
    inicio, rechazos = time.time(), 0
    faltan = sorted((o for o in ofertas if not o.get("descripcion")),
                    key=lambda o: (o["puntos"], o["fecha"]), reverse=True)
    for o in faltan:
        if o.get("portal", "LinkedIn") != "LinkedIn":
            continue
        if time.time() - inicio > SEGUNDOS_MAX_DETALLE or rechazos >= 6:
            break
        texto = leer_aviso(o["id"])
        if texto is None:
            rechazos += 1
            time.sleep(15 * rechazos)
            continue
        rechazos = 0
        o["descripcion"] = texto
        time.sleep(2.5)
    # Computrabajo: avisos de a uno, con tope de tiempo
    inicio = time.time()
    for o in faltan:
        if o.get("portal") != "Computrabajo" or o.get("descripcion"):
            continue
        if time.time() - inicio > SEGUNDOS_MAX_PORTALES:
            break
        texto = portales.leer_computrabajo(o["link"])
        if texto:
            o["descripcion"] = texto
        time.sleep(1.2)


def clave_repetida(o):
    """Misma oferta publicada en varios portales: mismo puesto y misma empresa."""
    empresa = re.sub(r"[^a-z0-9]", "", normalizar(o["empresa"]))
    if len(empresa) < 3 or any(g in empresa for g in EMPRESAS_GENERICAS):
        return None
    return re.sub(r"[^a-z0-9]", "", normalizar(o["titulo"])) + "|" + empresa


def quitar_repetidas(ofertas):
    """Deja una sola copia de cada oferta (LinkedIn primero) y anota en que otros portales esta."""
    ordenadas = sorted(ofertas, key=lambda o: ORDEN_PORTALES.get(o.get("portal", "LinkedIn"), 9))
    vistas, resultado = {}, []
    for o in ordenadas:
        clave = clave_repetida(o)
        base = vistas.get(clave) if clave else None
        if base is None:
            if clave:
                vistas[clave] = o
            resultado.append(o)
            continue
        otros = base.setdefault("tambien", [])
        if o.get("portal") != base.get("portal") and not any(t["portal"] == o["portal"] for t in otros):
            otros.append({"portal": o["portal"], "link": o["link"]})
        for t in o.get("tambien", []):
            if t["portal"] != base.get("portal") and not any(x["portal"] == t["portal"] for x in otros):
                otros.append(t)
        if o["fecha"] > base["fecha"]:
            base["fecha"] = o["fecha"]
    return resultado


def puntuar(titulo):
    t = normalizar(titulo)
    if any(d in t for d in DESCARTAR):
        return 0
    return max((p for term, p in TERMINOS.items() if term in t), default=0)


def proxima_publicacion(inicio=None):
    """Hora estimada de la proxima publicacion: cada corrida lanza la siguiente
    a las HORAS_ENTRE_ACTUALIZACIONES de haber empezado, y tarda lo mismo en publicar."""
    return (datetime.now(timezone.utc) + timedelta(hours=HORAS_ENTRE_ACTUALIZACIONES)
            ).astimezone().isoformat(timespec="seconds")


def escribir_pagina(datos):
    plantilla = (CARPETA / "plantilla.html").read_text("utf-8")
    liviano = dict(datos, ofertas=[
        {k: v for k, v in o.items() if k != "descripcion"} for o in datos["ofertas"]])
    incrustado = json.dumps(liviano, ensure_ascii=False).replace("</", "<\\/")
    ARCHIVO_HTML.write_text(plantilla.replace("/*__DATOS__*/null", incrustado), "utf-8")


def solo_pagina():
    """Rearma la pagina con los datos guardados, sin consultar LinkedIn.
    Sirve para publicar cambios de diseno en un minuto."""
    if not ARCHIVO_JSON.exists():
        return main()
    datos = json.loads(ARCHIVO_JSON.read_text("utf-8"))
    try:
        sigue = datetime.fromisoformat(datos["proxima"]) > datetime.now(timezone.utc)
    except (KeyError, ValueError):
        sigue = False
    if not sigue:
        datos["proxima"] = proxima_publicacion()
    escribir_pagina(datos)
    ARCHIVO_LOG.write_text("OK: pagina rearmada con %d ofertas guardadas\n"
                           % len(datos["ofertas"]), "utf-8")
    print(ARCHIVO_LOG.read_text("utf-8").strip())
    return 0


def main():
    ahora = datetime.now().astimezone()
    limite = (ahora - timedelta(days=DIAS)).strftime("%Y-%m-%d")

    anteriores, grupo_previo = {}, None
    if ARCHIVO_JSON.exists():
        try:
            guardado = json.loads(ARCHIVO_JSON.read_text("utf-8"))
            grupo_previo = guardado.get("grupo")
            for o in guardado["ofertas"]:
                anteriores[o["id"]] = o
        except Exception:
            pass
    primera_vez = not anteriores

    encontradas, fallos = {}, 0
    consultas = [(b, UBICACION) for b in BUSQUEDAS] + \
        [(b, z) for z in ZONAS_BUSQUEDA for b in BUSQUEDAS_ZONA]
    # Para que LinkedIn rechace menos, cada vuelta hace la mitad de las busquedas
    # y la siguiente la otra mitad. Sin datos previos se hacen todas.
    grupo = None
    if anteriores:
        grupo = 1 if grupo_previo == 0 else 0
        consultas = consultas[grupo::2]
    for busqueda, lugar in consultas:
        for pag in range(PAGINAS_POR_BUSQUEDA):
            pagina = descargar({
                "keywords": busqueda, "location": lugar,
                "f_TPR": "r%d" % (DIAS * 86400), "sortBy": "DD",
                "start": pag * 10})
            if pagina is None:
                fallos += 1
                break
            nuevas = extraer(pagina)
            if not nuevas:
                break
            for o in nuevas:
                o.setdefault("busquedas", [])
                if o["id"] in encontradas:
                    o = encontradas[o["id"]]
                else:
                    encontradas[o["id"]] = o
                if busqueda not in o["busquedas"]:
                    o["busquedas"].append(busqueda)
            time.sleep(1.5)

    # Otros portales (cada uno puede fallar sin afectar al resto)
    hoy = datetime.now()
    por_portal, fallos_portales = {}, {}
    for nombre, buscar in (("Computrabajo", portales.buscar_computrabajo),
                           ("Talent.com", portales.buscar_talent)):
        try:
            nuevas, f = buscar(hoy)
        except Exception as e:
            print("Portal %s: error %s" % (nombre, e))
            nuevas, f = [], 1
        por_portal[nombre] = len(nuevas)
        if f:
            fallos_portales[nombre] = f
        for o in nuevas:
            if not o["fecha"] or o["fecha"] < limite:
                continue
            o["busquedas"] = []
            encontradas.setdefault(o["id"], o)

    # Si no se pudo leer nada, no pisar los datos buenos que ya habia
    if not encontradas:
        ARCHIVO_LOG.write_text(
            "%s  ERROR: los portales no respondieron; no se actualiza la pagina\n"
            % ahora.isoformat(timespec="seconds"), "utf-8")
        print(ARCHIVO_LOG.read_text("utf-8").strip())
        return 1

    # Conservar ofertas vistas antes que sigan dentro de las 2 semanas
    for id_, o in anteriores.items():
        encontradas.setdefault(id_, o)

    ofertas = []
    for o in encontradas.values():
        if o["fecha"] and o["fecha"] < limite:
            continue
        o["puntos"] = puntuar(o["titulo"])
        previa = anteriores.get(o["id"])
        o["visto"] = previa["visto"] if previa and previa.get("visto") \
            else ahora.isoformat(timespec="seconds")
        o["nueva"] = (not primera_vez) and previa is None
        if previa and previa.get("descripcion"):
            o["descripcion"] = previa["descripcion"]
        ofertas.append(o)
    for o in ofertas:
        o.setdefault("portal", "LinkedIn")
    ofertas = quitar_repetidas(ofertas)
    completar_avisos(ofertas)
    for o in ofertas:
        texto = o.get("descripcion", "")
        o["zona"] = zona(o["titulo"], o["ubicacion"], texto)
        o["idioma"] = idioma(o["titulo"], texto)
    ofertas.sort(key=lambda o: (o["fecha"], o["puntos"]), reverse=True)

    datos = {
        "actualizado": ahora.isoformat(timespec="seconds"),
        "proxima": proxima_publicacion(ahora),
        "ubicacion": UBICACION, "dias": DIAS,
        "busquedas": BUSQUEDAS, "consultas": len(consultas), "grupo": grupo,
        "busquedas_fallidas": fallos,
        "portales": por_portal, "portales_fallidos": fallos_portales,
        "ofertas": ofertas,
    }
    ARCHIVO_JSON.write_text(json.dumps(datos, ensure_ascii=False, indent=1), "utf-8")
    escribir_pagina(datos)
    ARCHIVO_LOG.write_text(
        "%s  OK: %d ofertas (%d encajan con el perfil), %d busquedas fallidas, "
        "%d avisos sin leer; portales %s, fallidos %s\n"
        % (datos["actualizado"], len(ofertas),
           sum(1 for o in ofertas if o["puntos"] > 0), fallos,
           sum(1 for o in ofertas if o["idioma"] == "sinver"),
           por_portal, fallos_portales or "ninguno"), "utf-8")
    print(ARCHIVO_LOG.read_text("utf-8").strip())
    return 0


if __name__ == "__main__":
    sys.exit(solo_pagina() if "--solo-pagina" in sys.argv else main())
