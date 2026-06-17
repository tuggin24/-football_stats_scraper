# Football Stats Scraper

Proyecto Python para extraer estadisticas de futbol desde 365scores.com de forma manual, moderada y mantenible.

URL base:

```text
https://www.365scores.com/es
```

## Objetivo

Extraer estadisticas como tarjetas, disparos, disparos al arco, goles, asistencias, xG, toques y promedios para jugadores o equipos especificos. La salida principal es JSON.

## Modos de uso

El scraper tiene tres modos:

### Modo natural: reportes por consulta

Genera reportes TXT a partir de una frase simple. Soporta pedidos de jugador por competicion/seleccion y ultimos partidos de equipos o selecciones.

```powershell
# Messi en la seleccion argentina
.\.venv\Scripts\python.exe main.py --ask "datos de messi en la seleccion argentina" --output messi_argentina_report.txt

# Messi en MLS
.\.venv\Scripts\python.exe main.py --ask "dame los datos de messi en MLS" --output messi_mls_report.txt

# Haaland en Premier League
.\.venv\Scripts\python.exe main.py --ask "estadisticas de haaland en premier league" --output haaland_premier_report.txt

# Ultimos partidos de una seleccion
.\.venv\Scripts\python.exe main.py --ask "ultimos 10 partidos de la seleccion de portugal" --output portugal_last_10.txt

# Ultimos partidos de un club
.\.venv\Scripts\python.exe main.py --ask "ultimos 5 partidos de barcelona" --output barcelona_last_5.txt
```

### Modo 1: Perfil detallado de jugador por URL

Extrae hasta 24 metricas por competicion usando el endpoint `/web/athletes/` de 365scores. Es el modo mas completo para jugadores individuales.

```powershell
# Un solo jugador con competicion especifica
.\.venv\Scripts\python.exe main.py --player-url "https://www.365scores.com/es/football/player/christian-eriksen-1661#competitionId=25"

# Varios jugadores en un solo comando
.\.venv\Scripts\python.exe main.py `
  --player-url `
    "https://www.365scores.com/es/football/player/christian-eriksen-1661#competitionId=25" `
    "https://www.365scores.com/es/football/player/lionel-messi-874#competitionId=104" `
  --output eriksen_messi.json

# Sin competitionId: devuelve todas las competiciones del jugador
.\.venv\Scripts\python.exe main.py --player-url "https://www.365scores.com/es/football/player/christian-eriksen-1661"

# Reporte completo en TXT con promedios por partido y por 90 minutos
.\.venv\Scripts\python.exe main.py --players "Lionel Messi" --competition-id 104 --report-format txt --output messi_report.txt
```

**Como encontrar la URL de un jugador:**
1. Abre `https://www.365scores.com/es` y busca el jugador.
2. Ingresa al perfil del jugador.
3. Copia la URL del navegador. Incluye el `#competitionId=N` si quieres filtrar por competicion.

**Metricas disponibles en este modo:**
Apariciones, Minutos jugados, Goles, Asistencias, Puntaje, Tarjetas Amarillas, Tarjetas Rojas, Total de tiros, Tiros al arco, Tiros fuera del arco, Toques, xG, xA, xG concedidos, xG de remates al arco, Goles de cabeza, Goles de derecha, Goles de zurda, Goles de tiro libre, Goles en el area, Goles fuera del area, Grandes chances creadas, Grandes chances perdidas, Grandes ocasiones convertidas.

### Modo 2: Jugador por nombre + ID de competicion

Resuelve el nombre del jugador via busqueda interna de 365scores y luego obtiene el perfil detallado.

```powershell
# Messi en MLS (competitionId=104)
.\.venv\Scripts\python.exe main.py --players "Lionel Messi" --competition-id 104

# Haaland en Premier League (competitionId=2)
.\.venv\Scripts\python.exe main.py --players "Erling Haaland" --competition-id 2 --output haaland_pl.json
```

**IDs de competicion frecuentes:**

| Competicion         | competitionId |
|---------------------|---------------|
| LaLiga              | 11            |
| Premier League      | 2             |
| Serie A             | 17            |
| Bundesliga          | 25            |
| Ligue 1             | 13            |
| Champions League    | 572           |
| MLS                 | 104           |

### Modo 3: Estadisticas de equipo (ranking)

Extrae el ranking de jugadores del equipo en la competicion principal.

```powershell
# Por nombre de equipo
.\.venv\Scripts\python.exe main.py --teams "Barcelona" --output barcelona_stats.json

# Varios equipos
.\.venv\Scripts\python.exe main.py --teams "Barcelona" "Real Madrid"

# Por nombre de jugador (resuelve el equipo automaticamente)
.\.venv\Scripts\python.exe main.py --players "Lionel Messi"
```

