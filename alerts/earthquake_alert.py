import logging
import requests
from requests.adapters import HTTPAdapter
from typing import Dict, Any, List, Optional
from urllib3.util.retry import Retry
from .base_alert import BaseAlert
from config.config import Config

USGS_TIMEOUT = (3.05, 6)
USGS_RETRIES = Retry(
    total=2,
    backoff_factor=0.5,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=("GET",),
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def in_region(lat: float, lon: float, region: Dict[str, Any]) -> bool:
    return (
        region["minlatitude"] <= lat <= region["maxlatitude"]
        and region["minlongitude"] <= lon <= region["maxlongitude"]
    )


class EarthquakeAlert(BaseAlert):
    def __init__(self, session: Optional[requests.Session] = None):
        self.config: Config = Config()
        self.api_url: str = "https://earthquake.usgs.gov/fdsnws/event/1/query"
        self.regions = [
            self._region("Western US", "CONUS_WEST"),
            self._region("Eastern US", "CONUS_EAST"),
            self._region("Alaska", "ALASKA"),
            self._region("Southeast Alaska", "SE_ALASKA"),
            self._region("Hawaii", "HAWAII"),
        ]
        self.session = session or self._build_session()

    def _region(self, name: str, prefix: str) -> Dict[str, Any]:
        return {
            "name": name,
            "minmagnitude": float(self.config.get(f"{prefix}_MIN_MAGNITUDE")),
            "minlatitude": float(self.config.get(f"{prefix}_MIN_LATITUDE")),
            "maxlatitude": float(self.config.get(f"{prefix}_MAX_LATITUDE")),
            "minlongitude": float(self.config.get(f"{prefix}_MIN_LONGITUDE")),
            "maxlongitude": float(self.config.get(f"{prefix}_MAX_LONGITUDE")),
        }

    @staticmethod
    def _build_session() -> requests.Session:
        session = requests.Session()
        session.mount("https://", HTTPAdapter(max_retries=USGS_RETRIES))
        return session

    def fetch_data(self) -> List[Dict[str, Any]]:
        # One worldwide query at the lowest threshold, then filter by region locally.
        params = {
            "format": "geojson",
            "starttime": self.config.get_start_time(),
            "endtime": self.config.get_current_time(),
            "minmagnitude": min(region["minmagnitude"] for region in self.regions),
        }
        response = self.session.get(self.api_url, params=params, timeout=USGS_TIMEOUT)
        response.raise_for_status()
        return response.json().get("features", [])

    def matching_region(self, earthquake: Dict[str, Any]) -> Optional[str]:
        try:
            magnitude = earthquake["properties"]["mag"]
            lon, lat = earthquake["geometry"]["coordinates"][:2]
        except (KeyError, TypeError, ValueError):
            logger.warning(f"Skipping malformed earthquake: {earthquake.get('id')}")
            return None
        if magnitude is None:
            return None
        for region in self.regions:
            if magnitude >= region["minmagnitude"] and in_region(lat, lon, region):
                return region["name"]
        return None

    def should_alert(self, earthquake: Dict[str, Any]) -> bool:
        return self.matching_region(earthquake) is not None

    def format_alert(self, earthquake: Dict[str, Any]) -> str:
        self._validate_earthquake(earthquake)
        magnitude = earthquake["properties"]["mag"]
        place = earthquake["properties"]["place"]
        time = earthquake["properties"]["time"]
        formatted_time = self.config.format_time(time)
        return f"ALERT! {magnitude} magnitude earthquake detected {place} at {formatted_time}"

    def get_id(self, earthquake: Dict[str, Any]) -> str:
        if "id" not in earthquake:
            raise KeyError("earthquake['id'] does not exist")
        return earthquake["id"]

    def get_ids(self, earthquake: Dict[str, Any]) -> List[str]:
        ids = [self.get_id(earthquake)]
        aliases = (earthquake.get("properties") or {}).get("ids") or ""
        for alias in aliases.split(","):
            if alias and alias not in ids:
                ids.append(alias)
        return ids

    def _validate_earthquake(self, earthquake: Dict[str, Any]) -> None:
        if not isinstance(earthquake, dict):
            raise ValueError("invalid earthquake object: not a dictionary")

        properties = earthquake.get("properties")
        if not properties:
            raise KeyError("earthquake['properties'] does not exist")
        if "mag" not in properties:
            raise KeyError("earthquake['properties']['mag'] does not exist")
        if "place" not in properties:
            raise KeyError("earthquake['properties']['place'] does not exist")
        if "time" not in properties:
            raise KeyError("earthquake['properties']['time'] does not exist")
