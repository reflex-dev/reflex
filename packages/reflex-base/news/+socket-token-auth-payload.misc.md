The frontend sends its client token in the Socket.IO CONNECT auth payload instead of the socket URL, so request logs no longer record it. Connecting takes no extra round trip.
