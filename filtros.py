"""Clasifica cada oferta por zona y por si esta en ingles o pide ingles."""
import re
import unicodedata


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


# ----------------------------------------------------------------------- zonas
LOCALIDADES = {
    "pilar": ["pilar", "del viso", "villa rosa", "manzanares", "fatima",
              "presidente derqui"],
    "vlopez": ["vicente lopez", "olivos", "florida", "munro", "la lucila",
               "villa martelli", "carapachay", "villa adelina"],
    "sanisidro": ["san isidro", "martinez", "acassuso", "beccar", "boulogne"],
}


def zona(titulo, ubicacion, descripcion=""):
    partes = [p.strip() for p in normalizar(ubicacion).split(",")]
    lugar = partes[0].replace("partido de ", "")
    # Otros portales indican el barrio y "Capital Federal" ("Balvanera, Capital Federal")
    if "capital federal" in partes or (lugar == "retiro" and len(partes) == 1):
        return "retiro" if lugar == "retiro" else "caba"
    for clave, nombres in LOCALIDADES.items():
        if lugar in nombres:
            return clave
    t, d = normalizar(titulo), normalizar(descripcion)
    generico = lugar in ("buenos aires", "buenos aires y alrededores",
                         "greater buenos aires", "argentina",
                         "ciudad autonoma de buenos aires") \
        or lugar.startswith("comuna")
    if generico:
        if re.search(r"\bretiro\b", t) or re.search(
                r"\b(zona|barrio|en|oficinas? en) (de )?retiro\b", d):
            return "retiro"
        # el titulo suele aclarar la zona cuando la ubicacion es generica
        for clave, nombres in LOCALIDADES.items():
            if any(re.search(r"\b%s\b" % n, t) for n in nombres if n != "florida"):
                return clave
        if "alrededores" in lugar or "greater" in lugar or lugar == "argentina":
            return "sinprecisar"
        return "caba"
    return "otra"


# ---------------------------------------------------------------------- ingles
EN = set("the and of to with for you your our we are is will be this that "
         "from have as on or an in at".split())
ES = set("el la los las de del y que con para por una un en se su sus es "
         "como al o nuestro somos".split())
TITULO_INGLES = re.compile(
    r"\b(assistant|analyst|manager|specialist|support|customer|service|agent|"
    r"intern|internship|buyer|purchaser|coordinator|lead|supervisor of|"
    r"representative|officer|associate|desk|trainee|executive|sales|the|and)\b")
# "office manager", "e-commerce", etc. se usan tambien en avisos en castellano
PIDE_EN_TITULO = re.compile(
    r"bilingue|bilingual|english|ingles|portugu|aleman|german|french|frances")
MENCION = re.compile(r"\bingles\b|\benglish\b|\bbilingue\b|\bbilingual\b|\bportugues\b")
OPCIONAL = re.compile(
    r"no (es )?excluyente|deseable|valora|se valorara|plus|preferente|"
    r"preferible|no (se )?requi|no (es )?necesari|sin ingles|opcional|suma")


def en_ingles(texto):
    palabras = re.findall(r"[a-z]+", normalizar(texto))
    return sum(p in EN for p in palabras) > sum(p in ES for p in palabras) * 1.3


def idioma(titulo, descripcion):
    """'ingles'  = el aviso esta en ingles
       'pide'    = en castellano, pero requiere ingles u otro idioma
       'deseable'= menciona el ingles como no obligatorio
       'ok'      = no pide ingles
       'sinver'  = todavia no se pudo leer el aviso completo"""
    t = normalizar(titulo)
    if descripcion and en_ingles(descripcion):
        return "ingles"
    if PIDE_EN_TITULO.search(t) and not OPCIONAL.search(t):
        return "pide"
    palabras_titulo = len(TITULO_INGLES.findall(t))
    if not descripcion:
        return "ingles" if palabras_titulo and "office manager" not in t else "sinver"
    estado = "ok"
    lineas = [l for l in re.split(r"[\n.;•]", normalizar(descripcion)) if l.strip()]
    for linea in lineas:
        if MENCION.search(linea):
            if not OPCIONAL.search(linea):
                return "pide"
            estado = "deseable"
    return estado
