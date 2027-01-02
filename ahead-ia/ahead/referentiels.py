"""
Tables de référence écrites à la main : pays, villes, devises, vocabulaire des thèmes.

Aucune de ces tables n'est une liste fermée du contrat (celles-là sont dans ahead/enums.py).
Elles servent à LIRE un texte : une ville ou un pays absents d'ici ne sont pas « faux »,
ils ne sont simplement pas reconnus par les règles (le LLM ou l'humain prend le relais).
"""
import re
import unicodedata

from ahead.enums import THEMES

# ── Pays : tous les codes ISO 3166-1 alpha-2, rangés par continent AHEAD ──
_CODES = {
    "africa": "AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW KE KM LR LS LY MA "
              "MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG YT ZA ZM ZW",
    "asia": "AF AM AZ BD BN BT CC CN CX GE HK ID IN IO JP KG KH KP KR KZ LA LK MM MN MO MV MY NP PH PK "
            "SG TH TJ TL TM TW UZ VN",
    "europe": "AD AL AT AX BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT JE LI LT "
              "LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM TR UA VA",
    "middle_east": "AE BH IL IQ IR JO KW LB OM PS QA SA SY YE",
    "north_america": "AG AI AW BB BL BM BQ BS BZ CA CR CU CW DM DO GD GL GP GT HN HT JM KN KY LC MF MQ MS "
                     "MX NI PA PM PR SV SX TC TT US VC VG VI",
    "south_america": "AR BO BR CL CO EC FK GF GS GY PE PY SR UY VE",
    "oceania": "AS AU CK FJ FM GU KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS",
}
_SANS_CONTINENT = "AQ BV HM TF".split()  # Antarctique et îles inhabitées
CONTINENT_DU_PAYS = {code: cont for cont, codes in _CODES.items() for code in codes.split()}
CODES_ISO = frozenset(CONTINENT_DU_PAYS) | frozenset(_SANS_CONTINENT)

