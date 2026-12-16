/*
 * SIÈCLE Community Design & Creator Awards — calendrier officiel 2027.
 * Les horaires sont définis en heure de Paris (Europe/Paris).
 * Les clôtures sont fixées à 23 h 59 min 59 s le jour indiqué, heure de Paris.
 */
window.SCLCreatorAwardsConfig = Object.freeze({
  edition: '2027',
  timezone: 'Europe/Paris',
  sessions: Object.freeze([
    Object.freeze({
      id: '01',
      openAt: '2027-02-12T20:00:00+01:00',
      closeAt: '2027-02-28T23:59:59+01:00',
      month: 'FÉVRIER',
      drop: 'DROP 01'
    }),
    Object.freeze({
      id: '02',
      openAt: '2027-07-02T20:00:00+02:00',
      closeAt: '2027-07-18T23:59:59+02:00',
      month: 'JUILLET',
      drop: 'DROP 02'
    }),
    Object.freeze({
      id: '03',
      openAt: '2027-11-05T20:00:00+01:00',
      closeAt: '2027-11-21T23:59:59+01:00',
      month: 'NOVEMBRE',
      drop: 'DROP 03'
    })
  ]),
  finaleAt: '2027-12-18T20:00:00+01:00',
  scoring: Object.freeze({ community: 60, jury: 40 })
});
