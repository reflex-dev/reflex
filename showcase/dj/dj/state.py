"""What the server keeps: the library, what each deck has loaded, and the settings.

The sound never waits for it: the controls act on the audio engine in the
browser, and report here what is worth keeping, such as a knob's value when it
is let go.
"""

from __future__ import annotations

from typing import Any, TypedDict

import reflex as rx


class Track(TypedDict):
    """A track of the library."""

    id: str
    title: str
    artist: str
    bpm: float | None
    duration: float


def _demo(track_id: str, title: str, bpm: int, bars: int) -> Track:
    """Describe a demo track the browser synthesizes.

    Args:
        track_id: Its id, as the engine knows it.
        title: Its title.
        bpm: Its tempo.
        bars: Its length in bars.

    Returns:
        The track.
    """
    return {
        "id": track_id,
        "title": title,
        "artist": "Reflex Audio Lab",
        "bpm": bpm,
        "duration": round(bars * 240 / bpm + 1.5, 1),
    }


DEMO_TRACKS: list[Track] = [
    _demo("synth:copper-lines", "Copper Lines", 112, 36),
    _demo("synth:glass-circuit", "Glass Circuit", 124, 40),
    _demo("synth:low-tide", "Low Tide Run", 98, 32),
]

EMPTY_TRACK: Track = {
    "id": "",
    "title": "No track",
    "artist": "Drop a file or load one",
    "bpm": None,
    "duration": 0,
}

DECK_SETTINGS = ("range", "keylock", "mode")


def _time(seconds: float) -> str:
    """Format a length as m:ss.

    Args:
        seconds: The length.

    Returns:
        The text.
    """
    whole = round(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


class DJState(rx.State):
    """The library, the decks and the settings kept between visits."""

    library: rx.Field[list[Track]] = rx.field(default_factory=lambda: list(DEMO_TRACKS))
    deck_ids: rx.Field[list[str]] = rx.field(
        default_factory=lambda: [DEMO_TRACKS[0]["id"], DEMO_TRACKS[1]["id"]]
    )
    params: rx.Field[dict[str, float]] = rx.field(default_factory=dict)
    deck_settings: rx.Field[list[dict[str, Any]]] = rx.field(
        default_factory=lambda: [{}, {}]
    )
    commits: rx.Field[int] = rx.field(0)

    @rx.var
    def rows(self) -> list[dict[str, str]]:
        """The library as the browser lists it.

        Returns:
            Each track's id, title, artist, tempo and length as text.
        """
        return [
            {
                "id": track["id"],
                "title": track["title"],
                "artist": track["artist"],
                "bpm": f"{track['bpm']:.0f}" if track["bpm"] else "–",
                "time": _time(track["duration"]),
            }
            for track in self.library
        ]

    @rx.var
    def decks(self) -> list[Track]:
        """The track on each deck.

        Returns:
            The tracks, an empty one for a deck with none.
        """
        by_id = {track["id"]: track for track in self.library}
        return [by_id.get(track_id, EMPTY_TRACK) for track_id in self.deck_ids]

    @rx.var
    def settings(self) -> dict[str, Any]:
        """The settings the engine restores when the page loads.

        Returns:
            The params, each deck's settings, and whether any were kept.
        """
        return {
            "saved": self.commits > 0,
            "params": self.params,
            "decks": self.deck_settings,
        }

    @rx.event
    def load(self, deck: int, track_id: str):
        """Load a track onto a deck.

        Args:
            deck: The deck, 1 or 2.
            track_id: The track.
        """
        if deck in (1, 2) and any(track["id"] == track_id for track in self.library):
            self.deck_ids[deck - 1] = track_id

    @rx.event
    def add_tracks(self, tracks: list[dict[str, Any]]):
        """Add the files the person chose to the library.

        Args:
            tracks: The tracks the browser decoded.
        """
        known = {track["id"] for track in self.library}
        for track in tracks:
            if track.get("id") in known:
                continue
            self.library.append({
                "id": str(track["id"]),
                "title": str(track.get("title", "Untitled"))[:120],
                "artist": str(track.get("artist", ""))[:120],
                "bpm": float(track["bpm"]) if track.get("bpm") else None,
                "duration": float(track.get("duration", 0)),
            })

    @rx.event
    def track_analyzed(self, track_id: str, bpm: float):
        """Keep the tempo the browser found for a track.

        Args:
            track_id: The track.
            bpm: Its tempo.
        """
        for track in self.library:
            if track["id"] == track_id:
                track["bpm"] = bpm

    @rx.event
    def commit(self, name: str, value: float):
        """Keep the value a control was let go at.

        Args:
            name: The control, as the engine names it.
            value: Its value.
        """
        self.params[name] = value
        self.commits += 1

    @rx.event
    def deck_setting(self, deck: int, settings: dict[str, Any]):
        """Keep a deck's settings: its tempo range, key lock and pad mode.

        Args:
            deck: The deck, 1 or 2.
            settings: Its settings.
        """
        if deck in (1, 2):
            self.deck_settings[deck - 1] = {
                key: settings.get(key) for key in DECK_SETTINGS
            }
            self.commits += 1
