from app.modules.memory.service import (
    REUSE_SIMILARITY_THRESHOLD,
    normalize_question,
    question_key_for,
    question_similarity,
)


def test_normalize_and_key_ignore_case_punctuation_and_spacing() -> None:
    first = "Are you authorized to work in the EU?"
    second = "  are   YOU authorized to work in the eu "

    assert normalize_question(first) == "are you authorized to work in the eu"
    assert question_key_for(first) == question_key_for(second)
    assert question_key_for(first) != question_key_for("What is your notice period?")


def test_question_similarity_ranking() -> None:
    question = "Are you authorized to work in the EU?"
    similar = "Are you authorized to work in India?"
    unrelated = "What is your favourite colour?"

    assert question_similarity(question, question) == 1.0
    assert question_similarity(question, similar) >= REUSE_SIMILARITY_THRESHOLD
    assert question_similarity(question, similar) > question_similarity(question, unrelated)
    assert question_similarity(question, unrelated) < REUSE_SIMILARITY_THRESHOLD
    assert question_similarity("", question) == 0.0
