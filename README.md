<div align="center">

# ⚽ My Team

**A lightweight Home Assistant integration for tracking your favorite
football teams and their upcoming matches.**

Powered by [TheSportsDB](https://www.thesportsdb.com/) · Native HA entities · Config-flow setup

![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5?logo=home-assistant&logoColor=white)
![Release](https://img.shields.io/github/v/release/Mkhimer69/My-Team)
![Version](https://img.shields.io/badge/version-0.7.0-blue)
![Stars](https://img.shields.io/github/stars/Mkhimer69/My-Team?style=flat)
![License](https://img.shields.io/badge/license-MIT-green)

<img src="assets/matchday-cards.png" alt="My Team match-day dashboard" width="480">

</div>

---

Fixtures, kickoff times, venues and badges for **any team** — Al Ahly, Zamalek,
Liverpool, Barcelona, Trabzonspor… — straight into your dashboards, TV overlays
and match-day automations. No YAML required.

## ✨ Features
- ⚽ Track **multiple teams**, each with its own entities
- 🔎 Team search built into the config flow
- 📅 Next upcoming match, auto-advancing the moment a match is over
- 🎴 Dashboard card shows the next kickoff, the **live score and match minute**,
  and keeps the **last finished result** on screen until a new fixture appears
- 🔁 **Second source fills a missing fixture.** If TheSportsDB lists only a
  finished game (league break, or a cup match it does not carry) the next match
  comes from ESPN instead of showing “No upcoming match”
- 🟢🔚 Match state (`scheduled` / `live` / `finished`) and the score — a kickoff
  in the past alone is never shown as LIVE
- 🕒 Kickoff time as a native **timestamp sensor** (automation-ready)
- 🌍 All times converted to your Home Assistant timezone
- 🏟️ Venue, city, league, season & match status
- 📊 **Match stage line** — league round (`Round 16`), group stage (`Group Stage · Group B · Matchday 3`) or knockout round (`Semi-final · 2nd Leg`, `Final`) so dashboards and TV notifications tell the full story
- 🖼️ League + team **badge URLs** for rich dashboards & notification artwork
- 🔄 Automatic refresh every 3 hours
- 🧩 HACS compatible

## 📦 Installation

### HACS (recommended)
1. HACS → **Integrations** → ⋮ menu → **Custom repositories**
2. Add `https://github.com/Mkhimer69/My-Team` — category: **Integration**
3. Install **My Team** → restart Home Assistant
4. **Settings → Devices & Services → Add Integration → My Team**

[![Open your Home Assistant instance and set up My Team](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sports_team_tracker)

### Manual
Copy the integration folder into your configuration directory, then restart:

```text
/config
└── custom_components
    └── sports_team_tracker
        ├── __init__.py
        ├── config_flow.py
        ├── const.py
        ├── coordinator.py
        ├── manifest.json
        ├── sensor.py
        ├── strings.json
        └── translations / en.json
```

> `sports_team_tracker` is the internal HA domain — the user-facing name is **My Team**.

## 🃏 Add the card

My Team ships its own match card — **no Mushroom, no card-mod, no YAML template
to copy.**

1. Edit a dashboard → **Add card** → search **My Team Match**
2. Pick that team's `Next match` sensor
3. Save — badge, fixture, kickoff and countdown update themselves

The integration serves the card at `/sports_team_tracker/sports-team-card.js`
and registers it as a dashboard resource the first time it loads. On a
YAML-mode dashboard, add that URL yourself as a **JavaScript module**
(Settings → Dashboards → ⋮ → Resources).

```yaml
type: custom:sports-team-card
entity: sensor.zamalek_next_match_2
accent: "#43a047"      # optional left border colour
show_venue: true       # optional
show_last_result: true # optional, keep the last result when no fixture is listed
```

It shows the league and team badges, the match stage (for example `Round 16`
or `Group Stage · Group B`), `Home vs Away`, **Today / Tomorrow / weekday
· kickoff · in 2d 4h**, and switches to **🔴 LIVE 63' · 2–1** while the match is on,
with a thin progress bar and your team's name in the accent colour. The minute
comes from the provider clock when it sends one (ESPN does), otherwise it is
counted from kickoff with the half-time break added; **HT** shows at the break.
When no next fixture is listed yet, the card keeps the **last finished result**
with its score and **FT** badge — so a team never shows an empty card. A kickoff
in the past alone is no longer treated as a live match. Tap opens the sensor.

<details>
<summary><b>Prefer the Mushroom version?</b></summary>

The screenshot at the top is a stack of Mushroom template cards with card-mod.
That still works — see [Match-Day Cards](#-match-day-cards-mushroom--card-mod) —
but the shipped card needs neither frontend HACS install.

</details>

## ⚙️ Configuration
No YAML — full config flow. Enter a team name, pick it from the search results,
done. Repeat for as many teams as you like.

## 📡 Sensors

Each tracked team creates **two sensors**:

### ⚽ Next Match — `sensor.al_ahly_next_match`
State: `Al Ahly vs Smouha`

| Attribute | Description |
|---|---|
| `home_team` / `away_team` | Team names |
| `league` / `season` | Competition info |
| `round` / `group` | Raw round number and group label when the provider sends them |
| `stage` | One-line match stage: `Round 16`, `Group Stage · Group B · Matchday 3`, `Semi-final · 2nd Leg`, `Final` (empty when the source has no stage data) |
| `date` / `api_time_utc` / `local_time` | Kickoff details |
| `venue` / `city` / `country` | Where |
| `status` / `postponed` | Raw provider status |
| `next_match_provider` / `event_provider` | Which source supplied this match |
| `match_state` | `scheduled` / `live` / `finished` (provider status first, 3 h clock fallback) |
| `home_score` / `away_score` | Final score once the match is over |
| `league_badge` / `home_team_badge` / `away_team_badge` | Artwork URLs |
| `event_id` / `home_team_id` / `away_team_id` | IDs |

### 🕒 Match Time — `sensor.al_ahly_match_time`
State: `2026-09-03T17:00:00+00:00` — device class **timestamp**, perfect for
time-based triggers (`trigger: time / at: sensor.al_ahly_match_time`), countdowns
and match-day automations.

## 🎨 Match-Day Cards (Mushroom + card-mod)

The screenshot above is a **vertical stack of Mushroom template cards** — one per
team, color-coded, with a live countdown that switches to **🔴 LIVE NOW** while
the match is on and to **Full time** once it is over.

**Prerequisites** (HACS → **Frontend**):
- [Mushroom](https://github.com/piitaya/lovelace-mushroom)
- [card-mod](https://github.com/thomasloven/lovelace-card-mod)

**How it works:**
- `picture:` pulls the **league badge** from the sensor attributes
- `primary:` = `home_team vs away_team`
- `secondary:` computes `match_time − now()` → renders **Today / Tomorrow / weekday**,
  the kickoff hour, and a live `Xd Xh Xm` countdown; **`match_state` = LIVE /
  Full time**, so a finished match stops claiming to be live
- `card_mod` adds the colored left border — pick one accent color per team

**Template** (duplicate the block per team — change the entity and accent color):

```yaml
type: vertical-stack
cards:
  - type: custom:mushroom-template-card
    picture: "{{ state_attr('sensor.zamalek_next_match_2','league_badge') or '' }}"
    primary: >-
      {{ state_attr('sensor.zamalek_next_match_2','home_team') or '—' }} vs
      {{ state_attr('sensor.zamalek_next_match_2','away_team') or '' }}
    secondary: >-
      {% set d = state_attr('sensor.zamalek_next_match_2','date') %}
      {% set t = state_attr('sensor.zamalek_next_match_2','local_time') %}
      {% set ts = as_timestamp((d or '1970-01-01') ~ 'T' ~ (t or '00:00:00'), 0) %}
      {% set diff = ts - as_timestamp(now()) %}
      {% set phase = state_attr('sensor.zamalek_next_match_2', 'match_state') %}
      {% if states('sensor.zamalek_next_match_2') in ['unknown','unavailable'] %}
        no data
      {% elif phase == 'live' or (not phase and -10800 < diff < 0) %}
        🔴 LIVE NOW
      {% elif phase == 'finished' or diff < 0 %}
        Full time
      {% else %}
        {{ 'Today' if diff < 86400 else 'Tomorrow' if diff < 172800
           else ts | timestamp_custom('%a %d %b') }} · {{ (t or '')[:5] }}
        · in {{ (diff // 86400) | int }}d {{ ((diff % 86400) // 3600) | int }}h
        {{ ((diff % 3600) // 60) | int }}m
      {% endif %}
    tap_action:
      action: more-info
      entity: sensor.zamalek_next_match_2
    card_mod:
      style: |
        ha-card { border-left: 3px solid #b71c1c; border-radius: 12px; }

  - type: custom:mushroom-template-card
    picture: "{{ state_attr('sensor.barcelona_next_match','league_badge') or '' }}"
    primary: >-
      {{ state_attr('sensor.barcelona_next_match','home_team') or '—' }} vs
      {{ state_attr('sensor.barcelona_next_match','away_team') or '' }}
    secondary: >-
      {% set d = state_attr('sensor.barcelona_next_match','date') %}
      {% set t = state_attr('sensor.barcelona_next_match','local_time') %}
      {% set ts = as_timestamp((d or '1970-01-01') ~ 'T' ~ (t or '00:00:00'), 0) %}
      {% set diff = ts - as_timestamp(now()) %}
      {% set phase = state_attr('sensor.barcelona_next_match', 'match_state') %}
      {% if states('sensor.barcelona_next_match') in ['unknown','unavailable'] %}
        no data
      {% elif phase == 'live' or (not phase and -10800 < diff < 0) %}
        🔴 LIVE NOW
      {% elif phase == 'finished' or diff < 0 %}
        Full time
      {% else %}
        {{ 'Today' if diff < 86400 else 'Tomorrow' if diff < 172800
           else ts | timestamp_custom('%a %d %b') }} · {{ (t or '')[:5] }}
        · in {{ (diff // 86400) | int }}d {{ ((diff % 86400) // 3600) | int }}h
        {{ ((diff % 3600) // 60) | int }}m
      {% endif %}
    tap_action:
      action: more-info
      entity: sensor.barcelona_next_match
    card_mod:
      style: |
        ha-card { border-left: 3px solid #1e88e5; border-radius: 12px; }
```

<details>
<summary><b>🖥️ Alternative: pure Markdown card (no HACS frontend needed)</b></summary>

```yaml
type: markdown
content: >
  {% set sensors = [
  'sensor.al_ahly_next_match',
  'sensor.barcelona_next_match',
  'sensor.liverpool_next_match',
  'sensor.zamalek_next_match_2'
  ] %}
  {% for sensor in sensors %}
  {% if states(sensor) != 'unknown' and state_attr(sensor, 'home_team') != None %}
  <div align="center">
  <img src="{{ state_attr(sensor, 'league_badge') }}" height="52">
  <br><sub>{{ state_attr(sensor, 'league') }}</sub>
  </div>
  <table width="100%">
  <tr>
  <td width="40%" align="center">
  <img src="{{ state_attr(sensor, 'home_team_badge') }}" height="60">
  <br><b>{{ state_attr(sensor, 'home_team') }}</b>
  </td>
  <td width="20%" align="center">
  <h2>{{ state_attr(sensor, 'local_time')[:5] }}</h2>
  <sub>{{ as_timestamp(strptime(state_attr(sensor, 'date'), '%Y-%m-%d', now())) | timestamp_custom('%d %b') }}</sub>
  </td>
  <td width="40%" align="center">
  <img src="{{ state_attr(sensor, 'away_team_badge') }}" height="60">
  <br><b>{{ state_attr(sensor, 'away_team') }}</b>
  </td>
  </tr>
  </table>
  {% if not loop.last %}<hr>{% endif %}
  {% endif %}
  {% endfor %}
```
</details>

## 🤖 Automations

**Kickoff notification**
```yaml
triggers:
- trigger: time
  at: sensor.zamalek_match_time
actions:
- action: notify.mobile_app_your_phone
  data:
    title: "⚽ Match Started"
    message: >
      {{ state_attr('sensor.zamalek_next_match', 'home_team') }} vs
      {{ state_attr('sensor.zamalek_next_match', 'away_team') }}
```

**TV overlay with artwork** (works great with Android TV / Fire TV notifications)
```yaml
action: notify.android_tv_fire_tv
data:
  title: "⚽ Match Center"
  message: >
    🏆 {{ state_attr('sensor.al_ahly_next_match', 'league') }}
    {% if state_attr('sensor.al_ahly_next_match', 'stage') %}📊 {{ state_attr('sensor.al_ahly_next_match', 'stage') }}
    {% endif %}🏠 {{ state_attr('sensor.al_ahly_next_match', 'home_team') }} ⚔️
    ✈️ {{ state_attr('sensor.al_ahly_next_match', 'away_team') }}
    🕒 {{ state_attr('sensor.al_ahly_next_match', 'local_time')[:5] }}
  data:
    image: "{{ state_attr('sensor.al_ahly_next_match', 'league_badge') }}"
```

## 🔄 Data Updates
Fixtures refresh every **3 hours** (faster near kickoff); when a match ends, the
integration automatically advances to the next fixture. When one source has no
upcoming game, the other source is asked for it. All football data is provided by
[TheSportsDB](https://www.thesportsdb.com/) — check their site for API terms.

## 🐛 Troubleshooting

| Problem | Fix |
|---|---|
| Not in HACS | Verify the custom repo URL + **Integration** category, then restart HA |
| Team not found in search | Try the official/common name; results depend on TheSportsDB |
| No upcoming match | Fixture may not be published yet, or upstream API is down. Since 0.5.0 the integration also asks the other source before it gives up |
| Wrong/old match info | Data refreshes every 3 h; leagues do change schedules |
| Missing badges | Artwork comes from TheSportsDB — some teams lack artwork upstream |

## 🧾 Changelog

### 0.7.0
- Sensors: new `stage` and `group` attributes explain the match stage in one line.
  League matches show the round (`Round 16`); group-stage matches show the group
  and matchday when known (`Group Stage · Group B · Matchday 3`); knockout ties
  show the round (`Round of 16`, `Quarter-final`, `Semi-final`, `Final`) plus the
  leg when the provider sends it (`Semi-final · 2nd Leg`).
- Sources: TheSportsDB `intRound` / `strGroup`; ESPN `seasonType`, `week`,
  event notes and group. For ESPN group-stage fixtures the group letter is read
  from the match scoreboard when the next-event payload omits it.
- Card: shows the stage line under the league name.
- Notifications: add `{% if state_attr(info, 'stage') %}📊 {{ state_attr(info, 'stage') }}{% endif %}`
  as an extra line in your match template.

### 0.6.0
- Card: shows the live score, the match minute and a progress bar during a match.
- Card: keeps the last finished result (score, **FT**, win/draw/loss colour) when
  no next fixture is listed, instead of an empty card.
- Sensors: `match_clock` and `status_detail` attributes for an exact live minute.

### 0.5.0
- Second source fills a missing next fixture; match state and score exposed.

## ❤️ Contributing
Issues and PRs are welcome. When reporting a bug include: HA version, My Team
version, tracked team, and relevant logs (**remove sensitive data first**).

## ⭐ Support
If My Team is useful in your setup, give it a ⭐ — it helps others find it.

## 📄 License
MIT — © 2026 [Fathy Mkhimer](https://github.com/Mkhimer69)

---

<div align="center">
<b>⚽ My Team</b><br><i>Your teams. Your matches. Your Home Assistant.</i>
</div>
