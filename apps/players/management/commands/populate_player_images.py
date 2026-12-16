"""Populate ``Player.fpl_code`` and ``Player.image_url`` without page-load API calls.

Sources, in order:
1. ``PlayerSeasonStats.element_code`` already stored in the local database.
2. Any local processed CSV containing a ``player_key`` column plus a
   ``code`` / ``element_code`` / ``photo`` column.
3. Optionally, one request to the public FPL bootstrap endpoint to match any
   remaining players by normalized name + club.

The command never touches the network during normal requests; it is a
one-time/occasional maintenance task.
"""

import csv
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.players.models import (
    PLAYER_PHOTO_BASE,
    PLAYER_PHOTO_LEGACY_BASE,
    Player,
    PlayerSeasonStats,
)

FPL_BOOTSTRAP_URL = "https://fantasy.premierleague.com/api/bootstrap-static/"
USER_AGENT = "football-platform/1.0 (+local data sync)"


def normalize_name(value) -> str:
    """Lowercase, strip accents/punctuation so name matching is forgiving."""
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("'", "").replace("\u2019", "")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


TEAM_ALIASES = {
    "man utd": "man united",
    "manchester utd": "man united",
    "manchester united": "man united",
    "man city": "man city",
    "manchester city": "man city",
    "nottm forest": "nottingham forest",
    "nott m forest": "nottingham forest",
    "nottingham forest": "nottingham forest",
    "spurs": "tottenham",
    "tottenham hotspur": "tottenham",
    "tottenham": "tottenham",
    "west ham united": "west ham",
    "west ham": "west ham",
    "west bromwich albion": "west brom",
    "west brom": "west brom",
    "brighton and hove albion": "brighton",
    "brighton hove albion": "brighton",
    "brighton": "brighton",
    "newcastle united": "newcastle",
    "newcastle": "newcastle",
    "wolverhampton wanderers": "wolves",
    "wolverhampton": "wolves",
    "wolves": "wolves",
    "leicester city": "leicester",
    "leeds united": "leeds",
    "hull city": "hull",
    "coventry city": "coventry",
    "luton town": "luton",
    "norwich city": "norwich",
    "ipswich town": "ipswich",
    "sheffield utd": "sheffield united",
    "sheffield united": "sheffield united",
}


def team_key(value) -> str:
    key = normalize_name(value)
    return TEAM_ALIASES.get(key, key)


def _int_or_none(value):
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


