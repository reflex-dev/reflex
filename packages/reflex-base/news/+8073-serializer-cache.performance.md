Cache the serializer lookup for up to 4096 types instead of 128, so apps that serialize between 129 and 4096 distinct types no longer repeat the lookup on every state delta.
