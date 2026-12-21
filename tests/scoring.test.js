// Tests for rankings/scoring.js. Run with `node --test tests/scoring.test.js`; tests/test_scoring.py runs it with the rest.
const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../rankings/scoring.js');

// ---------------------------------------------------------------- weekly position rank

test('ties share a rank and the next one skips', () => {
  assert.deepEqual(S.competitionRanks([['a', 10], ['b', 20], ['c', 20], ['d', 5]]), {b: 1, c: 1, a: 3, d: 4});
  assert.deepEqual(S.competitionRanks([['a', 0.1 + 0.2], ['b', 0.3]]), {a: 1, b: 1}, 'float noise is not a difference');
  assert.deepEqual(S.competitionRanks([]), {});
});

test('weekly ranks: by position, with ties, and no rank for a missed week', () => {
  const r = S.weeklyRanks({
    1: [{sid: 'x', pos: 'RB', pts: 12}, {sid: 'y', pos: 'RB', pts: 20}, {sid: 'z', pos: 'RB', pts: 12}, {sid: 'w', pos: 'RB', pts: -1}, {sid: 'q', pos: 'QB', pts: 5}],
    2: [{sid: 'y', pos: 'RB', pts: 3}],
    3: [{sid: 'x', pos: 'RB', pts: 0}, {sid: 'y', pos: 'RB', pts: 9}],
  });
  assert.deepEqual(r[1].y, {rank: 1, pts: 20, of: 4, tied: false});
  assert.deepEqual(r[1].x, {rank: 2, pts: 12, of: 4, tied: true});
  assert.equal(r[1].z.rank, 2);
  assert.equal(r[1].w.rank, 4);
  assert.equal(r[1].q.rank, 1, 'a QB is only compared with QBs');
  assert.equal('x' in r[2], false, 'missed week: no entry, rather than a last place');
  assert.equal(r[3].x.rank, 2, 'played and scored nothing: still ranked');
});

test('the league scoring decides the rank', () => {
  const lines = {catcher: {rec: 8, rec_yd: 60}, runner: {rush_yd: 110}};
  const rank = settings => { const f = S.sleeperScorer(settings); return S.weeklyRanks({1: Object.entries(lines).map(([sid, l]) => ({sid, pos: 'RB', pts: f(l)}))})[1]; };
  assert.equal(rank({rec: 1, rec_yd: 0.1, rush_yd: 0.1}).catcher.rank, 1);
  assert.equal(rank({rec: 0, rec_yd: 0.1, rush_yd: 0.1}).catcher.rank, 2);
});

test('ESPN scoring: slot overrides, and points allowed only for a D/ST', () => {
  const f = S.espnScorer([{statId: 53, points: 1, pointsOverrides: {6: 1.5}}, {statId: 42, points: 0.1}, {statId: 89, points: 5}]);
  assert.equal(f({rec: 4, rec_yd: 50}, 'WR'), 9);
  assert.equal(f({rec: 4, rec_yd: 50}, 'TE'), 11);
  assert.equal(f({pts_allow: 0}, 'DEF'), 5);
});

// ---------------------------------------------------------------- bench rankings

// A league that starts one QB and one RB; players are {n, pos, w: {period: points}}.
const best = (players, p) => {
  const left = players.slice();
  const picks = ['QB', 'RB'].map(pos => {
    const pl = left.filter(x => x.pos === pos && x.w[p] > 0).sort((a, b) => b.w[p] - a.w[p])[0];
    if (!pl) return null;
    left.splice(left.indexOf(pl), 1);
    return {pl, pts: pl.w[p]};
  });
  return {picks, bench: left};
};
const strength = players => S.benchStrength(players, [1, 2], 2, best, pl => pl.pos);

test('bench strength counts only who is left after the best lineup, week by week', () => {
  const b = strength([
    {n: 'star', pos: 'RB', w: {1: 20, 2: 0}},      // bye in week 2, so the backup starts
    {n: 'backup', pos: 'RB', w: {1: 10, 2: 10}},
    {n: 'third', pos: 'RB', w: {1: 4, 2: 4}},
    {n: 'qb', pos: 'QB', w: {1: 18, 2: 18}},
  ]);
  assert.deepEqual(b.byPos, {RB: 7});                // (10 + 4) / 2 weeks
  assert.equal(b.total, 7);
  assert.deepEqual(b.players.map(x => [x.pl.n, x.pts]), [['backup', 5], ['third', 2]]);
});

