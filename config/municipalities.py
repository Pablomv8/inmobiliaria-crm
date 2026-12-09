"""Municipalities supported by the street catalog and address search."""
import unicodedata


MUNICIPALITIES = {
    "Arcos de la Frontera": {
        "name": "Arcos de la Frontera", "province": "Cádiz",
        "aliases": ["arcos", "arcos de la frontera"],
        "center": [36.7509, -5.8067],
    },
    "Las Cabezas de San Juan": {
        "name": "Las Cabezas de San Juan", "province": "Sevilla",
        "aliases": ["las cabezas", "las cabezas de san juan", "cabezas de san juan"],
        "center": [36.9800, -5.9367],
    },
}


def get_municipality(value):
    normalized = unicodedata.normalize("NFKD", str(value or ""))
    normalized = " ".join("".join(c for c in normalized if not unicodedata.combining(c)).casefold().split())
    return next((item for item in MUNICIPALITIES.values() if normalized in item["aliases"]), None)


def is_supported_municipality(value):
    return get_municipality(value) is not None
