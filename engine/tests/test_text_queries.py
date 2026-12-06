from bloom_coords.queries import build_queries
from bloom_coords.text import (
    TYPE_WORDS,
    clean_hint,
    country_code,
    detect_type,
    exonym_hints,
    kana_kanji_variants,
    language_code,
    localized_names,
    norm_key,
    strip_type,
)


def test_clean_hint_strips_glued_distance_prefix():
    assert clean_hint("距離：7,889,280mKvaløya") == "Kvaløya"
    assert clean_hint("Distance: 12,524,963m Theewaterskloof Rural") == "Theewaterskloof Rural"
    assert clean_hint("Kvaløya") == "Kvaløya"


def test_clean_hint_folds_bloom_traditional_kanji():
    assert clean_hint("距離：1m東廣島市 西條町御園宇") == "東広島市 西条町 御園宇"
    assert clean_hint("距離：1,600,188m佐伯市 上浦大字淺海井浦") == "佐伯市 上浦大字浅海井浦"


def test_norm_key_and_country_aliases():
    assert norm_key("Kvaløy kirke,") == "kvaloy kirke"
    assert country_code("Norway") == "no"
    assert country_code("挪威") == "no"
    assert country_code("NO") == "no"
    assert country_code("日本") == "jp"
    assert country_code("Atlantis") is None
    assert language_code(None, "Sweden") == "sv"
    assert language_code("Japanese") == "ja"


def test_detect_and_strip_type():
    assert detect_type("Kaldfjord Church") == ("church", "church")
    assert strip_type("Kaldfjord Church", "church") == "Kaldfjord"
    assert detect_type("滝神社")[0] == "shrine"
    assert strip_type("滝神社", "神社") == "滝"
    assert detect_type("Table for Giants") == (None, None)
    assert detect_type("Giants", "museum") == ("museum", None)


def test_type_word_table_covers_required_languages():
    church = TYPE_WORDS["church"]
    assert church["no"][0] == "kirke"
    assert church["sv"][0] == "kyrka"
    assert church["da"][0] == "kirke"
    assert church["de"][0] == "Kirche"
    assert church["fr"][0] == "église"
    assert church["ja"][0] == "教会"
    assert church["zh"][0] == "教堂"
    for key in ("park", "station", "bridge", "lake", "castle", "shrine", "temple"):
        assert {"en", "ja", "zh", "de", "fr", "no", "sv", "da"} <= set(TYPE_WORDS[key]), key


def test_localized_names_word_order():
    assert localized_names("Kaldfjord", "church", "no") == ["Kaldfjord kirke"]
    assert localized_names("Saint-Pierre", "church", "fr") == ["église Saint-Pierre"]
    assert localized_names("浅草", "temple", "ja") == ["浅草寺"]
    assert localized_names("Kaldfjord", None, "no") == []


def kaldfjord_plan(**overrides):
    kwargs = dict(
        place_type="church",
        locality_hints=["距離：7,889,280mKvaløya"],
        map_labels=["Kaldfjord"],
        country_guess="Norway",
        language_guess="en",
    )
    kwargs.update(overrides)
    return build_queries(["Kaldfjord Church"], **kwargs)


def test_kaldfjord_queries_include_local_and_locality_variants():
    plan = kaldfjord_plan()
    q = plan.queries
    assert q[0] == "Kaldfjord Church"
    assert "Kaldfjord kirke" in q
    assert "Kaldfjord Church Kvaløya" in q
    assert "Kaldfjord, Kvaløya" in q
    assert "Kaldfjord" in q
    assert plan.type_key == "church"
    assert plan.stems == ["Kaldfjord"]
    assert len(q) == len({x.casefold() for x in q})


def test_country_unknown_still_gets_nordic_variant_from_letters():
    plan = kaldfjord_plan(country_guess=None)
    assert "Kaldfjord kirke" in plan.queries


def test_queries_capped_at_twelve_and_cover_both_variants():
    plan = build_queries(
        ["Kaldfjord Church", "Koldlord Church"],
        place_type="church",
        locality_hints=["Kvaløya", "Tromsø", "Troms"],
        map_labels=["Kaldfjord", "Eidkjosen", "Fjordvegen"],
        country_guess="Norway",
        language_guess="en",
        max_queries=12,
    )
    assert len(plan.queries) == 12
    # Both readings are searched before any second-tier combination.
    assert plan.queries[:4] == [
        "Kaldfjord Church",
        "Kaldfjord kirke",
        "Koldlord Church",
        "Koldlord kirke",
    ]


def test_extra_hints_and_labels_are_combined_with_the_stem():
    plan = build_queries(
        ["Kaldfjord Church"],
        place_type="church",
        locality_hints=["Kvaløya", "Tromsø"],
        map_labels=["Kaldfjord", "Eidkjosen"],
        country_guess="Norway",
        language_guess="en",
    )
    assert "Kaldfjord, Tromsø" in plan.queries
    assert "Kaldfjord Church Eidkjosen" in plan.queries


def test_katakana_title_gets_kanji_variant():
    assert kana_kanji_variants("ニシハマ") == ["ニシ浜"]
    assert kana_kanji_variants("びっくりドンキー") == []
    plan = build_queries(
        ["ニシハマ"],
        place_type=None,
        locality_hints=["竹富町 波照間"],
        map_labels=[],
        country_guess="Japan",
        language_guess="ja",
    )
    assert plan.queries[:2] == ["ニシハマ", "ニシ浜"]
    assert "ニシ浜 竹富町 波照間" in plan.queries
    assert "ニシ浜" in plan.localized


def test_locality_alone_is_queried_for_caption_style_titles():
    plan = build_queries(
        ["Table for Giants"],
        place_type=None,
        locality_hints=["距離：12,524,963mTheewaterskloof Rural", "Dassiesfontein"],
        map_labels=[],
        country_guess="South Africa",
        language_guess="en",
    )
    assert "Dassiesfontein" in plan.queries
    assert "Theewaterskloof Rural" in plan.queries


def test_exonym_table_from_web_app():
    assert exonym_hints("Bielice 科祖霍夫") == ["Kożuchów"]
    assert exonym_hints("Bielice 科祖霍大") == ["Kożuchów"]
    assert exonym_hints("東広島市") == []


def test_japanese_queries_combine_name_and_locality():
    plan = build_queries(
        ["滝神社"],
        place_type="shrine",
        locality_hints=["距離：1,600,188m佐伯市 上浦大字淺海井浦"],
        map_labels=["浅海井", "日代"],
        country_guess="Japan",
        language_guess="ja",
    )
    assert plan.queries[0] == "滝神社"
    assert "滝神社 佐伯市 上浦大字浅海井浦" in plan.queries
    assert "滝神社 浅海井" in plan.queries
    # A one-kanji stem ("滝") is too vague to search on its own.
    assert "滝" not in plan.queries
    assert not any("神社神社" in q for q in plan.queries)