test('bench ranks: ties share, and a team with nobody there has no rank', () => {
  const benches = {a: {total: 9, byPos: {RB: 5, QB: 4}}, b: {total: 9, byPos: {RB: 9}}, c: {total: 3, byPos: {RB: 3}}, d: strength([])};
  assert.deepEqual(S.benchRanks(benches, ['QB', 'RB']), {a: {total: 1, QB: 1, RB: 2}, b: {total: 1, RB: 1}, c: {total: 3, RB: 3}, d: {}});
});

// ---------------------------------------------------------------- live scoring list

// Trimmed from ESPN's play-by-play of SF @ LAC, 17 December 2026.
// The plays between these are left out, so the score is held at 7-0.
const who = (type, id) => ({type, athlete: {$ref: `http://x/athletes/${id}?lang=en`}});
const between = (offense, defense) => [{type: 'offense', id: offense}, {type: 'defense', id: defense}];
const [PURDY, CMC, PINEIRO, HERBERT] = ['4361741', '3117251', '4034949', '4038941'];
const PLAYS = [
  {id: 'noplay', sequenceNumber: '30800', awayScore: 0, homeScore: 0, statYardage: -10, type: {text: 'Penalty'}, wallclock: '2026-12-18T01:26:38Z',
    text: '(No Huddle, Shotgun) B.Purdy pass incomplete deep right to G.Kittle. PENALTY on SF-V.Lowe, Offensive Holding, 10 yards, enforced at LAC 40 - No Play.',
    participants: [who('passer', PURDY), who('receiver', '3040151')], teamParticipants: between('25', '24')},
  {id: 'td', sequenceNumber: '33100', awayScore: 7, homeScore: 0, scoringPlay: true, scoreValue: 6, statYardage: 50, type: {text: 'Passing Touchdown'}, wallclock: '2026-12-18T01:27:37Z',
    text: '(Shotgun) B.Purdy pass short right to C.McCaffrey for 50 yards, TOUCHDOWN. E.Pineiro extra point is GOOD, Center-J.Weeks, Holder-C.Waitman.',
    pointAfterAttempt: {text: 'Extra Point Good', value: 1}, start: {distance: 16, yardsToEndzone: 50}, period: {number: 1}, clock: {displayValue: '10:36'},
    participants: [who('passer', PURDY), who('receiver', CMC), who('scorer', CMC), who('kicker', PINEIRO), who('patScorer', PINEIRO)], teamParticipants: between('25', '24')},
  {id: 'sack', sequenceNumber: '167400', awayScore: 7, homeScore: 0, statYardage: -5, type: {text: 'Sack'}, wallclock: '2026-12-18T02:22:16Z', isTurnover: false,
    text: '(Shotgun) J.Herbert sacked at LAC 1 for -5 yards (N.Bosa).', start: {distance: 8, yardsToEndzone: 94},
    participants: [who('passer', HERBERT), who('sackedBy', '4040605')], teamParticipants: between('24', '25')},
  {id: 'int', sequenceNumber: '178100', awayScore: 7, homeScore: 0, statYardage: 7, type: {text: 'Pass Interception Return'}, wallclock: '2026-12-18T02:26:21Z', isTurnover: true,
    text: '(Shotgun) B.Purdy pass deep left intended for D.Robinson INTERCEPTED by C.Hart [T.Tart] at LAC 29. C.Hart pushed ob at LAC 36 for 7 yards (J.Brendel).',
    start: {distance: 10, yardsToEndzone: 48}, participants: [who('passer', PURDY), who('returner', '4427404')], teamParticipants: between('25', '24')},
];
const GAME = {id: 'g', sides: {away: '25', home: '24'}};
const PLAYERS = {[PURDY]: {sid: 'purdy', pos: 'QB'}, [CMC]: {sid: 'cmc', pos: 'RB'}, [PINEIRO]: {sid: 'pineiro', pos: 'K'}, [HERBERT]: {sid: 'herbert', pos: 'QB'}, 'DEF|24': {sid: 'LAC', pos: 'DEF'}, 'DEF|25': {sid: 'SF', pos: 'DEF'}};
const feed = (plays = PLAYS, settings = S.PPR) => S.gameFeed(plays, GAME, PLAYERS, S.sleeperScorer(settings)).entries;
const pts = (entries, key) => (entries.find(e => e.key === key) || {}).pts;

