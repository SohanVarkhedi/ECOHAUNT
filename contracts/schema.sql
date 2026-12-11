-- GreenCampus DB contract v1.0. Data creates every table; Backend writes only anomalies + decisions.

CREATE TABLE IF NOT EXISTS zones (
  zone_id   TEXT PRIMARY KEY,          -- LAB, C1A, C1B, STAFF, AUDI, WASH, PUMP, CABIN
  name      TEXT NOT NULL,
  metrics   TEXT NOT NULL,             -- comma list: "energy" or "energy,water" or ""
  map_x INTEGER, map_y INTEGER, map_w INTEGER, map_h INTEGER   -- tile rectangle on the game map
);

CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY,          -- LAB-AC-1
  zone_id   TEXT NOT NULL REFERENCES zones(zone_id),
  kind      TEXT NOT NULL,             -- see CONTRACTS.md device kinds
  label     TEXT NOT NULL,
  rated_kw  REAL NOT NULL DEFAULT 0,
  rated_lpm REAL NOT NULL DEFAULT 0,   -- litres per minute when running
  always_on INTEGER NOT NULL DEFAULT 0 -- 1 = genuine 24x7 load (server, fridge)
);

CREATE TABLE IF NOT EXISTS readings (
  ts            TEXT NOT NULL,         -- 2026-11-02T02:15
  zone_id       TEXT NOT NULL REFERENCES zones(zone_id),
  metric        TEXT NOT NULL,         -- energy | water
  value         REAL NOT NULL,         -- kWh or L in the 15-min interval
  unit          TEXT NOT NULL,         -- kWh | L
  occupancy     INTEGER NOT NULL,      -- people present
  occupied      INTEGER NOT NULL,      -- occupancy > 0
  scheduled     INTEGER NOT NULL,      -- inside operating hours / booking
  day_type      TEXT NOT NULL,         -- weekday | saturday | sunday | holiday | exam
  hour          INTEGER NOT NULL,
  outdoor_temp_c REAL NOT NULL,
  PRIMARY KEY (ts, zone_id, metric)
);

-- Ground truth for evaluation only. Backend's detector must NEVER read this table.
CREATE TABLE IF NOT EXISTS ground_truth (
  ts       TEXT NOT NULL,
  zone_id  TEXT NOT NULL,
  metric   TEXT NOT NULL,
  scenario TEXT NOT NULL,              -- phantom_load | night_leak | ... | genuine
  PRIMARY KEY (ts, zone_id, metric)
);

-- Written by Backend.
CREATE TABLE IF NOT EXISTS anomalies (
  anomaly_id  TEXT PRIMARY KEY,        -- A000123
  ts          TEXT NOT NULL,
  zone_id     TEXT NOT NULL,
  metric      TEXT NOT NULL,
  actual      REAL NOT NULL,
  expected    REAL NOT NULL,
  robust_z    REAL NOT NULL,
  iforest     INTEGER NOT NULL,        -- 1 if Isolation Forest also flags
  confidence  TEXT NOT NULL,           -- high | review
  label       TEXT NOT NULL,
  explanation TEXT NOT NULL,
  acknowledged INTEGER NOT NULL DEFAULT 0
);

-- Written by Backend, one row per player action in a game session.
CREATE TABLE IF NOT EXISTS decisions (
  session_id TEXT NOT NULL,
  player     TEXT NOT NULL,
  mode       TEXT NOT NULL,            -- rookie | assisted | ghost
  night_id   TEXT NOT NULL,
  clock      TEXT NOT NULL,            -- HH:MM game time
  zone_id    TEXT NOT NULL,
  device_id  TEXT NOT NULL,
  action     TEXT NOT NULL,
  result     TEXT NOT NULL,            -- fixed_right | partial_fix | false_alarm | missed
  points     REAL NOT NULL,
  kwh_saved  REAL NOT NULL,
  l_saved    REAL NOT NULL,
  inr_saved  REAL NOT NULL
);
