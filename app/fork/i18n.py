"""Translations for fork-only strings.

The fork keeps its strings out of upstream's gettext catalogues: those are
regenerated wholesale upstream, so any edit to them would conflict on every
merge. Fork strings are written in English and looked up here by locale,
falling back to the English text itself.
"""

from flask_babel import get_locale

TRANSLATIONS = {
    'pt': {
        '%(total)s on fuel · 1 fill-up': '%(total)s em combustível · 1 abastecimento',
        'overdue by 1 day': 'em atraso há 1 dia',
        'Close': 'Fechar',
        'Consumption': 'Consumo',
        'Price': 'Preço',
        'This month': 'Este mês',
        '%(distance)s %(unit)s since the last full tank': '%(distance)s %(unit)s desde o último depósito cheio',
        'Same as your average (%(avg)s)': 'Igual à tua média (%(avg)s)',
        '%(diff)s %(unit)s above your average (%(avg)s)': '+%(diff)s %(unit)s acima da tua média (%(avg)s)',
        '%(diff)s %(unit)s below your average (%(avg)s)': '−%(diff)s %(unit)s abaixo da tua média (%(avg)s)',
        'Partial fill-up: consumption is shown at the next full tank.': 'Abastecimento parcial: o consumo aparece no próximo depósito cheio.',
        'Consumption is available from the next full tank.': 'O consumo fica disponível a partir do próximo depósito cheio.',
        'Best price within 5 km.': 'Melhor preço num raio de 5 km.',
        '%(name)s (%(km)s km) was at %(price)s': '%(name)s (%(km)s km) estava a %(price)s',
        '%(diff)s/%(unit)s cheaper: %(saving)s on this fill-up': 'Menos %(diff)s/%(unit)s: %(saving)s neste abastecimento',
        '%(total)s on fuel · %(count)s fill-ups': '%(total)s em combustível · %(count)s abastecimentos',
        'overdue by %(n)s days': 'em atraso há %(n)s dias',
        'today': 'hoje',
        'tomorrow': 'amanhã',
        'in %(n)s days': 'daqui a %(n)s dias',
        'A saved station without a location gets this one.': 'Se o posto já estiver guardado sem localização, fica com esta.',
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

        # Currency / volume unit per entry
        'Paid in': 'Pago em',
        'Volume unit': 'Unidade de volume',
        'Exchange rate': 'Taxa de câmbio',
        'Currency': 'Moeda',
        'account default': 'predefinida da conta',
        'Costs of this vehicle are kept in this currency. Amounts paid in another currency are converted at the exchange rate of the day.':
            'Os custos deste veículo ficam nesta moeda. Valores pagos noutra moeda são convertidos à taxa de câmbio do dia.',
        '(1 %(base)s = ? %(quote)s)': '(1 %(base)s = ? %(quote)s)',
        'ECB rate on %(date)s: 1 %(base)s = %(rate)s %(quote)s. Leave the box empty to use it, or type another rate.':
            'Taxa do BCE em %(date)s: 1 %(base)s = %(rate)s %(quote)s. Deixa a caixa vazia para a usar, ou escreve outra taxa.',
        'No ECB rate for %(base)s→%(quote)s. Type the rate.':
            'Não há taxa do BCE para %(base)s→%(quote)s. Escreve a taxa.',
        'Getting the exchange rate…': 'A obter a taxa de câmbio…',
        "Saved in %(currency)s, the vehicle's currency.":
            'Guardado em %(currency)s, a moeda do veículo.',
        'Saved converted to %(unit)s.': 'Guardado convertido para %(unit)s.',
        'The exchange rate must be a positive number.':
            'A taxa de câmbio tem de ser um número positivo.',
        'Could not get the %(base)s→%(quote)s exchange rate. Enter it by hand.':
            'Não foi possível obter a taxa de câmbio %(base)s→%(quote)s. Escreve-a à mão.',
        'Entered as %(amount)s; rate %(rate)s': 'Introduzido como %(amount)s; taxa %(rate)s',

        # Trips
        'Trip': 'Viagem',
        'All trips': 'Todas as viagens',
        'Start/End trip': 'Iniciar/terminar viagem',
        'Start trip': 'Iniciar viagem',
        'End trip': 'Terminar viagem',
        'Trip started': 'Viagem iniciada',
        'Trip ended': 'Viagem terminada',
        'Trip in progress': 'Viagem em curso',
        'trip in progress': 'viagem em curso',
        'In progress': 'Em curso',
        'Details': 'Detalhes',
        'View trip': 'Ver viagem',
        'Dashboard': 'Painel',
        'Odometer at start': 'Quilómetros no início',
        'Odometer at end': 'Quilómetros no fim',
        'Started %(when)s at %(odo)s': 'Iniciada em %(when)s com %(odo)s',
        'started at %(odo)s %(unit)s': 'iniciada com %(odo)s %(unit)s',
        'from %(place)s': 'em %(place)s',
        'Must be at least %(value)s.': 'Tem de ser pelo menos %(value)s.',
        'Distance: %(value)s': 'Distância: %(value)s',
        '%(distance)s driven.': '%(distance)s percorridos.',
        'No connection. Try again when you have signal.': 'Sem ligação. Tenta outra vez quando tiveres rede.',
        'This vehicle already has a trip in progress. End it first.':
            'Este veículo já tem uma viagem em curso. Termina-a primeiro.',
        'Trip not found.': 'Viagem não encontrada.',
        'This trip has already ended.': 'Esta viagem já terminou.',
        'The end reading (%(end)s) is lower than the start (%(start)s).':
            'A leitura final (%(end)s) é inferior à inicial (%(start)s).',
        'Distance (odometer)': 'Distância (conta-quilómetros)',
        'Distance (GPS)': 'Distância (GPS)',
        'Fuel used': 'Combustível gasto',
        'Cost': 'Custo',
        '%(n)s points': '%(n)s pontos',
        'Worked out from the full-tank fill-ups before and after the trip and every fill-up in between.':
            'Calculado a partir dos atestos cheios antes e depois da viagem e de todos os abastecimentos pelo meio.',
        'Estimate: %(km)s %(unit)s of this trip are not yet covered by a full-tank to full-tank interval, so the vehicle average is used for them. It becomes exact after the next full tank.':
            'Estimativa: %(km)s %(unit)s desta viagem ainda não estão cobertos por um intervalo entre atestos cheios, por isso é usada a média do veículo. Fica exato depois do próximo atesto cheio.',
        'Fuel and cost need at least two full-tank fill-ups on this vehicle.':
            'O combustível e o custo precisam de pelo menos dois atestos cheios neste veículo.',
        'Route': 'Percurso',
        'Reload from Dawarich': 'Recarregar do Dawarich',
        'Connect Dawarich to see the route of your trips.':
            'Liga o Dawarich para veres o percurso das viagens.',
        'Dawarich settings': 'Definições do Dawarich',
        'Dawarich has no positions for this period. Check that the Dawarich app was tracking during the trip.':
            'O Dawarich não tem posições para este período. Confirma que a app do Dawarich estava a registar durante a viagem.',
        'This trip has no start time, so its route cannot be looked up.':
            'Esta viagem não tem hora de início, por isso não é possível obter o percurso.',
        'Could not read the route from Dawarich (%(error)s).':
            'Não foi possível ler o percurso do Dawarich (%(error)s).',
        'Times': 'Horas',
        'Used to look up the route. Correct them if the trip was started or ended late.':
            'Usadas para obter o percurso. Corrige-as se a viagem foi iniciada ou terminada mais tarde.',
        'Start': 'Início',
        'End': 'Fim',
        'Save times': 'Guardar horas',
        'Times saved.': 'Horas guardadas.',
        'Invalid date or time.': 'Data ou hora inválida.',
        'The end time is before the start time.': 'A hora de fim é anterior à de início.',
        'May reads the GPS positions recorded by Dawarich between the start and end time of each trip to draw its route.':
            'O May lê as posições GPS registadas pelo Dawarich entre a hora de início e de fim de cada viagem para desenhar o percurso.',
        'Dawarich address': 'Endereço do Dawarich',
        'As seen from the May server. On the same NAS, the internal IP and port is the most direct.':
            'Visto a partir do servidor do May. No mesmo NAS, o IP interno e a porta é o mais direto.',
        'API key': 'Chave da API',
        'Saved — leave empty to keep it': 'Guardada — deixa vazio para a manter',
        'In Dawarich: Account → API key.': 'No Dawarich: Account → API key.',
        'Save and test': 'Guardar e testar',
        'Settings saved.': 'Definições guardadas.',
        'Connected to Dawarich.': 'Ligado ao Dawarich.',
        'Could not connect to Dawarich (%(error)s).': 'Não foi possível ligar ao Dawarich (%(error)s).',
        'The Dawarich address must start with http:// or https://.':
            'O endereço do Dawarich tem de começar por http:// ou https://.',

        # Portugal: country rules and DGEG
        'Extras': 'Extras',
        'Settings': 'Definições',
        'Trips': 'Viagens',
        'Country rules': 'Regras por país',
        'Set per vehicle: Vehicles → Edit → Country of registration.':
            'Por veículo: Veículos → Editar → País de matrícula.',
        'Country of registration': 'País de matrícula',
        'Not set (no country rules)': 'Não definido (sem regras de país)',
        'With Portugal, May keeps the inspection (IPO), IUC and insurance reminders up to date for you.':
            'Com Portugal, o May mantém atualizados os lembretes da inspeção (IPO), do IUC e do seguro.',
        'Date of first registration': 'Data da primeira matrícula',
        'On the DUA (Documento Único Automóvel).': 'No DUA (Documento Único Automóvel).',
        'Category': 'Categoria',
        'Light passenger car (M1)': 'Ligeiro de passageiros (M1)',
        'Light goods vehicle (N1)': 'Ligeiro de mercadorias (N1)',
        'Insurance renewal date': 'Data de renovação do seguro',
        'Periodic inspection (IPO)': 'Inspeção periódica (IPO)',
        'Deadline %(due)s. It can be done from %(start)s (up to 3 months before).':
            'Prazo %(due)s. Pode ser feita a partir de %(start)s (até 3 meses antes).',
        'IUC (vehicle tax) %(year)s': 'IUC %(year)s',
        'IUC is due by the last day of the month of first registration.':
            'O IUC paga-se até ao último dia do mês da primeira matrícula.',
        '2027 (transition): one payment in October; above 500 € of total IUC, two payments in July and October (or all in July).':
            '2027 (transição): pagamento em outubro; acima de 500 € de IUC total, duas prestações em julho e outubro (ou tudo em julho).',
        'From 2028: by the end of April; above 100 € of total IUC also October, above 500 € also July (or all in April).':
            'A partir de 2028: até ao fim de abril; acima de 100 € de IUC total também outubro, acima de 500 € também julho (ou tudo em abril).',
        'Insurance renewal': 'Renovação do seguro',
        'Yearly renewal of the vehicle insurance.': 'Renovação anual do seguro do veículo.',
        'Tomorrow: %(title)s': 'Amanhã: %(title)s',
        'You can now do the %(title)s': 'Já podes fazer: %(title)s',
        'Fuel prices': 'Preços dos combustíveis',
        'Fuel prices (DGEG)': 'Preços dos combustíveis (DGEG)',
        'DGEG prices (mainland Portugal)': 'Preços DGEG (Portugal continental)',
        'Official posted prices from DGEG – Preços dos Combustíveis Online: fuel price map, price suggested on the quick fill-up, current price of saved stations.':
            'Preços oficiais afixados, da DGEG – Preços dos Combustíveis Online: mapa de preços, preço sugerido no abastecimento rápido e preço atual dos postos guardados.',
        'Open fuel price map': 'Abrir mapa de preços',
        'Turn on DGEG fuel prices in the extra settings first.':
            'Liga primeiro os preços DGEG nas definições extra.',
        'Fuel for DGEG prices': 'Combustível para os preços DGEG',
        'Automatic (from the fuel type)': 'Automático (pelo tipo de combustível)',
        'Source: %(source)s. Posted prices; the price at the pump may differ.':
            'Fonte: %(source)s. Preços afixados; o preço na bomba pode ser diferente.',
        'No stations with a price in this area.': 'Não há postos com preço nesta zona.',
        'Could not load prices.': 'Não foi possível carregar os preços.',
        'old price': 'preço antigo',
        'cheapest': 'mais barato',
        'DGEG price %(price)s at %(station)s (%(date)s).': 'Preço DGEG %(price)s em %(station)s (%(date)s).',

        # Dashboard
        'Vehicles shown': 'Veículos mostrados',
        'Active vehicles': 'Veículos ativos',
        'All vehicles': 'Todos os veículos',
        'Includes amounts converted from %(currencies)s to %(home)s at the ECB rate of each date.':
            'Inclui valores convertidos de %(currencies)s para %(home)s à taxa do BCE de cada data.',
        '%(n)s amount(s) could not be converted (no exchange rate) and are added unconverted.':
            '%(n)s valor(es) sem taxa de câmbio foram somados sem conversão.',
    },
}


def ft(text, _lang=None, **params):
    """Translate a fork string, then interpolate.

    The language is the request's locale, or ``_lang`` when given (for text
    written outside a request, such as reminders created by the scheduler).
    """
    if _lang:
        locale = _lang
    else:
        try:
            locale = str(get_locale() or 'en')
        except Exception:
            locale = 'en'
    lang = locale.split('_')[0].split('-')[0]
    translated = TRANSLATIONS.get(lang, {}).get(text, text)
    return translated % params if params else translated
