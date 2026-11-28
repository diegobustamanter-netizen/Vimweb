"""
Bot de publicaciones de @vimwebchile en GitHub Actions (funciona con el PC apagado).

Cómo se usa:
  - Cada publicación es una carpeta dentro de programados/ con la fecha y hora (de Chile) en el nombre:
        programados/2026-11-28_2300_dominio-hosting-web/
    Adentro:
      - post de una imagen: 1 JPG + texto.txt
      - carrusel: de 2 a 10 JPG (salen en orden de nombre: 01-, 02-, ...) + texto.txt
      - historia: el nombre de la carpeta termina en "-historia" y lleva 1 JPG (sin texto: la API no lo permite)
  - Cada 15 minutos GitHub revisa si a alguna carpeta ya le llegó su hora. Si es así, la publica en Instagram
    y la mueve a publicados/ (con el link de la publicación en publicados/registro.txt).
  - Si falla 3 veces, la carpeta pasa a con-error/ con el motivo en error.txt.

Las imágenes ya están en este repositorio público, así que Instagram las descarga directo de
raw.githubusercontent.com. El token de Instagram va como secreto del repositorio (IG_TOKEN), nunca en un archivo.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

ZONA = ZoneInfo('America/Santiago')
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROGRAMADOS = os.path.join(RAIZ, 'programados')
PUBLICADOS = os.path.join(RAIZ, 'publicados')
CON_ERROR = os.path.join(RAIZ, 'con-error')
REGISTRO = os.path.join(PUBLICADOS, 'registro.txt')

API = os.environ.get('IG_API', 'https://graph.facebook.com/v25.0').rstrip('/')
TOKEN = os.environ.get('IG_TOKEN', '').strip()
IG_ID = os.environ.get('IG_ID', '17841474376152614').strip()
REPO = os.environ.get('GITHUB_REPOSITORY', 'diegobustamanter-netizen/Vimweb')
RAMA = os.environ.get('RAMA', 'main')
RAW = os.environ.get('RAW_BASE', f'https://raw.githubusercontent.com/{REPO}/{RAMA}').rstrip('/')
SIMULAR = os.environ.get('SIMULAR', '0') == '1'
HACER_COMMIT = os.environ.get('HACER_COMMIT', '1') == '1'
MAX_INTENTOS = 3


def ahora():
    return datetime.now(ZONA)


def log(texto):
    print(texto.replace(TOKEN, '***') if TOKEN else texto, flush=True)


def api(metodo, ruta, datos=None):
    datos = dict(datos or {})
    datos['access_token'] = TOKEN
    url = f'{API}/{ruta}'
    cuerpo = None
    if metodo == 'GET':
        url += '?' + urllib.parse.urlencode(datos)
    else:
        cuerpo = urllib.parse.urlencode(datos).encode('utf-8')
    req = urllib.request.Request(url, data=cuerpo, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        detalle = e.read().decode('utf-8', 'replace')
        try:
            err = json.loads(detalle)['error']
            detalle = f"{err.get('message')} (código {err.get('code')})"
        except Exception:
            pass
        raise RuntimeError(f'Instagram respondió {e.code}: {detalle}') from None


def esperar_contenedor(cid, que):
    estado = ''
    for _ in range(24):
        estado = api('GET', cid, {'fields': 'status_code'}).get('status_code', '')
        if estado == 'FINISHED':
            return
        if estado in ('ERROR', 'EXPIRED'):
            raise RuntimeError(f'Instagram no aceptó {que} (estado {estado}).')
        time.sleep(5)
    raise RuntimeError(f'Instagram no terminó de procesar {que} (estado {estado}).')


def url_publica(carpeta_rel, archivo):
    partes = [urllib.parse.quote(p) for p in (carpeta_rel.replace(os.sep, '/') + '/' + archivo).split('/')]
    return RAW + '/' + '/'.join(partes)


def revisar_url(url):
    req = urllib.request.Request(url, method='HEAD')
    with urllib.request.urlopen(req, timeout=60) as r:
        tipo = r.headers.get('Content-Type', '')
    if not tipo.startswith('image/jpeg'):
        raise RuntimeError(f'El link público no responde como imagen JPG ({tipo}): {url}')


def leer_post(ruta):
    nombre = os.path.basename(ruta)
    fotos = sorted(f for f in os.listdir(ruta) if f.lower().endswith(('.jpg', '.jpeg')))
    pngs = [f for f in os.listdir(ruta) if f.lower().endswith('.png')]
    es_historia = nombre.endswith('-historia')
    texto = ''
    txt = os.path.join(ruta, 'texto.txt')
    if not os.path.exists(txt):
        otros = [f for f in os.listdir(ruta) if f.lower().endswith('.txt') and f != 'error.txt']
        txt = os.path.join(ruta, otros[0]) if len(otros) == 1 else None
    if txt:
        texto = open(txt, encoding='utf-8-sig').read().replace('\r\n', '\n').strip()
    problemas = []
    if pngs:
        problemas.append(f'tiene PNG ({pngs[0]}): Instagram solo acepta JPG')
    if es_historia:
        if len(fotos) != 1:
            problemas.append(f'una historia lleva 1 JPG y tiene {len(fotos)}')
    else:
        if not 1 <= len(fotos) <= 10:
            problemas.append(f'tiene {len(fotos)} JPG (debe tener entre 1 y 10)')
        if not texto:
            problemas.append('falta texto.txt con el texto de la publicación')
        elif len(texto) > 2200:
            problemas.append(f'el texto tiene {len(texto)} caracteres (máximo 2200)')
    for f in fotos:
        if os.path.getsize(os.path.join(ruta, f)) > 8 * 1024 * 1024:
            problemas.append(f'{f} pesa más de 8 MB')
    return fotos, texto, es_historia, problemas


def publicar(carpeta_rel, fotos, texto, es_historia):
    urls = [url_publica(carpeta_rel, f) for f in fotos]
    for u in urls:
        revisar_url(u)
    if es_historia:
        cid = api('POST', f'{IG_ID}/media', {'image_url': urls[0], 'media_type': 'STORIES'})['id']
        esperar_contenedor(cid, 'la historia')
    elif len(urls) == 1:
        cid = api('POST', f'{IG_ID}/media', {'image_url': urls[0], 'caption': texto})['id']
        esperar_contenedor(cid, 'la imagen')
    else:
        hijos = []
        for i, u in enumerate(urls, 1):
            h = api('POST', f'{IG_ID}/media', {'image_url': u, 'is_carousel_item': 'true'})['id']
            esperar_contenedor(h, f'la imagen {i} del carrusel')
            hijos.append(h)
        cid = api('POST', f'{IG_ID}/media', {'media_type': 'CAROUSEL', 'children': ','.join(hijos), 'caption': texto})['id']
        esperar_contenedor(cid, 'el carrusel')
    mid = api('POST', f'{IG_ID}/media_publish', {'creation_id': cid})['id']
    try:
        return api('GET', mid, {'fields': 'permalink'}).get('permalink') or mid
    except Exception:
        return mid


def mover(origen, destino_dir):
    os.makedirs(destino_dir, exist_ok=True)
    destino = os.path.join(destino_dir, os.path.basename(origen))
    n = 2
    while os.path.exists(destino):
        destino = os.path.join(destino_dir, f'{os.path.basename(origen)} ({n})')
        n += 1
    shutil.move(origen, destino)


def anotar(linea):
    os.makedirs(PUBLICADOS, exist_ok=True)
    with open(REGISTRO, 'a', encoding='utf-8') as f:
        f.write(linea + '\n')


def git(*args):
    subprocess.run(['git', *args], cwd=RAIZ, check=True)


def guardar_cambios(mensaje):
    if not HACER_COMMIT:
        return
    git('config', 'user.name', 'vimwebchile-bot')
    git('config', 'user.email', '41898282+github-actions[bot]@users.noreply.github.com')
    git('add', '-A')
    if subprocess.run(['git', 'diff', '--cached', '--quiet'], cwd=RAIZ).returncode == 0:
        return
    git('commit', '-m', mensaje)
    for intento in range(3):
        if subprocess.run(['git', 'push'], cwd=RAIZ).returncode == 0:
            return
        git('pull', '--rebase')
    raise RuntimeError('No se pudo guardar el cambio en GitHub (git push).')


def main():
    if not TOKEN:
        log('ERROR: falta el secreto IG_TOKEN (Settings > Secrets and variables > Actions).')
        return 1
    os.makedirs(PROGRAMADOS, exist_ok=True)
    momento = ahora()
    carpetas = sorted(d for d in os.listdir(PROGRAMADOS) if os.path.isdir(os.path.join(PROGRAMADOS, d)))
    pendientes, futuras = [], []
    for d in carpetas:
        try:
            cuando = datetime.strptime(d[:15], '%Y-%m-%d_%H%M').replace(tzinfo=ZONA)
        except ValueError:
            log(f'AVISO: "{d}" no empieza con AAAA-MM-DD_HHMM_ (ej. 2026-11-28_2300_nombre). Se ignora.')
            continue
        (pendientes if cuando <= momento else futuras).append((cuando, d))

    if SIMULAR:
        yo = api('GET', IG_ID, {'fields': 'id,username'})
        log(f"Cuenta: @{yo.get('username')} · id {yo.get('id')} (token OK)")
        log(f"Hora en Chile: {momento:%d-%m-%Y %H:%M}")
        for cuando, d in pendientes + futuras:
            ruta = os.path.join(PROGRAMADOS, d)
            fotos, texto, hist, problemas = leer_post(ruta)
            tipo = 'historia' if hist else ('carrusel de %d' % len(fotos) if len(fotos) > 1 else 'imagen')
            estado = 'TOCA AHORA' if (cuando, d) in pendientes else f'sale el {cuando:%d-%m-%Y a las %H:%M}'
            log(f'- {d}: {tipo} · {estado}' + (f' · PROBLEMA: {"; ".join(problemas)}' if problemas else ''))
            if not problemas:
                for f in fotos:
                    revisar_url(url_publica(os.path.relpath(ruta, RAIZ), f))
                log('  links públicos de las imágenes OK')
        if not carpetas:
            log('No hay nada en programados/.')
        log('SIMULACIÓN: no se publicó nada.')
        return 0

    if not pendientes:
        prox = f' Próxima: {futuras[0][1]}' if futuras else ''
        log(f'{momento:%d-%m-%Y %H:%M}: no toca nada.{prox}')
        return 0

    codigo = 0
    for cuando, d in pendientes:
        ruta = os.path.join(PROGRAMADOS, d)
        rel = os.path.relpath(ruta, RAIZ)
        fotos, texto, hist, problemas = leer_post(ruta)
        archivo_intentos = os.path.join(ruta, '.intentos')
        try:
            if problemas:
                raise ValueError('; '.join(problemas))
            enlace = publicar(rel, fotos, texto, hist)
        except Exception as e:
            codigo = 1
            msj = str(e).replace(TOKEN, '***') if TOKEN else str(e)
            n = (int(open(archivo_intentos).read().strip() or 0) if os.path.exists(archivo_intentos) else 0) + 1
            if isinstance(e, ValueError):
                n = MAX_INTENTOS  # error del contenido: no sirve reintentar
            log(f'ERROR en {d} (intento {n} de {MAX_INTENTOS}): {msj}')
            if n >= MAX_INTENTOS:
                with open(os.path.join(ruta, 'error.txt'), 'w', encoding='utf-8') as f:
                    f.write(f'{ahora():%Y-%m-%d %H:%M} {msj}\n')
                if os.path.exists(archivo_intentos):
                    os.remove(archivo_intentos)
                mover(ruta, CON_ERROR)
                mensaje = f'bot: {d} pasa a con-error'
            else:
                with open(archivo_intentos, 'w') as f:
                    f.write(str(n))
                mensaje = f'bot: intento {n} fallido en {d}'
            try:
                guardar_cambios(mensaje)
            except Exception as e2:
                log(f'ERROR al guardar en GitHub: {e2}')
            continue
        # Ya está publicado: se mueve a publicados/ y se guarda en GitHub para no repetirlo
        if os.path.exists(archivo_intentos):
            os.remove(archivo_intentos)
        mover(ruta, PUBLICADOS)
        anotar(f'{ahora():%Y-%m-%d %H:%M} OK {d} {enlace}')
        log(f'OK: publicado {d} {enlace}')
        try:
            guardar_cambios(f'bot: publicado {d}')
        except Exception as e:
            log(f'ERROR: se publicó {d}, pero no se pudo guardar en GitHub ({e}). Muévelo a publicados/ a mano para que no se repita.')
            return 1
    return codigo


if __name__ == '__main__':
    sys.exit(main())
