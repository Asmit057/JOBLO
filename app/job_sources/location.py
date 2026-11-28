"""Market filter: does a job's location fit the user's markets (e.g. ["IN", "REMOTE"])?"""

import re

INDIA_PLACES = (
    "india", "bengaluru", "bangalore", "mumbai", "navi mumbai", "pune", "hyderabad", "chennai", "delhi", "new delhi",
    "gurgaon", "gurugram", "noida", "ncr", "kolkata", "ahmedabad", "kochi", "cochin", "jaipur", "chandigarh",
    "indore", "coimbatore", "thiruvananthapuram", "trivandrum", "mysore", "mysuru", "nagpur", "lucknow",
    "bhubaneswar", "vadodara", "surat", "visakhapatnam", "mangalore", "goa", "karnataka", "maharashtra",
    "telangana", "tamil nadu", "kerala", "haryana", "uttar pradesh", "gujarat", "west bengal",
)
COUNTRY_TERMS: dict[str, tuple[str, ...]] = {
    "IN": INDIA_PLACES,
    "US": ("united states", "usa", "u.s.", "us", "us only", "new york", "san francisco", "seattle", "austin",
           "boston", "chicago", "los angeles", "california", "texas"),
    "GB": ("united kingdom", "uk", "london", "england", "manchester", "edinburgh"),
    "CA": ("canada", "toronto", "vancouver", "montreal"),
    "DE": ("germany", "berlin", "munich", "hamburg"),
    "SG": ("singapore",),
    "AE": ("united arab emirates", "uae", "dubai", "abu dhabi"),
    "AU": ("australia", "sydney", "melbourne"),
    "NL": ("netherlands", "amsterdam"),
    "IE": ("ireland", "dublin"),
    "FR": ("france", "paris"),
    "ES": ("spain", "madrid", "barcelona"), "PT": ("portugal", "lisbon", "lisboa", "porto"),
    "IT": ("italy", "milan", "rome"), "PL": ("poland", "warsaw", "krakow"), "RO": ("romania", "bucharest"),
    "SE": ("sweden", "stockholm"), "NO": ("norway", "oslo"), "DK": ("denmark", "copenhagen"),
    "FI": ("finland", "helsinki"), "CH": ("switzerland", "zurich", "geneva"), "AT": ("austria", "vienna"),
    "BE": ("belgium", "brussels"), "CZ": ("czech", "czechia", "prague"), "HU": ("hungary", "budapest"),
    "GR": ("greece", "athens"), "UA": ("ukraine", "kyiv"), "TR": ("turkey", "istanbul"),
    "IL": ("israel", "tel aviv"), "BR": ("brazil", "sao paulo"), "MX": ("mexico", "mexico city"),
    "AR": ("argentina", "buenos aires"), "CO": ("colombia", "bogota"), "CL": ("chile", "santiago"),
    "PE": ("peru", "lima"), "CR": ("costa rica",), "JP": ("japan", "tokyo"), "CN": ("china", "shanghai", "beijing"),
    "KR": ("korea", "seoul"), "HK": ("hong kong",), "TW": ("taiwan", "taipei"), "VN": ("vietnam", "ho chi minh"),
    "PH": ("philippines", "manila"), "ID": ("indonesia", "jakarta"), "MY": ("malaysia", "kuala lumpur"),
    "TH": ("thailand", "bangkok"), "NZ": ("new zealand", "auckland"),
    "ZA": ("south africa", "cape town", "johannesburg"), "NG": ("nigeria", "lagos"), "KE": ("kenya", "nairobi"),
    "EG": ("egypt", "cairo"), "SA": ("saudi arabia", "riyadh"), "QA": ("qatar", "doha"),
    "PK": ("pakistan", "karachi", "lahore"), "BD": ("bangladesh", "dhaka"), "LK": ("sri lanka", "colombo"),
    "LU": ("luxembourg",), "EE": ("estonia", "tallinn"), "LV": ("latvia", "riga"), "LT": ("lithuania", "vilnius"),
    "SK": ("slovakia", "bratislava"), "SI": ("slovenia", "ljubljana"), "HR": ("croatia", "zagreb"),
    "RS": ("serbia", "belgrade"), "BG": ("bulgaria", "sofia"), "CY": ("cyprus",), "MT": ("malta",),
    "IS": ("iceland",), "MA": ("morocco",), "TN": ("tunisia",), "GH": ("ghana", "accra"), "UY": ("uruguay",),
    "EC": ("ecuador",), "VE": ("venezuela",), "GT": ("guatemala",), "PA": ("panama",), "PR": ("puerto rico",),
    "KZ": ("kazakhstan",), "AM": ("armenia", "yerevan"), "GE": ("georgia", "tbilisi"), "NP": ("nepal", "kathmandu"),
    "UZ": ("uzbekistan",), "BY": ("belarus",), "MD": ("moldova",), "AL": ("albania",), "BA": ("bosnia",),
}
# Remote roles open to anyone (or to Asia/India time zones).
GLOBAL_REMOTE = ("worldwide", "anywhere", "global", "apac", "asia", "ist", "any location", "all locations",
                 "work from anywhere")
