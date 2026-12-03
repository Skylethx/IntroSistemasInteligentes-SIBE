from sibe.schema import CORPUS_COLUMNS, conform_corpus


def test_conform_corpus_adds_columns():
    result = conform_corpus(__import__("pandas").DataFrame({"text": ["hola"]}))
    assert list(result.columns) == CORPUS_COLUMNS
    assert result.loc[0, "text"] == "hola"
