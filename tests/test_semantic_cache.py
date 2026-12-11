from src.cache.semantic_cache import similarity_from_distance


def test_cosine_distance_conversion():
    assert similarity_from_distance(0.05) == 0.95
