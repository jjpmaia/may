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

        # Quick fill-up
        'Quick fill-up': 'Abastecimento rápido',
        'Classic fill-up': 'Abastecimento clássico',
        'Which vehicle?': 'Qual veículo?',
        'Odometer': 'Conta-quilómetros',
        'Volume': 'Volume',
        'Full tank': 'Depósito cheio',
        'Full': 'Cheio',
        'Partial': 'Parcial',
        'Price per %(unit)s': 'Preço por %(unit)s',
        'or': 'ou',
        'Total': 'Total',
        'Next': 'Seguinte',
        'Save': 'Guardar',
        'Saving…': 'A guardar…',
        'Confirm location': 'Confirmar localização',
        'Station': 'Posto',
        'Station name': 'Nome do posto',
        'Fuel station': 'Posto de combustível',
        'Saved': 'Guardado',
        'OpenStreetMap': 'OpenStreetMap',
        'Other (type a name)': 'Outro (escrever o nome)',
        'No station': 'Sem posto',
        'View vehicle': 'Ver veículo',
        'New fill-up': 'Novo abastecimento',
        'Vehicles': 'Veículos',
        'km': 'km',
        'Step %(n)s of %(total)s': 'Passo %(n)s de %(total)s',
        'Last: %(value)s': 'Último: %(value)s',
        'Last price: %(value)s': 'Último preço: %(value)s',
        'Total: %(value)s': 'Total: %(value)s',
        'Price: %(value)s': 'Preço: %(value)s',
        'Must be higher than the last reading (%(value)s).':
            'Tem de ser superior à última leitura (%(value)s).',
        'That is %(value)s more than last time. Check it is right.':
            'São mais %(value)s do que da última vez. Confirma se está certo.',
        'GPS…': 'GPS…',
        'GPS ±%(m)s m': 'GPS ±%(m)s m',
        'No GPS': 'Sem GPS',
        'Location permission denied. The fill-up can still be saved without it.':
            'Permissão de localização recusada. Podes guardar o abastecimento na mesma.',
        'No location yet. You can save without it.':
            'Ainda sem localização. Podes guardar sem ela.',
        'Location: ±%(m)s m': 'Localização: ±%(m)s m',
        'Looking for stations nearby…': 'A procurar postos perto…',
        'Could not search OpenStreetMap. Pick a saved station or type a name.':
            'Não foi possível pesquisar no OpenStreetMap. Escolhe um posto guardado ou escreve o nome.',
        'No stations found nearby.': 'Nenhum posto encontrado perto.',
        'Fill-up saved': 'Abastecimento guardado',
        'At %(name)s': 'Em %(name)s',
        'Saved on this phone': 'Guardado no telemóvel',
        'No connection. It will be sent automatically when you are back online.':
            'Sem ligação. Será enviado automaticamente quando voltares a ter rede.',
        'Your session has expired. Sign in again and it will be sent.':
            'A sessão expirou. Volta a iniciar sessão e será enviado.',
        '%(n)s fill-up(s) waiting to be sent.': '%(n)s abastecimento(s) por enviar.',
        'A queued fill-up was refused: %(error)s':
            'Um abastecimento em espera foi recusado: %(error)s',
        'Queued fill-up sent.': 'Abastecimento em espera enviado.',
        'Send now': 'Enviar agora',
        'Discard': 'Descartar',
        'No active fuel vehicle. Add a vehicle, or mark one as active.':
            'Não há veículos a combustível ativos. Adiciona um veículo ou marca um como ativo.',

        # Quick fill-up — server messages
        'Invalid request.': 'Pedido inválido.',
        'Vehicle not found.': 'Veículo não encontrado.',
        'Enter a valid odometer reading.': 'Indica uma leitura de quilómetros válida.',
        'The odometer (%(km)s) is lower than the last reading (%(last)s).':
            'Os quilómetros (%(km)s) são inferiores à última leitura (%(last)s).',
        'Check the volume and price.': 'Verifica o volume e o preço.',
        'Enter the volume.': 'Indica o volume.',
        'Enter the price per unit or the total.': 'Indica o preço por unidade ou o total.',
        'Invalid date.': 'Data inválida.',
        'Invalid location.': 'Localização inválida.',
        'Invalid station.': 'Posto inválido.',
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
