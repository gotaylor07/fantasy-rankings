// League scoring, weekly position ranks, play-by-play points and bench strength.
//
// Pure functions with no page access: site.render puts this file into the page (as `Scoring`), and
// tests/scoring.test.js runs it in node. Everything is counted in Sleeper's stat names ("rush_yd", "fgm_40_49"),
// which are also the names in Sleeper's weekly stats and scoring settings; ESPN's numbered stats are translated.
const Scoring = (() => {
  const round2 = n => Math.round((n + Number.EPSILON) * 100) / 100;

  // -------------------------------------------------------------- ranks

  /** [[id, value], ...] -> {id: rank}, 1 = highest. Equal values share a rank and the next one skips (1, 2, 2, 4). */
  function competitionRanks(pairs) {
    const sorted = pairs.map(([id, v]) => [id, round2(v)]).sort((a, b) => b[1] - a[1]);
    const out = {};
    sorted.forEach(([id, v], i) => { out[id] = i && sorted[i - 1][1] === v ? out[sorted[i - 1][0]] : i + 1; });
    return out;
  }

  /**
   * Every player's rank at his position in each week.
   * weeks: {week: [{sid, pos, pts}]}, only players who played. Returns {week: {sid: {rank, pts, of, tied}}}; a player
   * who didn't play a week isn't in it, so he never gets a rank for it.
   */
  function weeklyRanks(weeks) {
    const out = {};
    Object.entries(weeks).forEach(([w, rows]) => {
      const byPos = {};
      rows.forEach(r => (byPos[r.pos] = byPos[r.pos] || []).push(r));
      out[w] = {};
      Object.values(byPos).forEach(list => {
        const ranks = competitionRanks(list.map(r => [r.sid, r.pts]));
        const count = {};
        Object.values(ranks).forEach(r => { count[r] = (count[r] || 0) + 1; });
        list.forEach(r => { out[w][r.sid] = {rank: ranks[r.sid], pts: round2(r.pts), of: list.length, tied: count[ranks[r.sid]] > 1}; });
      });
    });
    return out;
  }

  // -------------------------------------------------------------- league scoring

  const between = (v, lo, hi) => (v >= lo && v <= hi ? 1 : 0);
  const num = (l, k) => l[k] || 0;
  const tier = (key, lo, hi) => l => between(num(l, key), lo, hi);
  const every = (key, n) => l => Math.floor(num(l, key) / n);

  // ESPN's stat ids (checked against ESPN's own Week 14 2026 stats for every player).
  const ESPN = {
    0: 'pass_att', 1: 'pass_cmp', 2: 'pass_inc', 3: 'pass_yd', 4: 'pass_td', 5: every('pass_yd', 5), 6: every('pass_yd', 10), 7: every('pass_yd', 20),
    8: every('pass_yd', 25), 9: every('pass_yd', 50), 10: every('pass_yd', 100), 11: every('pass_cmp', 5), 12: every('pass_cmp', 10),
    13: every('pass_inc', 5), 14: every('pass_inc', 10), 15: 'pass_td_40p', 16: 'pass_td_50p', 17: tier('pass_yd', 300, 399), 18: tier('pass_yd', 400, 9999),
    19: 'pass_2pt', 20: 'pass_int', 23: 'rush_att', 24: 'rush_yd', 25: 'rush_td', 26: 'rush_2pt', 27: every('rush_yd', 5), 28: every('rush_yd', 10),
    29: every('rush_yd', 20), 30: every('rush_yd', 25), 31: every('rush_yd', 50), 32: every('rush_yd', 100), 33: every('rush_att', 5), 34: every('rush_att', 10),
    35: 'rush_td_40p', 36: 'rush_td_50p', 37: tier('rush_yd', 100, 199), 38: tier('rush_yd', 200, 9999), 41: 'rec', 42: 'rec_yd', 43: 'rec_td', 44: 'rec_2pt',
    45: 'rec_td_40p', 46: 'rec_td_50p', 47: every('rec_yd', 5), 48: every('rec_yd', 10), 49: every('rec_yd', 20), 50: every('rec_yd', 25),
    51: every('rec_yd', 50), 52: every('rec_yd', 100), 53: 'rec', 54: every('rec', 5), 55: every('rec', 10), 56: tier('rec_yd', 100, 199), 57: tier('rec_yd', 200, 9999),
    58: 'rec_tgt', 62: l => num(l, 'pass_2pt') + num(l, 'rush_2pt') + num(l, 'rec_2pt'), 63: 'fum_rec_td', 64: 'pass_sack', 68: 'fum', 72: 'fum_lost',
    73: l => num(l, 'pass_int') + num(l, 'fum_lost'),
    74: 'fgm_50p', 76: 'fgmiss_50p', 77: 'fgm_40_49', 79: 'fgmiss_40_49', 80: l => num(l, 'fgm_0_19') + num(l, 'fgm_20_29') + num(l, 'fgm_30_39'),
    82: l => num(l, 'fgmiss_0_19') + num(l, 'fgmiss_20_29') + num(l, 'fgmiss_30_39'), 83: 'fgm', 84: 'fga', 85: 'fgmiss', 86: 'xpm', 87: 'xpa', 88: 'xpmiss',
    89: tier('pts_allow', 0, 0), 90: tier('pts_allow', 1, 6), 91: tier('pts_allow', 7, 13), 92: tier('pts_allow', 14, 17), 95: 'int',
    96: l => num(l, 'fum_rec') + num(l, 'def_st_fum_rec'), 97: 'blk_kick', 98: 'safe', 99: 'sack', 113: 'def_pass_def', 106: 'ff',
    114: l => num(l, 'kr_yd') + num(l, 'def_kr_yd'), 115: l => num(l, 'pr_yd') + num(l, 'def_pr_yd'), 120: 'pts_allow',
    121: tier('pts_allow', 18, 21), 122: tier('pts_allow', 22, 27), 123: tier('pts_allow', 28, 34), 124: tier('pts_allow', 35, 45), 125: tier('pts_allow', 46, 999),
    127: 'yds_allow', 128: tier('yds_allow', -999, 99), 129: tier('yds_allow', 100, 199), 130: tier('yds_allow', 200, 299), 131: tier('yds_allow', 300, 349),
    132: tier('yds_allow', 350, 399), 133: tier('yds_allow', 400, 449), 134: tier('yds_allow', 450, 499), 135: tier('yds_allow', 500, 549), 136: tier('yds_allow', 550, 9999),
    187: 'pts_allow', 198: 'fgm_50_59', 200: 'fgmiss_50_59', 201: 'fgm_60p', 203: 'fgmiss_60p', 206: 'def_2pt', 211: 'pass_fd', 212: 'rush_fd', 213: 'rec_fd', 214: 'fgm_yds',
  };
  // ESPN splits return touchdowns by kind; the box scores only have defensive and special-teams touchdowns.
  const ESPN_TD = [['def_td', [103, 104, 94, 105]], ['def_st_td', [101, 102, 93, 105]]];
  const DEF_ONLY = id => (id >= 89 && id <= 92) || (id >= 120 && id <= 136) || id === 187;   // points and yards allowed
  const ESPN_POS_SLOT = {QB: 0, RB: 2, WR: 4, TE: 6, DEF: 16, K: 17};

  /** Sleeper's scoring settings ({stat: points}) as a function (stat line, position) -> points. */
  function sleeperScorer(settings) {
    const terms = Object.entries(settings || {}).filter(([, w]) => w);
    return line => round2(terms.reduce((s, [k, w]) => s + w * num(line, k), 0));
  }

  /** ESPN's scoring items ([{statId, points, pointsOverrides}]) as a function (stat line, position) -> points. */
  function espnScorer(items) {
    const byId = Object.fromEntries((items || []).map(i => [i.statId, i]));
    const worth = (i, pos) => {
      const o = (i.pointsOverrides || {})[ESPN_POS_SLOT[pos]];
      return (o !== undefined ? o : i.points) || 0;
    };
    const cache = {};
    const termsFor = pos => {
      if (cache[pos]) return cache[pos];
      const terms = Object.values(byId).filter(i => ESPN[i.statId] && worth(i, pos) && (pos === 'DEF' || !DEF_ONLY(i.statId)))
        .map(i => { const f = ESPN[i.statId]; return [worth(i, pos), typeof f === 'string' ? l => num(l, f) : f]; });
      if (pos === 'DEF') ESPN_TD.forEach(([k, ids]) => { const id = ids.find(x => byId[x] && worth(byId[x], pos)); if (id) terms.push([worth(byId[id], pos), l => num(l, k)]); });
      else { const id = [101, 102].find(x => byId[x] && worth(byId[x], pos)); if (id) terms.push([worth(byId[id], pos), l => num(l, 'st_td')]); }
      return (cache[pos] = terms);
    };
    return (line, pos) => round2(termsFor(pos).reduce((s, [w, f]) => s + w * f(line), 0));
  }

  /** The site's standard scoring (full PPR), for players opened without a league. */
  const PPR = {
    pass_yd: 0.04, pass_td: 4, pass_int: -1, pass_2pt: 2, rush_yd: 0.1, rush_td: 6, rush_2pt: 2, rec: 1, rec_yd: 0.1, rec_td: 6, rec_2pt: 2,
    fum_lost: -2, fum_rec_td: 6, st_td: 6, xpm: 1, xpmiss: -1, fgm_0_19: 3, fgm_20_29: 3, fgm_30_39: 3, fgm_40_49: 4, fgm_50p: 5, fgmiss: -1,
    sack: 1, int: 2, fum_rec: 2, def_td: 6, def_st_td: 6, def_st_ff: 1, def_st_fum_rec: 1, ff: 1, safe: 2, blk_kick: 2,
    pts_allow_0: 10, pts_allow_1_6: 7, pts_allow_7_13: 4, pts_allow_14_20: 1, pts_allow_28_34: -1, pts_allow_35p: -4,
  };

  // -------------------------------------------------------------- football plays

  /** The game totals Sleeper scores that no single play carries: yardage bonuses, points and yards allowed. */
  function withTotals(l, pos) {
    const o = Object.assign({}, l);
    const set = (k, on) => { if (on) o[k] = 1; };
    const p = pos.toLowerCase();
    set('bonus_pass_yd_300', between(num(l, 'pass_yd'), 300, 399)); set('bonus_pass_yd_400', num(l, 'pass_yd') >= 400);
    set('bonus_pass_cmp_25', num(l, 'pass_cmp') >= 25); set('bonus_rush_att_20', num(l, 'rush_att') >= 20);
    const rr = num(l, 'rush_yd') + num(l, 'rec_yd');
    [['bonus_rush_yd', num(l, 'rush_yd')], ['bonus_rec_yd', num(l, 'rec_yd')], ['bonus_rush_rec_yd', rr]].forEach(([k, v]) => {
      set(k + '_100', between(v, 100, 199)); set(k + '_200', v >= 200);
    });
    if (l.rec) o['bonus_rec_' + p] = l.rec;
    const fd = num(l, 'pass_fd') + num(l, 'rush_fd') + num(l, 'rec_fd');
    if (fd) o['bonus_fd_' + p] = fd;
    if (pos === 'DEF') {
      const a = num(l, 'pts_allow'), y = num(l, 'yds_allow');
      o.pts_allow = a; o.yds_allow = y;
      [['0', 0, 0], ['1_6', 1, 6], ['7_13', 7, 13], ['14_20', 14, 20], ['21_27', 21, 27], ['28_34', 28, 34], ['35p', 35, 999]].forEach(([k, lo, hi]) => set('pts_allow_' + k, between(a, lo, hi)));
      [['0_100', -999, 99], ['100_199', 100, 199], ['200_299', 200, 299], ['300_349', 300, 349], ['350_399', 350, 399], ['400_449', 400, 449],
        ['450_499', 450, 499], ['500_549', 500, 549], ['550p', 550, 9999]].forEach(([k, lo, hi]) => set('yds_allow_' + k, between(y, lo, hi)));
    }
    return o;
  }

  const idIn = ref => ((String(ref || '').match(/\/(?:athletes|teams)\/(-?\d+)/)) || [])[1] || null;
  const NO_PLAY = /\bno play\b/i;
  const FG_BAND = y => (y < 20 ? '0_19' : y < 30 ? '20_29' : y < 40 ? '30_39' : y < 50 ? '40_49' : y < 60 ? '50_59' : '60p');
  const REC_BAND = y => (y < 5 ? '0_4' : y < 10 ? '5_9' : y < 20 ? '10_19' : y < 30 ? '20_29' : y < 40 ? '30_39' : '40p');

  /**
   * Yards the runner or receiver is credited with. ESPN's statYardage follows the ball to the end of the play, so when
   * there's a fumble or a penalty the play's own words are used: the gain stops where the other team recovered or where
   * a foul on the offense was enforced, if that's short of where he got to. A fumbled snap is never a loss.
   */
  function playYards(p, text, fumbled) {
    const stat = p.statYardage || 0;
    if (/Aborted/.test(text)) return /RECOVERED by/.test(text) ? 0 : Math.max(0, stat);
    const said = text.match(/for (-?\d+) yards?\b|for (no gain)/);
    const flag = /PENALTY on/.test(text);
    if (!said || !(fumbled || flag)) return stat;
    const yd = said[2] ? 0 : +said[1];
    const from = (p.start || {}).yardsToEndzone;
    const spot = (fumbled && text.match(/RECOVERED by [A-Z]+-[^ ]+ at (?:[A-Z]+ )?(\d+)/)) || (flag && /Offensive|Illegal (?:Crackback|Block|Use)|Tripping|Chop Block/.test(text) && text.match(/enforced at (?:[A-Z]+ )?(\d+)/));
    if (from == null || !spot) return yd;
    // The spot's distance to the end zone: "ARZ 11" is 11 or 89 yards away, whichever is nearer the end of the play.
    const n = +spot[1], end = from - yd;
    const away = Math.abs(n - end) <= Math.abs(100 - n - end) ? n : 100 - n;
    return Math.min(yd, Math.max(Math.min(0, yd), from - away));
  }

  /**
   * What one play adds to each player's stat line, from ESPN's play-by-play:
   * [{who: athlete id, or 'DEF|team id', stats: {...}, what: [text, athlete id of the other player or null]}].
   * prev: the scores before the play ({away, home}); sides: {away, home} team ids.
   */
  function playStats(p, prev, sides) {
    const type = (p.type || {}).text || '';
    const text = p.text || '';
    if (NO_PLAY.test(text) || /^(Timeout|Official Timeout|End |Two-minute|Coin Toss)/i.test(type)) return [];
    const by = {};
    (p.participants || []).forEach(x => { const id = idIn((x.athlete || {}).$ref); if (id && !(x.type in by)) by[x.type] = id; });
    const teams = {};
    (p.teamParticipants || []).forEach(t => { if (t.type) teams[t.type] = String(t.id || idIn((t.team || {}).$ref)); });
    const off = teams.offense || idIn((p.team || {}).$ref);
    const def = teams.defense || (off === sides.home ? sides.away : sides.home);
    const out = [];
    const add = (who, stats, what, other = null) => { if (who) out.push({who, stats, what: [what, other]}); };
    const D = id => 'DEF|' + id;

    const fumbled = /FUMBLES/.test(text), isKick = !!by.returner && /\b(punts|kicks)\b/.test(text);
    const yd = playYards(p, text, fumbled);
    const awayUp = Math.max(0, (p.awayScore || 0) - prev.away), homeUp = Math.max(0, (p.homeScore || 0) - prev.home);
    const td = p.scoringPlay && /Touchdown/i.test(type) || (p.scoringPlay && p.scoreValue === 6);
    const defTd = td && /Return Touchdown|Blocked/i.test(type);
    const offTd = td && !defTd && /Passing|Rushing/i.test(type);
    const firstDown = !offTd && p.start && p.start.distance > 0 && yd >= p.start.distance;
    const yards = n => `${n}-yard`;
    const gain = (what, n) => (n > 0 ? `${yards(n)} ${what}` : `${what[0].toUpperCase() + what.slice(1)} for ${n < 0 ? `a ${yards(-n)} loss` : 'no gain'}`);
    const intercepted = /Interception/i.test(type);
    const isSack = /^Sack/i.test(type) || (by.sackedBy && /sacked/i.test(text));

    if (intercepted) {
      add(by.passer, {pass_att: 1, pass_int: 1, pass_inc: 1}, 'Threw an interception');
      add(D(def), {int: 1}, 'Interception');
    } else if (isSack) {
      add(by.passer, {pass_sack: 1}, 'Sacked');
      add(D(def), {sack: 1, yds_allow: yd < 0 ? yd : -Math.abs(+((text.match(/sacked .*?for -?(\d+) yards?/) || [])[1] || 0))}, 'Sack');
    } else if (by.receiver && by.passer && (/Reception|Passing Touchdown/i.test(type) || (fumbled && !/incomplete/i.test(text)))) {
      const long = {}; const longRec = {};
      if (yd >= 40) { long.pass_cmp_40p = 1; if (offTd) { long.pass_td_40p = 1; longRec.rec_td_40p = 1; } }
      if (yd >= 50 && offTd) { long.pass_td_50p = 1; longRec.rec_td_50p = 1; }
      add(by.passer, Object.assign({pass_att: 1, pass_cmp: 1, pass_yd: yd}, firstDown && {pass_fd: 1}, offTd && {pass_td: 1}, long),
        offTd ? `${yards(yd)} touchdown pass to` : yd > 0 ? `${yards(yd)} completion to` : gain('completion', yd), yd > 0 ? by.receiver : null);
      add(by.receiver, Object.assign({rec: 1, rec_tgt: 1, rec_yd: yd, [yd < 0 ? 'rec_loss' : 'rec_' + REC_BAND(yd)]: 1}, firstDown && {rec_fd: 1}, offTd && {rec_td: 1}, longRec),
        offTd ? `${yards(yd)} touchdown catch from` : yd > 0 ? `${yards(yd)} catch from` : gain('catch', yd), yd > 0 ? by.passer : null);
      add(D(def), {yds_allow: yd}, `Allowed ${yd} yard${yd === 1 ? '' : 's'}`);
    } else if (/Incompletion/i.test(type)) {
      add(by.passer, {pass_att: 1, pass_inc: 1}, 'Incomplete pass');
      add(by.receiver, {rec_tgt: 1}, 'Target');
    } else if (by.rusher && type !== 'Penalty') {
      add(by.rusher, Object.assign({rush_att: 1, rush_yd: yd}, firstDown && {rush_fd: 1}, offTd && {rush_td: 1}, yd >= 40 && {rush_40p: 1},
        yd >= 40 && offTd && {rush_td_40p: 1}, yd >= 50 && offTd && {rush_td_50p: 1}), offTd ? `${yards(yd)} touchdown run` : gain('run', yd));
      add(D(def), {yds_allow: yd}, `Allowed ${yd} yard${yd === 1 ? '' : 's'}`);
    } else if (/^Field Goal/i.test(type) || /Blocked Field Goal/i.test(type)) {
      const dist = +((text.match(/(\d+)\s*(?:yard|yd)s? field goal/i) || [])[1] || 0);
      if (type === 'Field Goal Good') {
        add(by.kicker, Object.assign({fga: 1, fgm: 1, ['fgm_' + FG_BAND(dist)]: 1, fgm_yds: dist, fgm_yds_over_30: Math.max(0, dist - 30)}, dist >= 50 && {fgm_50p: 1}), `${yards(dist)} field goal`);
      } else {
        const known = dist || (p.start && p.start.yardsToEndzone ? p.start.yardsToEndzone + 18 : 0);
        add(by.kicker, Object.assign({fga: 1, fgmiss: 1, ['fgmiss_' + FG_BAND(known)]: 1}, known >= 50 && {fgmiss_50p: 1}), known ? `Missed a ${yards(known)} field goal` : 'Missed a field goal');
        if (/Blocked/i.test(type)) add(D(def), {blk_kick: 1}, 'Blocked a field goal');
      }
    } else if (/Blocked Punt/i.test(type)) add(D(def), {blk_kick: 1}, 'Blocked a punt');

    // Fumbles: a teammate falling on it is only a fumble; the other team getting it is a lost fumble and a takeaway.
    // On a punt or kickoff the receiving team is the one that fumbles.
    if (/Muffed (Punt|Kick)/i.test(type) && /Opponent/i.test(type)) {
      add(by.returner, {fum: 1, fum_lost: 1}, 'Lost a fumble');
      add(D(off), {def_st_fum_rec: 1}, 'Recovered a muffed kick');
    } else if (fumbled && !intercepted) {
      const kick = isKick;
      const lost = /RECOVERED by/.test(text) && (/Opp|Return Touchdown/i.test(type) || p.isTurnover || kick);
      add(by.fumbler || by.receiver || by.rusher || by.returner || by.passer, Object.assign({fum: 1}, lost && {fum_lost: 1}), lost ? 'Lost a fumble' : 'Fumbled');
      if (lost) {
        const winner = kick ? off : def;
        add(D(winner), kick ? {def_st_fum_rec: 1} : {fum_rec: 1}, 'Fumble recovery');
        if (by.forcedBy) add(D(winner), kick ? {def_st_ff: 1} : {ff: 1}, 'Forced a fumble');
      } else if (by.forcedBy) add(D(kick ? off : def), kick ? {def_st_ff: 1} : {ff: 1}, 'Forced a fumble');
    }

    // Touchdowns by the defense or on returns.
    if (defTd) {
      const kick = isKick || /Kickoff|Punt|Blocked/i.test(type);
      const scorerTeam = awayUp >= 6 ? sides.away : homeUp >= 6 ? sides.home : def;
      add(D(scorerTeam), kick ? {def_st_td: 1} : {def_td: 1}, kick ? 'Return touchdown' : intercepted ? 'Interception return touchdown' : 'Fumble return touchdown');
      if (/Kickoff Return|Punt Return/i.test(type)) add(by.returner || by.scorer, {st_td: 1}, 'Return touchdown');
    }
    if (/Safety/i.test(type) || (p.scoringPlay && p.scoreValue === 2 && /safety/i.test(text))) add(D(def), {safe: 1}, 'Safety');

    // The try after a touchdown.
    const pat = p.pointAfterAttempt;
    if (pat) {
      const good = (pat.value || 0) > 0;
      if (/Extra Point/i.test(pat.text || '')) {
        add(by.kicker || by.patScorer, good ? {xpa: 1, xpm: 1} : {xpa: 1, xpmiss: 1}, good ? 'Extra point' : 'Missed an extra point');
        if (!good && /blocked/i.test(text)) add(D(def), {blk_kick: 1}, 'Blocked an extra point');
      } else if (good && /Two Point Rush/i.test(pat.text || '')) add(by.patRusher || by.patScorer, {rush_2pt: 1}, 'Two-point run');
      else if (good && /Two Point Pass/i.test(pat.text || '')) {
        add(by.patPasser, {pass_2pt: 1}, 'Two-point pass to', by.patScorer);
        add(by.patScorer, {rec_2pt: 1}, 'Two-point catch from', by.patPasser);
      }
    }

    // Points against each defense: everything the other team's offense and special teams put up.
    // Touchdowns the other team's defense scores aren't charged to this one.
    const pick = defTd && !isKick && !/Kickoff|Punt|Blocked/i.test(type);
    [[sides.home, awayUp], [sides.away, homeUp]].forEach(([team, up]) => {
      const charged = pick && up >= 6 ? up - 6 : /safety/i.test(type) && up === 2 ? 0 : up;
      if (charged > 0) add(D(team), {pts_allow: charged}, `Allowed ${charged} point${charged === 1 ? '' : 's'}`);
    });
    return out;
  }

  // -------------------------------------------------------------- basketball plays

  /** Double- and triple-doubles, which only the whole game's line can show. */
  function withNbaTotals(l) {
    const tens = ['pts', 'reb', 'ast', 'stl', 'blk'].filter(k => num(l, k) >= 10).length;
    return Object.assign({}, l, {dd: tens >= 2 ? 1 : 0, td: tens >= 3 ? 1 : 0});
  }

  /** One basketball play as stats, from ESPN's play text and participants (its first participant did it). */
  function nbaPlayStats(p) {
    const ids = (p.participants || []).map(x => String((x.athlete || {}).id || idIn((x.athlete || {}).$ref) || ''));
    const text = p.text || '', type = (p.type || {}).text || '';
    const out = [];
    const add = (who, stats, what, other = null) => { if (who) out.push({who, stats, what: [what, other]}); };
    if (/free throw/i.test(type) || /free throw/i.test(text)) {
      const made = /makes/i.test(text);
      add(ids[0], made ? {pts: 1, ftm: 1, fta: 1} : {fta: 1, ftmi: 1}, made ? 'Made a free throw' : 'Missed a free throw');
    } else if (p.shootingPlay) {
      const three = p.pointsAttempted === 3 || /three point|3-pt/i.test(text);
      const n = three ? 3 : 2;
      if (/heave/i.test(type) && !p.scoringPlay) return out;   // a missed end-of-quarter heave isn't charged as a shot
      if (p.scoringPlay) {
        add(ids[0], Object.assign({pts: n, fgm: 1, fga: 1}, three && {tpm: 1, tpa: 1}), three ? 'Made a three' : 'Made a two');
        if (/assists?\)/i.test(text)) add(ids[1], {ast: 1}, 'Assist to', ids[0]);
      } else {
        add(ids[0], Object.assign({fga: 1, fgmi: 1}, three && {tpa: 1, tpmi: 1}), three ? 'Missed a three' : 'Missed a two');
        if (/ blocks /i.test(text)) add(ids[1], {blk: 1}, 'Block');   // "A blocks B's shot" still lists the shooter first
      }
    } else if (/rebound/i.test(type)) {
      const o = /offensive/i.test(type);
      if (!/team/i.test(text)) add(ids[0], Object.assign({reb: 1}, o ? {oreb: 1} : {dreb: 1}), o ? 'Offensive rebound' : 'Rebound');
    } else if (/turnover/i.test(type + ' ' + text)) {
      if (!/team/i.test(text)) add(ids[0], {to: 1}, 'Turnover');
      if (/steals?\)/i.test(text)) add(ids[1], {stl: 1}, 'Steal');
    }
    return out;
  }

  // -------------------------------------------------------------- one game's fantasy scoring

  const sumInto = (a, b) => { Object.entries(b).forEach(([k, v]) => { a[k] = (a[k] || 0) + v; }); return a; };

  /**
   * One game's fantasy scoring, play by play, for chosen players only.
   * plays: ESPN's plays. game: {id, sides: {away, home}} (ESPN team ids). players: {who: {sid, pos}} (who as in playStats);
   * anyone not in it is ignored. score(line, pos): the league's scoring. nba: basketball plays.
   * A play is worth the change in the player's league points, so a yardage bonus lands on the play that earns it.
   * Returns {entries: [{key, sid, gid, pts, total, parts: [[text, other player]], period, clock, at, seq}], lines: {who: stat line}}.
   */
  function gameFeed(plays, game, players, score, nba) {
    const lines = {}, entries = [], seen = new Set();
    const full = nba ? withNbaTotals : withTotals;
    let prev = {away: 0, home: 0};
    plays.slice().sort((a, b) => (+a.sequenceNumber || 0) - (+b.sequenceNumber || 0)).forEach(p => {
      if (seen.has(p.id)) return;
      seen.add(p.id);
      const mine = {};
      (nba ? nbaPlayStats(p) : playStats(p, prev, game.sides)).forEach(x => { if (players[x.who]) (mine[x.who] = mine[x.who] || []).push(x); });
      Object.entries(mine).forEach(([who, list]) => {
        const pl = players[who];
        const line = lines[who] || (lines[who] = {});
        const before = score(full(line, pl.pos), pl.pos);
        list.forEach(x => sumInto(line, x.stats));
        const after = score(full(line, pl.pos), pl.pos);
        const pts = round2(after - before);
        if (!pts) return;
        // A defense's yards allowed only need saying when nothing else happened on the play.
        const said = list.map(x => x.what), main = said.filter(([t]) => !/^Allowed -?\d+ yard/.test(t));
        entries.push({key: `${p.id}|${pl.sid}`, sid: pl.sid, gid: game.id, pts, total: after, parts: main.length ? main : said,
          period: (p.period || {}).number, clock: (p.clock || {}).displayValue || '', at: p.wallclock || '', seq: +p.sequenceNumber || 0});
      });
      if (p.awayScore != null && p.homeScore != null) prev = {away: Math.max(prev.away, p.awayScore), home: Math.max(prev.home, p.homeScore)};   // timeouts sometimes report 0-0
    });
    return {entries, lines};
  }

  // -------------------------------------------------------------- the matchup's list

  /** Two teams' starters as {sid: side index}, leaving out empty slots and unknown players. Bench players are never included. */
  function starterSides(teams) {
    const out = {};
    teams.forEach((t, i) => (t.current || []).forEach(c => { if (c && c.pl && c.pl.sid) out[c.pl.sid] = i; }));
    return out;
  }

  /** Only the starters' entries, each once, newest first, with the side (0 or 1) that starts the player. */
  function matchupFeed(entries, sides) {
    const seen = new Set();
    return entries.filter(e => e.sid in sides && !seen.has(e.key) && seen.add(e.key))
      .map(e => Object.assign({}, e, {side: sides[e.sid]}))
      .sort((a, b) => b.at.localeCompare(a.at) || b.seq - a.seq || Math.abs(b.pts) - Math.abs(a.pts) || a.key.localeCompare(b.key));
  }

  // -------------------------------------------------------------- bench strength

  /**
   * How good a lineup each team's bench could field: every period, the best lineup is set, then the best lineup from
   * who's left. best(players, period) -> {picks: [{pl, pts}|null], bench: [pl]}; posOf(pl) -> position.
   * Returns {total, byPos, players: [{pl, pts}] best first}, in points per week.
   */
  function benchStrength(players, periods, weeks, best, posOf) {
    const byPos = {}, by = new Map();
    let total = 0;
    periods.forEach(p => {
      const second = best(best(players, p).bench, p);
      second.picks.forEach(x => {
        if (!x || !(x.pts > 0)) return;
        total += x.pts;
        const pos = posOf(x.pl);
        byPos[pos] = (byPos[pos] || 0) + x.pts;
        by.set(x.pl, (by.get(x.pl) || 0) + x.pts);
      });
    });
    Object.keys(byPos).forEach(k => { byPos[k] /= weeks; });
    return {total: total / weeks, byPos, players: [...by].map(([pl, pts]) => ({pl, pts: pts / weeks})).sort((a, b) => b.pts - a.pts)};
  }

  /** {team id: benchStrength} -> {team id: {total: rank, POS: rank}}, 1 = best, ties share. No rank where there's nobody. */
  function benchRanks(benches, positions) {
    const out = Object.fromEntries(Object.keys(benches).map(id => [id, {}]));
    const put = (key, value) => {
      const pairs = Object.entries(benches).map(([id, b]) => [id, value(b) || 0]).filter(([, v]) => v > 0);
      Object.entries(competitionRanks(pairs)).forEach(([id, r]) => { out[id][key] = r; });
    };
    put('total', b => b.total);
    positions.forEach(pos => put(pos, b => b.byPos[pos]));
    return out;
  }

  return {round2, competitionRanks, weeklyRanks, sleeperScorer, espnScorer, PPR, withTotals, withNbaTotals, playStats, nbaPlayStats, gameFeed,
    starterSides, matchupFeed, benchStrength, benchRanks, idIn};
})();
if (typeof module !== 'undefined') module.exports = Scoring;