test('plays are worth what the league pays for them', () => {
  const e = feed();
  assert.equal(pts(e, 'td|purdy'), 6);          // 50 yards and a touchdown pass
  assert.equal(pts(e, 'td|cmc'), 12);           // a catch, 50 yards and a touchdown
  assert.equal(pts(e, 'td|pineiro'), 1);
  assert.equal(pts(e, 'int|purdy'), -1);
  assert.equal(pts(e, 'int|LAC'), 2);
  assert.equal(pts(e, 'sack|SF'), 1);
  assert.equal(e.some(x => x.key.startsWith('noplay')), false, 'a play wiped out by a penalty scores nothing');
  assert.equal(pts(feed(PLAYS, Object.assign({}, S.PPR, {rec: 0.5, pass_td: 6})), 'td|cmc'), 11.5);
  assert.equal(pts(feed(PLAYS, Object.assign({}, S.PPR, {rec: 0.5, pass_td: 6})), 'td|purdy'), 8);
});

test('a yardage bonus lands on the play that earns it', () => {
  const run = (id, yd) => ({id, sequenceNumber: id, statYardage: yd, type: {text: 'Rush'}, text: `C.McCaffrey right end for ${yd} yards`, participants: [who('rusher', CMC)], teamParticipants: between('25', '24')});
  const e = S.gameFeed([run('1', 60), run('2', 39), run('3', 2)], GAME, PLAYERS, S.sleeperScorer({rush_yd: 0.1, bonus_rush_yd_100: 3})).entries;
  assert.deepEqual(e.map(x => x.pts), [6, 3.9, 3.2]);
});

const pl = sid => ({pl: {sid}});
const TEAMS = [
  {current: [pl('purdy'), {slot: 'FLEX', pl: null}, null], players: [{sid: 'purdy'}, {sid: 'cmc'}]},   // cmc is benched, FLEX is empty
  {current: [pl('LAC'), pl('herbert')], players: [{sid: 'LAC'}, {sid: 'herbert'}, {sid: 'pineiro'}]},
];

test('starters only: bench players and empty slots never reach the list', () => {
  const sides = S.starterSides(TEAMS);
  assert.deepEqual(sides, {purdy: 0, LAC: 1, herbert: 1});
  const list = S.matchupFeed(feed(), sides);
  assert.ok(feed().some(e => e.sid === 'cmc') && feed().some(e => e.sid === 'pineiro'), 'they did score');
  assert.deepEqual([...new Set(list.map(e => e.sid))].sort(), ['LAC', 'purdy']);
  assert.ok(list.every(e => e.side === sides[e.sid]));
  assert.deepEqual(S.matchupFeed(feed(), S.starterSides([{current: []}, {}])), []);
});

test('newest first, and each play once however often it is sent', () => {
  const sides = S.starterSides(TEAMS);
  const list = S.matchupFeed(feed([...PLAYS, ...PLAYS].reverse()), sides);
  assert.deepEqual(list, S.matchupFeed(feed(), sides));
  assert.deepEqual(S.matchupFeed([...feed(), ...feed()], sides), list);
  assert.equal(new Set(list.map(e => e.key)).size, list.length);
  assert.deepEqual(list.map(e => e.at), list.map(e => e.at).sort().reverse());
});

test('basketball: a made three with an assist, a steal, and team rebounds ignored', () => {
  const ids = (...a) => a.map(id => ({athlete: {id}}));
  const plays = [
    {id: '1', sequenceNumber: '1', shootingPlay: true, scoringPlay: true, pointsAttempted: 3, type: {text: 'Jump Shot'}, text: 'A makes 26-foot three point jumper (B assists)', participants: ids('1', '2')},
    {id: '2', sequenceNumber: '2', type: {text: 'Bad Pass Turnover'}, text: 'A bad pass (B steals)', participants: ids('1', '2')},
    {id: '3', sequenceNumber: '3', type: {text: 'Defensive Rebound'}, text: 'Pacers defensive team rebound', participants: ids('1')},
  ];
  const e = S.gameFeed(plays, GAME, {1: {sid: 'a', pos: 'PG'}, 2: {sid: 'b', pos: 'SG'}}, S.sleeperScorer({pts: 1, tpm: 0.5, ast: 1.5, stl: 3, to: -1, reb: 1.2}), true).entries;
  assert.deepEqual(e.map(x => [x.key, x.pts]), [['1|a', 3.5], ['1|b', 1.5], ['2|a', -1], ['2|b', 3]]);
});