class Command(BaseCommand):
    help = "Populate player FPL codes and remote photo URLs from local data (and optionally the FPL API)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Check the premierleague25 photo URL and store the legacy p<code>.png URL when it fails.",
        )
        parser.add_argument(
            "--no-api",
            action="store_true",
            help="Skip the single FPL bootstrap request (fully offline).",
        )
        parser.add_argument(
            "--workers",
            type=int,
            default=8,
            help="Concurrent workers used by --verify (default: 8).",
        )

    def handle(self, *args, **options):
        players = list(Player.objects.select_related("team").order_by("pk"))
        total = len(players)
        by_pk = {p.pk: p for p in players}

        # ---------------------------------------------------------------
        # Step A1: local database (most recent non-null element_code)
        # ---------------------------------------------------------------
        from_db = {}
        rows = (
            PlayerSeasonStats.objects.filter(element_code__isnull=False)
            .order_by("player_id", "-season_name")
            .values_list("player_id", "element_code")
        )
        for player_id, code in rows:
            if player_id in from_db or player_id not in by_pk:
                continue
            parsed = _int_or_none(code)
            if parsed:
                from_db[player_id] = parsed

        for player_id, code in from_db.items():
            by_pk[player_id].fpl_code = code

        # ---------------------------------------------------------------
        # Step A2: local processed CSVs (code / element_code / photo)
        # ---------------------------------------------------------------
        csv_codes, csv_photos = self._read_local_csvs()
        players_by_key = {normalize_name(p.player_key): p for p in players}
        from_csv = 0
        for key, code in csv_codes.items():
            player = players_by_key.get(key)
            if player and not player.fpl_code:
                player.fpl_code = code
                from_csv += 1
        for key, url in csv_photos.items():
            player = players_by_key.get(key)
            if player and not player.image_url:
                player.image_url = url

        # ---------------------------------------------------------------
        # Step B: optional single FPL API request for remaining players
        # ---------------------------------------------------------------
        matched_api = 0
        api_error = ""
        remaining = [p for p in players if not p.fpl_code]
        if remaining and not options["no_api"]:
            try:
                payload = self._fetch_bootstrap()
                matched_api = self._match_with_api(payload, remaining)
            except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
                api_error = f"{type(exc).__name__}: {exc}"
                self.stderr.write(self.style.WARNING(f"FPL API skipped: {api_error}"))

        # ---------------------------------------------------------------
        # Step C: store remote URL, optionally verify CDN availability
        # ---------------------------------------------------------------
        with_code = [p for p in players if p.fpl_code]
        for player in with_code:
            if not player.image_url:
                player.image_url = self._modern_url(player.fpl_code)

        verified_legacy = 0
        if options["verify"] and with_code:
            verified_legacy = self._verify_and_fallback(
                with_code, workers=max(1, options["workers"])
            )

        # ---------------------------------------------------------------
        # Persist
        # ---------------------------------------------------------------
        Player.objects.bulk_update(players, ["fpl_code", "image_url"], batch_size=500)

        unmatched = [p for p in players if not p.fpl_code]
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Player image population summary"))
        self.stdout.write(f"  Total players:          {total}")
        self.stdout.write(f"  Matched from DB:        {len(from_db)}")
        self.stdout.write(f"  Matched from CSV:       {from_csv}")
        self.stdout.write(f"  Matched from FPL API:   {matched_api}")
        self.stdout.write(f"  Matched total:          {total - len(unmatched)}")
        self.stdout.write(f"  Unmatched (fallback):   {len(unmatched)}")
        if options["verify"]:
            self.stdout.write(f"  Legacy URL fallbacks:   {verified_legacy}")
        if unmatched:
            sample = ", ".join(p.name for p in unmatched[:8])
            self.stdout.write(f"  Unmatched sample:       {sample}")
        if api_error:
            self.stdout.write(f"  API note:               {api_error}")

    # ------------------------------------------------------------------
    # Local CSV helpers
    # ------------------------------------------------------------------
    def _read_local_csvs(self):
        """Return ({player_key: fpl_code}, {player_key: photo_url}) from processed CSVs."""
        processed_dir = Path(settings.BASE_DIR) / "data" / "processed"
        codes: dict[str, int] = {}
        photos: dict[str, str] = {}
        if not processed_dir.exists():
            return codes, photos

        code_columns = ("element_code", "code", "fpl_code")
        photo_columns = ("photo", "image_url")

        for csv_path in sorted(processed_dir.glob("*.csv")):
            try:
                with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
                    reader = csv.DictReader(fh)
                    fields = reader.fieldnames or []
                    if "player_key" not in fields:
                        continue
                    code_col = next((c for c in code_columns if c in fields), None)
                    photo_col = next((c for c in photo_columns if c in fields), None)
                    if not code_col and not photo_col:
                        continue
                    season_col = "season_name" if "season_name" in fields else None

                    latest_code: dict[str, tuple[str, int]] = {}
                    latest_photo: dict[str, tuple[str, str]] = {}
                    for row in reader:
                        key = normalize_name(row.get("player_key"))
                        if not key:
                            continue
                        season = (row.get(season_col) or "") if season_col else ""
                        if code_col:
                            code = _int_or_none(row.get(code_col))
                            if code and (key not in latest_code or season >= latest_code[key][0]):
                                latest_code[key] = (season, code)
                        if photo_col:
                            url = (row.get(photo_col) or "").strip()
                            if url.startswith(("http://", "https://")):
                                if key not in latest_photo or season >= latest_photo[key][0]:
                                    latest_photo[key] = (season, url)
            except (OSError, csv.Error, UnicodeDecodeError):
                continue

            for key, (_, code) in latest_code.items():
                codes.setdefault(key, code)
            for key, (_, url) in latest_photo.items():
                photos.setdefault(key, url)

        return codes, photos

    # ------------------------------------------------------------------
    # FPL API helpers
    # ------------------------------------------------------------------
    def _fetch_bootstrap(self):
        request = Request(FPL_BOOTSTRAP_URL, headers={"User-Agent": USER_AGENT})
        with urlopen(request, timeout=15) as response:
            if getattr(response, "status", 200) != 200:
                raise ValueError(f"unexpected HTTP status {response.status}")
            return json.loads(response.read().decode("utf-8"))

    def _match_with_api(self, payload, remaining):
        teams = {t.get("id"): t.get("name") for t in payload.get("teams", [])}
        name_index: dict[str, list[tuple[str, int]]] = {}
        for element in payload.get("elements", []):
            code = _int_or_none(element.get("code"))
            if not code:
                continue
            first = element.get("first_name", "")
            second = element.get("second_name", "")
            web = element.get("web_name", "")
            club = team_key(teams.get(element.get("team")))
            for candidate in {
                normalize_name(f"{first} {second}"),
                normalize_name(web),
                normalize_name(f"{first} {web}"),
            }:
                if candidate:
                    name_index.setdefault(candidate, []).append((club, code))

        matched = 0
        for player in remaining:
            names = {normalize_name(player.name), normalize_name(player.player_key)}
            names.discard("")
            player_club = team_key(player.team.name) if player.team else ""
            candidates = []
            for name in names:
                candidates.extend(name_index.get(name, []))
            if not candidates:
                continue
            # Prefer a club match; otherwise accept a unique candidate.
            club_matches = [c for c in candidates if player_club and c[0] == player_club]
            unique_codes = {c[1] for c in candidates}
            if club_matches:
                player.fpl_code = club_matches[0][1]
                matched += 1
            elif len(unique_codes) == 1:
                player.fpl_code = next(iter(unique_codes))
                matched += 1
        return matched

    # ------------------------------------------------------------------
    # URL helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _modern_url(code) -> str:
        return f"{PLAYER_PHOTO_BASE}/{code}.png"

    @staticmethod
    def _legacy_url(code) -> str:
        return f"{PLAYER_PHOTO_LEGACY_BASE}/p{code}.png"

    def _verify_and_fallback(self, players, workers=8):
        """HEAD-check modern URLs concurrently; store legacy URL on failure."""
        by_pk = {p.pk: p for p in players}
        urls = {p.pk: self._modern_url(p.fpl_code) for p in players}

        def check(player_id):
            url = urls[player_id]
            return player_id, self._url_ok(url)

        legacy_count = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(check, p.pk) for p in players]
            for future in as_completed(futures):
                player_id, ok = future.result()
                if not ok:
                    player = by_pk[player_id]
                    player.image_url = self._legacy_url(player.fpl_code)
                    legacy_count += 1
        return legacy_count

    @staticmethod
    def _url_ok(url: str) -> bool:
        for method in ("HEAD", "GET"):
            request = Request(url, method=method, headers={"User-Agent": USER_AGENT})
            try:
                with urlopen(request, timeout=8) as response:
                    if getattr(response, "status", 200) == 200:
                        return True
            except HTTPError as exc:
                if exc.code in (403, 405) and method == "HEAD":
                    continue  # some CDNs reject HEAD; retry with GET
                return False
            except (URLError, TimeoutError, OSError):
                return False
        return False
