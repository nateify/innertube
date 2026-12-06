from collections.abc import Mapping

__all__ = ("filter",)


def filter[K, V](dictionary: Mapping[K, V | None], /) -> dict[K, V]:
    return {key: value for key, value in dictionary.items() if value is not None}
