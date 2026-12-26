"""The agents' ledger filters resolved to a stored name (#263): case, accents, emoji and close
forms ("ristorante" for 🍝 Ristoranti) find it; two names never get confused."""

from lodestar.domain.name_match import best_match, mentions

CATEGORIES = ["💰 Stipendio", "🥦 Spesa", "🍝 Ristoranti", "🏡 Affitto", "🚲 Trasporti",
              "🧳 Vacanze", "📊 Investimenti", "❓ Varie"]  # fmt: skip


def test_the_exact_name_or_without_emoji_and_case() -> None:
    assert best_match("🍝 Ristoranti", CATEGORIES) == "🍝 Ristoranti"
    assert best_match("ristoranti", CATEGORIES) == "🍝 Ristoranti"
    assert best_match("RISTORANTI", CATEGORIES) == "🍝 Ristoranti"


def test_a_close_form_finds_the_name() -> None:
    assert best_match("ristorante", CATEGORIES) == "🍝 Ristoranti"
    assert best_match("spesa alimentare", CATEGORIES) == "🥦 Spesa"
    assert best_match("vacanza", CATEGORIES) == "🧳 Vacanze"
    assert best_match("contanti", ["Banca Aurora", "Contanti", "Broker Orsa"]) == "Contanti"


def test_accents_are_ignored() -> None:
    assert best_match("caffe", ["☕ Caffè"]) == "☕ Caffè"


def test_a_tag_is_found_by_one_of_its_words() -> None:
    tags = ["vacanza-lisbona-2026", "weekend-torino"]
    assert best_match("Lisbon", tags) == "vacanza-lisbona-2026"
    assert best_match("lisbona", tags) == "vacanza-lisbona-2026"
    assert best_match("Torino", tags) == "weekend-torino"


def test_nothing_close_or_ambiguous_gives_none() -> None:
    assert best_match("alimentari", CATEGORIES) is None
    assert best_match("xyz", CATEGORIES) is None
    assert best_match("", CATEGORIES) is None
    assert best_match("conto", ["Conto Aurora", "Conto Nebbia"]) is None  # which one?


def test_short_words_need_the_whole_word() -> None:
    assert best_match("bar", ["🍸 Bar", "🏦 Banca"]) == "🍸 Bar"
    assert best_match("ba", ["🍸 Bar", "🏦 Banca"]) is None


def test_mentions_finds_the_categories_a_text_names() -> None:
    assert mentions("ristoranti", CATEGORIES) == ["🍝 Ristoranti"]
    assert mentions("pizza", CATEGORIES) == []