**Metricas disponibles en este modo:**
Goles, Goles esperados (xG), Asistencias, Asistencias esperadas (xA), Tarjetas Amarillas, Tarjetas Rojas, Rating 365, Goles y Asistencias, Atajadas por partido, Barridas ganadas por partido, Intercepciones por partido, Porteria a cero, Penaltis convertidos, Penaltis parados.

## Limitaciones conocidas

**Faltas y corners no disponibles a nivel de temporada:**
Ni el endpoint de perfil de jugador (`/web/athletes/`) ni el de ranking de equipo (`/web/stats/`) exponen faltas ni corners como estadistica acumulada de temporada. 365scores trata estas metricas como datos de partido individual. Para obtenerlas se necesitaria iterar sobre cada partido del jugador/equipo de forma separada, lo cual esta fuera del alcance actual del proyecto.

**Solo 5 ultimos partidos por jugador:**
El campo `lastMatches` del endpoint `/web/athletes/` incluye los 5 partidos mas recientes con minutos jugados, goles y rating. No incluye faltas ni corners.

## Estructura del proyecto

```text
football_stats_scraper/
  src/
    config.py       # URLs, parametros API, keywords de metricas
    logger.py       # Logs a consola y archivo
    scraper.py      # Logica de fetch y endpoints 365scores
    parser.py       # Parseo de respuestas API
    cleaner.py      # Normalizacion de registros
    storage.py      # Guardado de JSON/CSV con timestamp
  data/
    raw/            # Respuestas crudas de cada ejecucion
    processed/      # JSONs procesados finales
  logs/             # scraper.log persistente
  main.py           # CLI principal
  requirements.txt
  README.md
```

## Instalacion

Desde PowerShell:

```powershell
cd "C:\Users\agust\OneDrive\Documents\football_stats_scraper"
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

Si PowerShell bloquea la activacion del entorno virtual:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

> Nota: usa `.\.venv\Scripts\python.exe` directamente en vez de `python` si el alias de Windows Store interfiere.

## Opciones CLI completas

```text
--player-url URL [URL ...]    URL(s) de perfil de jugador en 365scores
--ask TEXTO                   Consulta natural para reporte TXT de jugador
--competition-id N            ID de competicion para --players
--players NOMBRE [NOMBRE ...] Nombres de jugadores (modo ranking o con --competition-id)
--teams EQUIPO [EQUIPO ...]   Nombres de equipos (modo ranking)
--output ARCHIVO              Nombre del archivo de salida en data/processed/
--report-format json|txt      Formato de salida; txt funciona en modo jugador detallado
--no-playwright               Deshabilitar Playwright, solo requests/tablas/JSON embebido
--url URL                     URL generica para el flujo HTML basico
```

## Ejecuciones de prueba documentadas

```powershell
# Equipo: 199 registros (LaLiga, ranking jugadores)
.\.venv\Scripts\python.exe main.py --teams "Barcelona" --output barcelona_365scores_api.json

# Jugador por nombre, ranking: 11 registros
.\.venv\Scripts\python.exe main.py --players "Lionel Messi" --output messi_365scores_api.json

# Jugador por URL con competicion: 72 registros (Bundesliga)
.\.venv\Scripts\python.exe main.py `
  --player-url "https://www.365scores.com/es/football/player/christian-eriksen-1661#competitionId=25" `
  --output christian_eriksen_365scores_player.json

# Jugador por nombre + competition-id: 71 registros (MLS + CONCACAF + Finalissima)
.\.venv\Scripts\python.exe main.py --players "Lionel Messi" --competition-id 104 --output messi_mls_detail.json

# Dos jugadores por URL en un solo comando: 81 registros
.\.venv\Scripts\python.exe main.py `
  --player-url `
    "https://www.365scores.com/es/football/player/christian-eriksen-1661#competitionId=25" `
    "https://www.365scores.com/es/football/player/lionel-messi-874#competitionId=104" `
  --output multi_player_url_test.json
```

## Salidas

```text
data/raw/         Respuestas JSON/HTML crudas de cada ejecucion (con timestamp)
data/processed/   JSONs procesados finales
logs/scraper.log  Log persistente de todas las ejecuciones
```

## Uso Responsable

Ejecuta el scraper manualmente y con moderacion. El delay entre requests esta configurado en 2 segundos. Respeta `robots.txt`, terminos de uso y cualquier restriccion del sitio. No uses este proyecto para scraping agresivo ni para evadir protecciones. Si el servidor responde con 401, 403 o 429, el scraper se detiene automaticamente.
