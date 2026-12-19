/**
 * My Team — match-day card for the My Team integration.
 *
 * Shipped inside the integration: no Mushroom, no card-mod, no YAML template to
 * copy. Add it as `custom:sports-team-card` and pick a team's "Next match"
 * entity. The card then shows, in this order of preference:
 *
 *   1. the next match with a live countdown,
 *   2. the match that is on now, with the live score, the match minute and a
 *      progress bar,
 *   3. the last finished result — kept on the card until a new fixture shows up.
 *
 * The finished result comes from the team's "Last Result" sensor, which the
 * card finds by name (`sensor.<team>_next_match` → `sensor.<team>_last_result`).
 *
 * Config:
 *   entity: sensor.<team>_next_match   (required)
 *   accent: "#43a047"                  (optional border colour; default follows the phase)
 *   show_venue: true                   (optional, default true)
 *   show_last_result: true             (optional, default true)
 */

// A kickoff in the past is not proof of a live match: a game plus half time,
// stoppage, extra time and penalties fits in three hours.
const MATCH_OVER_AFTER_MS = 3 * 60 * 60 * 1000;

// Second half normally starts an hour after kickoff.
const HALF_TIME_END_MIN = 60;

const ACCENT_NEXT = '#43a047';
const ACCENT_LIVE = '#e53935';
const ACCENT_WIN = '#43a047';
const ACCENT_LOSS = '#e53935';
const ACCENT_DRAW = '#fb8c00';

const FINISHED_STATUSES = [
  'ft', 'aet', 'pen', 'pens', 'final', 'finished', 'full time', 'fulltime',
  'match finished', 'after extra time', 'after penalties', 'abandoned',
  'match abandoned', 'cancelled', 'match cancelled', 'awarded',
  'match awarded', 'no result'
];

const LIVE_STATUSES = [
  '1h', '2h', 'ht', 'live', 'in progress', 'inprogress', 'halftime',
  'half time', 'et', 'bt', 'p', 'extra time', 'penalties', '1st half',
  '2nd half', 'first half', 'second half'
];

