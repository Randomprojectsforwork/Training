-- Canonical SQLite schema. Rebuilt from the git-tracked CSVs; never hand-edited.
-- See schema/DATA_MODEL.md for the full explanation.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS exercises (
    exercise_id     TEXT PRIMARY KEY,
    display_name    TEXT NOT NULL,
    goal_group      TEXT NOT NULL,          -- level 1: rolls up for goals/volume
    movement        TEXT NOT NULL,          -- level 2: near-identical variants share this
    bar             TEXT,
    footwear        TEXT,
    grip            TEXT,
    box_height_in   REAL,
    deficit_in      REAL,
    pause           INTEGER,                -- 0/1
    tempo           INTEGER,
    feet_up         INTEGER,
    unilateral      INTEGER,
    from_pins       INTEGER,
    is_competition  INTEGER,
    status          TEXT DEFAULT 'auto',    -- 'auto' | 'curated'
    notes           TEXT
);

-- aliases split out of the CSV's pipe-delimited column for fast lookup
CREATE TABLE IF NOT EXISTS exercise_aliases (
    alias_norm      TEXT PRIMARY KEY,       -- normalized (lower, no punct)
    exercise_id     TEXT NOT NULL REFERENCES exercises(exercise_id)
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id      INTEGER PRIMARY KEY,
    date            TEXT NOT NULL,
    block           TEXT,
    week            INTEGER,
    day_label       TEXT,
    bodyweight      REAL,
    sleep_hours     REAL,
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS sets (
    set_id            INTEGER PRIMARY KEY,
    session_id        INTEGER REFERENCES sessions(session_id),
    date              TEXT NOT NULL,
    exercise_id       TEXT REFERENCES exercises(exercise_id),
    raw_name          TEXT,
    pri_acc           TEXT,
    set_index         INTEGER,                -- ordinal of this exercise within the session
    sets              REAL DEFAULT 1,         -- # of sets this row represents (log groups accessories)
    reps              REAL,
    weight            REAL,
    intensity         REAL,
    rpe               REAL,
    rest_min          REAL,
    volume            REAL,
    unit              TEXT DEFAULT 'lb',
    est_1rm           REAL,
    planned_reps      REAL,
    planned_weight    REAL,
    planned_intensity REAL,
    is_planned_only   INTEGER DEFAULT 0,
    notes             TEXT
);

CREATE TABLE IF NOT EXISTS goals (
    goal_id       TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    goal_group    TEXT,
    movement      TEXT,
    exercise_id   TEXT REFERENCES exercises(exercise_id),
    metric        TEXT NOT NULL,            -- est_1rm|rep_max|time|volume|distance
    target_value  REAL NOT NULL,
    direction     TEXT DEFAULT '>=',        -- '>=' | '<='
    target_date   TEXT,
    status        TEXT DEFAULT 'active',
    notes         TEXT
);

-- ---------------------------------------------------------------------------
-- WOD library: named, repeatable conditioning workouts. The workout is the unit
-- of comparison over time; components matter only in the context of the workout.
-- A session can hold BOTH strength `sets` AND `workout_results` (WOD after lifting).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS workouts (
    workout_id       TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    category         TEXT,                    -- benchmark | scaled | personal
    format           TEXT,                    -- for_time | amrap | rounds_for_time | chipper | emom
    rounds           INTEGER,                 -- prescribed rounds, if fixed
    time_cap_min     REAL,
    scaling_of       TEXT REFERENCES workouts(workout_id),  -- e.g. Modified Murph -> Murph
    benchmark_target TEXT,                    -- e.g. "sub 50 min"
    description      TEXT,
    source           TEXT,
    notes            TEXT
);

-- ordered movements that make up a workout; link to the exercise dictionary
-- where a canonical match exists (so components are reusable building blocks)
CREATE TABLE IF NOT EXISTS workout_components (
    workout_id   TEXT NOT NULL REFERENCES workouts(workout_id),
    seq          INTEGER NOT NULL,
    exercise_id  TEXT REFERENCES exercises(exercise_id),
    raw_movement TEXT,
    reps         REAL,
    load_lb      REAL,
    distance_m   REAL,
    cals         REAL,
    unit         TEXT,
    notes        TEXT,
    PRIMARY KEY (workout_id, seq)
);

-- dated performances of a workout (the thing you compare over time)
CREATE TABLE IF NOT EXISTS workout_results (
    result_id    INTEGER PRIMARY KEY,
    session_id   INTEGER REFERENCES sessions(session_id),
    date         TEXT NOT NULL,
    workout_id   TEXT REFERENCES workouts(workout_id),
    scaling_note TEXT,                        -- "20lb vest, walked the runs"
    score_type   TEXT,                        -- time | rounds_reps | reps | load
    score_seconds REAL,                       -- for time-based
    score_rounds REAL,
    score_reps   REAL,
    load_lb      REAL,
    notes        TEXT
);

CREATE INDEX IF NOT EXISTS ix_wc_workout       ON workout_components(workout_id);
CREATE INDEX IF NOT EXISTS ix_wr_workout       ON workout_results(workout_id);
CREATE INDEX IF NOT EXISTS ix_wr_date          ON workout_results(date);
CREATE INDEX IF NOT EXISTS ix_sets_date        ON sets(date);
CREATE INDEX IF NOT EXISTS ix_sets_exercise    ON sets(exercise_id);
CREATE INDEX IF NOT EXISTS ix_sets_session     ON sets(session_id);
CREATE INDEX IF NOT EXISTS ix_ex_group_move    ON exercises(goal_group, movement);
