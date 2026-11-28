# Cómo programar una publicación

1. Crea una carpeta aquí con la fecha y hora de Chile en el nombre: `AAAA-MM-DD_HHMM_nombre`
   (ej. `2026-11-30_1930_reparto-de-clientes`).
2. Pon adentro:
   - **Post de una imagen:** 1 JPG + `texto.txt`.
   - **Carrusel:** de 2 a 10 JPG (salen en orden de nombre: `01-...jpg`, `02-...jpg`) + `texto.txt`.
   - **Historia:** el nombre de la carpeta termina en `-historia` y lleva 1 JPG (sin texto).
3. En GitHub Desktop: **Commit** + **Push origin**.

GitHub revisa cada 15 minutos (puede atrasarse un poco). Cuando llega la hora, publica en @vimwebchile
y mueve la carpeta a `publicados/` (con el link en `publicados/registro.txt`). Si algo falla 3 veces,
queda en `con-error/` con el motivo en `error.txt`. Antes de hacer pull en GitHub Desktop, haz **Fetch origin**:
el bot también guarda cambios en el repositorio.