# code : (nom français, autres écritures...). Les noms ambigus en anglais (Georgia) sont exclus.
_NOMS_PAYS = {
    "FR": "France", "DE": "Allemagne|Germany|Deutschland", "GB": "Royaume-Uni|United Kingdom|U.K.|UK|England|Scotland|Angleterre",
    "US": "États-Unis|United States of America|United States|U.S.A.|USA", "CA": "Canada", "ES": "Espagne|Spain",
    "IT": "Italie|Italy", "PT": "Portugal", "NL": "Pays-Bas|Netherlands|The Netherlands", "BE": "Belgique|Belgium",
    "CH": "Suisse|Switzerland", "AT": "Autriche|Austria", "SE": "Suède|Sweden", "NO": "Norvège|Norway",
    "DK": "Danemark|Denmark", "FI": "Finlande|Finland", "IE": "Irlande|Ireland", "PL": "Pologne|Poland",
    "CZ": "Tchéquie|République tchèque|Czech Republic|Czechia", "RO": "Roumanie|Romania", "BG": "Bulgarie|Bulgaria",
    "GR": "Grèce|Greece", "HU": "Hongrie|Hungary", "HR": "Croatie|Croatia", "RS": "Serbie|Serbia",
    "SI": "Slovénie|Slovenia", "SK": "Slovaquie|Slovakia", "EE": "Estonie|Estonia", "LV": "Lettonie|Latvia",
    "LT": "Lituanie|Lithuania", "LU": "Luxembourg", "UA": "Ukraine", "TR": "Turquie|Turkey|Türkiye", "MT": "Malte|Malta",
    "CY": "Chypre|Cyprus", "IS": "Islande|Iceland", "RU": "Russie|Russia",
    "MA": "Maroc|Morocco", "TN": "Tunisie|Tunisia", "DZ": "Algérie|Algeria", "EG": "Égypte|Egypt",
    "SN": "Sénégal|Senegal", "CI": "Côte d'Ivoire|Ivory Coast", "BF": "Burkina Faso", "ML": "Mali", "BJ": "Bénin|Benin",
    "TG": "Togo", "NG": "Nigeria|Nigéria", "GH": "Ghana", "CM": "Cameroun|Cameroon", "GA": "Gabon",
    "CD": "République démocratique du Congo|Democratic Republic of the Congo", "RW": "Rwanda", "KE": "Kenya",
    "UG": "Ouganda|Uganda", "TZ": "Tanzanie|Tanzania", "ET": "Éthiopie|Ethiopia", "ZA": "Afrique du Sud|South Africa",
    "ZM": "Zambie|Zambia", "ZW": "Zimbabwe", "BW": "Botswana", "NA": "Namibie|Namibia", "MU": "Maurice|Mauritius",
    "MG": "Madagascar", "MZ": "Mozambique", "AO": "Angola",
    "AE": "Émirats arabes unis|United Arab Emirates|UAE|U.A.E.", "SA": "Arabie saoudite|Saudi Arabia", "QA": "Qatar",
    "IL": "Israël|Israel", "JO": "Jordanie|Jordan", "LB": "Liban|Lebanon", "BH": "Bahreïn|Bahrain", "KW": "Koweït|Kuwait",
    "OM": "Oman", "IN": "Inde|India", "CN": "Chine|China", "JP": "Japon|Japan", "KR": "Corée du Sud|South Korea",
    "SG": "Singapour|Singapore", "TH": "Thaïlande|Thailand", "VN": "Viêt Nam|Vietnam|Viet Nam", "ID": "Indonésie|Indonesia",
    "MY": "Malaisie|Malaysia", "PH": "Philippines", "TW": "Taïwan|Taiwan", "HK": "Hong Kong", "NP": "Népal|Nepal",
    "PK": "Pakistan", "BD": "Bangladesh", "LK": "Sri Lanka", "KZ": "Kazakhstan", "AU": "Australie|Australia",
    "NZ": "Nouvelle-Zélande|New Zealand", "BR": "Brésil|Brazil", "AR": "Argentine|Argentina", "CL": "Chili|Chile",
    "CO": "Colombie|Colombia", "PE": "Pérou|Peru", "UY": "Uruguay", "MX": "Mexique|Mexico", "CR": "Costa Rica",
}
NOM_PAYS_FR = {code: noms.split("|")[0] for code, noms in _NOMS_PAYS.items()}