# Region restrictions on remote roles, and the countries each region covers.
_EUROPE = {"GB", "DE", "FR", "NL", "IE", "ES", "PT", "IT", "PL", "RO", "SE", "NO", "DK", "FI", "CH", "AT", "BE",
           "CZ", "HU", "GR", "UA"}
REGION_COUNTRIES: dict[str, set[str]] = {
    "emea": _EUROPE | {"AE", "SA", "QA", "IL", "TR", "EG", "ZA", "NG", "KE"},
    "europe": _EUROPE, "european": _EUROPE, "eu": _EUROPE - {"GB", "CH", "NO", "UA"},
    "cet": _EUROPE - {"GB", "IE", "PT"},
    "uk timezone": {"GB"}, "gmt": {"GB", "IE", "PT"},
    "amer": {"US", "CA", "MX", "BR", "AR", "CO", "CL", "PE", "CR"},
    "north america": {"US", "CA"}, "americas": {"US", "CA", "MX", "BR", "AR", "CO", "CL", "PE", "CR"},
    "latam": {"MX", "BR", "AR", "CO", "CL", "PE", "CR"}, "south america": {"BR", "AR", "CO", "CL", "PE"},
    "us timezone": {"US"}, "us time": {"US"}, "est": {"US", "CA"}, "pst": {"US", "CA"},
    "africa": {"ZA", "NG", "KE", "EG"}, "middle east": {"AE", "SA", "QA", "IL", "TR", "EG"},
}


def _has(text: str, terms: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(t)}(?![a-z])", text) for t in terms)


def _countries_in(text: str) -> set[str]:
    return {code for code, terms in COUNTRY_TERMS.items() if _has(text, terms)}


def _regions_in(text: str) -> set[str]:
    return {region for region in REGION_COUNTRIES if _has(text, (region,))}


def location_matches(location: str | None, is_remote: bool, markets: list[str],
                     remote_countries: list[str] | tuple[str, ...] = ()) -> bool:
    """Keep a job if it is
    - on-site/hybrid in one of the user's `markets` countries (e.g. IN), or
    - remote and open worldwide / to Asia (needs "REMOTE" in markets), or
    - remote but restricted to a country or region the user accepts in `remote_countries` (e.g. US, GB, DE, FR).
    """
    markets_set = {m.upper() for m in markets}
    remote_ok = {c.upper() for c in remote_countries}
    text = f" {(location or '').lower()} "
    countries = _countries_in(text)

    if countries & markets_set:  # on-site / hybrid in one of the user's countries
        return True

    if is_remote or "remote" in text:
        if countries & remote_ok:  # e.g. "Remote - US", "Remote (Germany)"
            return True
        regions = _regions_in(text)
        if any(REGION_COUNTRIES[r] & remote_ok for r in regions):  # e.g. "Remote - EMEA" when DE/FR accepted
            return True
        if "REMOTE" not in markets_set:
            return False
        if _has(text, GLOBAL_REMOTE):
            return True
        if countries or regions:  # restricted to somewhere the user doesn't accept
            return False
        return True  # remote with no stated restriction

    # Unknown location: keep only if the user accepts anywhere-remote and nothing says otherwise.
    return not location and "REMOTE" in markets_set and is_remote