class SportsTeamCard extends HTMLElement {
  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      id => id.startsWith('sensor.') && id.endsWith('_next_match')
    );
    return { entity: entity || '' };
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error('My Team card: set an entity (a team’s Next match sensor)');
    }
    this._config = {
      show_venue: true,
      show_last_result: true,
      ...config
    };
    this._built = false;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
    this._startTicker();
  }

  getCardSize() {
    return 1;
  }

  connectedCallback() {
    this._startTicker();
  }

  disconnectedCallback() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
  }

  _startTicker() {
    if (this._timer) return;
    // a 10s tick keeps the countdown, the minute and the bar honest
    this._timer = setInterval(() => this._render(), 10000);
  }

  _build() {
    this.attachShadow({ mode: 'open' });
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; }
        ha-card {
          border-left: 4px solid var(--sports-accent, ${ACCENT_NEXT});
          border-radius: 14px;
          padding: 11px 14px 10px;
          cursor: pointer;
          overflow: hidden;
        }
        .top {
          display: flex;
          align-items: center;
          gap: 7px;
          min-height: 18px;
        }
        .league-img {
          width: 17px;
          height: 17px;
          flex: 0 0 17px;
          object-fit: contain;
          border-radius: 3px;
        }
        .league-img.empty { display: none; }
        .league-name {
          flex: 1 1 auto;
          min-width: 0;
          font-size: 11px;
          font-weight: 600;
          letter-spacing: .4px;
          text-transform: uppercase;
          color: var(--secondary-text-color);
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .stage {
          margin-top: 3px;
          font-size: 11.5px;
          font-weight: 600;
          line-height: 1.3;
          color: var(--secondary-text-color);
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .stage.empty { display: none; }
        .chip {
          flex: 0 0 auto;
          display: inline-flex;
          align-items: center;
          gap: 5px;
          padding: 2px 9px;
          border-radius: 999px;
          font-size: 11px;
          font-weight: 700;
          letter-spacing: .2px;
          background: var(--secondary-background-color, rgba(127,127,127,.14));
          color: var(--secondary-text-color);
          white-space: nowrap;
          font-variant-numeric: tabular-nums;
        }
        .chip.live { background: rgba(229,57,53,.14); color: #e53935; }
        .chip.win { background: rgba(67,160,71,.16); color: #2e7d32; }
        .chip.loss { background: rgba(229,57,53,.14); color: #c62828; }
        .chip.draw { background: rgba(255,152,0,.18); color: #ef6c00; }
        .dot {
          width: 7px;
          height: 7px;
          border-radius: 50%;
          background: #e53935;
          animation: pulse 1.6s ease-in-out infinite;
        }
        @keyframes pulse {
          0%, 100% { opacity: 1; transform: scale(1); }
          50% { opacity: .35; transform: scale(.8); }
        }
        .teams {
          display: flex;
          align-items: center;
          gap: 8px;
          margin-top: 7px;
        }
        .team {
          display: flex;
          align-items: center;
          gap: 6px;
          flex: 1 1 0;
          min-width: 0;
        }
        .team.away { justify-content: flex-end; text-align: right; }
        .crest {
          width: 24px;
          height: 24px;
          flex: 0 0 24px;
          object-fit: contain;
        }
        .crest.empty { display: none; }
        .name {
          font-size: 15px;
          font-weight: 600;
          line-height: 1.25;
          color: var(--primary-text-color);
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .team.ours .name {
          color: var(--sports-accent, ${ACCENT_NEXT});
          font-weight: 700;
        }
        .score {
          flex: 0 0 auto;
          min-width: 54px;
          text-align: center;
          font-size: 22px;
          font-weight: 700;
          line-height: 1.1;
          font-variant-numeric: tabular-nums;
          color: var(--primary-text-color);
        }
        .score .vs {
          font-size: 12px;
          font-weight: 600;
          color: var(--secondary-text-color);
        }
        .score .dash { opacity: .45; padding: 0 3px; }
        .live-bar {
          height: 3px;
          margin: 7px 1px 0;
          border-radius: 2px;
          background: var(--secondary-background-color, rgba(127,127,127,.18));
          overflow: hidden;
        }
        .live-bar.empty { display: none; }
        .live-fill {
          height: 100%;
          width: 0;
          border-radius: 2px;
          background: #e53935;
          transition: width .6s ease;
        }
        .foot {
          margin-top: 5px;
          font-size: 11.5px;
          line-height: 1.3;
          color: var(--secondary-text-color);
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
      </style>
      <ha-card>
        <div class="top">
          <img class="league-img empty" alt="" />
          <span class="league-name"></span>
          <span class="chip"></span>
        </div>
        <div class="stage empty"></div>
        <div class="teams">
          <div class="team home"><img class="crest home empty" alt="" /><span class="name home"></span></div>
          <div class="score"></div>
          <div class="team away"><span class="name away"></span><img class="crest away empty" alt="" /></div>
        </div>
        <div class="live-bar empty"><div class="live-fill"></div></div>
        <div class="foot"></div>
      </ha-card>
    `;
    this._built = true;
  }

  _setImage(img, src) {
    if (!img) return;
    if (src) {
      if (img.getAttribute('src') !== src) img.src = src;
      img.classList.remove('empty');
    } else {
      img.removeAttribute('src');
      img.classList.add('empty');
    }
  }

  _render() {
    if (!this._built) this._build();
    if (!this._hass || !this._config) return;

    const root = this.shadowRoot;
    const card = root.querySelector('ha-card');
    const leagueImg = root.querySelector('.league-img');
    const leagueName = root.querySelector('.league-name');
    const stageEl = root.querySelector('.stage');
    const chip = root.querySelector('.chip');
    const home = root.querySelector('.team.home');
    const away = root.querySelector('.team.away');
    const crestHome = root.querySelector('.crest.home');
    const crestAway = root.querySelector('.crest.away');
    const nameHome = root.querySelector('.name.home');
    const nameAway = root.querySelector('.name.away');
    const score = root.querySelector('.score');
    const bar = root.querySelector('.live-bar');
    const fill = root.querySelector('.live-fill');
    const foot = root.querySelector('.foot');

    card.onclick = () => {
      const id = this._shownEntity || this._config.entity;
      this.dispatchEvent(new CustomEvent('hass-more-info', {
        bubbles: true,
        composed: true,
        detail: { entityId: id }
      }));
    };

    const info = this._resolve();

    chip.className = 'chip';
    chip.removeAttribute('title');
    leagueImg.classList.add('empty');
    stageEl.classList.add('empty');
    stageEl.textContent = '';
    stageEl.removeAttribute('title');
    crestHome.classList.add('empty');
    crestAway.classList.add('empty');
    home.classList.remove('ours');
    away.classList.remove('ours');
    bar.classList.add('empty');
    fill.style.width = '0';
    score.innerHTML = '';
    foot.textContent = '';

    if (!info) {
      const raw = this._hass.states[this._config.entity];
      card.style.setProperty('--sports-accent', this._config.accent || ACCENT_NEXT);
      leagueName.textContent = this._config.entity;
      nameHome.textContent = raw ? 'No match' : this._config.entity;
      nameAway.textContent = '';
      foot.textContent = raw ? 'Nothing scheduled yet' : 'entity not found';
      this._shownEntity = this._config.entity;
      return;
    }

    this._shownEntity = info.entity;
    const a = info.event;
    const isFinished = info.phase === 'finished';
    const isLive = info.phase === 'live';
    const outcome = String(a.outcome || '').toUpperCase();

    // A faint colour per phase: red live, green win, red loss, amber draw.
    const accent = this._config.accent
      || (isLive ? ACCENT_LIVE
        : isFinished
          ? (outcome === 'W' ? ACCENT_WIN : outcome === 'L' ? ACCENT_LOSS : ACCENT_DRAW)
          : ACCENT_NEXT);
    card.style.setProperty('--sports-accent', accent);

    leagueName.textContent = a.league || (isFinished ? 'Last match' : 'Next match');
    if (a.stage) {
      stageEl.textContent = a.stage;
      stageEl.title = a.stage;
      stageEl.classList.remove('empty');
    }

    const teamNames = this._teams(a, info.state);
    nameHome.textContent = teamNames.home;
    nameAway.textContent = teamNames.away;
    nameHome.title = teamNames.home;
    nameAway.title = teamNames.away;
    if (a.is_home === true) home.classList.add('ours');
    if (a.is_home === false) away.classList.add('ours');
    this._setImage(crestHome, a.home_team_badge || a.home_badge);
    this._setImage(crestAway, a.away_team_badge || a.away_badge);
    this._setImage(leagueImg, a.league_badge);

    // ── score or kickoff in the middle ─────────────────────────────────────
    const hs = a.home_score;
    const as = a.away_score;
    const hasScore = hs !== null && hs !== undefined && hs !== ''
      && as !== null && as !== undefined && as !== '';
    if (hasScore) {
      score.innerHTML = `<span>${hs}</span><span class="dash">–</span><span>${as}</span>`;
    } else {
      score.innerHTML = '<span class="vs">vs</span>';
    }

    const kickoff = this._kickoff(a);
    const live = this._liveClock(a, kickoff);

    // ── status chip ────────────────────────────────────────────────────────
    if (isLive) {
      chip.classList.add('live');
      chip.innerHTML = `<span class="dot"></span>LIVE${live.label ? ` ${live.label}` : ''}`;
      chip.title = live.exact
        ? 'Live clock from the data provider'
        : 'Match minute estimated from kickoff time';
      if (live.minute !== null) {
        bar.classList.remove('empty');
        fill.style.width = `${Math.min(100, Math.max(2, (live.minute / 90) * 100))}%`;
      }
    } else if (isFinished) {
      if (outcome === 'W') chip.classList.add('win');
      else if (outcome === 'L') chip.classList.add('loss');
      else if (outcome === 'D') chip.classList.add('draw');
      chip.textContent = 'FT';
    } else {
      chip.textContent = this._countdown(kickoff);
    }

    // ── footer ─────────────────────────────────────────────────────────────
    const bits = [];
    if (isFinished) {
      bits.push('Last match');
      bits.push(this._dayMonth(kickoff, a));
      if (this._clock(a)) bits.push(this._clock(a));
    } else if (isLive) {
      bits.push(live.clock ? `Match clock ${live.clock}` : (kickoff ? `Kicked off ${this._clock(a)}` : 'In play'));
    } else {
      bits.push(this._dayWhen(kickoff, a));
      if (this._clock(a)) bits.push(this._clock(a));
    }
    if (this._config.show_venue && a.venue) bits.push(a.venue);
    else if (a.city) bits.push(a.city);
    foot.textContent = bits.filter(Boolean).join(' · ');
    foot.title = foot.textContent;
  }

  /** The state the card should show: live, next, or the last finished result. */
  _resolve() {
    if (!this._hass) return null;
    const next = this._hass.states[this._config.entity];
    if (next) {
      const a = next.attributes || {};
      const unavailable = ['unknown', 'unavailable'].includes(next.state);
      const empty = !a.home_team && !a.away_team && !a.kickoff_local && !a.kickoff_utc;
      if (!unavailable && !empty) {
        const phase = this._phase(this._kickoff(a), a);
        if (phase !== 'finished') {
          return { phase, event: a, state: next, entity: this._config.entity };
        }
      }
    }

    if (!this._config.show_last_result) return null;
    const last = this._lastState();
    if (last) {
      const a = last.attributes || {};
      if (!['unknown', 'unavailable'].includes(last.state)) {
        return { phase: 'finished', event: a, state: last, entity: last.entity_id };
      }
    }
    return null;
  }

  _lastState() {
    if (!this._hass) return null;
    const match = /^(.*?)_next_match(?:_\d+)?$/.exec(this._config.entity);
    const guess = match ? `${match[1]}_last_result` : null;
    if (guess && this._hass.states[guess]) return this._hass.states[guess];

    if (match) {
      const prefix = match[1];
      const id = Object.keys(this._hass.states).find(
        key => key.startsWith(`${prefix}_last_result`)
          || (key.startsWith('sensor.') && key.endsWith('_last_result')
            && key.includes(prefix.split('.').pop()))
      );
      if (id) return this._hass.states[id];
    }
    return null;
  }

  _teams(a, state) {
    let home = a.home_team;
    let away = a.away_team;
    if (!home || !away) {
      const text = String(state && state.state || '');
      const parts = text.split(/\s+vs\s+|\s+\d+\s*[–-]\s*\d+\s+/i);
      if (parts.length >= 2) {
        home = home || parts[0];
        away = away || parts[1];
      }
    }
    return { home: home || '—', away: away || '—' };
  }

  _kickoff(a) {
    // ISO with offset from the integration beats any hand-built string
    for (const iso of [a.kickoff_local, a.kickoff_utc]) {
      if (!iso) continue;
      const parsed = Date.parse(iso);
      if (!Number.isNaN(parsed)) return parsed;
    }
    const date = a.date;
    if (!date) return null;
    const time = (a.local_time || '00:00:00').slice(0, 8);
    const ts = Date.parse(`${date}T${time}`);
    return Number.isNaN(ts) ? null : ts;
  }

  _phase(ts, a) {
    // The integration's own verdict wins; status strings and the clock are the
    // fallback when an older backend does not send it.
    const reported = String(a.match_state || '').toLowerCase();
    if (['finished', 'live', 'scheduled'].includes(reported)) return reported;

    const status = String(a.status || '').trim().toLowerCase();
    if (FINISHED_STATUSES.includes(status)) return 'finished';
    if (LIVE_STATUSES.includes(status)) return 'live';
    if (!ts) return 'scheduled';

    const elapsed = Date.now() - ts;
    if (elapsed < 0) return 'scheduled';
    return elapsed < MATCH_OVER_AFTER_MS ? 'live' : 'finished';
  }

  /**
   * The live minute: the provider clock when there is one, else the status
   * string, else the time since kickoff with the 15-minute half time added.
   * `exact` tells the caller which of the three it was.
   */
  _liveClock(a, ts) {
    const clock = String(a.match_clock || '').trim();
    const read = /^(\d{1,3})(?::(\d{2}))?/.exec(clock);
    if (read) {
      return {
        label: `${read[1]}'`,
        minute: Number(read[1]),
        clock: clock.slice(0, 5),
        exact: true
      };
    }

    const status = String(a.status || '').trim();
    const fromStatus = /(\d{1,3})\s*[':]/.exec(status);
    if (fromStatus) {
      return { label: `${fromStatus[1]}'`, minute: Number(fromStatus[1]), exact: true };
    }
    const lower = status.toLowerCase();
    if (/half|ht|break/.test(lower)) {
      return { label: 'HT', minute: 45, exact: true };
    }
    if (!ts) return { label: '', minute: null, exact: false };

    const mins = Math.floor((Date.now() - ts) / 60000);
    if (mins < 0) return { label: '', minute: null, exact: false };
    if (mins <= 45) {
      return { label: `${Math.max(1, mins)}'`, minute: Math.max(1, mins), exact: false };
    }
    if (mins < HALF_TIME_END_MIN) {
      return { label: 'HT', minute: 45, exact: false };
    }
    const minute = Math.min(90, 45 + (mins - HALF_TIME_END_MIN));
    return { label: `${minute}'`, minute, exact: false };
  }

  _clock(a) {
    return String(a.local_time || '').slice(0, 5);
  }

  _countdown(ts) {
    if (!ts) return 'TBC';
    const diff = Math.round((ts - Date.now()) / 1000);
    if (diff <= 0) return 'starting';
    if (diff < 3600) return `in ${Math.max(1, Math.round(diff / 60))}m`;
    const d = Math.floor(diff / 86400);
    const h = Math.floor((diff % 86400) / 3600);
    const m = Math.floor((diff % 3600) / 60);
    if (d > 0) return `in ${d}d ${h}h`;
    return `in ${h}h ${m}m`;
  }

  _dayWhen(ts, a) {
    if (!ts) return a.date || 'Date to be confirmed';
    const diff = (ts - Date.now()) / 86400000;
    if (diff < 1 && new Date(ts).getDate() === new Date().getDate()) return 'Today';
    if (diff < 2) return 'Tomorrow';
    return new Date(ts).toLocaleDateString(undefined, {
      weekday: 'short', day: '2-digit', month: 'short'
    });
  }

  _dayMonth(ts, a) {
    if (!ts) return a.date || '';
    const d = new Date(ts);
    const sameYear = d.getFullYear() === new Date().getFullYear();
    return d.toLocaleDateString(undefined, {
      day: '2-digit',
      month: 'short',
      ...(sameYear ? {} : { year: 'numeric' })
    });
  }
}

if (!customElements.get('sports-team-card')) {
  customElements.define('sports-team-card', SportsTeamCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some(c => c.type === 'sports-team-card')) {
  window.customCards.push({
    type: 'sports-team-card',
    name: 'My Team Match',
    description: 'Next match with the league round or stage, a countdown, the live score and minute, or the last finished result.',
    preview: true,
    documentationURL: 'https://github.com/Mkhimer69/My-Team#-add-the-card'
  });
}
