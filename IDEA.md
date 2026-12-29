# SWL Notes — Especificación de diseño

| | |
|---|---|
| **Estado** | Diseño cerrado y mockup aprobado. **Fases 0 a 9 terminadas**: versión 1.0.0, en inglés y en español. |
| **Versión del documento** | 46 (2026-12-28) |
| **Siguiente paso** | Probar la 1.0.0 en uso real |
| **Referencia visual** | [`mockup/`](mockup/): [main.png](mockup/main.png), [config.png](mockup/config.png), [export.png](mockup/export.png) |

Este documento es la **fuente de verdad** del proyecto. Describe el estado final acordado. La
historia de cómo se llegó a cada decisión está en el Anexo A. Los valores marcados como "por defecto"
son configurables o ajustables durante el desarrollo sin cambiar el diseño.

## Índice

1. [Visión general](#1-visión-general)
2. [Conceptos y glosario](#2-conceptos-y-glosario)
3. [Alcance de la versión 1](#3-alcance-de-la-versión-1)
4. [Interfaz de usuario](#4-interfaz-de-usuario)
5. [Reglas de funcionamiento](#5-reglas-de-funcionamiento)
6. [Exportación](#6-exportación)
7. [Arquitectura técnica](#7-arquitectura-técnica)
8. [Datos](#8-datos)
9. [Build, empaquetado e instalación](#9-build-empaquetado-e-instalación)
10. [Riesgos técnicos](#10-riesgos-técnicos)
11. [Plan por fases](#11-plan-por-fases)
- [Anexo A — Registro de decisiones](#anexo-a--registro-de-decisiones)
- [Anexo B — Ejemplo original de Human Text](#anexo-b--ejemplo-original-de-human-text)

---

## 1. Visión general

**SWL Notes** es una aplicación de escritorio para Linux que sirve de **cuaderno de escuchas de
radio** (*Short Wave Listening*). Permite anotar rápidamente qué se oyó, dónde, cuándo y cómo, con
grabaciones de audio e imágenes, y exportar el log en formatos estándar y legibles.

Principios que guían el diseño:

- **Todo en UTC.** Fechas, horas, sesiones y exportes usan siempre UTC.
- **Rápido de anotar.** Se abre la app, se sintoniza y se guarda. Las sesiones se crean solas.
- **CAT opcional.** Funciona igual de bien con un radio portátil sin control que con uno controlado
  por hamlib. Con CAT, la frecuencia, el modo y el nivel se leen solos.
- **Datos portables.** Todo vive en una sola carpeta: si se copia la carpeta, se conserva todo.
- **Instalación limpia.** Se construye en Docker y se instala como paquete `.deb`.
- **Software libre.** Licencia GPL-3.0-or-later.

---

## 2. Conceptos y glosario

| Término | Significado |
|---|---|
| **Escucha** | Un registro del log: una frecuencia oída en un momento dado, con estación, modo, idioma, nivel, SINPO, comentarios y adjuntos. |
| **Sesión** | Grupo de escuchas consecutivas sin pausas de más de 30 minutos entre ellas. Puede cubrir varias bandas. Se crea sola (§5.1). |
| **Banda** | Clasificación de la frecuencia: `MW`, `49m`, `31m`… (§5.2). |
| **Perfil de escucha** | Ubicación desde la que se escucha: país, provincia, ciudad y, opcionalmente, Grid Locator. |
| **Radio / Antena** | Equipos definidos en la configuración. Cada escucha guarda cuáles se usaron. |
| **Adjunto** | Grabación de audio (FLAC) o imagen asociada a una escucha. |
| **CAT** | *Computer Aided Transceiver*: control del radio desde el ordenador. |
| **hamlib / rigctld** | Biblioteca estándar de control de radios y su demonio de red (TCP). |
| **Medidor S** | Nivel de señal en unidades S (S1…S9, y dB por encima de S9). |
| **SINPO** | Valoración subjetiva de 5 dígitos (1–5): **S**eñal, **I**nterferencia, ruido (**N**oise), **P**ropagación, calidad general (**O**verall). |
| **UNID** | Estación no identificada (*unidentified*). |
| **ADIF** | Formato estándar de intercambio de logs de radioaficionado. |
| **EiBi** | Lista gratuita de horarios de radiodifusión en onda corta de Eike Bierwirth ([eibispace.de](http://www.eibispace.de/)), publicada por temporada: **A** = verano, **B** = invierno (§5.5). |

---

## 3. Alcance de la versión 1

**Incluido**

| Área | Funcionalidad | Sección |
|---|---|---|
| Log | Escuchas con frecuencia, estación, modo, idioma, nivel S, SINPO y comentarios con corrección ortográfica ES + EN | §4.5–§4.8 |
| Organización | Árbol Año › Mes › Sesión › Banda › Frecuencia; sesiones automáticas de 30 min | §4.4, §5.1 |
| Edición | Modos *Nueva escucha*, *Viendo* y *Editando*; eliminar con confirmación y papelera | §4.3, §5.4 |
| Radio | Display LED de frecuencia editable; CAT por hamlib (`rigctld` propio o externo) | §4.5, §7.2 |
| Señal | Medidor S con actual, media de 60 s, mínimo y pico | §4.6 |
| Sugerencias | Estación más reciente a ±5 kHz, con lista de anteriores; `UNID` por defecto | §4.7 |
| Horarios | Lista EiBi de la temporada, descargada en segundo plano; propone las emisoras en el aire | §4.7, §5.5 |
| Adjuntos | Grabación FLAC a 24 kHz (máx. 2:00 por defecto), reproducción, imágenes y cualquier archivo (pegar o arrastrar) | §4.9, §7.3 |
| Configuración | Radioescucha, perfiles, radios, antenas, audio y general | §4.10 |
| Apariencia | Tema: seguir el sistema, claro u oscuro | §4.11 |
| Idiomas | Interfaz en 13 idiomas: inglés, español y once más; preparada para otros | §4.12 |
| Exportación | CSV, ADIF (`.adi` / `.adx`) y Human Text; copia al portapapeles | §6 |
| Datos | Carpeta portable con SQLite y `multimedia/`; copia de seguridad en `.zip` | §8 |
| Instalación | `make && sudo make install` mediante Docker y `.deb` | §9 |

**Fuera de alcance por ahora**

- Distribuciones distintas de **Ubuntu 26.04**.
- Cambio del idioma de la interfaz **sin reiniciar**.
- Diccionarios ortográficos distintos de español e inglés.
- Importar logs de otros programas.

---

## 4. Interfaz de usuario

> Las capturas muestran la interfaz **en español**, con la traducción activa. El idioma fuente del
> código es el inglés (§4.12).

### 4.1 Principios de usabilidad

1. **Modo siempre visible.** El panel derecho está siempre en uno de tres modos, indicado con una
   franja de color (§4.3). Nunca hay duda de si *Guardar* crea una escucha o modifica una existente.
2. **Nada solo escondido.** Todo lo que hay en un menú contextual tiene también un botón visible o un
   atajo. El clic derecho es un acelerador, no la única vía.
3. **No se pierde trabajo.** Si hay cambios sin guardar y el usuario cambia de escucha o cierra la
   app, se pregunta **Guardar / Descartar / Cancelar**. La franja muestra "●" si hay cambios pendientes.
4. **Confirmar solo lo destructivo, y con cifras.** Por ejemplo: *"Se eliminarán 1 sesión,
   14 escuchas, 6 grabaciones y 3 imágenes."* El botón por defecto es **Cancelar** (§5.4).
5. **Avisos discretos.** Tras guardar aparece un mensaje en la barra de estado, sin diálogo modal:
   *"Guardado · 5024.8 kHz · 49m"*.
6. **Teclado de primera clase.** Atajos para todo (§4.13), orden de tabulación lógico, y el display
   de frecuencia se puede usar sin ratón.
7. **Siempre listo para anotar.** El panel arranca en *Nueva escucha* y la sesión se crea al guardar.
   En el primer arranque, un asistente breve (radioescucha → ubicación → radio) deja la app lista.
8. **Desactivar en lugar de ocultar.** Lo que no está disponible (p. ej., el medidor S sin CAT) se ve
   gris, con un tooltip que explica el motivo.
9. **UTC visible y estado persistente.** Reloj UTC permanente en la barra de estado. La geometría de
   la ventana, el divisor y el estado del árbol se recuerdan entre usos.

### 4.2 Ventana principal

![Ventana principal](mockup/main.png)

| Zona | Contenido |
|---|---|
| **Barra de herramientas** | ⚙ Configuración · ＋ Nueva sesión (fuerza una sesión nueva, §5.1) · ⇪ Exportar |
| **Panel izquierdo** | Buscador (estación o kHz) y árbol de sesiones (§4.4) |
| **Franja de modo** | Modo actual, sesión activa y tiempo desde la última escucha; botón ✎ Editar |
| **Fila de equipo** | Desplegables de ubicación, radio, antena y entrada de audio; indicador CAT |
| **Display de frecuencia** | LED de 7 segmentos con banda y modo (§4.5); a la derecha, ⏺ Grabar y ▶ Reproducir |
| **Medidor S** | Barras de nivel actual y media de 60 s, con marcas de mínimo y pico (§4.6) |
| **Datos de la escucha** | Estación; modo, idioma, SINPO con ⓘ, 🎙 Grabar (Ctrl+R) y 🔎 Buscarla; comentarios (§4.3, §4.7, §4.8) |
| **Adjuntos** | Tarjetas de grabaciones e imágenes; a la derecha, 📷 Imagen (Ctrl+I) a todo el ancho, correo y compartir (§4.9, §4.14, §4.15) |
| **Acciones** | Descartar · **Guardar (Ctrl+Enter)** |
| **Barra de estado** | Último aviso, estado CAT y reloj UTC |

Comportamiento de la fila de equipo:

- Un cambio en los desplegables de ubicación, radio, antena o audio se aplica a las escuchas
  **siguientes** y se **recuerda** para las próximas escuchas y sesiones, también tras reiniciar.
  Las escuchas ya guardadas conservan sus valores.
- **Indicador CAT**: ● verde = conectado, ● rojo = error (un clic reintenta), gris = el radio no
  tiene CAT.

### 4.3 Modos del panel derecho

| Modo | Franja | Cómo se entra | Qué se puede editar | Guardar (Ctrl+Enter) |
|---|---|---|---|---|
| **Nueva escucha** | verde | Al abrir la app, con ＋ o tras guardar | Todo | Crea una escucha en la sesión activa, o en una nueva si no la hay (§5.1) |
| **Viendo** | gris | Clic en una frecuencia del árbol, o menú *Ver* | Frecuencia, modo, estación, idioma, SINPO y comentarios, como punto de partida. Los datos de la sesión son de solo lectura | Crea una **escucha nueva** con la hora UTC actual (ver abajo) |
| **Editando** | ámbar | Botón ✎, Ctrl+E/F2 o menú *Editar* | Todo, incluidos los adjuntos | **Modifica** la escucha existente. **Esc** cancela |

Al guardar desde **Viendo**:

- La escucha nueva va a la sesión activa. Si no hay ninguna, se crea una sesión nueva con la hora actual.
- Si los comentarios no cambiaron, se pregunta: *"¿Reutilizar el comentario anterior?"*
  **[Reutilizar] [Editar]**.
- Los adjuntos de la escucha original **no** se copian. La nueva guarda una referencia a la original
  (`copied_from_id`).

Al cargar una escucha del árbol con CAT conectado, el radio **se sintoniza** en su frecuencia y modo.
Si hay una grabación en curso, se pregunta antes de cambiar.

Sincronización CAT por modo: en *Nueva escucha* y *Viendo*, el display sigue al radio y el radio
sigue al display (frecuencia y modo). En *Editando* la escucha antigua queda **desacoplada** del
radio: girar el dial no cambia lo que se está corrigiendo. El CAT siempre usa el radio **en uso**
(el recordado en la fila de equipo), no el de la escucha que se está viendo.

**Dial de banda.** Entre la línea Ubicación · Radio · Antena y el display LED, a todo el ancho y
con la altura aproximada del LED, un dial clásico de la banda actual:

- Escala horizontal de la banda más un 15 % a cada lado (sombreado). Marcas altas en los MHz exactos,
  medianas con frecuencia (kHz) en los 100 kHz y cortas en los 50 kHz; en bandas muy anchas o muy
  estrechas los pasos se adaptan (como mucho 40 marcas cortas, etiquetas a 48 px como mínimo).
- Debajo, las estaciones: en **verde** todas las de la sesión activa; en **cian** las de sesiones
  anteriores oídas en los últimos 7 días (configurable en *General → Historial del dial*) a menos de
  una hora de la hora actual, una sola marca por frecuencia y cada nombre una vez (si la sesión
  activa ya la tiene, queda en verde); en ámbar las de EiBi en el
  aire ahora, **solo radiodifusión y solo en onda corta (1,7–30 MHz)**: nunca en LW ni MW, y sin
  utilitarias, digitales (DRM), militares, Volmet, meteo, numéricas, interferidoras, etc.
- Los nombres se acortan si chocan: completo → abreviado (*Radio* = *R.*, *Voice of* = *Vo.*,
  *International* = *Int.*…) → abreviado en dos líneas (partido en un espacio) → siglas (*RRI*; un
  indicativo inicial como *WRMI* se queda solo). Tres filas; eligen primero las de la sesión, luego
  las del registro y por último las de EiBi. Si no
  cabe ni así, queda un punto en la escala.
- Una sombra roja con línea fina marca la posición del receptor.
- Clic en un nombre sintoniza esa estación; clic en la línea o en una frecuencia sintoniza allí
  (redondeado); clic en un punto abre un menú con las estaciones. El CAT sigue como al teclear.
- El bloque de comentarios y el de adjuntos (lista + botones a su derecha) se reparten a partes
  iguales el alto libre; el título *Adjuntos (n)* queda fuera de ese reparto.

**Buscarla.** El botón *🔎 Buscarla*, junto a Grabar, abre en el navegador (con `xdg-open`; si no
está, el navegador del sistema) una búsqueda en Google de lo que suena: *radio station on 820 khz
in English MW heard at night from Camagüey, Cuba*, es decir, la frecuencia en kHz, el idioma si
está puesto (sin `?`), la banda (las de radioaficionados con *ham*), el modo salvo AM, si es de día
o de noche en la ubicación y su ciudad y país. Día o noche es aproximado: de 06 a 18 h en la hora
solar del cuadrado Maidenhead de la ubicación o, si no tiene, en la hora local del ordenador. La
búsqueda se escribe en inglés.

**Tiempo escuchado.** Junto al SINPO, *Escuchado 03:12* cuenta en vivo desde que se sintonizó la
frecuencia. Afinar dentro de la tolerancia de estación (±5 kHz) sigue contando; alejarse más, empezar
una escucha nueva (tras guardar) o abrir una en *Viendo* lo reinicia. Al guardar se anota como
`listened_s` (de sintonizar a guardar); *Editando* conserva el valor guardado, y *Viendo* y *Editando*
lo muestran en gris (*Escuchado 12 min*). Se usa en el tooltip del árbol y en las exportaciones (CSV
`listened_min`, ADIF `TIME_ON`/`TIME_OFF`, Human Text *2113z (12 min)*).

### 4.4 Árbol de sesiones

Niveles: **Año › Mes › Sesión › Banda › Frecuencia**.

```
▾ 2026
  ▸ Enero
  ▾ Febrero
    ▸ Sesión d1, 02:15z
    ▾ Sesión d1, 21:02z          activa
      ▾ MW
          670 - Radio Progreso
          800 - TWN
          1180 - Radio Martí          🎙🖼
      ▾ 49m
          5010 - WRMI Legends
          5024.8 - Radio Rebelde      🎙
    ▸ Sesión d3, 23:40z
```

| Nivel | Formato | Ejemplo (inglés / español) |
|---|---|---|
| Año | número | `2026` |
| Mes | nombre en el idioma de la interfaz | `February` / `Febrero` |
| Sesión | `Session d<día>, <HH:MM>z`: día del mes y hora UTC de inicio | `Session d1, 21:02z` / `Sesión d1, 21:02z` |
| Banda | nombre corto sin espacio (§5.2) | `MW`, `49m`, `FM` |
| Frecuencia | `<kHz> - <estación>` (formato de kHz en §5.3) | `5024.8 - Radio Rebelde` |

- **Orden**: años, meses y sesiones en orden cronológico ascendente. Bandas y frecuencias de menor a
  mayor frecuencia. Si una frecuencia se repite en la sesión, aparece dos veces, ordenada por hora.
- La sesión activa aparece en negrita con la etiqueta *activa*. Al abrir la app, el árbol se
  despliega en ella (o en la última sesión).
- Las etiquetas son limpias: los iconos 🎙🖼 indican adjuntos y el resto va en el **tooltip**
  (ubicación, radio y antena de la sesión, número de escuchas, y hora y nivel de cada escucha).
- **Un clic** en un nodo con hijos lo despliega o contrae. **Un clic** en una frecuencia la carga en
  modo *Viendo*.
- **Menús contextuales**:

  | Nodo | Acciones |
  |---|---|
  | Año, mes, sesión | Exportar…, Eliminar… |
  | Banda | Exportar…, Eliminar… |
  | Frecuencia | Ver, Editar, Eliminar… |

- **Teclado**: ↑↓ navegar · ←→ contraer/desplegar · Enter ver · F2 editar · Supr eliminar.
- **Buscador** (Ctrl+F): filtra el árbol por estación o kHz.

### 4.5 Display de frecuencia

- **10 dígitos en Hz** (`0.000.000.000`, hasta 9,999 GHz) agrupados de 3 en 3, verde sobre negro.
  Los ceros a la izquierda se ven **apagados**, como en un LED real. Los segmentos se dibujan con
  `QPainter`, sin fuentes.
- **Ratón**:
  - Clic en la **mitad superior** de un dígito = +1. Clic en la **mitad inferior** = −1.
  - Rueda arriba = +1. Rueda abajo = −1.
  - Hay **acarreo y préstamo**: 9 + 1 pasa a 0 y suma 1 al dígito de la izquierda, y 0 − 1 pasa a 9
    y resta 1 al de la izquierda.
  - Límites: 0 Hz y el máximo del display, o el rango del radio si hamlib lo informa.
  - Al pasar el ratón, el dígito se ilumina y muestra ▲/▼ en la mitad activa.
- **Teclado**: ←→ elige el dígito, ↑↓ lo cambia, y se puede escribir un valor en kHz y pulsar Enter.
- **Doble clic** abre un campo para escribir la frecuencia directamente.
- A la derecha del display se muestran la **banda** y el **modo** actuales.
- **Lista de bandas**: cualquier clic (izquierdo o derecho) en el recuadro de la banda, o Ctrl+B,
  abre un panel con el mismo estilo LED y dos columnas:
  - **Radiodifusión**: LW, MW, 120m … 11m, **CB** y **FM**; en **AM** (FM en FM).
  - **Radioaficionado (HF)**: 160m … 10m; **LSB** por debajo de 10 MHz y **USB** por encima (60m
    en USB, por convención).
  - Cada fila muestra la banda, sus límites en kHz **según la región UIT** del radioescucha y el
    modo. Las bandas que no existen en esa región (en la Región 2, LW y 75m) se ven en gris, no se
    pueden elegir y su tooltip lo explica; la banda actual va resaltada.
  - Elegir una banda **sintoniza su borde inferior** con su modo (LW y MW, en su primer canal:
    153 / 531 kHz, o 530 kHz en la Región 2), como si el usuario lo hubiera escrito; con CAT, el
    radio la sigue. Teclado: flechas, Enter y Esc. Funciona en los tres modos del panel.
- **Con CAT**, la frecuencia se lee del radio y los cambios hechos en el display se envían al radio
  (§7.2).

### 4.6 Medidor S y SINPO

**Medidor S** (solo si el radio informa del nivel por CAT)

- **Medidor de aguja** en el panel del LED, a la izquierda de los dígitos (que ya no dejan espacio
  vacío a los lados): solo la escala S en arco, S1 … S9 en blanco y +20 +40 +60 dB en azul.
- La **aguja roja** sigue el nivel del radio y se desliza hasta él como una aguja real.
- Bajo la escala, **marcas amarillas** de **mínimo** y **máximo** y un **triángulo verde** en la
  **media móvil de los últimos 60 s**. Todo **se reinicia al cambiar de frecuencia** y vuelve a
  contar hacia los 60 s.
- El texto *actual · media · mín · pico* va en el tooltip.
- Al guardar se registran los cuatro valores.
- Si el radio no informa del nivel, el medidor aparece atenuado, con la aguja en reposo y un tooltip que lo explica.

**SINPO** (siempre visible, con o sin CAT)

- Cinco casillas del 1 al 5, validadas, con leyenda **S I N P O**. El oyente escribe **S, I, N y P**.
- **O (valoración general) es siempre el menor de S, I, N y P**: se calcula sola, se muestra en gris
  y no se puede editar. Una escucha guardada antes de esta regla se muestra tal como se guardó, y
  O se recalcula en cuanto se cambia un dígito.
- Es **opcional**: se puede guardar sin rellenarlo; si se rellena, hacen falta S, I, N y P.
- **Teclado**: al entrar en una casilla con dígito (teclado o ratón) este queda seleccionado, y
  escribir otro lo reemplaza. **Retroceso** borra el dígito; en una casilla ya vacía pasa a la de su
  izquierda con el dígito seleccionado (en S, la primera, no salta).
- **Guía al escribir**: mientras el cursor está en S, I, N o P, debajo de la casilla aparece una
  guía (estilo tooltip) con el nombre de esa letra y su escala de 5 a 1, con las palabras de la
  tabla ⓘ; en S, también los niveles del medidor S. La fila del dígito escrito (o sugerido, en S)
  va en negrita. Desaparece al salir de la casilla o con **Esc**; ese Esc solo cierra la guía, no
  descarta la escucha.
- El botón **ⓘ** muestra la tabla UIT-R (como la de Wikipedia, *SINPO code*) y debajo la tabla de
  niveles S que se describe a continuación:

  | Valor | S · Intensidad de señal | I · Interferencia | N · Ruido | P · Perturbación de propagación | O · Valoración general |
  |---|---|---|---|---|---|
  | 5 | Excelente | Nula | Nula | Nula | Excelente |
  | 4 | Buena | Ligera | Ligera | Ligera | Buena |
  | 3 | Regular | Moderada | Moderada | Moderada | Regular |
  | 2 | Pobre | Fuerte | Fuerte | Fuerte | Pobre |
  | 1 | Apenas audible | Extrema | Extrema | Extrema | Inutilizable |
- Con medidor S, el dígito **S** se **sugiere** en gris a partir de la media de 60 s, sin imponerlo:

  | S del SINPO | Medidor S (media de 60 s) | En dB respecto a S9 |
  |---|---|---|
  | 5 | ≥ S9+10 dB | ≥ +10 dB |
  | 4 | S8 … S9+9 dB | −9 … +9 dB |
  | 3 | S6 … S7 | −21 … −10 dB |
  | 2 | S4 … S5 | −33 … −22 dB |
  | 1 | ≤ S3 | ≤ −34 dB |

  Cada unidad S son 6 dB y la media se redondea a la unidad S más cercana. Si el oyente deja S
  vacía, al guardar se usa la sugerida (y cuenta para calcular O). I, N y P los pone siempre el
  oyente.

### 4.7 Estación, modo e idioma

**Estación** — campo editable con autocompletado.

- **Relleno automático**: al cambiar la frecuencia (tras ~400 ms sin cambios), busca la escucha
  **más reciente a ±5 kHz** y pone su estación. Si no hay ninguna, pone **`UNID`**.
- El valor automático se ve en *cursiva gris* hasta que el usuario lo confirma o lo cambia. Nunca
  sustituye lo que el usuario ya escribió en esa escucha.
- **Al hacer clic** se despliegan las estaciones anteriores a ±5 kHz, con su frecuencia y la fecha de
  la última escucha (`Radio Rebelde — 5024.8 kHz — 2026-01-28`), ordenadas por cercanía y luego por
  fecha. Siempre se puede escribir una identificación propia.
- Al aceptar una sugerencia, también se sugieren su **modo** e **idioma**, si aún no se han tocado.
- La tolerancia (±5 kHz) se configura en ⚙ → General.

**Emisoras según EiBi** (§5.5) — al poner el cursor en *Estación* (clic o Tab), si la lista EiBi tiene
emisoras **en el aire** en esa frecuencia, fecha y hora UTC, las muestra en un grupo propio, debajo
de las del log:

```
  De tu log
    Radio Rebelde — 5024.8 kHz — 2026-01-28
  EiBi B26 · 5025 kHz · 21:41z
    Radio Rebelde · Español · Car · 0000–2400 · CUB · irregular
    Radio Habana Cuba · Inglés · ENA · 0200–0230 · CUB
```

- Cada línea: estación, idioma, zona de destino, horario UTC y país, más los días si no es diaria
  (*Lu–Vi*, *Sá*) y *irregular* / *alternativa* / *prueba* cuando EiBi lo marca así.
- Coinciden las entradas a **±1 kHz** de la frecuencia (EiBi da la nominal), ordenadas por
  cercanía; las de días dudosos (`irr`, `alt`, `test`…) van al final, en gris.
- Al elegir una, se rellena la **estación** con el nombre de EiBi y se sugiere el **idioma** (si no
  se ha tocado), traducido a la lista de idiomas de la app; un código que no esté en ella se pone
  con su nombre en inglés de EiBi. El **modo** solo se sugiere cuando EiBi lo indica (`USB`, `LSB`,
  `-CW` → CW). Todo sigue siendo editable.
- La hora que se usa es la **actual** en *Nueva escucha* y la **de la escucha** en *Viendo* y
  *Editando*, con la lista de su temporada si está en la carpeta.
- El tooltip de cada línea da los nombres completos: idioma, zona de destino, país, código del
  transmisor y la última escucha conocida (`[1026]` → *Último reporte: 10/26*).
- No cambia el relleno automático: sigue siendo la estación del log a ±5 kHz o `UNID`. EiBi solo
  propone; nunca escribe en el campo sin un clic del usuario.
- Sin lista EiBi (nunca descargada y sin red), el grupo simplemente no aparece.

**Cuándo se abre el desplegable**: al entrar en *Estación* (clic o Tab), o al hacer clic en ella si ya
tenía el cursor, **si el campo está vacío o con el valor automático** y hay opciones (del log o de
EiBi). Nunca tapa lo que escribió el usuario. Queda abierto —también si se refresca por detrás— hasta
que el usuario **elige** una opción, **empieza a escribir** (la primera letra cierra la lista, va al
campo y sustituye el valor automático), pulsa Esc o hace clic fuera. Las flechas y Enter siguen
moviéndose por la lista.

**Modo** — desplegable editable: **AM / FM / CW / LSB / USB**.

- **Sin CAT**: se elige a mano. Por defecto se propone el último modo usado en esa banda.
- **Con CAT**: se lee del radio (§7.2) y, si se cambia en la interfaz, se envía al radio.

**Idioma** — desplegable editable con autocompletado.

- Lista inicial: Español, Inglés, Portugués, Francés, Árabe, Chino (mandarín), Ruso, Alemán, Coreano
  y Japonés, mostrados en el idioma de la interfaz.
- Admite **cualquier texto**: *"Posible inglés"*, *"¿Dialecto árabe?"*, *"Esperanto"*. Los textos
  nuevos se recuerdan, y la lista se ordena por uso.
- Puede quedar vacío. Se guarda el texto tal cual se eligió.

### 4.8 Comentarios

- Editor de texto con **corrección ortográfica en español e inglés a la vez**: una palabra es
  correcta si existe en cualquiera de los dos diccionarios. Las faltas se subrayan en rojo, y con
  clic derecho se ven sugerencias y la opción *"Añadir al diccionario"*.
- **Enter** = nueva línea · **Ctrl+Enter** = guardar según el modo (§4.3).

### 4.9 Adjuntos

- **Grabar** (⏺, botón 🎙 o Ctrl+R): graba la entrada de audio seleccionada en **FLAC a 24 kHz**
  (§7.3).
  - El botón muestra el tiempo **`m:ss / máx`** y una barra de progreso.
  - Al llegar al máximo (**2:00 por defecto**), la grabación se detiene sola y se avisa.
  - Se pueden hacer **varias grabaciones** por escucha.
- **Reproducir** (▶ o Ctrl+P): reproduce la grabación seleccionada, o la última si no hay ninguna
  seleccionada, por el dispositivo de salida configurado.
- **Imagen** (📷 o Ctrl+I): elige imágenes (PNG, JPG, WEBP, GIF, BMP, TIFF) o, cambiando el
  filtro, cualquier archivo.
- **Pegar y arrastrar** en la zona de adjuntos: **Ctrl+V** o clic derecho → **Pegar** (activo solo
  si el portapapeles tiene algo que adjuntar). Lo más cómodo para capturas de un waterfall SDR:
  - una **captura de pantalla** (imagen en el portapapeles) se guarda como PNG, con la etiqueta
    *Imagen pegada 21:45z*;
  - **archivos copiados** en el gestor de archivos (Ctrl+C) o arrastrados se adjuntan **tal cual**,
    sean del tipo que sean, con su nombre como etiqueta. Por la extensión se reconocen las
    imágenes (miniatura), el audio (FLAC, WAV, OGG, Opus, MP3: duración y reproducción en la app)
    y el resto queda como **archivo** (PDF de una QSL, un log de decodificación…), con el icono
    del sistema.
  - Clic derecho → *Añadir archivos…* abre el selector con todos los tipos.
  - En *Comentarios*, pegar o soltar una imagen también la adjunta (no se inserta como texto).
- **Lista de adjuntos**: tarjetas con la duración de cada grabación, la miniatura de cada imagen o
  el icono del archivo.
  - **Doble clic** abre el adjunto: el audio en la app y lo demás con la aplicación del sistema.
  - **Supr** o clic derecho → *Eliminar* (con confirmación), *Abrir carpeta*, *Renombrar*.
  - Un clic derecho sobre ⏺ o ▶ muestra la lista de grabaciones de la escucha (`Grabación #1 · 0:42 ·
    21:41z`, marcada la que suena): elegir una la reproduce. Debajo, *Detener reproducción* y
    *Nueva grabación* / *Detener grabación*.
- Los adjuntos de una escucha **aún no guardada** se escriben en disco desde el principio y se
  asocian al guardar. Si se descarta la escucha, se pregunta qué hacer con ellos.

### 4.10 Configuración (⚙)

![Configuración › Radios](mockup/config.png)

Ventana con pestañas. Las que gestionan listas tienen la lista a la izquierda, el formulario a la
derecha y los botones *Añadir / Duplicar / Archivar*. Un elemento archivado deja de aparecer en los
desplegables, pero las escuchas antiguas lo conservan.

| Pestaña | Contenido |
|---|---|
| **Radioescucha** | Nombre, apellidos, indicativo (opcional), **dirección postal para QSL** (*Physical QSL Address*, 4 líneas; §4.14), **región UIT** (1, 2, 3 o *Extendido*, por defecto *Extendido*, con tooltip; §5.2) e **idioma de la interfaz** (§4.12) |
| **Perfiles de escucha** | Nombre, país, provincia, ciudad y Grid Locator opcional (formato `AA00aa` validado) |
| **Radios** | Nombre y casilla *Soporta CAT*. Con CAT: conexión (`rigctld` propio o externo), parámetros y tiempos (§7.2), y botón **Probar conexión** |
| **Antenas** | Lista. Por defecto: *Telescópica integrada* e *Hilo largo* |
| **Audio** | Dispositivo de grabación (con vúmetro de prueba) y de reproducción; duración máxima de grabación (**2:00**); frecuencia de muestreo (**24 kHz**; opciones 16 / 22,05 / 24 / 48), con una nota que indica si el dispositivo graba a 24 kHz directamente o se reduce desde 48 kHz |
| **General** | **Tema** (§4.11); tolerancia de estación (**±5 kHz**); pausa máxima entre escuchas de una sesión (**30 min**); lista de idiomas sugeridos; carpeta de datos; copia de seguridad `.zip`; **horarios EiBi** (§5.5): casilla *Descargar automáticamente* (activada), estado (`B26 · actualizada 2026-12-05 · 8 870 entradas`) y botón *Actualizar ahora* |

**Probar conexión** lee frecuencia, modo y nivel, mide el tiempo de respuesta real del radio y
sugiere un intervalo de consulta, con un botón *Aplicar*.

### 4.11 Tema

- Opciones en ⚙ → General → *Apariencia*: **Seguir el sistema** (por defecto), **Claro** u **Oscuro**.
- El cambio se aplica **al instante**, sin reiniciar. Con *Seguir el sistema*, la app cambia sola si
  el usuario cambia el tema del escritorio con la app abierta.
- *Claro* y *Oscuro* fijan una paleta propia de Qt (Fusion), porque no todos los escritorios Linux
  respetan la petición de esquema de color; *Seguir el sistema* usa la paleta del escritorio.
- El display LED es **siempre** verde sobre negro. El resto de elementos propios (medidor S, franjas
  de modo, tarjetas de adjuntos, subrayado ortográfico) tienen variantes clara y oscura con un
  contraste legible (WCAG AA).

### 4.12 Idiomas de la interfaz

- **Idioma fuente: inglés.** **Traducciones incluidas**: español, alemán, árabe, bengalí, chino
  simplificado, francés, hindi, indonesio, italiano, portugués (base brasileña), ruso y urdu: los más
  hablados del mundo por número total de hablantes, más el italiano. Se pueden añadir más idiomas: la app detecta las traducciones instaladas y las ofrece en el selector (§9.4).
- **Selector**: ⚙ → Radioescucha → *Idioma de la interfaz*: *English* (por defecto), los demás idiomas o
  *Automático* (el idioma del sistema; si no hay traducción, inglés). En el primer arranque se
  toma el del sistema con la misma regla.
- **Al cambiar el idioma**, un diálogo avisa de que el cambio se aplica al reiniciar, con
  **[Reiniciar ahora] [Más tarde]**. *Reiniciar ahora* comprueba antes que no haya cambios sin
  guardar ni una grabación en curso.
- También se cargan las traducciones de Qt, para que los diálogos estándar salgan en el mismo idioma.
  Qt no tiene hindi, bengalí, indonesio ni urdu: los botones estándar salen de nuestros `.ts`.
- **Árabe y urdu** se muestran de derecha a izquierda; las casillas S I N P O, el dial, el
  medidor S y la frecuencia mantienen su orden.
- **Plurales**: hay dos formas (uno y otro número). En los idiomas con más, la segunda se redacta
  para que valga con cualquier número (en ruso, *записей: 5*).
- **Ortografía**: además de español e inglés se usa el diccionario del idioma de la interfaz si está
  instalado. Sin él no se marca nada: en los idiomas con alfabeto latino se desactiva la revisión, y
  en los demás se ignoran las palabras en otro alfabeto.
- **No se traducen**:
  - Los datos del usuario: estaciones, comentarios e idiomas anotados.
  - Las abreviaturas técnicas: `UNID`, `SINPO`, `AM/FM/CW/LSB/USB`, `MW`, `49m`, y la `d` y la `z`
    de las etiquetas de sesión.

### 4.13 Atajos de teclado

| Atajo | Acción |
|---|---|
| Ctrl+Enter | Guardar (según el modo) |
| Esc | Cancelar la edición / descartar |
| Ctrl+E, F2 | Editar la escucha cargada |
| Ctrl+N | Forzar una sesión nueva |
| Ctrl+R | Grabar / detener |
| Ctrl+P | Reproducir / detener |
| Ctrl+I | Añadir imagen |
| Ctrl+B | Lista de bandas |
| Ctrl+Shift+↑ / ↓ | Unir la sesión elegida en el árbol con la anterior / siguiente |
| Ctrl+F | Buscar en el árbol |
| Ctrl+Shift+E | Exportar… |
| Ctrl+Shift+B | Libreta de estaciones |
| Ctrl+, | Configuración |

### 4.14 Libreta de estaciones e informe por correo

**Para qué.** Tras escuchar (o al ver, guardar o editar una escucha) se envía a la estación un
**informe de recepción** por correo, con la grabación y las imágenes adjuntas, para pedir la QSL.

**Libreta de estaciones** (botón *📖 Libreta de estaciones* a la derecha de *Exportar…*, Ctrl+Shift+B):
ventana aparte con la lista de estaciones en orden alfabético a la izquierda, los botones arriba
(*Añadir*, *Guardar*, *Revertir*, *Eliminar*, *Unir / Alias…*, *Añadir del registro*, y una búsqueda)
y los campos a la derecha:

| Campo | Contenido |
|---|---|
| Estación | Nombre real, único (sin distinguir mayúsculas) |
| Persona de contacto | Encargado de QSL, de frecuencias… |
| Correo | Uno o varios, separados por `, `. Se avisa si alguno no parece una dirección |
| Dirección | Dos líneas |
| Notas | Texto libre |
| Alias | Uno por línea: formas cortas y errores (*R. Romania Int.*, *RRI*) |

- La libreta es **independiente** de los nombres escritos en las escuchas, que nunca cambia (una
  escucha puede decir *canal 292?* por una sospecha). Una escucha encuentra su estación de la
  libreta por nombre o alias, sin importar mayúsculas, espacios, `?` ni `{…}`.
- **Unir / Alias** (clic derecho en la lista, o el botón): se elige la estación real; la pulsada se
  borra y su nombre y sus alias pasan a los alias de la real, junto con los correos que la real no
  tenga, y los datos vacíos de la real se completan (contacto, dirección, notas).
- **Añadir del registro**: añade las estaciones de las escuchas que la libreta no conoce (sin `UNID`).

**Informe por correo.** A la derecha de la lista de adjuntos:

- **✉ Enviar informe a la estación**: activo si la estación de la escucha está en la libreta y tiene
  correo. El borrador va a sus correos y saluda a la persona de contacto.
- **✉ Enviar informe**: el mismo borrador sin destinatario.

El informe es de la escucha mostrada o, en modo Nueva, de la recién guardada (si se está editando con
cambios, primero se guarda). Va **en inglés**: asunto *Reception report: estación, kHz, fecha hora
UTC*; cuerpo con estación, fecha, horas (inicio–fin con el tiempo escuchado), frecuencia y banda,
modo, idioma, SINPO, nivel S (media, mínimo y pico), receptor, antena, ubicación con locator,
comentarios, la lista de adjuntos y la petición de QSL, firmado con el nombre, indicativo y ciudad.
Si en *⚙ → Radioescucha* hay **dirección postal para QSL** (hasta 4 líneas; las vacías se quitan),
tras la petición va *For a paper QSL card, my postal address is:* con esas líneas sangradas.

SWL Notes **no envía nada**: abre un borrador en el programa de correo del sistema con `xdg-email`
(xdg-utils), que entrega los adjuntos (Thunderbird, Evolution, KMail…). Sin `xdg-email` se usa un
enlace `mailto:` con el texto y se avisa de que los adjuntos hay que añadirlos a mano.

### 4.15 Compartir en redes sociales

Bajo los botones de correo hay una fila **𝕏 · Facebook · Reddit · Bluesky · Mastodon**, activa con la
misma escucha que el informe por correo. Ninguna red permite que un enlace precargue imágenes o
archivos, así que al pulsar:

1. Se abre en el navegador la publicación nueva con el **texto ya escrito**, en inglés: estación (el
   nombre de la libreta si la encuentra), kHz y banda, fecha y hora UTC, modo, idioma, SINPO,
   receptor y antena, ciudad, los comentarios recortados al límite de la red (X 280, Bluesky 300,
   Mastodon 500) y `#SWL #shortwave #DX`. Reddit recibe título y el informe completo (elige la
   comunidad, p. ej. r/shortwave, en su página). Mastodon necesita el servidor (⚙ → General; se
   pregunta la primera vez). Facebook solo comparte enlaces web: abre facebook.com y el texto queda
   en el portapapeles.
2. Siempre se crea una **tarjeta** 1280×720 con estación, kHz, fecha, SINPO y el oyente; queda en
   el portapapeles (Ctrl+V la pega en la publicación).
3. Se abre la carpeta `share/L000123/` de la carpeta de datos con todo lo que se puede arrastrar: la
   tarjeta, las imágenes, los otros archivos, `post.txt` y, si hay grabación, un **vídeo MP4** (las
   redes no aceptan audio suelto): un pase de la tarjeta y luego cada imagen de la escucha, todas el
   mismo tiempo, repartido sobre la duración de la grabación (la guardada o, si falta, la del
   archivo). El vídeo lo hace `ffmpeg` (H.264 + AAC, 1280×720); sin `ffmpeg` se avisa y se comparte
   lo demás. La carpeta se rehace en cada uso.

Instagram no admite publicar desde un enlace y no tiene botón.


---

## 5. Reglas de funcionamiento

### 5.1 Sesiones automáticas

- Una **sesión** agrupa escuchas consecutivas **sin pausas de más de 30 minutos** entre ellas (el
  umbral se configura en ⚙ → General). Una sesión **puede cubrir varias bandas**: cambiar de banda no
  abre otra.
- **Sesión activa**: la más reciente cuya última escucha (o su inicio, si aún no tiene escuchas) fue
  hace 30 minutos o menos.
- **Al guardar** en los modos *Nueva escucha* o *Viendo*:
  - Si hay sesión activa, la escucha se añade a ella.
  - Si no, se **crea una sesión nueva** con la hora UTC actual, y la barra de estado lo indica:
    *"Nueva sesión d1, 23:40z"*.
- **Editar** una escucha antigua no la cambia de sesión ni reactiva su sesión.
- Una sesión nueva usa la ubicación, el radio, la antena y el audio seleccionados en ese momento.
- **＋ / Ctrl+N** fuerza una sesión nueva aunque la activa siga abierta, por ejemplo al cambiar de
  ubicación. Si una sesión forzada se queda sin escuchas, se elimina sola al cerrar la app.
- **Medianoche UTC**: una sesión que empieza a las 23:50 y sigue a las 00:10 se queda entera en el
  día y el mes en que **empezó** (`Sesión d31, 23:50z`).
- La franja de modo muestra *"Sesión d1, 21:02z · última escucha hace 12 min"*, y se pone en ámbar
  cuando faltan menos de 5 minutos para que la siguiente escucha abra otra sesión.
- **Unir sesiones**: si una sesión se interrumpió y quedó partida en dos, el menú contextual de una
  sesión del árbol ofrece *Unir con la sesión anterior* (Ctrl+Shift+↑) y *Unir con la sesión
  siguiente* (Ctrl+Shift+↓). Se puede cuando entre la última escucha de la primera y el inicio de
  la segunda hay **1 h o menos** (aunque sean de días distintos) y las dos tienen la **misma
  ubicación**; si no, la opción sale en gris con el motivo (*a 1 h 15 min (más de 1 h)*, *otra
  ubicación*). Pide confirmación con las cifras; las escuchas de la segunda pasan a la primera, que
  conserva su inicio, y la segunda desaparece. No se puede deshacer.

### 5.2 Plan de bandas

La banda de cada escucha se calcula a partir de su frecuencia, en este orden:

1. **Bandas de radiodifusión**: LW, MW, 120m, 90m, 75m, 60m, 49m, 41m, 31m, 25m, 22m, 19m, 16m,
   15m, 13m, 11m y FM.
2. **Bandas de radioaficionado**: 160m … 10m, 6m, 2m y 70cm.
   Además, la **banda ciudadana (CB)**, 26 965–27 405 kHz en todas las regiones.
3. **Fuera de banda**: si no está dentro de ninguna, pero está a **50 kHz o menos** del borde de una
   banda de radiodifusión de onda corta (120m a 11m), cuenta como la más cercana. Así WTWW en
   9930 kHz va a **31m** (9400–9900) y no a *9-10MHz*. LW, MW y FM conservan sus límites.
4. Si no encaja en ninguna: **Utilitaria**, con su rango en MHz.

**Región UIT.** Los límites dependen de la región del radioescucha, que se elige en
⚙ → Radioescucha: **Región 1** (Europa, África, Oriente Medio), **Región 2** (América), **Región 3**
(Asia y Oceanía) o **Extendido**. *Extendido* es la opción por defecto: para cada banda toma los
límites más amplios de las tres regiones, así que reconoce todas las bandas estén donde estén.

> Tooltip de *Extendido*: "Usa los límites más amplios de las tres regiones UIT, para que se
> reconozcan todas las bandas, también las que no existen en tu región (por ejemplo, onda larga en
> América). A cambio, algunas frecuencias pueden quedar en una banda que en tu región no les
> corresponde, como 7250 kHz, que se clasifica como 41m aunque en la Región 2 es radioaficionado."

Al cambiar de región se **recalcula la banda de todas las escuchas guardadas**, y el árbol se
reorganiza en consecuencia.

Radiodifusión según el Reglamento de Radiocomunicaciones de la UIT (art. 5); radioaficionado según
los planes de banda de la IARU de cada región. Si una frecuencia cae en las dos, gana la de
radiodifusión. Límites en kHz (ambos incluidos); "—" significa que la banda no existe en esa región.

| Banda | Región 1 | Región 2 | Región 3 | Extendido |
|---|---|---|---|---|
| LW | 148,5–283,5 | — | — | 148,5–283,5 |
| MW | 526,5–1606,5 | 525–1705 | 526,5–1606,5 | 525–1705 |
| 120m | 2300–2498 | 2300–2495 | 2300–2498 | 2300–2498 |
| 75m | 3950–4000 | — | 3900–4000 | 3900–4000 |
| 41m | 7200–7450 | 7300–7400 | 7200–7450 | 7200–7450 |
| FM | 87,5–108 MHz | 88–108 MHz | 76–108 MHz | 76–108 MHz |
| 90m, 60m, 49m, 31m, 25m, 22m, 19m, 16m, 15m, 13m, 11m | iguales en las tres regiones: 3200–3400, 4750–5060, 5900–6200, 9400–9900, 11600–12100, 13570–13870, 15100–15800, 17480–17900, 18900–19020, 21450–21850, 25670–26100 | | | |
| 160m (radioaf.) | 1810–2000 | 1800–2000 | 1800–2000 | 1800–2000 |
| 80m | 3500–3800 | 3500–4000 | 3500–3900 | 3500–4000 |
| 60m | 5351,5–5366,5 | 5330–5410 | 5351,5–5366,5 | 5330–5410 |
| 40m | 7000–7200 | 7000–7300 | 7000–7200 | 7000–7300 |
| 6m | 50–52 MHz | 50–54 MHz | 50–54 MHz | 50–54 MHz |
| 2m | 144–146 MHz | 144–148 MHz | 144–148 MHz | 144–148 MHz |
| 70cm | 430–440 MHz | 420–450 MHz | 430–440 MHz | 420–450 MHz |
| 30m, 20m, 17m, 15m, 12m, 10m | iguales: 10100–10150, 14000–14350, 18068–18168, 21000–21450, 24890–24990, 28000–29700 | | | |

- Se guarda un **código** de banda y el árbol muestra su **etiqueta**. En radiodifusión coinciden
  (`49m`). Las de radioaficionado llevan el sufijo `-ham` en el código (`40m-ham`), porque 60m y 15m
  existen en los dos planes; la etiqueta es la misma (`40m`).
- Utilitaria: tramos de 1 MHz, con código y etiqueta `4-5MHz`.

### 5.3 Formatos de frecuencia y hora

| Dato | Formato | Ejemplos |
|---|---|---|
| Frecuencia en árbol y exportes | kHz sin unidad, **punto decimal** en todos los idiomas, sin ceros sobrantes | `670`, `5010`, `5024.8` |
| Frecuencia almacenada | Hz, número entero | `5024800` |
| Fecha y hora | UTC, formato ISO | `2026-02-01 21:02` |
| Hora en etiquetas y Human Text | `HH:MMz` o `HHMMz` | `21:02z`, `2102z` |

### 5.4 Eliminación

- Se pueden eliminar años, meses, sesiones, bandas, escuchas y adjuntos, siempre con confirmación.
- La confirmación enumera **qué se elimina**: sesiones, escuchas, grabaciones e imágenes. El botón
  por defecto es **Cancelar**.
- Los archivos de grabaciones e imágenes van a la **papelera del sistema**, no se borran
  definitivamente.
- Una sesión que se queda sin escuchas por una eliminación se elimina también, y la confirmación la
  cuenta.
- Primero se borran los registros y después se mueven los archivos. Si alguno no se puede mover a la
  papelera, se queda en su sitio y se avisa: nunca queda una escucha apuntando a un archivo que ya no
  existe.

### 5.5 Horarios EiBi

La app usa la lista **EiBi** (Eike Bierwirth, [eibispace.de](http://www.eibispace.de/)), libre de
uso, copia y distribución, también dentro de programas de terceros (según su `README.TXT`).

**Temporadas.** EiBi publica un archivo por temporada, que coincide con los cambios de hora europeos:

| Temporada | Desde (00:00 UTC) | Hasta | Archivo |
|---|---|---|---|
| **A** (primavera + verano) | último domingo de marzo | último domingo de octubre | `sked-A26.csv` = verano 2026 |
| **B** (otoño + invierno) | último domingo de octubre | último domingo de marzo del año siguiente | `sked-B26.csv` = invierno 2026/27 |

Los dos dígitos son el año en que **empieza** la temporada: en enero de 2027 sigue vigente la B26.

**Descarga en segundo plano**, al arrancar (unos segundos después de mostrar la ventana, sin
retrasarla):

1. Se calcula la temporada de la fecha UTC actual.
2. Se pide `http://www.eibispace.de/dx/sked-<temporada>.csv` (en minúsculas, como en el servidor)
   con `If-Modified-Since` / `ETag`. Si no ha cambiado (304), no se descarga nada.
3. **Transición**: si el archivo de la temporada nueva aún no existe (404, suele publicarse con
   retraso), se usa el de la **temporada anterior**: el que ya esté en la carpeta o, si no, se
   descarga. Se vuelve a probar la nueva en el siguiente arranque.
4. La comprobación se hace **como máximo una vez al día** (EiBi actualiza la lista varias veces por
   temporada). *Actualizar ahora* en ⚙ → General la fuerza.
5. Se valida antes de reemplazar: la cabecera debe empezar por `kHz:75;Time(UTC):93;` y casi todas
   las líneas deben tener 10 `;`. Si no, se conserva el archivo anterior.
6. Sin red, o con el servidor caído, se usa lo que haya en la carpeta **sin avisos molestos**: el
   estado se ve en ⚙ → General y en el tooltip del grupo EiBi.

- Solo es una petición HTTP GET a eibispace.de, con `User-Agent: SWL-Notes/<versión>`; no se envía
  ningún dato del usuario. Se puede desactivar con la casilla *Descargar automáticamente*.
- Los archivos se guardan **tal cual** (Latin-1, CRLF) en `eibi/` dentro de la carpeta de datos
  (§8.1), junto con `README.TXT` (de donde salen los nombres de los códigos de idioma). Se
  conservan las temporadas anteriores para consultar escuchas antiguas; ocupan ~0,5 MB cada una.
  El `ETag`, el `Last-Modified` y la hora de la última comprobación van en `eibi/state.json`.
- La descarga corre en un hilo aparte; la lista se lee al usarla por primera vez (~9 000 líneas,
  unos 20 ms) y se indexa en memoria por kHz.

**Coincidencia** de una entrada con una frecuencia y un instante UTC:

| Campo EiBi | Regla |
|---|---|
| kHz | a ±1 kHz de la frecuencia |
| Hora (`2023-0100`) | el instante está en el intervalo; cruza la medianoche si el fin es menor que el inicio; `0000-2400` = todo el día |
| Días | vacío = diario; `Mo`…`Su`, rangos (`We-Mo`, con vuelta), listas (`Tu,Th`, `SaSu`), dígitos (`1245`, 1 = lunes), fechas (`24Dec`). `irr`, `alt`, `tent`, `test`, `Ram`, `Haj`… = posible (al final, en gris). Lo que no se reconozca cuenta como posible |
| Persistencia (#9) | `8` (inactiva) se descarta; `6` solo entre las fechas de inicio y fin (`ddmm`) |
| `[mmyy]` en #11 | "última escucha conocida": se muestra en el tooltip |

Las fechas y horas de EiBi son UTC, igual que las del log (§5.3).

---

## 6. Exportación

![Diálogo Exportar](mockup/export.png)

### 6.1 Diálogo

- Se abre con **⇪ Exportar**, con **Ctrl+Shift+E** o desde el clic derecho de un año, mes, sesión o
  banda del árbol (con ese ámbito ya elegido).
- **Qué exportar**: todo el log, un año, un mes, la sesión seleccionada o un rango UTC, y opcionalmente
  solo lo que coincide con el buscador del árbol.
- **Formato**: CSV, ADIF o Human Text, cada uno con sus opciones.
- **Recuento** antes de exportar: escuchas, sesiones, bandas, radios y antenas incluidos.
- **Vista previa** en vivo del resultado.
- **Incluir archivos adjuntos**: genera un `.zip` con el archivo exportado y una carpeta
  `multimedia/`. Las rutas del exporte son relativas a ese zip.
- Botones **Copiar al portapapeles** y **Exportar**. La app recuerda el último formato, las opciones
  y la carpeta de destino.

### 6.2 CSV

UTF-8, RFC 4180, una fila por escucha. Los nombres de columna van siempre en inglés, para que el
archivo no cambie según el idioma de la interfaz.

```
date_utc,time_utc,listened_min,freq_khz,band,mode,station,language,sinpo,s_avg,s_now,s_min,s_peak,location,grid,radio,antenna,session,comments,attachments
2026-02-01,21:05,7.5,5024.8,60m,AM,Radio Rebelde,Español,44344,S6,S7,S5,S8,Casa,FL03,FT-991A,Hilo largo,d1 21:02z,"Noticiero nacional, QSB lento",5024.8_Radio-Rebelde_02m_20260201-2105z_001.flac;L000002_img1.png
```

- `listened_min`: tiempo escuchado en minutos con un decimal (vacío en escuchas anteriores).
- **Una línea física por fila**: los saltos de línea de los comentarios se cambian por `\ ` y las
  líneas en blanco se quitan (`Débil.⏎⏎Luego entra R. Rebelde.` → `Débil.\ Luego entra R. Rebelde.`).
  RFC 4180 admite saltos dentro de comillas, pero muchas hojas de cálculo y herramientas se rompen.
- Al guardar o editar una escucha, las líneas en blanco del final del comentario se eliminan.

Opciones:
- Separador `,` o `;` (con `;`, Excel y LibreOffice en español lo abren directamente).
- BOM UTF-8 sí/no.
- Nivel S como `S7` o en dB relativos a S9.

### 6.3 ADIF

ADIF 3.1.x, una entrada por escucha, marcada como SWL. Se ofrece en **`.adi`** (ASCII: pierde los
acentos, como en *Radio Martí*) y en **`.adx`** (XML, UTF-8: los conserva con los campos `*_INTL`).

| Campo ADIF | Origen |
|---|---|
| `QSO_DATE`, `TIME_ON` | Fecha y hora UTC en que se sintonizó (hora de guardado − tiempo escuchado); sin tiempo escuchado, la hora de la escucha |
| `QSO_DATE_OFF`, `TIME_OFF` | Hora de guardado, solo si hay tiempo escuchado |
| `FREQ` | Frecuencia en MHz (`5.0248`) |
| `BAND` | Solo si es una banda definida en ADIF (de radioaficionado). Las de radiodifusión (`49m`) se omiten |
| `MODE`, `SUBMODE` | `AM`, `FM`, `CW`; LSB/USB se exportan como `MODE=SSB` con `SUBMODE=LSB` o `USB` |
| `CALL` | **Nombre de la estación** (las emisoras no tienen indicativo) |
| `SWL` | `Y` |
| `RST_RCVD` | SINPO (`44344`) |
| `COMMENT`, `NOTES` | Comentarios (en una línea, o multilínea) |
| `STATION_CALLSIGN`, `OPERATOR` | Indicativo del radioescucha, si tiene |
| `MY_GRIDSQUARE`, `MY_CITY`, `MY_COUNTRY` | Perfil de escucha (la provincia va en `APP_SWLNOTES_PROVINCE`: `MY_STATE` de ADIF es un código de subdivisión, no texto libre) |
| `MY_RIG`, `MY_ANTENNA` | Radio y antena |
| `APP_SWLNOTES_LANGUAGE`, `APP_SWLNOTES_S_AVG`, … | Campos propios para lo que ADIF no cubre |

La cabecera incluye `ADIF_VER`, `PROGRAMID=SWL Notes`, `PROGRAMVERSION` y `CREATED_TIMESTAMP`.

### 6.4 Human Text

Texto plano (`.txt`, UTF-8) para leer, pegar en un foro o grupo, o mandar por correo. Se basa en el
ejemplo del Anexo B, con reglas fijas para que sea consistente.

**Ejemplo**

```
RX session for February 1, 2026 from 2102 UTC, from Camagüey, Cuba

Legend for the radios/antennas:

* [RA]: Yaesu FT-991A
* [RB]: TECSUN PL-880
* [AA]: Hilo largo
* [AB]: Telescópica integrada

60m
===
5010 - 2113z (12 min) - WRMI Legends, English [RA/AA] S9+10dB SINPO: 44344 Wavescan program
5024.8 - 2118z - Radio Rebelde, Español [RB/AB] S7-9 SINPO: 34344 Noticiero / QSB lento
5025 - 2121z - UNID [RA/AA] S3 sounds like arabic speech

31m
===
9490 - 2141z - R. República, French [RA/AA] S9+20dB good signal
```

**Estructura**

- Cada sesión empieza con una cabecera: `RX session for <fecha larga> from <HHMM> UTC, from <ciudad>,
  <país>`, con la fecha de **inicio** de la sesión y la ciudad y el país de su ubicación. Si falta
  uno de los dos se escribe el otro; sin ninguno, la línea acaba en `UTC`.
- Después va la leyenda de radios y antenas (ver reglas abajo).
- Luego, cada banda: su nombre, un subrayado `===` del mismo largo y las escuchas, una por línea.
- Hay una línea en blanco entre bandas y dos entre sesiones.
- **Orden**: sesiones cronológicas; dentro de cada sesión, bandas y escuchas de menor a mayor
  frecuencia, y por hora si se repite una frecuencia.

**Línea de escucha** (siempre una sola línea)

```
<kHz> - <HHMM>z - <estación>[, <idioma>] [<etiqueta>] [<nivel>] [SINPO: <sinpo>] [<comentarios>]
```

| Parte | Regla |
|---|---|
| `<kHz>` | Formato de §5.3 (`5010`, `5024.8`) |
| `<HHMM>z` | Hora UTC de la escucha (`0025z`) |
| `<estación>` | Tal cual se guardó, incluidas las dudas (`WRMI?`); `UNID` si no se identificó |
| `, <idioma>` | Solo si el idioma tiene valor |
| `[<etiqueta>]` | Código de radio y/o antena, según la leyenda; se omite con un solo radio y una sola antena |
| `<nivel>` | Solo con medidor S: la media de 60 s (`S7`, `S9+30dB`). Si entre mínimo y pico hay 2 o más unidades S y la señal no pasa de S9, se escribe el rango (`S7-9`) |
| `SINPO: <sinpo>` | Solo si se registró |
| `<comentarios>` | Los saltos de línea se sustituyen por ` / ` |

**Leyenda** (se calcula para cada sesión, con los radios y antenas que se usaron en ella)

| Caso | Cabecera | Etiqueta en cada línea |
|---|---|---|
| 1 radio y 1 antena | `Radio: Yaesu FT-991A · Antenna: Hilo largo`, sin códigos | ninguna |
| Varios radios, 1 antena | Leyenda `[RA]`, `[RB]`… y `Antenna: …` | `[RA]` |
| 1 radio, varias antenas | `Radio: …` y leyenda `[AA]`, `[AB]`… | `[AA]` |
| Varios radios y varias antenas | Leyenda completa | `[RA/AA]` |

Los códigos se asignan por orden de primer uso en la sesión: el primer radio es `RA`, el segundo
`RB`, y lo mismo con las antenas (`AA`, `AB`…).

**Opciones**

- **Idioma de los textos fijos** (*RX session for…*, *Legend…*): **English** por defecto, o el de la
  interfaz. En español: *"Sesión RX del 1 de febrero de 2026 a partir de las
  2102 UTC, desde Camagüey, Cuba"*. Los datos del usuario no se traducen.
- **Frecuencia nominal** (desactivada por defecto): redondea a kHz enteros y, si la frecuencia real
  es distinta, la añade al final: `5025 … (5024.850 kHz)`.
- **Incluir adjuntos en cada línea** (desactivada por defecto): añade `[rec 0:42] [img]`.

---

## 7. Arquitectura técnica

### 7.1 Stack

| Pieza | Elección | Motivo |
|---|---|---|
| Lenguaje | **Python 3** | — |
| GUI | **PySide6** (Qt 6.10, estilo Fusion) | Binding oficial del Qt Project y al ritmo de Qt. Licencia LGPL v3, la más libre de las opciones (PyQt6 es GPL o comercial y lo mantiene un tercero) |
| CAT | **hamlib vía `rigctld`** (TCP) | El radio va en otro proceso: si se cuelga, la interfaz sigue funcionando. Permite radios remotos o compartidos |
| Captura de audio | **`QAudioSource`** (QtMultimedia) | Control exacto del formato de captura |
| Codificación | **FLAC** con `python3-soundfile` (libsndfile) | Sin pérdida, abierto, sin los artefactos de MP3 |
| Diezmado | **numpy** | Filtro paso bajo para pasar de 48 a 24 kHz |
| Reproducción | **`QMediaPlayer` + `QAudioOutput`** | Reproduce FLAC con el backend FFmpeg de Qt |
| Ortografía | **pyenchant** + `hunspell-es` + `hunspell-en-us` | Resaltado con `QSyntaxHighlighter` |
| Base de datos | **SQLite** (`sqlite3` de la biblioteca estándar) | Sin dependencias; migraciones con `PRAGMA user_version` |
| Traducciones | **Qt Linguist** (`tr()` → `.ts` → `.qm`) | Sistema estándar de Qt |
| Tema | `QStyleHints.setColorScheme()` (Qt ≥ 6.8) | Claro, oscuro o del sistema, en caliente |
| Tests | **pytest** + `pytest-qt`, dentro de Docker | — |
| Metadatos del paquete Python | **`pyproject.toml`** (setuptools) | Estándar de Python: nombre, versión, punto de entrada `swl-notes` y datos del paquete |
| Empaquetado | **debhelper** + **dh-python** (`pybuild`) | Forma estándar de empaquetar apps Python en Debian/Ubuntu. No se usa CMake: en una app solo Python no hay nada que compilar |

Todas las dependencias existen como paquetes de **Ubuntu 26.04**, así que no hace falta pip ni venv:
`python3-pyside6.*`, `python3-soundfile`, `python3-numpy`, `python3-enchant`, `hunspell-es`,
`hunspell-en-us`, `libhamlib-utils` y `qt6-translations-l10n`.

### 7.2 CAT

**Conexión.** La app habla por TCP con `rigctld` o con GQRX. En cada radio se elige uno de tres modos:

| Modo | Qué hace la app | Se configura |
|---|---|---|
| **Gestionado** (por defecto) | Arranca su propio `rigctld` en un puerto local libre al seleccionar el radio, lo detiene al cambiar de radio o al salir, y lo reinicia si se cae (avisando en el indicador CAT) | Modelo hamlib (buscable, de `rigctl -l`), puerto serie, baudios, bits, paridad, stop, handshake y dirección CI-V |
| **Externo** | Se conecta como **cliente** a un `rigctld` que ya está corriendo; nunca lo arranca ni lo detiene. Sirve para un radio en otra máquina o compartido con WSJT-X o fldigi | IP/host y puerto (por defecto `127.0.0.1:4532`) |
| **GQRX** (Linux) | Se conecta al **control remoto de GQRX** (Herramientas → Control remoto). GQRX no usa hamlib: habla una copia reducida del protocolo *simple* de `rigctld` (sin respuestas extendidas `+`, sin `\get_level ?` ni `\get_info`), así que tiene su propio cliente. Tampoco tiene órdenes de transmisión | IP/host y puerto (por defecto `127.0.0.1:7356`) y **S9 = … dBFS** (por defecto −73) |

**Tiempos** (por radio, en la sección *Avanzado*)

| Parámetro | Por defecto | Notas |
|---|---|---|
| Consulta de frecuencia y modo | 250 ms | Para radios lentos (modelos antiguos a 4800 bps), 500–1000 ms. El FT-991A va bien con 250 ms |
| Consulta de nivel S | 250 ms | 0 = desactivado |
| Espera antes de enviar | 150 ms | Tras el último giro de la rueda, para no saturar el radio |
| Timeout | 1000 ms | Modo gestionado: opción `timeout` de hamlib. Modo externo: timeout del socket |
| Reintentos | 2 | Opción `retry` de hamlib (solo gestionado) |
| Retardo entre bytes | 0 ms | Opción `write_delay` de hamlib (solo gestionado) |
| Retardo tras comando | 0 ms | Opción `post_write_delay` de hamlib (solo gestionado) |

En modo externo, las opciones que solo tienen sentido al lanzar `rigctld` aparecen desactivadas.

**Nivel S.** Se lee `STRENGTH` de hamlib, en dB relativos a S9 (cada unidad S son 6 dB). GQRX da
`STRENGTH` en **dBFS**, que depende de la ganancia del SDR: se convierte con la calibración *S9 = …
dBFS* del radio (*Probar conexión* muestra los dBFS actuales para ajustarla).

**Modos.** Los modos de hamlib se agrupan así:

| hamlib | SWL Notes |
|---|---|
| `AM`, `AMS`, `SAM` | AM |
| `FM`, `FMN`, `WFM`, `WFM_ST`, `WFM_ST_OIRT` | FM |
| `CW`, `CWR`, `CWU`, `CWL` | CW |
| `LSB`, `PKTLSB` | LSB |
| `USB`, `PKTUSB` | USB |
| otros (`RTTY`, `DSB`…) | el nombre de hamlib tal cual |

Al cambiar el modo en la interfaz se envía al radio con `set_mode`, usando el ancho de banda por
defecto del radio.

### 7.3 Audio

- **Captura**: PCM mono de 16 bits a **24 kHz**. El audio útil de una escucha ocupa 2–10 kHz, así que
  muestrear más rápido no aporta nada.
- **Si el dispositivo no acepta 24 kHz**, se captura a **48 kHz** y se reduce a 24 kHz (filtro FIR
  paso bajo a ~10 kHz y una de cada dos muestras). El archivo final siempre queda a 24 kHz.
- **Formato**: **FLAC**, escrito en disco a medida que se graba, para no perder nada si la app se
  cierra de golpe.
- **Tamaño**: unos 1,5 MB por minuto, así que una grabación de 2 minutos ocupa unos 3 MB.
- **Salida de GQRX (PipeWire)**: en Linux con PipeWire, la entrada *Salida de GQRX* graba **solo el
  audio que reproduce GQRX** (`pw-record --target GQRX`, sin recurrir a otra fuente si no está), no
  el monitor de los altavoces, que mezclaría música o avisos del escritorio. PipeWire entrega mono a
  la frecuencia elegida. Si GQRX no está reproduciendo, no se graba y se avisa.

### 7.4 Estructura del código

```
swl-notes/
├── IDEA.md  LICENSE  Makefile  pyproject.toml
├── docker/               # Dockerfile (ubuntu:26.04 + herramientas) y build-deb.sh
├── debian/               # control, rules, changelog, copyright, install, manpages
├── data/                 # swl-notes.desktop, icono SVG, página de manual
├── translations/         # swl-notes_<idioma>.ts (fuentes de traducción)
├── mockup/               # mockups HTML y PNG
├── tests/
└── src/swl_notes/
    ├── app.py            # arranque, idioma, tema
    ├── paths.py          # carpeta de datos (--data-dir, SWL_NOTES_DIR, XDG) y rutas de adjuntos
    ├── db/               # esquema, migraciones, repositorios
    ├── domain/           # sesiones, plan de bandas, sugerencias de estación
    ├── cat/              # cliente rigctld, gestor del proceso, catálogo hamlib,
    │                     # controlador en hilo propio (sondeo, envío, reconexión)
    ├── audio/            # grabación FLAC, diezmado, reproducción
    ├── eibi/             # temporadas, descarga en segundo plano, lector CSV,
    │                     # códigos de idioma y búsqueda por frecuencia y hora
    ├── export/           # CSV, ADIF, Human Text, copia .zip
    ├── i18n/             # .qm compilados (se generan en el build, no se versionan)
    └── ui/               # ventana, árbol, panel, tema, ortografía
        ├── settings/     # diálogo ⚙ (pestañas), formularios y asistente de primer arranque
        └── widgets/      # FrequencyDisplay, SMeter, SinpoField, SpellTextEdit,
                          # StationField, AttachmentsPanel
```

---

## 8. Datos

### 8.1 Carpeta portable

Todo vive en **una sola carpeta**: `~/.local/share/swl-notes/` (`$XDG_DATA_HOME`). La configuración
se guarda dentro de la propia base de datos, así que no se usa `~/.config`.

```
~/.local/share/swl-notes/
├── swl-notes.sqlite
├── dictionary.txt                   # palabras añadidas al diccionario (§4.8)
├── eibi/                            # horarios EiBi descargados (§5.5)
│   ├── sked-a26.csv
│   ├── sked-b26.csv
│   └── README.TXT
└── multimedia/
    └── 2026/02/01/                  # fecha UTC de la escucha
        ├── 5024.8_Radio-Rebelde_02m_20260201-2141z_001.flac   # grabaciones de la app
        ├── 5024.8_Radio-Rebelde_01m_20260201-2150z_002.flac
        ├── L000123_rec1.flac            # audio traído del PC
        ├── L000123_img1.png
        └── L000123_file1.pdf            # cualquier otro archivo adjunto
```

- **Grabaciones** hechas con la app: `frecuencia_estación_duración_AAAAMMDD-HHMMz_NNN.flac`, por
  ejemplo `1180_Radio-Martí_02m_20261210-0113z_001.flac`, para reconocerlas en la carpeta:
  - frecuencia en kHz como en el árbol; estación con `-` en lugar de espacios y sin los caracteres
    que no admiten los sistemas de archivos ni `,` `;` (se conservan los acentos; vacía → `UNID`);
  - duración en minutos redondeados (`02m`), o en segundos si dura menos de un minuto (`45s`);
  - fecha y hora UTC del **inicio** de la grabación, con sufijo `z`;
  - `NNN`: contador de las grabaciones de esa estación en todo el log (001, 002…); nunca se reutiliza
    un nombre que siga en disco.
  - El nombre se fija al guardar la escucha; editar después la estación no renombra el archivo.
  - Las grabaciones antiguas (`L000123_rec1.flac`) se renombran solas al arrancar, de la más antigua
    a la más reciente (archivo y ruta en la base de datos a la vez; si un archivo falta o no se puede
    mover, se deja como está).
- Imágenes, otros archivos y el audio traído del PC siguen el esquema `L000123_img1.png`.
- La base de datos guarda **rutas relativas**, así que la carpeta se puede mover o copiar a otro equipo.
- Otra carpeta se puede indicar con `swl-notes --data-dir /ruta` o con la variable `SWL_NOTES_DIR`
  (útil para llevarla en un USB).
- **Copia de seguridad** (⚙ → General): consolida la base de datos y comprime la carpeta en un
  `.zip`. Copiar la carpeta con la app abierta podría dejar la base de datos inconsistente.

### 8.2 Modelo de datos

```
operator    (id=1, first_name, last_name, callsign, ui_language,
             itu_region ['1'|'2'|'3'|'extended'],               -- migración v2
             qsl_address)                                       -- migración v10: hasta 4 líneas
location    (id, name, country, province, city, grid_locator?, archived)
radio       (id, name, has_cat,
             cat_backend ['managed'|'external'],
             hamlib_model?, serial_port?, baud?, data_bits?, stop_bits?, parity?, handshake?,
             civ_address?,                                   -- solo 'managed'
             rigctld_host, rigctld_port,                     -- 'external': destino; 'managed': puerto local
             poll_freq_ms, poll_level_ms, debounce_ms, timeout_ms, retry,
             write_delay_ms, post_write_delay_ms,
             archived)
antenna     (id, name, notes, archived)                      -- iniciales: "Telescópica integrada", "Hilo largo"
setting     (key, value)                                     -- tema, audio, rec_max_seconds=120,
                                                             -- station_tolerance_khz=5,
                                                             -- session_gap_minutes=30, últimos desplegables…

session     (id, started_utc, location_id, radio_id, antenna_id, audio_input, forced)
listening   (id, session_id, created_utc, updated_utc?,
             freq_hz, band, mode, station, language,
             radio_id, antenna_id,                           -- pueden variar dentro de la sesión
             s_avg_db?, s_now_db?, s_min_db?, s_peak_db?,    -- solo con medidor S
             sinpo?, comments,
             copied_from_id?,                                -- si se creó desde otra escucha
             listened_s?)                                    -- de sintonizar a guardar (§4.3)
station_book  (id, name UNIQUE NOCASE, person, emails, address1, address2, notes)  -- v9, §4.14
station_alias (id, station_id → station_book, alias)                             -- v9
attachment  (id, listening_id, kind ['audio'|'image'], rel_path, created_utc,
             duration_s?, sample_rate?,
             label?)                                         -- nombre visible (migración v3)
                                                             -- kind 'file' = otro archivo (v4)
```

- La frecuencia se guarda en Hz (entero). La banda se calcula al guardar.
- Un índice sobre `freq_hz` hace instantánea la búsqueda de estaciones a ±5 kHz.
- La última actividad de una sesión es la hora de su última escucha, y determina si sigue activa.
- `station` vale `UNID` si no se identificó.

---

## 9. Build, empaquetado e instalación

### 9.1 Comandos

El **Makefile** es la interfaz para el usuario. Por debajo, el `.deb` se construye con el sistema
estándar de Debian (**debhelper** + **dh-python**) dentro de un contenedor Docker. No se usa CMake.

| Comando | Qué hace |
|---|---|
| `make` | Construye la imagen Docker (ubuntu:26.04) y, dentro de ella, ejecuta `dpkg-buildpackage`: compila las traducciones, pasa los tests, genera el paquete, lo revisa con `lintian` y lo deja en `dist/swl-notes_<versión>_all.deb` |
| `sudo make install` | Instala ese `.deb` con `apt`, que resuelve las dependencias |
| `make uninstall` | `apt remove swl-notes` |
| `make test` | Ejecuta los tests en el contenedor (Qt en modo `offscreen`) |
| `make run` | Arranca la app desde el código fuente, en el equipo (`python3 -m swl_notes`). Necesita PySide6 en el equipo: lo instala `sudo make install`, o `sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtmultimedia` |
| `make i18n` | Actualiza los `.ts` con los textos nuevos del código |
| `make clean` | Borra lo generado |

- `sudo make install` **no** ejecuta Docker como root: si no existe el `.deb`, pide ejecutar `make`
  primero.
- `make` necesita que el usuario esté en el grupo `docker`. Los archivos generados en `dist/`
  quedan a nombre del usuario, no de root.

### 9.2 Empaquetado Debian

| Archivo | Función |
|---|---|
| `pyproject.toml` | Metadatos del paquete Python, punto de entrada `swl-notes = swl_notes.app:main` y datos incluidos (traducciones `.qm`) |
| `debian/control` | Nombre, descripción, `Architecture: all`, dependencias de build y de ejecución |
| `debian/rules` | `dh $@ --with python3 --buildsystem=pybuild`, más un paso previo que compila los `.ts` a `.qm` con `lrelease` |
| `debian/changelog` | **Fuente única de la versión** del `.deb` (la de `pyproject.toml` se mantiene igual) |
| `debian/copyright` | Licencia GPL-3.0-or-later en formato DEP-5 |
| `debian/swl-notes.install`, `debian/swl-notes.manpages` | Copian el `.desktop`, el icono, la ficha AppStream y la página de manual de `data/` a sus rutas |
| `docker/build-deb.sh` | Dentro del contenedor: copia limpia del código, `dpkg-buildpackage`, `desktop-file-validate`, `lintian --fail-on error,warning` y copia del `.deb` a `dist/` |

**Dependencias de ejecución** (`Depends:` en `debian/control`):

- `${python3:Depends}` y `${misc:Depends}`, que calcula dh-python.
- Explícitas, porque no se deducen solas:
  - `python3-pyside6.qtwidgets` y `python3-pyside6.qtmultimedia`;
  - `python3-soundfile`, `python3-numpy` y `python3-enchant`;
  - `hunspell-es` y `hunspell-en-us`;
  - `libhamlib-utils` (aporta `rigctld`);
  - `qt6-translations-l10n`.

**Dependencias de build** (`Build-Depends:`, instaladas en la imagen Docker): `debhelper-compat`,
`dh-python`, `pybuild-plugin-pyproject`, `python3-setuptools`, las herramientas de Qt Linguist
(`lrelease`), `pyside6-tools` (`lupdate`) y, para los tests, `python3-pytest`, `python3-pytest-qt`
y las dependencias de ejecución.

### 9.3 Instalación en el sistema

| Ruta | Contenido |
|---|---|
| `/usr/bin/swl-notes` | Lanzador, generado a partir del punto de entrada de `pyproject.toml` |
| `/usr/lib/python3/dist-packages/swl_notes/` | Código de la app y traducciones compiladas (`i18n/*.qm`) |
| `/usr/share/applications/swl-notes.desktop` | Entrada en el menú |
| `/usr/share/icons/hicolor/scalable/apps/swl-notes.svg` | Icono |
| `/usr/share/man/man1/swl-notes.1.gz` | Página de manual |
| `/usr/share/metainfo/io.github.stdevPavelmc.swl-notes.metainfo.xml` | Ficha para los centros de software (AppStream, en inglés y español) |

Las traducciones van **dentro del paquete Python** y se cargan con `importlib.resources`. Así se
encuentran igual con la app instalada que con `make run`.

### 9.4 Añadir un idioma

1. Generar el `.ts` del nuevo idioma con `make i18n` (o copiar uno existente).
2. Traducirlo con Qt Linguist (o en una plataforma como Weblate).
3. Añadir los textos de Human Text (`export/human_texts.py`), los nombres de antena iniciales
   (`db/database.py`), el `.desktop` y la metainfo, y el código en `tests/test_translations.py`.
4. Ejecutar `make`. La app detecta la nueva traducción y la ofrece en el selector.

### 9.5 Licencia

- **GPL-3.0-or-later.**
- Archivo `LICENSE` con el texto de la GPL v3, cabecera `SPDX-License-Identifier: GPL-3.0-or-later`
  en cada archivo fuente, `license = "GPL-3.0-or-later"` en `pyproject.toml`, y `debian/copyright`
  en formato DEP-5.
- Compatible con todas las dependencias: PySide6 (LGPL v3), hamlib (LGPL/GPL), libsndfile (LGPL),
  pyenchant (LGPL) y numpy (BSD).

### 9.6 Versiones, autores y publicación en GitHub

- **Versiones semánticas** `MAYOR.MENOR.REVISIÓN`, que **cada commit sube** en el mismo commit:
  revisión (1.0.0 → 1.0.1) por una corrección, un ajuste de CI o un retoque de una función ya
  hecha; menor (1.0.0 → 1.1.0) por una función nueva; mayor (1.6.67 → 2.0.0) por un cambio que
  rompe: una plataforma nueva (Windows, macOS, Android…) o una carpeta de datos o forma de trabajar
  incompatible. Un solo salto por commit (manda el mayor); los commits solo de documentos fuera del
  paquete (IDEA.md, AGENTS.md, wiki) no suben. Cada salto añade su sección
  `## [x.y.z] - fecha` en `CHANGELOG.md`, y el borrador de release reúne todas las secciones desde
  la release anterior. La versión se escribe
  **en un solo lugar**, `__version__` en `src/swl_notes/__init__.py`; todo lo demás la lee de ahí
  (código, `pyproject.toml`, `Makefile`, GitHub Actions). Al construir el paquete,
  `docker/stamp_version.py` la pone en la página de manual (y la fecha, de la sección de
  `CHANGELOG.md`), añade el `<release>` a la metainfo si falta, y `build-deb.sh` añade la entrada de
  `debian/changelog`, solo en la copia de construcción. `tests/test_version.py` lo comprueba.
- **`CHANGELOG.md`** en formato *Keep a Changelog*: cada cambio visible entra en *Unreleased* en el
  mismo commit.
- **Autores**: idea y realización inicial de **Pavel Milanes, CO7WT** &lt;pavelmc@gmail.com&gt;, en
  `AUTHORS.md`, en *Acerca de*, en la página de manual, en el README y en `pyproject.toml`. Los
  colaboradores se añaden a `AUTHORS.md` cuando el mantenedor los nombra o se fusiona un *pull
  request* suyo (reglas en `AGENTS.md`, que también lee `CLAUDE.md`).
- **Repositorio** <https://github.com/stdevPavelmc/swl-notes>: todo el desarrollo en la rama
  `develop`; `main` solo recibe versiones terminadas.
- **GitHub Actions**:
  - `develop.yml` (push a `develop` y *pull requests*): ruff, compilación, traducción completa,
    pruebas y paquete en Docker; deja el artefacto `swl-notes_<versión>~dev<n>+g<commit>_all.deb`
    (amd64).
  - `release.yml` (push a `main`): construye y prueba el paquete en Docker en amd64 y arm64 (el
    paquete es `Architecture: all`: uno sirve para las dos) y crea un **borrador** de release
    `v<versión>` con el `.deb`, `SHA256SUMS`, la sección del changelog y los commits desde la
    versión anterior. Se publica a mano.
- **Wiki** del repositorio con la ayuda para usuarios (en inglés).

---

### 9.7 Windows

Desde la versión 2.0.0 SWL Notes funciona en **Windows 10/11 x64**. Está **probada en uso real y
funciona igual que la de Linux**, salvo las diferencias de abajo (plan y estado:
`docs/windows-roadmap.md`).

- **Paquetes**: instalador Inno Setup por usuario, sin permisos de administrador
  (`%LOCALAPPDATA%\Programs\SWL Notes`), y `.zip` portable. Un instalador más nuevo actualiza en
  su sitio (mismo `AppId`): cierra la app, reemplaza el programa entero y no toca los datos. El
  portable tiene `portable.txt` junto al `.exe` y guarda los datos en `SWL Notes\data`.
- **Incluye** Hamlib 4.7.2 (la app arranca su propio `rigctld.exe`), ffmpeg 8.1 (build GPL de
  BtbN) y el diccionario español RLA-ES junto a los ingleses de pyenchant; versiones y SHA-256 en
  `windows/deps.json`, descargados y verificados al construir.
- **Datos**: `%LOCALAPPDATA%\swl-notes`, con la misma estructura que en Linux: una copia de
  seguridad pasa de un sistema a otro.
- **Diferencias**: puertos COM (desde el registro; COM10 y más como `\\.\COM10`), correo con
  adjuntos por Simple MAPI (Outlook, Thunderbird…), programas externos sin ventana de consola,
  reintentos al mover o borrar archivos bloqueados. Sin grabación de la salida de GQRX (PipeWire
  es de Linux).
- **Comprobación**: `swl-notes --self-test informe.json`; GitHub Actions instala, actualiza,
  desinstala y prueba el portable en Windows limpio en cada push.

## 10. Riesgos técnicos

| Riesgo | Cómo se valida | Plan B |
|---|---|---|
| El radio no informa del nivel S, o lo hace mal calibrado | *Probar conexión* con cada radio (fase 1) | Medidor desactivado; se usa SINPO |
| El diezmado de 48 a 24 kHz introduce *aliasing* audible | Escuchar una grabación real (fase 1) | Ajustar el filtro (el audio útil está por debajo de 10 kHz) |
| Un radio lento (modelos antiguos a 4800 bps) se satura con las consultas | Medir el tiempo de respuesta (fase 1) | Intervalos configurables por radio (§7.2) |
| EiBi cambia el formato o el nombre de los archivos, o el sitio deja de estar disponible | Validar la cabecera y las líneas al descargar; tests con un extracto real | Se conserva la última lista buena; la app funciona igual sin EiBi |

---

## 11. Plan por fases

Cada fase termina con algo que se puede ejecutar (`make && sudo make install` o `make run`) y con
sus tests pasando en Docker.

| Fase | Contenido | Resultado verificable |
|---|---|---|
| **0. Esqueleto y build** ✅ | `git init`, `LICENSE`, estructura de §7.4, `pyproject.toml`, `debian/`, Dockerfile, Makefile, `.desktop` e icono provisional | `make` genera un `.deb` que pasa `lintian`, y `sudo make install` instala una ventana vacía "SWL Notes" que aparece en el menú |
| **1. Prototipo de riesgos** ✅ | Cliente `rigctld` (gestionado y externo): leer y enviar frecuencia, modo y nivel. Grabación FLAC a 24 kHz con reducción desde 48 kHz. Scripts de prueba en línea de comandos | Con el FT-991A y el PL-880: tiempos CAT medidos, nivel S disponible sí/no, y una grabación FLAC sin artefactos |
| **2. Datos y reglas** ✅ | Carpeta portable, SQLite y migraciones, plan de bandas, sesiones de 30 min, sugerencias de estación, papelera | Tests de bandas, sesiones (incluida la medianoche UTC) y sugerencias |
| **3. Ventana principal** ✅ | Tema, árbol (etiquetas, orden, menús, buscador), los tres modos, estación, modo, idioma, SINPO, comentarios con ortografía; guardar, editar y eliminar | Se puede llevar un log completo **a mano**, sin CAT ni audio |
| **4. Widgets propios** ✅ | Display LED (clic, rueda, teclado, acarreo) y medidor S (actual, media, mínimo y pico) | Tests de acarreo y préstamo; uso con ratón y teclado |
| **5. Configuración y CAT** ✅ | Todas las pestañas de ⚙, asistente de primer arranque, integración CAT (consulta, envío, indicador, reconexión) | Con el FT-991A, frecuencia y modo se sincronizan en ambos sentidos |
| **6. Adjuntos** ✅ | Grabar, reproducir, límite de duración; imágenes por botón, arrastre y pegado; lista, apertura y eliminación | Grabaciones e imágenes asociadas a escuchas y portables con la carpeta |
| **7. Exportación y copia** ✅ | CSV, ADIF (`.adi` / `.adx`), Human Text, portapapeles y copia `.zip` | Los exportes de una sesión de prueba coinciden con los ejemplos de §6 |
| **8. Horarios EiBi** ✅ | Temporadas A/B, descarga en segundo plano con transición, lector y búsqueda, grupo EiBi en *Estación*, opciones en ⚙ → General | Con la B26, a 5025 kHz y a la hora correcta aparece Radio Rebelde; sin red se usa la lista guardada |
| **9. Idiomas y acabado** ✅ | Traducción al español, aviso de reinicio, icono definitivo, README, revisión de usabilidad | `.deb` 1.0.0 instalable, en inglés y en español |

- Las **fases 0 y 1** van primero porque despejan los riesgos técnicos antes de construir la interfaz.
- Las fases 2, 4, 7 y 8 tienen mucha lógica pura y se cubren bien con tests.
- La fase 1 necesita los radios **conectados a este equipo**.

**Fase 0 — resultado (2026-12-10):** `make` construye `dist/swl-notes_0.1.0_all.deb` en Docker,
con 3 tests y `lintian` sin avisos. Se comprobó en un contenedor Ubuntu 26.04 limpio que el
paquete se instala con todas sus dependencias, arranca, carga la traducción al español y se
desinstala. Mientras no exista el diálogo de configuración, el idioma se puede forzar con
`SWL_NOTES_LANG=es`.

**Fase 1 — resultado (2026-12-10):** paquetes `swl_notes.cat` (cliente `rigctld` con protocolo
extendido `+`, proceso gestionado en un puerto libre, modos normalizados, S-meter) y
`swl_notes.audio` (captura a 24 kHz nativa o 48 kHz con diezmado FIR 2:1, estéreo → mono,
FLAC 16 bits escrito en streaming, límite de duración). El cliente **no tiene ningún comando de
transmisión** (ni PTT ni CW), y un test lo vigila. Herramientas de prueba:
`python3 -m swl_notes.tools.cat_probe` y `python3 -m swl_notes.tools.audio_probe`.
40 tests, incluidos los de CAT contra el radio simulado de hamlib (modelo 1) y contra un FT-991A emulado.

Medido con el **FT-991A** (rigctld externo, hamlib 4.6.5, modelo 1035, 38400 bps):
frecuencia y modo < 1 ms (rigctld los sirve de su caché), `STRENGTH` ≈ 4 ms, escritura de
frecuencia y lectura de vuelta correctas. Intervalo de sondeo sugerido: 250 ms para ambos.

Audio del FT-991A: su códec USB (Burr-Brown PCM2903B, en el mismo concentrador USB que el puerto
serie CP2105) **solo captura a 48 kHz estéreo**, con el mismo audio en los dos canales
(correlación 1,000), así que la mezcla a mono no pierde nada. Si se piden 24 kHz, los remuestrea
PipeWire. Las dos rutas (remuestreo de PipeWire y diezmado propio desde 48 kHz) dan grabaciones
limpias: en AM con filtro de 9 kHz el audio útil llega a ~5 kHz y por encima solo hay ruido de
fondo a −60…−65 dB, sin alias ni recortes. ≈ 1,1 MiB por minuto. 

`rigctld` gestionado por la app: como el puerto serie del FT-991A está en uso por otro
`rigctld`, se probó con un **FT-991A simulado** (`tests/fake_ft991.py`, protocolo CAT de Yaesu
sobre un pseudo-terminal). El `rigctld` modelo 1035 a 38400 bps arranca en ~1,4 s, lee y cambia
frecuencia y modo, lee el S-meter, se detiene limpio y **no envía ningún comando de
transmisión**. Queda como test automático. Valores de hamlib para el FT-991: 8N2, handshake
hardware, timeout 2000 ms, 3 reintentos.

PL-880 (sin CAT), por el micrófono 1 del sistema (*Ryzen HD Audio Controller Digital
Microphone*, 48 kHz en el hardware): grabación limpia, RMS ≈ −23 dBFS y ruido por encima de
8 kHz a −36 dB (es un micrófono captando un altavoz). En la ruta de 24 kHz que remuestrea
PipeWire, este micrófono suelta a veces **un chasquido a fondo de escala en los primeros
~300 ms**: 2 de 4 grabaciones lo tenían. Por eso el grabador **descarta los primeros 350 ms**,
y con eso salieron limpias 10 de 10.

**Fase 2 — resultado (2026-12-10):**
- `paths.py`: carpeta de datos (`--data-dir`, luego `SWL_NOTES_DIR`, luego
  `$XDG_DATA_HOME/swl-notes`) y rutas de adjuntos `multimedia/AAAA/MM/DD/L000123_rec1.flac`. Los
  números de adjunto no se reutilizan aunque se borre uno.
- `db/`: esquema de §8.2 (v1, y v2 con la región UIT), con migraciones por `PRAGMA user_version`, cada una en su
  transacción. Una base de datos de una versión más nueva se rechaza. Al crearla se siembran el
  operador, los ajustes por defecto y las dos antenas, en el idioma de la interfaz. Restricciones en
  la propia base de datos: SINPO de 5 dígitos 1–5, frecuencia positiva y tipo de adjunto.
- `domain/`: plan de bandas, formatos de kHz y hora, sesiones automáticas (hueco configurable,
  sesión forzada, limpieza de forzadas vacías al salir, aviso de cierre a 5 min), sugerencias de
  estación, modo e idioma, y eliminación con resumen y papelera.
- La app ya abre o crea la base de datos al arrancar.
- Región UIT configurable (1, 2, 3 o Extendido), con recálculo de las bandas guardadas.
- 149 tests en total. Cubren la medianoche UTC y el cambio de año (una sesión 2026-12-31 23:50 →
  2027-01-01 00:10 queda en `d31, 23:50z`), que editar no reactiva una sesión, el orden de las
  sugerencias y la papelera real de Qt.

**Fase 3 — resultado (2026-12-10):** `ui/` con la ventana principal.
- **Árbol** Año › Mes › Sesión › Banda › Frecuencia, con meses en el idioma de la interfaz, sesión
  activa en negrita, iconos de adjuntos y tooltips. Buscador por estación o kHz (acepta coma), menús
  contextuales, teclado (Enter, F2, Supr), y el estado de despliegue se recuerda.
- **Panel en tres modos** con franja de color (verde, gris, ámbar; ámbar también en Nueva escucha
  cuando faltan menos de 5 min para que cierre la sesión) y "●" si hay cambios.
  - *Nueva escucha*: tras guardar mantiene frecuencia y modo y vacía el resto.
  - *Viendo* guarda una copia: pregunta si reutilizar el comentario y anota `copied_from_id`.
  - *Editando* modifica la escucha sin cambiarla de sesión. Esc cancela.
- **Guardar, Descartar y Cancelar** al cambiar de escucha o cerrar con cambios pendientes.
  Eliminar pide confirmación con cifras, y el botón por defecto es Cancelar.
- **Estación** con relleno automático en gris cursiva a los 400 ms, lista de anteriores a ±5 kHz;
  al elegir una se sugieren su modo e idioma. El modo se sugiere también a partir de la banda.
- **Idioma** editable y ordenado por uso, **SINPO** de 5 casillas con ⓘ, y **comentarios con
  ortografía en español e inglés a la vez** (Hunspell vía pyenchant; ignora abreviaturas como
  QSB o UNID).
- La fila de equipo se recuerda entre usos. Barra de estado con avisos y reloj UTC. Geometría y
  divisor se recuerdan.
- **Tema** del sistema, claro u oscuro, aplicado al instante. Interfaz traducida al español.
- Hasta la fase 4, la frecuencia se escribe en kHz en un campo grande; el display LED y el
  medidor S lo sustituyen. Configuración, exportación, CAT y adjuntos aparecen desactivados con
  un tooltip, hasta sus fases.
- 173 tests (28 de interfaz, sin pantalla), también en el build de Docker.

**Fase 4 — resultado (2026-12-10):** `ui/widgets/` y `domain/smeter.py`.
- **Display LED** de 10 dígitos (hasta 9,999 GHz) dibujado con QPainter, con la geometría del
  mockup; ceros a la izquierda apagados. Clic en la mitad superior/inferior de un dígito = ±1 (con
  resaltado ▲/▼ al pasar el ratón), rueda = ±1 por muesca (acumula medias muescas del touchpad),
  ←/→ eligen dígito (subrayado), ↑/↓ y RePág/AvPág lo cambian. Escribir una cifra o hacer doble
  clic abre la entrada en kHz (Enter acepta, Esc cancela); el doble clic deshace el paso del
  primer clic. El acarreo y el préstamo salen solos al sumar ±10ⁿ al valor; los límites (0 Hz y
  el máximo, o el rango del radio con `set_range`) se respetan.
- Banda y modo como insignias verdes a la derecha del display.
- **Medidor S** bajo el display: escala S1…S9 en la mitad izquierda y +10…+60 dB (zona roja) en la
  derecha; barra fina del nivel actual sobre la media de 60 s, marcas de mínimo y pico, y el
  resumen "ahora · media 60 s · mín · pico". La ventana de 60 s se reinicia al cambiar de
  frecuencia. Sin nivel por CAT se ve desactivado con un tooltip (siempre, hasta la fase 5).
- La media sugiere la **S del SINPO** (≥S9+10 → 5, S8–S9 → 4, S6–S7 → 3, S4–S5 → 2, ≤S3 → 1) en
  gris; si se deja vacía y se rellenan I N P O, se usa la sugerida. Las lecturas se guardan con
  las escuchas nuevas, pero no al editar una antigua.
- 209 tests (36 nuevos de widgets), también en el build de Docker.

**Fase 5 — resultado (2026-12-10):** `ui/settings/` y `cat/controller.py`, `cat/hamlib_models.py`.
- **⚙ Configuración** (Ctrl+,) con las seis pestañas de §4.10. Nada se escribe hasta *Guardar*;
  *Cancelar* lo descarta todo, incluida la vista previa del tema.
  - Las pestañas de listas (perfiles, radios, antenas) tienen *Añadir / Duplicar / Archivar*; un
    elemento archivado se ve en cursiva y se puede *Restaurar*.
  - **Radios**: modelo hamlib buscable (los 314 modelos de `rigctl -l`), puertos serie detectados
    (primero los nombres estables como `/dev/ft991a` y `/dev/serial/by-id`), formato serie con
    *(predeterminado)* = lo que traiga hamlib, modo gestionado o externo, y tiempos en *Avanzado*.
  - **Probar conexión** lee frecuencia, modo y nivel, mide la respuesta media y sugiere el sondeo
    (como mínimo 250 ms, y 9 veces la latencia, para que el radio esté ocupado menos de 1/3 del
    tiempo); *Aplicar* lo copia.
  - **Audio**: dispositivos de grabación y reproducción, vúmetro de prueba, duración máxima y
    frecuencia de muestreo, con la nota de si el dispositivo graba a 24 kHz o se reduce. La
    grabación en sí llega en la fase 6.
  - **General**: tema, tolerancia de estación, pausa de sesión, idiomas sugeridos, carpeta de
    datos (*Abrir carpeta*). La copia `.zip` aparece desactivada hasta la fase 7.
  - Cambiar la región UIT recalcula las bandas y avisa de cuántas cambiaron. Cambiar el idioma
    ofrece **Reiniciar ahora / Más tarde**; `SWL_NOTES_LANG` sigue teniendo prioridad.
- **Asistente de primer arranque**: radioescucha → perfil de escucha → radio (con *Probar
  conexión*). Todo es opcional y no vuelve a salir; las bases de datos que ya tienen ubicaciones o
  radios no lo ven.
- **CAT en la ventana**: el controlador corre en un hilo propio y sigue al radio en uso.
  - Lee frecuencia y modo según el sondeo; el nivel S alimenta el medidor si el radio lo informa.
  - Envía la frecuencia tras la espera (*debounce*) e ignora las lecturas mientras tanto, para que
    el display no salte hacia atrás al girar la rueda; el modo se envía al elegirlo.
  - Indicador **● CAT** verde / ámbar (conectando) / rojo (error; un clic reintenta) / gris, y el
    estado en la barra de estado. Si se cae, reintenta solo cada 1, 2, 5 y 10 s, y vuelve a lanzar
    un `rigctld` gestionado que haya muerto.
  - Al abrir ⚙ se suelta el puerto serie (para que *Probar conexión* pueda usarlo) y al cerrar se
    reconecta con la configuración nueva.
- Verificado con el FT-991A real a través del `rigctld` externo en `:4533`, solo lectura:
  11 930 kHz AM, nivel S9+2…+18 dB, S sugerido 5. Los envíos se probaron con el emulador del
  FT-991A (`tests/fake_ft991.py`), que confirma que nunca llega un comando de transmisión.
- 235 tests (26 nuevos), también en el build de Docker. La prueba intermitente de la fase 1
  (rigctld cortando a veces una segunda conexión recién aceptada) admite un reintento, igual que
  hace la app.

**Fase 6 — resultado (2026-12-10):** `domain/attachments.py`, `audio/player.py` y
`ui/widgets/attachments.py`.
- Los adjuntos nuevos esperan en `multimedia/.pending/` hasta *Guardar*; entonces se mueven a
  `multimedia/AAAA/MM/DD/L000123_rec1.flac` (o `_img1.png`) y se registran en una sola
  transacción. *Descartar* los manda a la papelera. Lo que quede ahí tras un cierre inesperado
  se ofrece en la *Nueva escucha* al arrancar.
- **Grabar** (⏺ junto al display, o Ctrl+R): FLAC mono a la frecuencia de ⚙ → Audio (24 kHz
  directa o reducida desde 48 kHz), con tiempo y barra hasta la duración máxima, donde se
  detiene sola y avisa. **Reproducir** (▶ o Ctrl+P) toca la grabación seleccionada o la última.
  La entrada de audio se elige en *Audio rec* (se recuerda y queda en la sesión).
- **Imágenes** (PNG, JPG, WEBP) por botón (Ctrl+I), arrastrando a la ventana o pegando con
  Ctrl+V, también sobre los comentarios (no se insertan como texto).
- **Lista de adjuntos** con miniatura, duración, hora y formato; doble clic abre (las imágenes
  con la app del sistema, el audio en SWL Notes), Supr elimina con el recuento de confirmación,
  F2 renombra (solo cambia el nombre visible: los archivos mantienen el nombre sistemático) y
  *Abrir carpeta*.
- Si hay una grabación en curso, cambiar de escucha, abrir ⚙ o cerrar pregunta antes; *Guardar*
  la detiene y la incluye.
- Opción en ⚙ → Audio: **normalizar las grabaciones a −1 dBFS** (desactivada por defecto). Al
  detener la grabación se escala el FLAC para que el pico quede a −1 dB del máximo (0 dB); sube o
  baja la ganancia por igual, sin compresión, y el aviso indica los dB aplicados.
- Probado con el audio USB del FT-991A (PCM2903B): 3 s grabados a 24 kHz, pico −13 dBFS.
- Se puede adjuntar cualquier archivo y pegar capturas o archivos copiados (Ctrl+V o clic derecho → Pegar).
- 261 tests (26 nuevos de adjuntos), también en el build de Docker.

**Fase 7 — resultado (2026-12-10):** `export/` (`data`, `csv_export`, `adif`, `human`, `bundle`,
`backup`) y `ui/export_dialog.py`.
- **⇪ Exportar** (Ctrl+Shift+E, o clic derecho en un año, mes, sesión o banda del árbol) abre el
  diálogo del mockup: qué exportar (todo, año, mes, sesión o banda seleccionada, rango UTC, y solo
  lo que coincide con el buscador), formato con sus opciones, recuento, destino y vista previa en
  vivo (las primeras 400 líneas). Recuerda formato, opciones y carpeta.
  - Sin nada seleccionado en el árbol, propone la última sesión; con una escucha, su sesión.
  - El nombre propuesto sigue el ámbito: `swl-notes_2026-02-01_2102z.txt`, `swl-notes_2026-02.csv`,
    `swl-notes_all.adx`; con *Incluir archivos adjuntos* pasa a `.zip` con el exporte y `multimedia/`.
  - Escritura atómica (archivo temporal y renombrado); si falta algún adjunto en disco se avisa.
- **CSV**: columnas en inglés, RFC 4180; separador `,` o `;`, BOM y nivel S en dB opcionales. Los
  adjuntos van por nombre (`L000002_rec1.flac`) o, en el `.zip`, por su ruta dentro de él.
- **ADIF 3.1.5**: `.adi` en ASCII puro (`Radio Martí` → `Radio Marti`) y `.adx` con los campos
  `*_INTL` cuando hay acentos. `BAND` solo en bandas de radioaficionado; LSB/USB como `SSB` +
  `SUBMODE`. Campos propios `APP_SWLNOTES_*`: estación original, idioma, modo, banda, sesión,
  niveles S en dB, provincia, perfil y adjuntos.
- **Human Text**: idéntico al ejemplo de §6.4 (verificado en un test); textos fijos en inglés o en
  español, frecuencia nominal y adjuntos por línea opcionales.
- **Copiar al portapapeles** copia el texto del exporte (sin adjuntos).
- **Copia de seguridad** (⚙ → General → *Copia de seguridad en .zip…*): copia coherente de la base de
  datos con la API de *backup* de SQLite (sirve con la app abierta) más `multimedia/` y el
  diccionario, sin `.pending/` ni temporales. Recuerda la carpeta.
- Nota: el ejemplo de §6.4 ponía 5010 kHz en *49m*, pero el plan de bandas de §5.2 la sitúa en
  *60m* (4750–5060 kHz); los ejemplos de §6 quedan corregidos.
- 276 tests (15 nuevos de exportación), también en el build de Docker.

**Fase 8 — resultado (2026-12-10):** `eibi/` (`season`, `schedule`, `codes`, `updater`) y `ui/eibi.py`.
- **Temporadas** A/B por fecha UTC (último domingo de marzo y de octubre): hoy, B26 (25-10-2026 →
  28-03-2027).
- **Descarga**: a los 3 s del arranque, en un hilo, como máximo una vez al día, con peticiones
  condicionales; si la temporada nueva aún no está (404) se usa la anterior; un archivo que no
  parece EiBi (cabecera, líneas rotas) no sustituye al bueno; sin red no se marca como comprobado y
  se reintenta en el siguiente arranque. También baja `README.TXT` para los nombres de los códigos.
- **Lectura y búsqueda** según §5.5: días (rangos con vuelta, listas, dígitos, fechas, *n-ésimo
  día*), cruce de medianoche (después de las 00:00 cuenta el día anterior), persistencia 8 y 6.
  Probado con la B26 real: a 5025 kHz sale Radio Rebelde (irregular); a 6000 kHz a las 00:30z de
  un jueves, Radio Habana Cuba (*Mar–Vie*) y China National Radio 1.
- **Estación**: grupo *EiBi B26 · 6000 kHz · 00:30z* bajo *De tu log*, abierto al entrar con clic
  o Tab. Elegir una línea pone la estación y sugiere el idioma (y el modo si EiBi lo indica).
- **⚙ → General**: *Horarios EiBi* con *Descargar automáticamente*, estado
  (`B26 · descargada 2026-12-05 · 8869 entradas`, última comprobación) y *Actualizar ahora*.
- Los tests nunca usan la red: el servidor se simula y la descarga real queda desactivada en ellos.
- 305 tests (29 nuevos de EiBi), también en el build de Docker.

**Fase 9 — resultado (2026-12-10):** versión **1.0.0**.
- **Icono definitivo**: una página de libro de registro con el display LED verde y una antena con
  ondas; legible hasta 16 px sobre fondo claro y oscuro. La app lo usa también como icono de ventana.
- **README** para usuarios (funciones, instalación, carpeta de datos, atajos, compilación,
  créditos), **página de manual** con `--data-dir`, `--version`, `SWL_NOTES_DIR`, `SWL_NOTES_LANG`
  y `XDG_DATA_HOME`, y descripción del paquete al día. Recomienda `qt6-svg-plugins`.
- **Acerca de** (ⓘ en la barra, F1): versión, carpeta de datos como enlace, créditos (EiBi, Hamlib)
  y licencia.
- **Revisión de usabilidad**: atajos de §4.13 y orden de tabulación comprobados; la geometría, el
  divisor y el árbol ya se recordaban; el número de entradas EiBi ya no usa separador inglés.
- **Ficha AppStream** `io.github.stdevPavelmc.swl-notes` (decisión 52), en inglés y español, con
  enlaces a `github.com/stdevPavelmc/swl-notes`; `appstreamcli validate` la acepta (solo un aviso
  *pedantic* por la mayúscula del identificador).
- 306 tests, `lintian` limpio.

---

## Anexo A — Registro de decisiones

Decisiones tomadas durante el diseño, en orden. La especificación anterior ya las incorpora.

| # | Decisión | Dónde |
|---|---|---|
| 1 | App de escritorio en Python 3 + Qt 6, construida en Docker e instalada con `make && sudo make install` o `.deb` (inicialmente con CMake; ver #33) | §7.1, §9 |
| 2 | SQLite local con adjuntos en `multimedia/`, todo en una sola carpeta portable | §8 |
| 3 | Todo en UTC | §1, §5.3 |
| 4 | Display LED de 7 segmentos editable con clic (mitad superior +1, inferior −1) y rueda, con acarreo | §4.5 |
| 5 | Medidor S con barra actual y media de 60 s que se reinicia al cambiar de frecuencia | §4.6 |
| 6 | Comentarios con ortografía ES + EN; Enter = nueva línea, Ctrl+Enter = guardar | §4.8 |
| 7 | Imágenes adjuntas con lista, doble clic para abrir y eliminación | §4.9 |
| 8 | Grabaciones sin pérdida (nunca MP3) a ~24 kHz, con tiempo visible y máximo configurable de 2:00 | §4.9, §7.3 |
| 9 | Clic en el árbol: despliega o carga la escucha y sintoniza el radio con CAT; menús *Ver / Editar / Eliminar* | §4.4 |
| 10 | Guardar desde una escucha cargada crea otra nueva, y pregunta si se reutiliza el comentario sin cambios | §4.3 |
| 11 | Edición con botón ✎; Ctrl+Enter guarda la modificación | §4.3 |
| 12 | Campo Estación con la más reciente a ±5 kHz, lista de anteriores y `UNID` por defecto | §4.7 |
| 13 | Interfaz rediseñada con criterios de usabilidad | §4.1 |
| 14 | Tiempos CAT configurables por radio | §7.2 |
| 15 | Grabación a 24 kHz, o a 48 kHz con reducción si la tarjeta no lo admite | §7.3 |
| 16 | Modo (AM/FM/CW/LSB/USB, manual o desde el radio) e idioma (lista editable) en cada escucha | §4.7 |
| 17 | SINPO siempre, también con CAT | §4.6 |
| 18 | Sesión = escuchas sin pausas de más de 30 min; puede cubrir varias bandas; se crea sola al guardar | §5.1 |
| 19 | PySide6 como binding (el más libre y actualizado) | §7.1 |
| 20 | Licencia GPL-3.0-or-later | §9.5 |
| 21 | Interfaz en inglés con traducción al español, ampliable, con aviso de reinicio al cambiar | §4.12 |
| 22 | Los desplegables de equipo se recuerdan para escuchas y sesiones siguientes | §4.2 |
| 23 | `rigctld` propio o externo (cliente por IP:puerto), a elegir por radio | §7.2 |
| 24 | Exportación a CSV, ADIF y Human Text | §6 |
| 25 | Solo Ubuntu 26.04 por ahora | §3 |
| 26 | Los archivos eliminados van a la papelera | §5.4 |
| 27 | Árbol Año › Mes › `Session d1, 21:02z` › Banda › Frecuencia, sin nivel de día | §4.4 |
| 28 | Lista inicial de 10 idiomas | §4.7 |
| 29 | Formato Human Text según el ejemplo del Anexo B | §6.4 |
| 30 | En ADIF, `CALL` = nombre de la estación | §6.3 |
| 31 | Mockup de la interfaz aprobado | `mockup/` |
| 32 | Tema: seguir el sistema (por defecto), claro u oscuro | §4.11 |
| 33 | Sin CMake: `pyproject.toml` + empaquetado Debian estándar (debhelper + dh-python), manteniendo `make && sudo make install` | §9 |
| 34 | Límites de banda según la región UIT del radioescucha (1, 2, 3 o *Extendido*, que es la unión de las tres y el valor por defecto); al cambiarla se recalculan las bandas guardadas. Códigos `-ham` y tramos utilitarios `4-5MHz` | §5.2 |
| 35 | Papelera con `QFile.moveToTrash` de Qt, sin dependencias nuevas | §5.4 |
| 36 | Tema claro/oscuro con paleta Fusion explícita | §4.11 |
| 37 | Diccionario personal en la carpeta portable (`dictionary.txt`) | §8.1 |
| 38 | En *Editando*, la escucha queda desacoplada del CAT (solo se sintoniza al cargarla) | §4.3 |
| 39 | Al abrir ⚙ se detiene el CAT para liberar el puerto serie | §4.10 |
| 40 | La O del SINPO es siempre el menor de S, I, N y P, calculada y no editable; ⓘ muestra la tabla UIT-R y los niveles S | §4.6 |
| 41 | Los adjuntos nuevos esperan en `multimedia/.pending/` hasta guardar la escucha; se recuperan tras un cierre inesperado | §8.1 |
| 42 | *Renombrar* un adjunto cambia solo su etiqueta (`attachment.label`); el archivo conserva el nombre sistemático | §8.2 |
| 43 | Se puede adjuntar **cualquier archivo** (tipo `file`, migración v4); pegar (Ctrl+V o clic derecho) acepta capturas y archivos copiados en el gestor de archivos | §4.9 |
| 44 | Horarios EiBi: la temporada (A/B) se calcula por la fecha UTC; en la transición, si la nueva aún no está publicada, se usa la anterior | §5.5 |
| 45 | EiBi solo **propone** en el desplegable de *Estación* (grupo propio, abierto al poner el cursor); el relleno automático sigue siendo del log o `UNID` | §4.7 |
| 46 | Descarga en segundo plano como máximo una vez al día, con `ETag`; desactivable; los archivos se guardan tal cual en `eibi/` y se conservan las temporadas anteriores | §5.5, §8.1 |
| 47 | Coincidencia EiBi a ±1 kHz (frecuencia nominal), con la hora actual en *Nueva escucha* y la de la escucha al verla o editarla | §4.7, §5.5 |
| 48 | La provincia del perfil va en `APP_SWLNOTES_PROVINCE` (no en `MY_STATE`, que en ADIF es un código); el CSV nombra los adjuntos por su archivo, o por su ruta dentro del `.zip` | §6.2, §6.3 |
| 49 | La copia de seguridad usa la API de *backup* de SQLite y omite `multimedia/.pending/` | §8.1 |
| 50 | El desplegable de *Estación* se abre solo con el campo vacío o automático (con opciones del log o de EiBi), sigue abierto hasta elegir, escribir o hacer clic fuera, y no filtra por lo escrito | §4.7 |
| 51 | Estado de la descarga EiBi (`ETag`, última comprobación) en `eibi/state.json`, no en la base de datos, para que viaje con los archivos | §5.5 |
| 52 | Identificador AppStream `io.github.stdevPavelmc.swl-notes` (esquema de GitHub); el `.desktop` conserva su nombre `swl-notes.desktop` y la ficha lo enlaza como *launchable* | §9 |
| 53 | Emisoras hasta 50 kHz fuera de una banda de onda corta cuentan en la más cercana (9930 kHz → 31m); la migración 5 recalcula las escuchas existentes | §5.2 |
| 54 | Lista de bandas en el recuadro de la banda (clic o Ctrl+B): radiodifusión + CB + FM y radioaficionado HF, según la región; sintoniza el borde inferior con AM / LSB / USB. CB pasa a ser una banda (migración 6) | §4.5, §5.2 |
| 55 | Guía de la escala SINPO bajo la casilla con el cursor; Esc la cierra sin descartar la escucha | §4.6 |
| 56 | Unir una sesión con la anterior o la siguiente si hay 1 h o menos entre ellas y comparten ubicación; la primera conserva su inicio | §5.1 |
| 57 | En CSV, los comentarios de varias líneas se unen con `\ ` y sin líneas en blanco: una línea física por fila | §6.2 |
| 58 | Grabaciones con nombre legible `frecuencia_estación_duración_AAAAMMDD-HHMMz_NNN.flac` (contador por estación); el resto de adjuntos mantiene `L000123_…` | §8.1 |
| 59 | Tiempo escuchado (de sintonizar a guardar) en cada escucha; afinar dentro de la tolerancia no lo reinicia; en ADIF da `TIME_ON` y `TIME_OFF` | §4.3, §6 |
| 60 | Dial de banda sobre el LED: registro (30 días, ±1 h) y EiBi (solo radiodifusión en onda corta); nombres abreviados, plegados o en siglas; clic para sintonizar | §4.3 |
| 61 | Medidor S de aguja junto a los dígitos del LED, en lugar de las barras horizontales; mín/máx y media de 60 s bajo la escala | §4.6 |
| 62 | Conexión GQRX con su propio cliente (no hamlib), S9 calibrable en dBFS; grabación de la salida de GQRX por PipeWire | §7.2, §7.3 |
| 63 | Libreta de estaciones (correo, contacto, dirección, notas, alias, unir) separada de los nombres de las escuchas; informe de recepción en inglés por correo con `xdg-email` y adjuntos | §4.14 |
| 64 | Compartir en X, Facebook, Reddit, Bluesky y Mastodon: texto en el enlace, imagen en el portapapeles, carpeta con adjuntos y vídeo de la grabación (ffmpeg); sin Instagram | §4.15 |
| 65 | 🎙 Grabar pasa a la fila del SINPO y 📷 Imagen encabeza la columna de botones de los adjuntos; comentarios y adjuntos con el mismo alto | §4.2, §4.3 |
| 66 | Compartir siempre con la tarjeta (al portapapeles) y el vídeo como pase de la tarjeta y las imágenes, cada una el mismo tiempo | §4.15 |
| 67 | Dial: la sesión activa en verde y las sesiones anteriores en cian (7 días por defecto, ±1 h, sin repetir) | §4.3 |
| 68 | *Buscarla*: búsqueda en Google (vía `xdg-open`) con kHz, idioma, banda, modo (salvo AM), día o noche en la ubicación y su ciudad y país | §4.3 |
| 69 | Versiones semánticas, `CHANGELOG.md`, `AUTHORS.md`, ramas `develop`/`main`, GitHub Actions (desarrollo y borrador de release amd64 + arm64) y wiki | §9.6 |
| 70 | Dirección postal para QSL en papel (4 líneas) en *Radioescucha*, incluida en los informes por correo | §4.10, §4.14 |
| 71 | La versión se escribe solo en `__init__.py`; la construcción la pone en la página de manual, la metainfo y `debian/changelog` | §9.6 |
| 72 | Cada commit sube la versión: revisión por correcciones y ajustes, menor por funciones, mayor por cambios que rompen (plataformas nuevas) | §9.6 |
| 73 | Windows 10/11 x64 (2.0.0): instalador por usuario que se actualiza en su sitio y `.zip` portable, con Hamlib, ffmpeg y diccionario español incluidos | §9.7 |
| 74 | La cabecera de Human Text termina con la ciudad y el país de la sesión | §6.4 |
| 75 | Casillas SINPO: el dígito se selecciona al entrar; Retroceso en una casilla vacía vuelve a la anterior | §4.6 |
| 76 | Versión de Windows probada en uso real: funciona igual que la de Linux | §9.7 |
| 77 | Interfaz y Human Text en once idiomas más: los diez más hablados del mundo y el italiano; árabe y urdu de derecha a izquierda | §4.12 |

---

## Anexo B — Ejemplo original de Human Text

Ejemplo aportado como referencia del formato (puede contener errores). Las reglas de §6.4 lo
normalizan.

```
RX session for December 10, 2026 from 0025 UTC

Legend for the radios/antennas:

* [RA]: Yaesu FT-991A
* [RB]: TECSUN PL-880
* [AA]: EFHW 40m + tuner
* [AB]: Integrated telescopic

60m
===
5010 - 0025z - WRMI Radio Prague, [RA] S9+30dB SINPO: 44444 Strong, no fading
5025 - 0026z - R. Rebelde [RA] strong S9+10dB "compressed" audio but low vs the carrier level, as usual (5024.850 kHz) Music strong fading
5050 - 0027z - WRMI [RA] S9+20dB, little fading: Wavescan program, then Shortwave radiogram

49m
===
5850 - 0041z - WRMI? Radio Slovakia in english [RA] S9 low fading, music
5880 - 0042z - UNID very low, sounds like arabic speech
5990 - 0047z - CRI Spanish, [RA] S7, SAWA transmitter CUBA, muffled audio
6185 - 0054z - R. Educación Mex. [RA] readable S7-9, mid fading, instrumental music

41m
===
7220 - 0059z - RRI Tuning tones [RA] S9+10dB S: Readable with no problem, started English broadcasts
7305 - 0103z - Vatican Radio, Portuguese, [RA] S9+10dB S: readable, low fading

31m
===
9265 - 0109z WinB religious [RA] low S3-5 deep fading
9490 - 0111z R. República Issondrum FR [RA] S9+20dB low to none fading S: good signal
```

Anotaciones sobre cada parte de una línea:

```
{freq kHz} - {hora UTC}z - {estación}, {radio si hay más de uno} {nivel} SINPO: {si se registró} {comentarios}
```

Sobre la leyenda: *"if more than one, just list the radio and the antenna if only one"*.