# Ville (en minuscules sans accent) : (nom d'usage, pays, fuseau IANA).
_VILLES = """
Paris FR Europe/Paris|Lyon FR Europe/Paris|Marseille FR Europe/Paris|Toulouse FR Europe/Paris|Nantes FR Europe/Paris
Lille FR Europe/Paris|Bordeaux FR Europe/Paris|Rennes FR Europe/Paris|Strasbourg FR Europe/Paris|Montpellier FR Europe/Paris
Cannes FR Europe/Paris|Grenoble FR Europe/Paris|Berlin DE Europe/Berlin|Munich DE Europe/Berlin|Hamburg DE Europe/Berlin
Cologne DE Europe/Berlin|Frankfurt am Main DE Europe/Berlin|Frankfurt DE Europe/Berlin|Mainz DE Europe/Berlin
Leipzig DE Europe/Berlin|Dresden DE Europe/Berlin|Karlsruhe DE Europe/Berlin|Stuttgart DE Europe/Berlin|Hannover DE Europe/Berlin
London GB Europe/London|Londres GB Europe/London|Manchester GB Europe/London|Edinburgh GB Europe/London
Newcastle-Upon-Tyne GB Europe/London|Bristol GB Europe/London|Amsterdam NL Europe/Amsterdam|Rotterdam NL Europe/Amsterdam
Utrecht NL Europe/Amsterdam|Brussels BE Europe/Brussels|Bruxelles BE Europe/Brussels|Antwerp BE Europe/Brussels|Ghent BE Europe/Brussels
Zurich CH Europe/Zurich|Geneva CH Europe/Zurich|Genève CH Europe/Zurich|Lausanne CH Europe/Zurich|Davos CH Europe/Zurich
Vienna AT Europe/Vienna|Barcelona ES Europe/Madrid|Barcelone ES Europe/Madrid|Madrid ES Europe/Madrid|Málaga ES Europe/Madrid
Lisbon PT Europe/Lisbon|Lisbonne PT Europe/Lisbon|Porto PT Europe/Lisbon|Rome IT Europe/Rome|Milan IT Europe/Rome|Bologna IT Europe/Rome
Stockholm SE Europe/Stockholm|Gothenburg SE Europe/Stockholm|Malmö SE Europe/Stockholm|Oslo NO Europe/Oslo
Copenhagen DK Europe/Copenhagen|Copenhague DK Europe/Copenhagen|Aarhus DK Europe/Copenhagen|Helsinki FI Europe/Helsinki
Dublin IE Europe/Dublin|Warsaw PL Europe/Warsaw|Varsovie PL Europe/Warsaw|Kraków PL Europe/Warsaw|Wrocław PL Europe/Warsaw|Gdańsk PL Europe/Warsaw
Prague CZ Europe/Prague|Bucharest RO Europe/Bucharest|Sofia BG Europe/Sofia|Athens GR Europe/Athens|Budapest HU Europe/Budapest
Zagreb HR Europe/Zagreb|Belgrade RS Europe/Belgrade|Ljubljana SI Europe/Ljubljana|Bratislava SK Europe/Bratislava|Tallinn EE Europe/Tallinn
Riga LV Europe/Riga|Vilnius LT Europe/Vilnius|Luxembourg LU Europe/Luxembourg|Istanbul TR Europe/Istanbul|Kyiv UA Europe/Kyiv|Reykjavik IS Atlantic/Reykjavik
Marrakech MA Africa/Casablanca|Casablanca MA Africa/Casablanca|Rabat MA Africa/Casablanca|Tunis TN Africa/Tunis|Algiers DZ Africa/Algiers|Alger DZ Africa/Algiers
Cairo EG Africa/Cairo|Le Caire EG Africa/Cairo|Dakar SN Africa/Dakar|Abidjan CI Africa/Abidjan|Ouagadougou BF Africa/Ouagadougou
Bobo-Dioulasso BF Africa/Ouagadougou|Bamako ML Africa/Bamako|Cotonou BJ Africa/Porto-Novo|Lomé TG Africa/Lome|Lagos NG Africa/Lagos|Abuja NG Africa/Lagos
Accra GH Africa/Accra|Douala CM Africa/Douala|Yaoundé CM Africa/Douala|Libreville GA Africa/Libreville|Kinshasa CD Africa/Kinshasa
Kigali RW Africa/Kigali|Nairobi KE Africa/Nairobi|Kampala UG Africa/Kampala|Dar es Salaam TZ Africa/Dar_es_Salaam|Addis Ababa ET Africa/Addis_Ababa
Johannesburg ZA Africa/Johannesburg|Cape Town ZA Africa/Johannesburg|Le Cap ZA Africa/Johannesburg|Pretoria ZA Africa/Johannesburg|Durban ZA Africa/Johannesburg
Lusaka ZM Africa/Lusaka|Harare ZW Africa/Harare|Windhoek NA Africa/Windhoek|Port Louis MU Indian/Mauritius
Dubai AE Asia/Dubai|Dubaï AE Asia/Dubai|Abu Dhabi AE Asia/Dubai|Riyadh SA Asia/Riyadh|Riyad SA Asia/Riyadh|Doha QA Asia/Qatar|Tel Aviv IL Asia/Jerusalem
Bangalore IN Asia/Kolkata|Bengaluru IN Asia/Kolkata|Mumbai IN Asia/Kolkata|New Delhi IN Asia/Kolkata|Delhi IN Asia/Kolkata|Chennai IN Asia/Kolkata|Hyderabad IN Asia/Kolkata|Pune IN Asia/Kolkata
Kathmandu NP Asia/Kathmandu|Tokyo JP Asia/Tokyo|Osaka JP Asia/Tokyo|Kyoto JP Asia/Tokyo|Seoul KR Asia/Seoul|Séoul KR Asia/Seoul|Beijing CN Asia/Shanghai|Pékin CN Asia/Shanghai|Shanghai CN Asia/Shanghai|Shenzhen CN Asia/Shanghai
Hong Kong HK Asia/Hong_Kong|Singapore SG Asia/Singapore|Singapour SG Asia/Singapore|Bangkok TH Asia/Bangkok|Hanoi VN Asia/Ho_Chi_Minh|Ho Chi Minh City VN Asia/Ho_Chi_Minh
Jakarta ID Asia/Jakarta|Kuala Lumpur MY Asia/Kuala_Lumpur|Manila PH Asia/Manila|Taipei TW Asia/Taipei|Sydney AU Australia/Sydney|Melbourne AU Australia/Melbourne|Brisbane AU Australia/Brisbane|Auckland NZ Pacific/Auckland|Wellington NZ Pacific/Auckland
San Francisco US America/Los_Angeles|Los Angeles US America/Los_Angeles|San Diego US America/Los_Angeles|San Jose US America/Los_Angeles|Pasadena US America/Los_Angeles|Seattle US America/Los_Angeles|Las Vegas US America/Los_Angeles
New York US America/New_York|New York City US America/New_York|Boston US America/New_York|Atlanta US America/New_York|Miami US America/New_York|Orlando US America/New_York|Philadelphia US America/New_York|Chicago US America/Chicago|Austin US America/Chicago|Dallas US America/Chicago|Denver US America/Denver|Salt Lake City US America/Denver
Toronto CA America/Toronto|Montreal CA America/Toronto|Montréal CA America/Toronto|Ottawa CA America/Toronto|Vancouver CA America/Vancouver|Mexico City MX America/Mexico_City
São Paulo BR America/Sao_Paulo|Rio de Janeiro BR America/Sao_Paulo|Florianópolis BR America/Sao_Paulo|Buenos Aires AR America/Argentina/Buenos_Aires|Bogotá CO America/Bogota|Medellín CO America/Bogota|Santiago CL America/Santiago|Lima PE America/Lima
"""

