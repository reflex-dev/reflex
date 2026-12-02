Cache the serializer lookup for every type instead of only the last 128, so apps that serialize more than 128 distinct types no longer repeat the lookup on every state delta.
