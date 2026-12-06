"""Name cleanup and the place-type / country lookup tables.

Ported from the web app's parseLocation.ts / geocode.ts where the logic is
still relevant for a vision model (CJK spacing, Bloom's Traditional Chinese
kanji, the glued "距離：7,889,280mKvaløya" distance line, fi/fj variants).
"""

from __future__ import annotations

import re
import unicodedata

from unidecode import unidecode

CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_CJK_CLASS = r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]"
_CJK_SPACE_RE = re.compile(rf"({_CJK_CLASS})[ \t\u3000]+(?={_CJK_CLASS})")

# Bloom's Traditional Chinese UI writes place names with these forms; OSM in
# Japan uses the shinjitai on the right (東廣島市 → 東広島市).
_TRAD_TO_JA = str.maketrans(
    {
        "廣": "広",
        "條": "条",
        "縣": "県",
        "國": "国",
        "濱": "浜",
        "澤": "沢",
        "圓": "円",
        "臺": "台",
        "鹽": "塩",
        "邊": "辺",
        "應": "応",
        "會": "会",
        "發": "発",
        "對": "対",
        "關": "関",
        "鐵": "鉄",
        "驛": "駅",
        "龍": "竜",
        "藝": "芸",
        "淺": "浅",
    }
)

_DISTANCE_PREFIX_RE = re.compile(
    r"^\s*(?:距離|距离|Distance)?\s*[:：]?\s*\d[\d\s,，.]*\s*(?:km|m)\s*",
    re.IGNORECASE,
)


def has_cjk(s: str) -> bool:
    return bool(CJK_RE.search(s))