# Devises ISO 4217 en circulation.
DEVISES = frozenset(
    "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD CAD "
    "CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ "
    "GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR "
    "LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN "
    "PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB "
    "TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW".split())

# Vocabulaire des thèmes (français + anglais). \b = mot entier : « AI » n'est pas dans « Paris ».
VOCABULAIRE_THEMES = {
    "ai_ml": r"A\.?I\.?|ML|IA|LLMs?|MLOps|GenAI|GENAIX|artificial intelligence|machine learning|deep learning|agentic|"
             r"generative ai|intelligence artificielle|apprentissage automatique|neural networks?|computer vision|"
             r"nlp|AiX|(?-i:[A-Z][a-z]+AI)",
    "data": r"data(?!\s+cent(?:er|re))|big data|analytics|données|data ?science|databases?|bases? de données|PyData|SciPy|SQL|PostgreSQL|dbt",
    "cloud_infra": r"cloud|kubernetes|kubecon|k8s|devops\w*|SRE|serverless|platform engineering|infrastructure|"
                   r"data cent(?:er|re)s?|AWS|Azure|observability|containers?",
    "cybersecurity": r"cyber\w*|security|sécurité informatique|infosec|\w*seccon|\w*sec con|BSides|hackers?|"
                     r"pentest\w*|OWASP|ransomware|FutureSec|Unhacked",
    "semiconductors": r"semiconductors?|semi-?conducteurs?|chips?|FPGA|embedded|puces? électroniques?",
    "telecom": r"telecoms?|télécoms?|5G|6G|network engineering|réseaux télécoms?|broadband|satcom",
    "robotics": r"robot(?:ics?|ique|s)?|autonomous systems|drones?|ROSCon",
    "quantum": r"quantum|quantique",
    "industry_40": r"industr(?:y|ie) 4\.0|IoT|internet of things|internet des objets|smart (?:factory|manufacturing)|"
                   r"usine du futur|digital twins?",
    "edtech": r"ed-?tech|e-?learning|éducation numérique|learning technolog(?:y|ies)|technology,? education",
    "space": r"space ?tech|spatial(?:e|es)?|aerospace|satellite (?:communications?|imagery|industry)|newspace",
    "energy_climate": r"climate ?tech|clean ?tech|green ?tech|energy|énergie|climat|sustainab\w+|décarbonation",
    "health_biotech": r"health ?tech|e-?health|healthcare|santé numérique|e-?santé|bio-?tech\w*|medtech",
    "fintech_blockchain": r"fin-?tech|blockchain|crypto(?:currency|currencies)?|web3|bitcoin|ethereum|defi|payments?|paiements?",
    "mobility": r"mobility|mobilité|autonomous vehicles?|véhicules? autonomes?|electric vehicles?|automotive",
    "defense_geopolitics": r"defen[cs]e tech|défense|geopoliti\w+|géopoliti\w+|military|security conference",
    "digital_policy": r"digital policy|régulation|regulation|AI Act|GDPR|RGPD|gouvernance (?:de l'internet|numérique)|"
                      r"internet governance|privacy",
    "venture_capital": r"venture capital|capital-risque|investisseurs?|investors?|VCs?|private equity",
    "startups": r"start-?ups?|founders?|entrepreneur\w*|scale-?ups?",
    "agritech": r"agri-?tech|agtech|agriculture|smart farming|agricole",
    "dev_software": r"développement logiciel|développeurs?|developer?s?|software engineering|génie logiciel|"
                    r"javascript|typescript|node\.?js|jsconf|react|angular|vue\.?js|frontend|front[- ]end|"
                    r"backend|back[- ]end|full[- ]stack|java(?!script)|python|pycon|rust|golang|c\+\+|c#|\.net|"
                    r"php|ruby|kotlin|swift|scala|programming|programmation|clean code|architecture logicielle|"
                    r"ux|ui/?ux|devoxx|dev(?:con|days?|fest|camp)|open[- ]?source",
}
MOTIFS_THEMES = {t: re.compile(rf"(?<!\w)(?:{m})(?!\w)", re.I) for t, m in VOCABULAIRE_THEMES.items()}
assert set(MOTIFS_THEMES) == set(THEMES), "le vocabulaire doit couvrir exactement la liste fermée"

