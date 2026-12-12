"""Lectores de otros portales de empleo (ademas de LinkedIn).
Cada funcion devuelve ofertas con el mismo formato que LinkedIn:
id, titulo, empresa, ubicacion, fecha (AAAA-MM-DD), link, portal, descripcion (resumen)."""
import hashlib
import html
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def bajar(url, intentos=3):
    """Texto de la pagina; None si el portal no responde."""
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept-Language": "es-AR,es;q=0.9"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return ""
            time.sleep(4 * (i + 1))
        except Exception:
            time.sleep(4 * (i + 1))
    return None


def limpio(fragmento):
    texto = html.unescape(re.sub(r"<[^>]+>", " ", fragmento))
    return re.sub(r"\s+", " ", texto).strip()


# ---------------------------------------------------------------- Computrabajo
CT = "https://ar.computrabajo.com"
CT_ZONAS = ["capital-federal", "pilar", "vicente-lopez", "san-isidro"]
CT_BUSQUEDAS = ["recepcionista", "asistente-administrativa", "office-manager",
                "secretaria", "administrativa", "asistente-de-gerencia",
                "atencion-al-cliente"]


def fecha_relativa(texto, hoy):
    t = texto.lower()
    if "hoy" in t or "hora" in t or "minuto" in t:
        return hoy.strftime("%Y-%m-%d")
    if "ayer" in t:
        return (hoy - timedelta(days=1)).strftime("%Y-%m-%d")
    m = re.search(r"(\d+)\s*d", t)
    if "más de" in t or "mas de" in t or not m:
        return None
    return (hoy - timedelta(days=int(m.group(1)))).strftime("%Y-%m-%d")


def extraer_computrabajo(pagina, hoy):
    ofertas = []
    for bloque in pagina.split("<article")[1:]:
        m_id = re.search(r"data-id='?\"?([0-9A-F]{32})", bloque)
        m_tit = re.search(r'<a class="js-o-link[^>]*href="([^"#]+)[^>]*>(.*?)</a>', bloque, re.S)
        if not (m_id and m_tit):
            continue
        parrafos = re.findall(r'<p class="[^"]*fc_base mt5">(.*?)</p>', bloque, re.S)
        m_fec = re.search(r'<p class="fs13 fc_aux[^>]*>(.*?)</p>', bloque, re.S)
        fecha = fecha_relativa(limpio(m_fec.group(1)), hoy) if m_fec else None
        if not fecha:
            continue
        ofertas.append({
            "id": "8" + str(int(m_id.group(1)[:12], 16)),   # solo digitos, como LinkedIn
            "titulo": limpio(m_tit.group(2)),
            "empresa": re.sub(r"^\d[,.]\d\s+", "", limpio(parrafos[0])) if parrafos else "",
            "ubicacion": limpio(parrafos[1]) if len(parrafos) > 1 else "",
            "fecha": fecha,
            "link": CT + m_tit.group(1),
            "portal": "Computrabajo",
        })
    return ofertas


def buscar_computrabajo(hoy, paginas=2, pausa=1.5):
    """(ofertas, fallos)"""
    encontradas, fallos = {}, 0
    for zona in CT_ZONAS:
        for q in CT_BUSQUEDAS:
            for p in range(1, paginas + 1):
                url = "%s/trabajo-de-%s-en-%s?pubdate=15%s" % (
                    CT, q, zona, "&p=%d" % p if p > 1 else "")
                pagina = bajar(url)
                time.sleep(pausa)
                if pagina is None:
                    fallos += 1
                    break
                nuevas = extraer_computrabajo(pagina, hoy)
                if not nuevas:
                    break
                for o in nuevas:
                    encontradas.setdefault(o["id"], o)
    return list(encontradas.values()), fallos


# ------------------------------------------------------------------- Talent.com
TL = "https://ar.talent.com"
TL_BUSQUEDAS = ["recepcionista", "asistente administrativa", "office manager",
                "secretaria", "administrativa", "asistente de gerencia"]
TL_LUGARES = ["Buenos Aires", "Pilar", "Vicente Lopez", "San Isidro"]


def extraer_talent(pagina, hoy):
    ofertas = []
    for bloque in pagina.split('data-job-id="')[1:]:
        m_href = re.search(r'href="(/view\?id=\d+)"', bloque)
        m_aria = re.search(r'aria-label="[^"]*? for (.*?) at (.*?)"', bloque)
        m_fec = re.search(r'dateTime="(\d{4}-\d\d-\d\d)', bloque)
        if not (m_href and m_aria and m_fec):
            continue
        m_ubi = re.search(r'class="JobCard_location[^>]*>(.*?)</', bloque, re.S)
        m_snip = re.search(r'class="JobCard_snippet[^>]*>(.*?)(?:<!--|<a )', bloque, re.S)
        ofertas.append({
            "id": "9" + m_href.group(1).split("=")[1],
            "titulo": limpio(m_aria.group(1)),
            "empresa": limpio(m_aria.group(2)),
            "ubicacion": limpio(m_ubi.group(1)) if m_ubi else "",
            "fecha": m_fec.group(1),
            "link": TL + m_href.group(1),
            "portal": "Talent.com",
            "descripcion": limpio(html.unescape(m_snip.group(1))) if m_snip else "",
        })
    return ofertas


def buscar_talent(hoy, pausa=1.5):
    encontradas, fallos = {}, 0
    for lugar in TL_LUGARES:
        for q in TL_BUSQUEDAS:
            url = "%s/jobs?%s" % (TL, urllib.parse.urlencode({"k": q, "l": lugar}))
            pagina = bajar(url)
            time.sleep(pausa)
            if pagina is None:
                fallos += 1
                continue
            for o in extraer_talent(pagina, hoy):
                encontradas.setdefault(o["id"], o)
    return list(encontradas.values()), fallos


def leer_computrabajo(link):
    """Texto del aviso de Computrabajo; None si no responde."""
    pagina = bajar(link, intentos=2)
    if pagina is None:
        return None
    i = pagina.find("Descripci")
    if i < 0:
        return ""
    trozo = pagina[i:i + 12000]
    fin = trozo.find("<h2", 20)
    if fin > 0:
        trozo = trozo[:fin]
    return limpio(trozo)[:4000]