def tidy(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "")
    for _ in range(8):
        nxt = _CJK_SPACE_RE.sub(r"\1", s)
        if nxt == s:
            break
        s = nxt
    s = s.replace("｜", " ").replace("|", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s.strip(" .。,，;；:：-")


def norm_key(s: str) -> str:
    """ASCII, lowercase, punctuation-free key used for comparisons."""
    t = unidecode(tidy(s)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def clean_hint(s: str) -> str:
    """Drop the distance prefix from a caption line and fold Bloom's kanji."""
    t = tidy(s)
    if not t:
        return ""
    stripped = _DISTANCE_PREFIX_RE.sub("", t)
    if stripped != t and stripped:
        t = stripped
    elif re.match(r"^(?:距離|距离|Distance)\b", t, re.IGNORECASE):
        return ""
    if has_cjk(t):
        t = t.translate(_TRAD_TO_JA)
        t = re.sub(r"([市区町村郡])(?=\S)", r"\1 ", t)
    return re.sub(r"\s+", " ", t).strip()


def clean_name(s: str) -> str:
    t = tidy(s)
    if has_cjk(t):
        t = t.translate(_TRAD_TO_JA)
    return t


# Bloom's Traditional Chinese UI writes some foreign towns as transliterations.
CJK_EXONYMS: dict[str, str] = {
    "科祖霍夫": "Kożuchów",
}


def _levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def exonym_hints(hint: str) -> list[str]:
    """Local spellings for transliterated towns in a hint, allowing one OCR slip."""
    out: list[str] = []
    for token in re.findall(r"[\u3400-\u9fff]{3,}", hint):
        for cjk, latin in CJK_EXONYMS.items():
            if (token == cjk or _levenshtein(token, cjk) <= 1) and latin not in out:
                out.append(latin)
    return out


# Katakana endings that OSM usually writes in kanji (ニシハマ → ニシ浜).
_KANA_SUFFIX_KANJI = sorted(
    [
        ("ハマ", "浜"), ("バマ", "浜"), ("シマ", "島"), ("ジマ", "島"), ("ヤマ", "山"),
        ("カワ", "川"), ("ガワ", "川"), ("サキ", "崎"), ("ザキ", "崎"), ("ミサキ", "岬"),
        ("ハシ", "橋"), ("バシ", "橋"), ("タキ", "滝"), ("ダキ", "滝"), ("イケ", "池"),
        ("ミナト", "港"), ("ダケ", "岳"), ("タケ", "岳"), ("ムラ", "村"), ("マチ", "町"),
        ("テラ", "寺"), ("デラ", "寺"), ("ジンジャ", "神社"), ("ジョウ", "城"),
        ("コウエン", "公園"), ("エキ", "駅"),
    ],
    key=lambda p: -len(p[0]),
)  # fmt: skip


def kana_kanji_variants(name: str) -> list[str]:
    t = tidy(name)
    if not re.fullmatch(r"[\u30a0-\u30ff]+", t):
        return []
    for kana, kanji in _KANA_SUFFIX_KANJI:
        if t.endswith(kana) and len(t) > len(kana):
            return [t[: -len(kana)] + kanji]
    return []


def fi_fj_variants(name: str) -> list[str]:
    """Nordic "fj" is easy to misread as "fi" (Kaldfjord ↔ Kaldfiord)."""
    out: list[str] = []
    if re.search(r"fi", name, re.IGNORECASE) and re.search(r"[A-Za-z]", name):
        out.append(re.sub(r"fi", "fj", name))
    return [v for v in out if v != name]


# --- place types -----------------------------------------------------------

# type -> language -> words (first word is the one used in queries).
TYPE_WORDS: dict[str, dict[str, list[str]]] = {
    "church": {
        "en": ["church", "chapel", "cathedral"],
        "no": ["kirke", "kirka", "kapell"],
        "sv": ["kyrka", "kapell"],
        "da": ["kirke"],
        "de": ["Kirche", "Kapelle", "Dom"],
        "fr": ["église", "chapelle", "cathédrale"],
        "ja": ["教会", "聖堂"],
        "zh": ["教堂", "教會", "教会"],
        "fi": ["kirkko"],
        "is": ["kirkja"],
        "nl": ["kerk"],
        "pl": ["kościół"],
        "cs": ["kostel"],
        "es": ["iglesia"],
        "it": ["chiesa"],
        "pt": ["igreja"],
    },
    "park": {
        "en": ["park", "garden"],
        "no": ["park"],
        "sv": ["park"],
        "da": ["park"],
        "de": ["Park", "Garten"],
        "fr": ["parc", "jardin"],
        "ja": ["公園", "庭園"],
        "zh": ["公園", "公园"],
        "fi": ["puisto"],
        "nl": ["park"],
        "pl": ["park"],
        "cs": ["park"],
        "es": ["parque"],
        "it": ["parco"],
        "pt": ["parque"],
    },
    "station": {
        "en": ["station"],
        "no": ["stasjon"],
        "sv": ["station"],
        "da": ["station"],
        "de": ["Bahnhof"],
        "fr": ["gare"],
        "ja": ["駅"],
        "zh": ["車站", "车站", "站"],
        "fi": ["asema"],
        "nl": ["station"],
        "pl": ["stacja"],
        "cs": ["nádraží"],
        "es": ["estación"],
        "it": ["stazione"],
        "pt": ["estação"],
    },
    "bridge": {
        "en": ["bridge"],
        "no": ["bru", "bro"],
        "sv": ["bro"],
        "da": ["bro"],
        "de": ["Brücke"],
        "fr": ["pont"],
        "ja": ["橋"],
        "zh": ["橋", "桥"],
        "fi": ["silta"],
        "nl": ["brug"],
        "pl": ["most"],
        "cs": ["most"],
        "es": ["puente"],
        "it": ["ponte"],
        "pt": ["ponte"],
    },
    "lake": {
        "en": ["lake"],
        "no": ["vatnet", "vatn", "vann"],
        "sv": ["sjön", "sjö"],
        "da": ["sø"],
        "de": ["See"],
        "fr": ["lac"],
        "ja": ["湖", "池"],
        "zh": ["湖"],
        "fi": ["järvi"],
        "nl": ["meer"],
        "pl": ["jezioro"],
        "cs": ["jezero"],
        "es": ["lago"],
        "it": ["lago"],
        "pt": ["lago"],
    },
    "castle": {
        "en": ["castle", "palace"],
        "no": ["slott", "festning"],
        "sv": ["slott"],
        "da": ["slot"],
        "de": ["Schloss", "Burg"],
        "fr": ["château"],
        "ja": ["城"],
        "zh": ["城堡", "城"],
        "fi": ["linna"],
        "nl": ["kasteel"],
        "pl": ["zamek"],
        "cs": ["hrad", "zámek"],
        "es": ["castillo"],
        "it": ["castello"],
        "pt": ["castelo"],
    },
    "shrine": {
        "en": ["shrine"],
        "no": ["helligdom"],
        "sv": ["helgedom"],
        "da": ["helligdom"],
        "de": ["Schrein"],
        "fr": ["sanctuaire"],
        "ja": ["神社", "神宮", "大社"],
        "zh": ["神社"],
    },
    "temple": {
        "en": ["temple"],
        "no": ["tempel"],
        "sv": ["tempel"],
        "da": ["tempel"],
        "de": ["Tempel"],
        "fr": ["temple"],
        "ja": ["寺"],
        "zh": ["寺", "廟", "庙"],
        "nl": ["tempel"],
        "es": ["templo"],
        "it": ["tempio"],
        "pt": ["templo"],
    },
    "museum": {
        "en": ["museum"],
        "no": ["museum"],
        "sv": ["museum"],
        "da": ["museum"],
        "de": ["Museum"],
        "fr": ["musée"],
        "ja": ["博物館", "美術館", "資料館"],
        "zh": ["博物館", "博物馆", "美術館"],
        "fi": ["museo"],
        "nl": ["museum"],
        "pl": ["muzeum"],
        "cs": ["muzeum"],
        "es": ["museo"],
        "it": ["museo"],
        "pt": ["museu"],
    },
}

# Languages that put the type word first ("église Saint-Pierre").
PREFIX_LANGS = {"fr", "es", "it", "pt", "pl", "cs"}
CJK_LANGS = {"ja", "zh"}

# Synonyms the model might use for place_type.
_PLACE_TYPE_ALIASES = {
    "place_of_worship": "church",
    "chapel": "church",
    "cathedral": "church",
    "kirke": "church",
    "railway_station": "station",
    "train_station": "station",
    "garden": "park",
    "palace": "castle",
    "fort": "castle",
    "pond": "lake",
    "reservoir": "lake",
}

# OSM key/value pairs that count as each type.
TYPE_OSM: dict[str, list[tuple[str, str | None]]] = {
    "church": [
        ("amenity", "place_of_worship"),
        ("building", "church"),
        ("building", "chapel"),
        ("building", "cathedral"),
        ("historic", "church"),
        ("historic", "chapel"),
    ],
    "park": [("leisure", "park"), ("leisure", "garden"), ("boundary", "national_park")],
    "station": [
        ("railway", "station"),
        ("railway", "halt"),
        ("public_transport", "station"),
        ("building", "train_station"),
    ],
    "bridge": [("man_made", "bridge"), ("bridge", None)],
    "lake": [("natural", "water"), ("water", "lake"), ("water", None)],
    "castle": [("historic", "castle"), ("historic", "fort"), ("castle", None)],
    "shrine": [("amenity", "place_of_worship"), ("historic", "wayside_shrine")],
    "temple": [("amenity", "place_of_worship"), ("building", "temple")],
    "museum": [("tourism", "museum"), ("tourism", "gallery")],
}


def _word_pattern(word: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![^\W\d_]){re.escape(word)}(?![^\W\d_])", re.IGNORECASE)


def normalize_place_type(place_type: str | None) -> str | None:
    if not place_type:
        return None
    key = norm_key(place_type).replace(" ", "_")
    if key in TYPE_WORDS:
        return key
    return _PLACE_TYPE_ALIASES.get(key)


def detect_type(name: str, place_type: str | None = None) -> tuple[str | None, str | None]:
    """Return (type_key, matched word in the name)."""
    name = clean_name(name)
    hinted = normalize_place_type(place_type)
    found: tuple[str | None, str | None] = (None, None)
    for type_key, langs in TYPE_WORDS.items():
        for lang, words in langs.items():
            for word in sorted(words, key=len, reverse=True):
                if lang in CJK_LANGS:
                    if has_cjk(name) and name.endswith(word) and len(name) > len(word):
                        if hinted in (None, type_key):
                            return type_key, word
                        found = found if found[0] else (type_key, word)
                elif _word_pattern(word).search(name):
                    if hinted in (None, type_key):
                        return type_key, word
                    found = found if found[0] else (type_key, word)
    if hinted:
        return hinted, None
    return found


def strip_type(name: str, word: str | None) -> str:
    name = clean_name(name)
    if not word:
        return name
    if has_cjk(name) and name.endswith(word):
        return name[: -len(word)].strip()
    stem = _word_pattern(word).sub(" ", name)
    return tidy(stem)


def localized_names(stem: str, type_key: str | None, lang: str | None) -> list[str]:
    if not stem or not type_key or not lang:
        return []
    words = TYPE_WORDS.get(type_key, {}).get(lang)
    if not words:
        return []
    word = words[0]
    if lang in CJK_LANGS:
        return [f"{stem}{word}"] if has_cjk(stem) else [f"{stem} {word}"]
    if lang in PREFIX_LANGS:
        return [f"{word} {stem}"]
    return [f"{stem} {word}"]


# --- countries -------------------------------------------------------------

# iso2 -> (main language, aliases)
COUNTRIES: dict[str, tuple[str, list[str]]] = {
    "no": ("no", ["norway", "norge", "noreg", "挪威", "ノルウェー"]),
    "se": ("sv", ["sweden", "sverige", "瑞典", "スウェーデン"]),
    "dk": ("da", ["denmark", "danmark", "丹麥", "丹麦", "デンマーク"]),
    "fi": ("fi", ["finland", "suomi", "芬蘭", "芬兰", "フィンランド"]),
    "is": ("is", ["iceland", "island", "ísland", "冰島", "冰岛", "アイスランド"]),
    "de": ("de", ["germany", "deutschland", "德國", "德国", "ドイツ"]),
    "at": ("de", ["austria", "österreich", "奧地利", "奥地利", "オーストリア"]),
    "ch": ("de", ["switzerland", "schweiz", "suisse", "瑞士", "スイス"]),
    "fr": ("fr", ["france", "法國", "法国", "フランス"]),
    "be": ("nl", ["belgium", "belgië", "belgique", "比利時", "比利时", "ベルギー"]),
    "nl": ("nl", ["netherlands", "nederland", "holland", "荷蘭", "荷兰", "オランダ"]),
    "es": ("es", ["spain", "españa", "西班牙", "スペイン"]),
    "it": ("it", ["italy", "italia", "義大利", "意大利", "イタリア"]),
    "pt": ("pt", ["portugal", "葡萄牙", "ポルトガル"]),
    "pl": ("pl", ["poland", "polska", "波蘭", "波兰", "ポーランド"]),
    "cz": ("cs", ["czechia", "czech republic", "česko", "捷克", "チェコ"]),
    "gb": (
        "en",
        [
            "united kingdom",
            "uk",
            "great britain",
            "england",
            "scotland",
            "wales",
            "英國",
            "英国",
            "イギリス",
        ],
    ),
    "ie": ("en", ["ireland", "愛爾蘭", "爱尔兰", "アイルランド"]),
    "us": ("en", ["united states", "usa", "america", "美國", "美国", "アメリカ"]),
    "ca": ("en", ["canada", "加拿大", "カナダ"]),
    "au": ("en", ["australia", "澳洲", "澳大利亚", "オーストラリア"]),
    "nz": ("en", ["new zealand", "紐西蘭", "新西兰", "ニュージーランド"]),
    "za": ("en", ["south africa", "南非", "南アフリカ"]),
    "jp": ("ja", ["japan", "nippon", "日本"]),
    "tw": ("zh", ["taiwan", "台灣", "臺灣", "台湾"]),
    "cn": ("zh", ["china", "中國", "中国"]),
    "hk": ("zh", ["hong kong", "香港"]),
    "kr": ("ko", ["south korea", "korea", "韓國", "韩国", "韓国", "대한민국"]),
}

_LANG_ALIASES = {
    "norwegian": "no",
    "nb": "no",
    "nn": "no",
    "bokmål": "no",
    "swedish": "sv",
    "danish": "da",
    "finnish": "fi",
    "icelandic": "is",
    "german": "de",
    "french": "fr",
    "dutch": "nl",
    "spanish": "es",
    "italian": "it",
    "portuguese": "pt",
    "polish": "pl",
    "czech": "cs",
    "english": "en",
    "japanese": "ja",
    "chinese": "zh",
    "korean": "ko",
    "日文": "ja",
    "日語": "ja",
    "日本語": "ja",
    "中文": "zh",
    "英文": "en",
}


def country_code(guess: str | None) -> str | None:
    if not guess:
        return None
    t = tidy(guess).lower()
    if len(t) == 2 and t.isalpha() and t in COUNTRIES:
        return t
    for code, (_, aliases) in COUNTRIES.items():
        if t in aliases or t == code:
            return code
    for code, (_, aliases) in COUNTRIES.items():
        if any(a in t for a in aliases if len(a) >= 4 or has_cjk(a)):
            return code
    return None


_LETTER_LANGS: list[tuple[str, list[str]]] = [
    ("øæ", ["no", "da"]),
    ("å", ["no", "sv"]),
    ("ð þ", ["is"]),
    ("ß", ["de"]),
    ("łąęśźżń", ["pl"]),
    ("řěůčš", ["cs"]),
    ("äö", ["sv", "de", "fi"]),
    ("ü", ["de"]),
    ("çèêëœ", ["fr"]),
    ("ñ", ["es"]),
    ("ãõ", ["pt"]),
]


def languages_from_letters(text: str) -> list[str]:
    """Fallback when the model gave no country: guess from special letters."""
    t = (text or "").lower()
    out: list[str] = []
    if re.search(r"[\u3040-\u30ff]", t):
        out.append("ja")
    for letters, langs in _LETTER_LANGS:
        if any(ch in t for ch in letters if ch != " "):
            out.extend(lang for lang in langs if lang not in out)
    return out


def language_code(language_guess: str | None, country_guess: str | None = None) -> str | None:
    cc = country_code(country_guess)
    if cc:
        return COUNTRIES[cc][0]
    if not language_guess:
        return None
    t = tidy(language_guess).lower()
    t = re.split(r"[-_ ,/]", t)[0] if not has_cjk(t) else t
    if t in _LANG_ALIASES:
        return _LANG_ALIASES[t]
    known = {lang for langs in TYPE_WORDS.values() for lang in langs}
    return t if t in known else None
