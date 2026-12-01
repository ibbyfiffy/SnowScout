from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Mountain:
    id: str
    name: str
    latitude: float
    longitude: float
    state: str
    provenance: str
    elevation_m: float | None = None
    destination_type: str = "mountain_summit"
    coordinate_type: str = "summit"


# Coordinates identify the named summit or ski area; provenance records the source class.
MOUNTAINS: tuple[Mountain, ...] = (
    Mountain("nh-mount-washington", "Mount Washington", 44.2706, -71.3033, "NH", "USGS GNIS summit"),
    Mountain("nh-mount-adams", "Mount Adams", 44.3206, -71.2906, "NH", "USGS GNIS summit"),
    Mountain("nh-mount-jefferson", "Mount Jefferson", 44.3042, -71.3161, "NH", "USGS GNIS summit"),
    Mountain("nh-mount-madison", "Mount Madison", 44.3281, -71.2819, "NH", "USGS GNIS summit"),
    Mountain("nh-mount-monadnock", "Mount Monadnock", 42.8614, -72.1081, "NH", "USGS GNIS summit"),
    Mountain("nh-mount-moosilauke", "Mount Moosilauke", 44.0236, -71.8325, "NH", "USGS GNIS summit"),
    Mountain("nh-cannon-mountain", "Cannon Mountain", 44.1564, -71.6997, "NH", "USGS GNIS summit / ski area"),
    Mountain("nh-wildcat-mountain", "Wildcat Mountain", 44.2614, -71.2017, "NH", "USGS GNIS summit / ski area"),
    Mountain("nh-attitash-mountain", "Attitash Mountain", 44.0825, -71.2292, "NH", "USGS GNIS summit / ski area"),
    Mountain("nh-gunstock-mountain", "Gunstock Mountain", 43.5453, -71.3667, "NH", "USGS GNIS summit / ski area"),
    Mountain("nh-sunapee", "Mount Sunapee", 43.3281, -72.0800, "NH", "USGS GNIS summit / ski area"),
    Mountain("nh-cardigan-mountain", "Mount Cardigan", 43.6556, -71.9117, "NH", "USGS GNIS summit"),
    Mountain("nh-franconia-ridge", "Franconia Ridge", 44.1606, -71.6447, "NH", "USGS GNIS ridge high point"),
)


def search_mountains(*, name: str | None = None, state: str | None = None, limit: int = 15) -> list[Mountain]:
    name_query = (name or "").strip().casefold()
    state_query = (state or "").strip().upper()
    return [
        mountain for mountain in MOUNTAINS
        if (not name_query or name_query in mountain.name.casefold())
        and (not state_query or mountain.state == state_query)
    ][:limit]