# Une phrase par thème : sert de point de comparaison à la similarité sémantique.
DESCRIPTION_THEMES = {
    "ai_ml": "intelligence artificielle, machine learning, modèles de langage, agents IA",
    "data": "données, big data, analytique, science des données, bases de données",
    "cloud_infra": "cloud, DevOps, Kubernetes, infrastructures et centres de données",
    "cybersecurity": "cybersécurité, sécurité informatique, hackers, protection des systèmes",
    "semiconductors": "semi-conducteurs, puces électroniques, matériel, systèmes embarqués",
    "telecom": "télécommunications, réseaux, 5G, opérateurs",
    "robotics": "robotique, robots, automatisation, drones",
    "quantum": "informatique quantique, technologies quantiques",
    "industry_40": "industrie 4.0, internet des objets, usine connectée",
    "edtech": "éducation numérique, technologies pour apprendre",
    "space": "spatial, satellites, aérospatial",
    "energy_climate": "énergie, climat, technologies vertes, développement durable",
    "health_biotech": "santé numérique, biotechnologies, technologies médicales",
    "fintech_blockchain": "fintech, blockchain, cryptomonnaies, paiements",
    "mobility": "mobilité, véhicules autonomes, automobile, transport",
    "defense_geopolitics": "défense, géopolitique, technologies militaires",
    "digital_policy": "régulation du numérique, gouvernance, vie privée, politiques publiques",
    "venture_capital": "investissement, capital-risque, investisseurs, levées de fonds",
    "startups": "startups, entrepreneuriat, fondateurs, innovation",
    "agritech": "agriculture numérique, agritech",
    "dev_software": "développement logiciel, langages de programmation, frontend, backend, architecture logicielle, développeurs",
}


def sans_accents(texte: str) -> str:
    decompose = unicodedata.normalize("NFKD", texte.replace("ł", "l").replace("Ł", "L"))
    return "".join(c for c in decompose if not unicodedata.combining(c))


