"""Translations for fork-only strings.

The fork keeps its strings out of upstream's gettext catalogues: those are
regenerated wholesale upstream, so any edit to them would conflict on every
merge. Fork strings are written in English and looked up here by locale,
falling back to the English text itself.
"""

from flask_babel import get_locale

TRANSLATIONS = {
    'pt': {
        'Location': 'Localização',
        'Click the map or drag the pin to set the exact spot.':
            'Clica no mapa ou arrasta o pin para marcar o sítio exato.',
        'Latitude': 'Latitude',
        'Longitude': 'Longitude',
        'Paste coordinates or a map link':
            'Colar coordenadas ou link de mapa',
        'e.g. 40.2033, -8.4103 or a Google Maps link':
            'ex.: 40.2033, -8.4103 ou um link do Google Maps',
        'Use my location': 'Usar a minha localização',
        'Clear': 'Limpar',
        'Locating…': 'A localizar…',
        'Accuracy: %(m)s m': 'Precisão: %(m)s m',
        'Location is not available in this browser.':
            'A localização não está disponível neste browser.',
        'Could not get your location: %(error)s':
            'Não foi possível obter a localização: %(error)s',
        'Coordinates not recognised.': 'Coordenadas não reconhecidas.',
        'Short links (maps.app.goo.gl) cannot be read. Open the link and copy the coordinates instead.':
            'Links curtos (maps.app.goo.gl) não podem ser lidos. Abre o link e copia as coordenadas.',
        'Latitude must be between -90 and 90.':
            'A latitude tem de estar entre -90 e 90.',
        'Longitude must be between -180 and 180.':
            'A longitude tem de estar entre -180 e 180.',
        'Enter both latitude and longitude, or neither.':
            'Indica a latitude e a longitude, ou nenhuma.',
        'Map': 'Mapa',
        'Favourite': 'Favorito',
        '%(n)s of %(total)s stations have no location yet.':
            '%(n)s de %(total)s postos ainda não têm localização.',
        'Edit': 'Editar',
        'Open in Google Maps': 'Abrir no Google Maps',
    },
}


def ft(text, **params):
    """Translate a fork string for the current locale, then interpolate."""
    try:
        locale = str(get_locale() or 'en')
    except Exception:
        locale = 'en'
    lang = locale.split('_')[0].split('-')[0]
    translated = TRANSLATIONS.get(lang, {}).get(text, text)
    return translated % params if params else translated
