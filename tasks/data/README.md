# Catálogos de calles

## Las Cabezas de San Juan (Sevilla)

`las_cabezas_streets.json` contiene 603 tramos viarios con nombre, agrupados en
386 calles por el CRM. Descargado el 9 de diciembre de 2026 desde
`https://overpass.private.coffee/api/interpreter`; la instancia declara como fecha
base de sus datos **1 de junio de 2026, 08:52:28 UTC**. Es una instantánea de
OpenStreetMap, no una garantía de exhaustividad del callejero municipal actual.

Consulta utilizada:

```overpass
[out:json][timeout:90];
area["boundary"="administrative"]["name"="Las Cabezas de San Juan"]["admin_level"="8"]->.searchArea;
way(area.searchArea)["highway"]["name"]["highway"!~"motorway|motorway_link|trunk|trunk_link"];
out tags geom;
```

Para cargarlo sin conexión:

```bash
python manage.py import_las_cabezas_streets --file tasks/data/las_cabezas_streets.json
```

Sin `--file` descarga desde Overpass, igual que el comando de Arcos. Es
idempotente; solo modifica registros de Las Cabezas de San Juan. No es necesario
aplicar migraciones. La opción `--prune` elimina únicamente calles del municipio
importado y puede quitar asociaciones de tareas: utilizar solo deliberadamente.

Fuente: colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright),
licencia Open Database License (ODbL), igual que el catálogo de Arcos.

En tareas, el selector de localidad filtra el mapa y la lista sin perder las
selecciones de otra localidad. En inmuebles, el campo Ciudad ofrece las dos
localidades y filtra las sugerencias; Las Cabezas utiliza la provincia Sevilla.

## Arcos de la Frontera (Cádiz)

`arcos_streets.json` es una instantánea de los tramos viarios con nombre del
término municipal de Arcos de la Frontera. Se incluye para poder inicializar la
base de datos en entornos sin conexión saliente, como respaldo de la descarga
directa que realiza `import_arcos_streets`.

- Fuente: colaboradores de OpenStreetMap.
- Consulta: Overpass API, instancia `overpass.private.coffee`.
- Descarga: 3 de septiembre de 2026.
- Datos procesados: 1.228 tramos, agrupados por el CRM en 617 calles.
- Licencia: Open Database License (ODbL), consulta los términos y la atribución
  en <https://www.openstreetmap.org/copyright>.

Para importar o actualizar el catálogo desde esta copia:

```bash
python manage.py import_arcos_streets --file tasks/data/arcos_streets.json
```

El comando es idempotente: crea las calles que falten y actualiza nombre,
geometría e identificadores de las que ya existan. No elimina otras calles salvo
que se añada explícitamente `--prune`.

