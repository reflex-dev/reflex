Cache the serializer lookup for up to 4096 types instead of 128, so apps that serialize more than 128 distinct types no longer repeat the lookup on every state delta.
