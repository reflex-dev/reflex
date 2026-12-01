Keep resolved serializers cached without a 128-entry LRU eviction limit so apps with many serialized types do not re-run the `issubclass` scan on subsequent state deltas.