VILLES = {}
for _entree in _VILLES.replace("\n", "|").split("|"):
    if _entree.strip():
        _nom, _pays, _fuseau = _entree.strip().rsplit(" ", 2)
        VILLES[sans_accents(_nom).lower()] = (_nom, _pays, _fuseau)

PAYS_PAR_NOM = {sans_accents(n).lower(): code for code, noms in _NOMS_PAYS.items() for n in noms.split("|")}


def _motif(noms) -> re.Pattern:
    # Les noms les plus longs d'abord : « New York City » avant « New York ».
    tries = sorted(noms, key=len, reverse=True)
    return re.compile(r"(?<!\w)(" + "|".join(re.escape(n) for n in tries) + r")(?!\w)")


_MOTIF_VILLES, _MOTIF_PAYS = _motif(VILLES), _motif(PAYS_PAR_NOM)


def _chercher(motif, texte):
    """Renvoie [(clé, extrait exact du texte, position)]. NFC d'abord : une lettre = un caractère."""
    texte = unicodedata.normalize("NFC", texte)
    plat = "".join(sans_accents(c)[:1] or " " for c in texte).lower()
    return [(m.group(1), texte[m.start():m.end()], m.start()) for m in motif.finditer(plat)]


def villes_dans(texte: str) -> list[tuple[str, str, int]]:
    # Une ville s'écrit avec une majuscule : évite « nice », « lima bean »...
    # « Jakarta EE » est un logiciel, pas une ville.
    return [x for x in _chercher(_MOTIF_VILLES, texte) if x[1][:1].isupper() and texte[x[2] + len(x[1]):][:3] != " EE"]


def pays_dans(texte: str) -> list[tuple[str, str, int]]:
    return [x for x in _chercher(_MOTIF_PAYS, texte) if x[1][:1].isupper()]


def code_pays(nom_ou_code: str | None) -> str | None:
    """« France », « FR », « U.S.A. » -> code ISO, ou None si inconnu."""
    if not nom_ou_code:
        return None
    brut = nom_ou_code.strip()
    if brut.upper() in CODES_ISO and len(brut) == 2:
        return brut.upper()
    return PAYS_PAR_NOM.get(sans_accents(brut).lower())


# Écritures d'une même ville selon la langue.
_ALIAS_VILLES = [{"londres", "london"}, {"bruxelles", "brussels", "brussel"}, {"geneve", "geneva"}, {"barcelone", "barcelona"},
                 {"lisbonne", "lisbon", "lisboa"}, {"copenhague", "copenhagen"}, {"varsovie", "warsaw", "warszawa"}, {"pekin", "beijing"},
                 {"le caire", "cairo"}, {"le cap", "cape town"}, {"alger", "algiers"}, {"bangalore", "bengaluru"},
                 {"singapour", "singapore"}, {"riyad", "riyadh"}, {"new york", "new york city"}, {"delhi", "new delhi"},
                 {"cologne", "koln"}, {"munich", "munchen"}, {"prague", "praha"}, {"vienna", "vienne", "wien"}, {"milan", "milano"},
                 {"rome", "roma"}, {"nuremberg", "nurnberg"}, {"seville", "sevilla"}, {"frankfurt", "frankfurt am main", "francfort"},
                 {"athens", "athenes"}, {"edinburgh", "edimbourg"}]


def ville_simple(nom: str) -> str:
    """« San Diego, CA » -> « san diego » ; « Newcastle-Upon-Tyne » -> « newcastle upon tyne » ; « Praha 5 » -> « praha »."""
    plat = sans_accents(nom).lower().split(",")[0]
    return " ".join(re.sub(r"[-\d]", " ", plat).split())


def ecritures_ville(nom: str) -> set[str]:
    cle = ville_simple(nom)
    return next((g for g in _ALIAS_VILLES if cle in g), {cle})


def meme_nom_de_ville(a: str, b: str) -> bool:
    return bool(ecritures_ville(a) & ecritures_ville(b))
