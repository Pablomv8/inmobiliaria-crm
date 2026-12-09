from .import_arcos_streets import Command as StreetImportCommand, OVERPASS_QUERY


class Command(StreetImportCommand):
    help = "Importa y actualiza las calles de Las Cabezas de San Juan desde OpenStreetMap."
    municipality = "Las Cabezas de San Juan"
    overpass_query = OVERPASS_QUERY.replace("Arcos de la Frontera", municipality)
