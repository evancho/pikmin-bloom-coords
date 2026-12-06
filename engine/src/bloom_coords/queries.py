"""Turn the vision reads into geocoder query strings."""

from __future__ import annotations

from dataclasses import dataclass, field

from .text import (
    clean_hint,
    clean_name,
    detect_type,
    fi_fj_variants,
    has_cjk,
    kana_kanji_variants,
    language_code,
    languages_from_letters,
    localized_names,
    norm_key,
    strip_type,
)


@dataclass
class QueryPlan:
    queries: list[str]
    type_key: str | None
    stems: list[str] = field(default_factory=list)
    localized: list[str] = field(default_factory=list)


def _join(a: str, b: str, comma: bool = False) -> str:
    if has_cjk(a) and has_cjk(b):
        return f"{a} {b}"
    return f"{a}, {b}" if comma else f"{a} {b}"


def _contains(haystack: str, needle: str) -> bool:
    h, n = norm_key(haystack), norm_key(needle)
    return bool(n) and (n == h or f" {n} " in f" {h} ")


def build_queries(
    name_variants: list[str],
    *,
    place_type: str | None,
    locality_hints: list[str],
    map_labels: list[str],
    country_guess: str | None,
    language_guess: str | None,
    max_queries: int = 12,
) -> QueryPlan:
    hints = [h for h in (clean_hint(x) for x in locality_hints) if len(h) >= 2]
    labels = [lb for lb in (clean_hint(x) for x in map_labels) if len(lb) >= 2]
    lang = language_code(None, country_guess)
    if lang:
        langs = [lang]
    else:
        langs = languages_from_letters(" ".join([*name_variants, *hints, *labels]))[:2]
        guessed = language_code(language_guess)
        if not langs and guessed:
            langs = [guessed]

    type_key: str | None = None
    stems: list[str] = []
    localized: list[str] = []
    tiers: list[list[list[str]]] = []

    for variant in name_variants:
        name = clean_name(variant)
        if not name:
            continue
        tk, word = detect_type(name, place_type)
        type_key = type_key or tk
        stem = strip_type(name, word) if word else name
        stem_ok = len(stem) >= 2 if has_cjk(stem) else len(norm_key(stem)) >= 3
        if not stem_ok:
            stem = name
        local: list[str] = []
        for lg in langs if stem_ok else []:
            for q in localized_names(stem, tk, lg):
                if norm_key(q) != norm_key(name) and q not in local:
                    local.append(q)
        local.extend(v for v in kana_kanji_variants(name) if v not in local)
        if stem != name:
            stems.append(stem)
        localized.extend(local)

        own_hints = [h for h in hints if not _contains(name, h)]
        own_labels = [lb for lb in labels if not _contains(name, lb) and lb not in own_hints]
        h1 = own_hints[0] if own_hints else None
        m1 = own_labels[0] if own_labels else None

        t1 = [name, *local[:1]]
        t2: list[str] = []
        if h1:
            t2.append(_join(name, h1))
            if stem != name:
                t2.append(_join(stem, h1, comma=True))
            t2.extend(_join(q, h1) for q in local[:1])
        t3: list[str] = []
        if stem != name:
            t3.append(stem)
        if m1:
            t3.append(_join(name, m1))
            if stem != name:
                t3.append(_join(stem, m1, comma=True))
        t4: list[str] = []
        for h in own_hints[1:3]:
            t4.append(_join(stem, h, comma=True))
        for lb in own_labels[1:3]:
            t4.append(_join(stem, lb, comma=True))
        t4.extend(fi_fj_variants(name))
        t4.extend(
            q
            for v in fi_fj_variants(stem)
            for q in localized_names(v, tk, langs[0] if langs else None)
        )
        tiers.append([t1, t2, t3, t4])

    # The locality itself ("Dassiesfontein", "Bielice") finds the place when the
    # title is a caption-style name that OSM does not know ("Table for Giants").
    names_blob = " ".join(name_variants)
    locality_only = [q for q in [*hints, *labels] if not _contains(names_blob, q)]

    queries: list[str] = []
    seen: set[str] = set()

    def push(q: str) -> None:
        key = q.casefold().strip()
        if key and key not in seen:
            seen.add(key)
            queries.append(q.strip())

    for level in range(4):
        if level == 3:
            for q in locality_only:
                push(q)
        for variant_tiers in tiers:
            for q in variant_tiers[level]:
                push(q)
    if not queries:
        for q in [*hints, *labels]:
            push(q)
    return QueryPlan(
        queries=queries[:max_queries],
        type_key=type_key,
        stems=stems,
        localized=localized,
    )
