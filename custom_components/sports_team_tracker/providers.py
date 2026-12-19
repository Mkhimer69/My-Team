"""Data providers for My Team.

Two independent sources, normalized into one shape so the coordinator, sensors and
diagnostics never care where a match came from:

* **TheSportsDB** — rich event metadata (badges, venue, season, status). Needs an
  API key: the old free ``"3"`` key is permanently disabled (HTTP 403), ``"123"``
  is the current free test key, and a premium key can be set in the options.
* **ESPN** — the public site API, no key, no quota worth worrying about. Used as
  the automatic fallback when TheSportsDB is down, rate-limited or out of luck,
  and as the first choice if the user prefers it.

Every function raises :class:`ProviderError` with a human-readable reason; the
coordinator turns that into a fallback attempt and, only if both fail, into an
``UpdateFailed``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import (
    DEFAULT_API_KEY,
    ESPN_SEARCH,
    ESPN_SITE,
    FINISHED_STATUSES,
    MATCH_OVER_AFTER,
    PROVIDER_ESPN,
    PROVIDER_THESPORTSDB,
    TSDB_BASE,
    TSDB_LAST,
    TSDB_NEXT,
    TSDB_SEARCH,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)


class ProviderError(Exception):
    """A provider could not answer (network, quota, bad key, empty payload)."""


# ── small helpers ──────────────────────────────────────────────────────────────
def _as_int(value: Any) -> int | None:
    """Best-effort int, ``None`` for anything that isn't a number."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, dict):                      # ESPN wraps scores
        value = value.get("value", value.get("displayValue"))
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _parse_dt(value: Any) -> datetime | None:
    """Parse the several timestamp shapes both APIs use, always UTC-aware."""
    if not value:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none"}:
        return None
    text = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(text[:19], fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _event_key(event: dict[str, Any]) -> str:
    """Stable identity for de-duplication across refreshes."""
    return f"{event.get('provider')}:{event.get('id')}"


# ── match stage / round helpers ───────────────────────────────────────────────
_GROUP_RE = re.compile(
    r"\bgroup\s+(?!(?:stage|stages)\b)([a-z0-9]{1,3})\b", re.I
)
_LEG_RE = re.compile(r"\b(1st|2nd|first|second)\s+leg\b", re.I)

# Competitions that use a group stage and where providers only send a round
# number (the CAF cups are the ones the owner follows).
_GROUP_STAGE_LEAGUES = (
    "caf champions league",
    "caf confederation cup",
    "copa libertadores",
    "copa sudamericana",
    "africa cup of nations",
    "afcon",
    "fifa world cup",
    "world cup",
    "concacaf champions",
    "gulf cup",
    "arab cup",
)

_STAGE_ALIASES = {
    "group stage": "Group Stage",
    "group stages": "Group Stage",
    "league phase": "League Phase",
    "league stage": "League Stage",
    "round of 128": "Round of 128",
    "round of 64": "Round of 64",
    "round of 32": "Round of 32",
    "round of 16": "Round of 16",
    "last 16": "Round of 16",
    "last 32": "Round of 32",
    "last 64": "Round of 64",
    "quarterfinal": "Quarter-final",
    "quarterfinals": "Quarter-final",
    "quarter final": "Quarter-final",
    "quarter finals": "Quarter-final",
    "semi final": "Semi-final",
    "semi finals": "Semi-final",
    "semifinal": "Semi-final",
    "semifinals": "Semi-final",
    "final": "Final",
    "final match": "Final",
    "championship match": "Final",
    "third place": "Third-place match",
    "third place match": "Third-place match",
    "3rd place": "Third-place match",
    "3rd place match": "Third-place match",
    "knockout round playoff": "Knockout Play-off",
    "knockout round playoffs": "Knockout Play-offs",
    "playoff": "Play-offs",
    "playoffs": "Play-offs",
    "play off": "Play-offs",
    "play offs": "Play-offs",
}

_KNOCKOUT_STAGES = {
    "Final",
    "Semi-final",
    "Quarter-final",
    "Round of 16",
    "Round of 32",
    "Round of 64",
    "Round of 128",
    "Third-place match",
}


def _clean_text(value: Any) -> str | None:
    """Trim and collapse whitespace; empty strings become None."""
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text or None


def _parse_group(value: Any) -> str | None:
    """Pull 'Group B' out of a raw group string such as a long ESPN name."""
    text = _clean_text(value)
    if not text:
        return None
    match = _GROUP_RE.search(text)
    if not match:
        return None
    return f"Group {match.group(1).strip().upper()}"


def _normalise_stage(value: Any) -> str | None:
    """Turn provider stage/round text into one clean label (or None)."""
    raw = _clean_text(value)
    if not raw:
        return None
    key = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
    if not key:
        return None
    if "," in key:
        tail = key.rsplit(",", 1)[-1].strip()
        if tail:
            key = tail
    if key in _STAGE_ALIASES:
        return _STAGE_ALIASES[key]
    match = re.fullmatch(r"round of (\d+)", key)
    if match:
        return f"Round of {match.group(1)}"
    match = re.fullmatch(r"(?:matchday|round|week)\s+(\d+)", key)
    if match:
        return f"Round {match.group(1)}"
    if "quarter" in key and "final" in key:
        return "Quarter-final"
    if "semi" in key and "final" in key:
        return "Semi-final"
    if key == "final" or (
        key.endswith(" final")
        and "quarter" not in key
        and "semi" not in key
    ):
        return "Final"
    if "group stage" in key:
        return "Group Stage"
    if "preliminary round" in key or "qualifying round" in key:
        return raw.title()
    if any(
        word in key
        for word in ("playoff", "play off", "knockout", "wild card")
    ):
        return raw.title()
    return None


def _extract_leg(notes: Any) -> str | None:
    """'1st Leg' / '2nd Leg' from ESPN event notes, when present."""
    for note in notes or []:
        if not isinstance(note, dict):
            continue
        for key in ("headline", "text"):
            text = _clean_text(note.get(key))
            if not text:
                continue
            match = _LEG_RE.search(text)
            if match:
                first = match.group(1).lower() in {"1st", "first"}
                return "1st Leg" if first else "2nd Leg"
    return None


def _is_group_competition(league: str | None) -> bool:
    key = (league or "").lower()
    return any(name in key for name in _GROUP_STAGE_LEAGUES)


def format_match_stage(
    *,
    league: str | None,
    round_value: Any = None,
    group: Any = None,
    season_type: Any = None,
    week: Any = None,
    notes: Any = None,
) -> tuple[str | None, str | None]:
    """Return ``(stage_line, kind)`` for a fixture.

    Examples: ``Round 17`` (league), ``Group Stage · Group B · Matchday 3``
    (group stage), ``Semi-final · 2nd Leg`` or ``Final`` (knockout).
    ``stage_line`` is None when the provider gives no stage information.
    """
    round_text = _clean_text(round_value)
    round_num: int | None = None
    if round_text and round_text.isdigit():
        number = int(round_text)
        round_num = number if number > 0 else None
        round_text = None
    week_text = _clean_text(week)
    if round_num is None and week_text and week_text.isdigit():
        number = int(week_text)
        round_num = number if number > 0 else None

    stage = _normalise_stage(season_type)
    group_label = _parse_group(group) or _parse_group(season_type)
    notes = notes or []
    if group_label is None:
        for note in notes:
            if isinstance(note, dict):
                group_label = _parse_group(
                    note.get("headline")
                ) or _parse_group(note.get("text"))
                if group_label:
                    break
    if stage is None and round_text:
        stage = _normalise_stage(round_text)
    if stage is None:
        for note in notes:
            if isinstance(note, dict):
                candidate = _normalise_stage(note.get("headline"))
                if candidate and candidate != "Group Stage":
                    stage = candidate
                    break
    leg = _extract_leg(notes)

    if stage == "Group Stage" or (stage is None and group_label):
        parts = ["Group Stage"]
        if group_label:
            parts.append(group_label)
        if round_num:
            parts.append(f"Matchday {round_num}")
        return " · ".join(parts), "group"

    if stage in _KNOCKOUT_STAGES:
        parts = [stage]
        if leg:
            parts.append(leg)
        return " · ".join(parts), "knockout"

    if stage:
        parts = [stage]
        if round_num:
            parts.append(f"Matchday {round_num}")
        if leg:
            parts.append(leg)
        lowered = stage.lower()
        kind = (
            "knockout"
            if "final" in lowered or "round of" in lowered
            else "cup"
        )
        return " · ".join(parts), kind

    if round_num:
        if _is_group_competition(league):
            parts = ["Group Stage"]
            if group_label:
                parts.append(group_label)
            parts.append(f"Matchday {round_num}")
            return " · ".join(parts), "group"
        parts = [f"Round {round_num}"]
        if leg:
            parts.append(leg)
        return " · ".join(parts), "league"

    if leg:
        return leg, "cup"
    return None, None


def event_is_over(event: dict[str, Any]) -> bool:
    """Whether this fixture is over: a finished status, or kickoff long ago.

    Both APIs keep returning today's fixture for a while after full time, so the
    snapshot has to decide for itself instead of trusting the ordering.
    """
    status = str(event.get("status") or "").strip().lower()
    if status in FINISHED_STATUSES:
        return True
    start = event.get("start")
    if not isinstance(start, datetime):
        return False
    return (datetime.now(UTC) - start).total_seconds() > MATCH_OVER_AFTER


# ── normalization ──────────────────────────────────────────────────────────────
def parse_tsdb_event(event: dict[str, Any]) -> dict[str, Any]:
    """Normalize one TheSportsDB event."""
    start = _parse_dt(event.get("strTimestamp"))
    if start is None and event.get("dateEvent"):
        start = _parse_dt(
            f"{event['dateEvent']}T{event.get('strTime') or '00:00:00'}"
        )
    round_value = _clean_text(event.get("intRound"))
    group_raw = _clean_text(event.get("strGroup"))
    stage, stage_kind = format_match_stage(
        league=event.get("strLeague"),
        round_value=round_value,
        group=group_raw,
        season_type=group_raw,
    )
    return {
        "provider": PROVIDER_THESPORTSDB,
        "id": str(event.get("idEvent") or ""),
        "name": event.get("strEvent") or "Unknown match",
        "start": start,
        "date": event.get("dateEvent"),
        "time": event.get("strTime"),
        "sport": event.get("strSport"),
        "league": event.get("strLeague"),
        "league_badge": event.get("strLeagueBadge"),
        "season": event.get("strSeason"),
        "round": round_value,
        "group": _parse_group(group_raw),
        "stage": stage,
        "stage_kind": stage_kind,
        "home_team": event.get("strHomeTeam"),
        "away_team": event.get("strAwayTeam"),
        "home_id": event.get("idHomeTeam"),
        "away_id": event.get("idAwayTeam"),
        "home_score": _as_int(event.get("intHomeScore")),
        "away_score": _as_int(event.get("intAwayScore")),
        "status": event.get("strStatus"),
        "venue": event.get("strVenue"),
        "city": event.get("strCity"),
        "country": event.get("strCountry"),
        "badge": event.get("strThumb") or event.get("strEventThumb"),
        "home_badge": event.get("strHomeTeamBadge"),
        "away_badge": event.get("strAwayTeamBadge"),
        "postponed": event.get("strPostponed"),
    }


def parse_espn_event(
    event: dict[str, Any],
    *,
    sport: str | None = None,
    league: str | None = None,
    group_hint: str | None = None,
) -> dict[str, Any]:
    """Normalize one ESPN event from a team schedule."""
    comp = (event.get("competitions") or [{}])[0]
    competitors = comp.get("competitors") or []

    def pick(side: str) -> dict[str, Any]:
        return next(
            (c for c in competitors if c.get("homeAway") == side),
            {},
        )

    home, away = pick("home"), pick("away")

    def team_of(side_event: dict[str, Any]) -> dict[str, Any]:
        return side_event.get("team") or {}

    def logo(side_event: dict[str, Any]) -> str | None:
        team = team_of(side_event)
        if team.get("logo"):
            return team["logo"]
        logos = team.get("logos") or []
        return logos[0].get("href") if logos else None

    status_type = (event.get("status") or {}).get("type") or {}
    venue = comp.get("venue") or {}
    address = venue.get("address") or {}
    season = (event.get("season") or {}).get("displayName")
    league_name = (
        league
        or (event.get("seasonType") or {}).get("name")
        or (event.get("season") or {}).get("displayName")
    )

    start = _parse_dt(event.get("date") or comp.get("date"))
    home_score = _as_int(home.get("score"))
    away_score = _as_int(away.get("score"))
    status = status_type.get("description") or status_type.get("detail")
    if not status and home_score is not None and away_score is not None:
        status = "Final"

    season_type = event.get("seasonType") or {}
    season_type_name = season_type.get("name") or season_type.get("abbreviation")
    week = event.get("week") or comp.get("week") or {}
    week_value = week.get("number") if isinstance(week, dict) else week
    notes = comp.get("notes") or []
    headline = next(
        (
            n.get("headline")
            for n in notes
            if isinstance(n, dict) and n.get("headline")
        ),
        None,
    )
    round_value = week_value if week_value not in (None, "") else headline
    group_raw = (
        group_hint
        or (comp.get("group") or {}).get("name")
        or (comp.get("groups") or {}).get("name")
    )
    stage, stage_kind = format_match_stage(
        league=league_name,
        round_value=round_value,
        group=group_raw,
        season_type=season_type_name,
        week=week_value,
        notes=notes,
    )

    return {
        "provider": PROVIDER_ESPN,
        "id": str(event.get("id") or comp.get("id") or ""),
        "name": event.get("name") or "Unknown match",
        "start": start,
        "date": start.date().isoformat() if start else None,
        "time": start.strftime("%H:%M:%S") if start else None,
        "sport": sport,
        "league": league_name,
        "league_badge": None,
        "season": season,
        "round": _clean_text(round_value),
        "group": _parse_group(group_raw),
        "stage": stage,
        "stage_kind": stage_kind,
        "home_team": team_of(home).get("displayName"),
        "away_team": team_of(away).get("displayName"),
        "home_id": str(team_of(home).get("id") or "") or None,
        "away_id": str(team_of(away).get("id") or "") or None,
        "home_score": home_score,
        "away_score": away_score,
        "status": status,
        # ESPN sends a running clock ("63:45") and a short detail ("63'");
        # the card uses them for an exact live minute when they exist.
        "clock": status_type.get("displayClock"),
        "status_detail": status_type.get("detail") or status_type.get("shortDetail"),
        "venue": venue.get("fullName"),
        "city": address.get("city"),
        "country": address.get("country"),
        "badge": (comp.get("image") or {}).get("href") if comp.get("image") else None,
        "home_badge": logo(home),
        "away_badge": logo(away),
        "postponed": "yes" if status_type.get("name") == "STATUS_POSTPONED" else None,
    }


# ── HTTP ───────────────────────────────────────────────────────────────────────
async def _get_json(
    session: aiohttp.ClientSession,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    label: str,
) -> Any:
    """GET a JSON document, turning every failure into a ProviderError."""
    try:
        async with session.get(
            url,
            params=params,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        ) as response:
            text = await response.text()
            if response.status == 403 and "permanently disabled" in text.lower():
                raise ProviderError(
                    f"{label} rejected the API key (the old free key is dead — "
                    "use the key 123 or add a premium key in the options)"
                )
            if response.status == 429:
                raise ProviderError(f"{label} rate limit reached (HTTP 429)")
            if response.status >= 400:
                snippet = " ".join(text.split())[:160]
                raise ProviderError(f"{label} HTTP {response.status}: {snippet}")
            try:
                return json.loads(text)
            except json.JSONDecodeError as err:
                raise ProviderError(
                    f"{label} answered with something that is not JSON"
                ) from err
    except TimeoutError as err:
        raise ProviderError(f"{label} timed out") from err
    except aiohttp.ClientError as err:
        raise ProviderError(f"{label} unreachable: {err}") from err


# ── TheSportsDB ────────────────────────────────────────────────────────────────
class TheSportsDBProvider:
    """Primary provider — rich match metadata."""

    key = PROVIDER_THESPORTSDB
    label = "TheSportsDB"

    def __init__(self, session: aiohttp.ClientSession, api_key: str | None) -> None:
        self._session = session
        self._api_key = (api_key or DEFAULT_API_KEY).strip() or DEFAULT_API_KEY

    def _url(self, endpoint: str) -> str:
        return f"{TSDB_BASE}/{quote(self._api_key, safe='')}/{endpoint}"

    async def search(self, query: str) -> list[dict[str, Any]]:
        """Search teams by name."""
        data = await _get_json(
            self._session,
            self._url(TSDB_SEARCH),
            params={"t": query},
            label=self.label,
        )
        teams = (data or {}).get("teams") or []
        results: list[dict[str, Any]] = []
        for team in teams:
            team_id = str(team.get("idTeam") or "")
            if not team_id:
                continue
            results.append(
                {
                    "provider": self.key,
                    "team_id": team_id,
                    "team_name": team.get("strTeam") or "Unknown team",
                    "sport": team.get("strSport"),
                    "league": team.get("strLeague"),
                    "badge": team.get("strTeamBadge") or team.get("strBadge"),
                    "subtitle": team.get("strLeague")
                    or team.get("strCountry")
                    or team.get("strSport"),
                }
            )
        return results

    async def team_snapshot(self, team: dict[str, Any]) -> dict[str, Any]:
        """Next + recent events for one team."""
        team_id = str(team["team_id"])
        next_data, last_data = await asyncio.gather(
            _get_json(
                self._session,
                self._url(TSDB_NEXT),
                params={"id": team_id},
                label=self.label,
            ),
            _get_json(
                self._session,
                self._url(TSDB_LAST),
                params={"id": team_id},
                label=self.label,
            ),
            return_exceptions=True,
        )

        errors: list[str] = []
        upcoming: list[dict[str, Any]] = []
        recent: list[dict[str, Any]] = []

        if isinstance(next_data, Exception):
            errors.append(str(next_data))
        else:
            upcoming = [
                parse_tsdb_event(ev)
                for ev in ((next_data or {}).get("events") or [])
                if ev
            ]

        if isinstance(last_data, Exception):
            errors.append(str(last_data))
        else:
            recent = [
                parse_tsdb_event(ev)
                for ev in ((last_data or {}).get("results") or [])
                if ev
            ]

        # both endpoints usually fail for the same reason (bad key, outage) —
        # report each distinct cause once instead of twice
        errors = list(dict.fromkeys(errors))
        if not upcoming and not recent and errors:
            raise ProviderError("; ".join(errors))
        if errors:
            _LOGGER.debug("TheSportsDB partial failure: %s", errors)

        # A finished match must never come back as "next" — TheSportsDB keeps
        # listing today's fixture after full time. It belongs in the results.
        just_finished = [e for e in upcoming if event_is_over(e)]
        if just_finished:
            recent.extend(just_finished)
            upcoming = [e for e in upcoming if not event_is_over(e)]

        upcoming.sort(key=lambda e: e["start"] or datetime.max.replace(tzinfo=UTC))
        recent.sort(key=lambda e: e["start"] or datetime.min.replace(tzinfo=UTC))

        return {
            "team": team,
            "next": next((e for e in upcoming if e["start"]), None),
            "last": recent[-1] if recent else None,
            "upcoming": [e for e in upcoming if e["start"]][:10],
        }

    async def check_key(self) -> bool:
        """Cheap probe used by the options flow."""
        await self.search("Arsenal")
        return True


# ── ESPN ───────────────────────────────────────────────────────────────────────
class EspnProvider:
    """Keyless fallback — the public ESPN site API."""

    key = PROVIDER_ESPN
    label = "ESPN"

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session

    async def search(self, query: str) -> list[dict[str, Any]]:
        """Search teams by name across every sport ESPN covers."""
        data = await _get_json(
            self._session,
            ESPN_SEARCH,
            params={"query": query, "limit": "15", "type": "team"},
            label=self.label,
        )
        results: list[dict[str, Any]] = []
        for block in (data or {}).get("results") or []:
            if block.get("type") != "team":
                continue
            for item in block.get("contents") or []:
                if item.get("type") != "team":
                    continue
                team_id = self._team_id(item)
                sport = item.get("sport")
                league = item.get("defaultLeagueSlug")
                if not team_id or not sport or not league:
                    continue
                results.append(
                    {
                        "provider": self.key,
                        "team_id": team_id,
                        "team_name": item.get("displayName") or "Unknown team",
                        "sport": sport,
                        "league": league,
                        "league_name": item.get("subtitle"),
                        "badge": (item.get("image") or {}).get("default"),
                        "subtitle": " · ".join(
                            part
                            for part in (item.get("subtitle"), item.get("sport", "").title())
                            if part
                        ),
                    }
                )
        return results

    @staticmethod
    def _team_id(item: dict[str, Any]) -> str | None:
        uid = str(item.get("uid") or "")
        if "~t:" in uid:
            return uid.rsplit("~t:", 1)[1]
        return str(item.get("id") or "") or None

    async def team_snapshot(self, team: dict[str, Any]) -> dict[str, Any]:
        """Next fixture plus the team's recent results.

        The schedule endpoint only carries *completed* games for some sports
        (soccer, for one), so the next fixture comes from the team endpoint's
        ``nextEvent`` and the schedule only supplies the results.
        """
        sport = team.get("sport")
        league = team.get("league")
        team_id = str(team["team_id"])
        if not sport or not league:
            raise ProviderError("ESPN needs the sport and league for this team")

        base = f"{ESPN_SITE}/{sport}/{league}/teams/{team_id}"
        league_label = team.get("league_name") or league

        team_data, schedule_data = await asyncio.gather(
            _get_json(self._session, base, label=self.label),
            _get_json(
                self._session,
                f"{base}/schedule",
                label=self.label,
            ),
            return_exceptions=True,
        )

        if isinstance(team_data, Exception) and isinstance(schedule_data, Exception):
            raise ProviderError(f"ESPN unreachable: {team_data}")

        upcoming: dict[str, dict[str, Any]] = {}
        finished: list[dict[str, Any]] = []

        # 1 · the next fixture (small payload, always current)
        if not isinstance(team_data, Exception):
            profile = (team_data or {}).get("team") or {}
            next_events = profile.get("nextEvent") or []
            if isinstance(next_events, dict):
                next_events = [next_events]
            group_hints: dict[str, str] = {}
            if any(
                "group"
                in str((raw.get("seasonType") or {}).get("name") or "").lower()
                for raw in next_events
            ):
                group_hints = await self._scoreboard_groups(
                    sport, league, next_events
                )
            for raw in next_events:
                parsed = parse_espn_event(
                    raw,
                    sport=sport,
                    league=league_label,
                    group_hint=group_hints.get(str(raw.get("id") or "")),
                )
                if parsed["start"]:
                    upcoming[parsed["id"] or parsed["name"]] = parsed

            record = profile.get("standingSummary")
            if record:
                team = {**team, "standing": record}
            summary = ((profile.get("record") or {}).get("items") or [{}])[0].get(
                "summary"
            )
            if summary:
                team = {**team, "record": summary}

        # 2 · the season schedule (results, plus any future games it carries)
        if not isinstance(schedule_data, Exception):
            for raw in (schedule_data or {}).get("events") or []:
                parsed = parse_espn_event(raw, sport=sport, league=league_label)
                start = parsed["start"]
                if not start:
                    continue
                if not event_is_over(parsed):
                    upcoming.setdefault(parsed["id"] or parsed["name"], parsed)
                else:
                    finished.append(parsed)

        if not upcoming and not finished:
            raise ProviderError(
                f"ESPN returned no fixtures for {team.get('team_name')}"
            )

        ordered_upcoming = sorted(upcoming.values(), key=lambda e: e["start"])
        finished.sort(key=lambda e: e["start"])

        return {
            "team": team,
            "next": ordered_upcoming[0] if ordered_upcoming else None,
            "last": finished[-1] if finished else None,
            "upcoming": ordered_upcoming[:10],
        }

    async def _scoreboard_groups(
        self, sport: str, league: str, events: list[dict[str, Any]]
    ) -> dict[str, str]:
        """Map event id -> group name from ESPN's scoreboard.

        A team's nextEvent says "Group Stage" in seasonType but often has no
        group letter. The scoreboard for that date carries the group name
        (for example "2026-27 CAF Champions League - Group B").
        """
        out: dict[str, str] = {}
        dates = {
            str(raw.get("date") or "")[:10].replace("-", "")
            for raw in events
            if raw.get("date")
        }
        for day in sorted(day for day in dates if day):
            try:
                data = await _get_json(
                    self._session,
                    f"{ESPN_SITE}/{sport}/{league}/scoreboard",
                    params={"dates": day},
                    label=self.label,
                )
            except ProviderError:
                continue
            for event in (data or {}).get("events") or []:
                comp = (event.get("competitions") or [{}])[0]
                group = (
                    (comp.get("group") or {}).get("name")
                    or (comp.get("groups") or {}).get("name")
                )
                event_id = str(event.get("id") or "")
                if group and event_id:
                    out[event_id] = group
        return out

    async def check_key(self) -> bool:
        await self.search("Arsenal")
        return True
