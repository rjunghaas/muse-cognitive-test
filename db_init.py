import json
import argparse
import psycopg2
from psycopg2.extras import RealDictCursor
from pathlib import Path
from datetime import datetime

# Database connection settings — match your docker-compose.yml
DB_CONFIG = {
    'host':     'localhost',
    'port':     5432,
    'dbname':   'muse_cognitive',
    'user':     'muse',
    'password': 'your_password',
}

ANALYZED_DIR = Path('./data/analyzed')

CREATE_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id              TEXT PRIMARY KEY,
    analyzed_at             TIMESTAMP,
    pipeline_version        TEXT,
    time_of_day_hour        INTEGER,
    eeg_samples_recorded    INTEGER,
    eeg_duration_seconds    FLOAT,
    nback_erp_epochs_total  INTEGER,
    nback_erp_epochs_kept   INTEGER,
    nback_erp_artifact_rate FLOAT,
    erd_artifact_rate       FLOAT,
    rt_erp_epochs_total     INTEGER,
    rt_erp_epochs_kept      INTEGER,
    rt_erp_artifact_rate    FLOAT,
    rt_beta_artifact_rate   FLOAT,
    overall_artifact_rate   FLOAT
);

CREATE TABLE IF NOT EXISTS covariates (
    session_id              TEXT PRIMARY KEY REFERENCES sessions(session_id),
    sleep_hours             FLOAT,
    sleep_quality           INTEGER,
    caffeine_last_2hr       BOOLEAN,
    caffeine_cups           INTEGER,
    alcohol_last_12hr       BOOLEAN,
    exercise_today          TEXT,
    hours_since_meal        TEXT,
    stress_level            INTEGER,
    mood                    INTEGER
);

CREATE TABLE IF NOT EXISTS baseline_metrics (
    id                      SERIAL PRIMARY KEY,
    session_id              TEXT REFERENCES sessions(session_id),
    channel                 TEXT,
    delta_abs               FLOAT,
    delta_rel               FLOAT,
    theta_abs               FLOAT,
    theta_rel               FLOAT,
    alpha_abs               FLOAT,
    alpha_rel               FLOAT,
    beta_abs                FLOAT,
    beta_rel                FLOAT,
    gamma_abs               FLOAT,
    gamma_rel               FLOAT,
    UNIQUE(session_id, channel)
);

CREATE TABLE IF NOT EXISTS baseline_composites (
    session_id                  TEXT PRIMARY KEY REFERENCES sessions(session_id),
    baseline_duration_seconds   FLOAT,
    frontal_alpha_asymmetry     FLOAT,
    frontal_theta_beta_ratio    FLOAT,
    mean_alpha_rel              FLOAT,
    mean_theta_rel              FLOAT
);

CREATE TABLE IF NOT EXISTS nback_eeg_metrics (
    session_id              TEXT PRIMARY KEY REFERENCES sessions(session_id),
    frontal_theta_af7       FLOAT,
    frontal_theta_af8       FLOAT,
    theta_alpha_af7         FLOAT,
    theta_alpha_af8         FLOAT,
    alpha_erd_tp9           FLOAT,
    alpha_erd_af7           FLOAT,
    alpha_erd_af8           FLOAT,
    alpha_erd_tp10          FLOAT,
    p300_latency_ms         FLOAT,
    p300_amplitude_uv       FLOAT
);

CREATE TABLE IF NOT EXISTS rt_eeg_metrics (
    session_id              TEXT PRIMARY KEY REFERENCES sessions(session_id),
    beta_pre_stimulus_af7   FLOAT,
    beta_pre_stimulus_af8   FLOAT
);

CREATE TABLE IF NOT EXISTS nback_behavioral (
    session_id              TEXT PRIMARY KEY REFERENCES sessions(session_id),
    total_trials            INTEGER,
    total_targets           INTEGER,
    hits                    INTEGER,
    misses                  INTEGER,
    false_alarms            INTEGER,
    correct_rejections      INTEGER,
    accuracy_pct            FLOAT,
    d_prime                 FLOAT,
    mean_rt_ms              FLOAT,
    std_rt_ms               FLOAT
);

CREATE TABLE IF NOT EXISTS rt_behavioral (
    session_id              TEXT PRIMARY KEY REFERENCES sessions(session_id),
    total_trials            INTEGER,
    missed                  INTEGER,
    mean_rt_ms              FLOAT,
    std_rt_ms               FLOAT,
    min_rt_ms               FLOAT,
    max_rt_ms               FLOAT,
    cv_rt                   FLOAT
);
"""


def connect():
    return psycopg2.connect(**DB_CONFIG)


def create_tables(conn):
    with conn.cursor() as cur:
        cur.execute(CREATE_TABLES_SQL)
    conn.commit()
    print("Tables created or already exist.")


def session_exists(conn, session_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM sessions WHERE session_id = %s",
            (session_id,)
        )
        return cur.fetchone() is not None


def load_json_file(path):
    with open(path) as f:
        return json.load(f)


def insert_session(conn, m):
    dq = m.get('data_quality', {})
    cov = m.get('covariates', {})

    # Derive time_of_day_hour from session_id if available
    try:
        dt = datetime.fromisoformat(m['session_id'])
        time_of_day_hour = dt.hour
    except Exception:
        time_of_day_hour = None

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO sessions (
                session_id, analyzed_at, pipeline_version,
                time_of_day_hour, eeg_samples_recorded, eeg_duration_seconds,
                nback_erp_epochs_total, nback_erp_epochs_kept,
                nback_erp_artifact_rate, erd_artifact_rate,
                rt_erp_epochs_total, rt_erp_epochs_kept,
                rt_erp_artifact_rate, rt_beta_artifact_rate,
                overall_artifact_rate
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            m.get('analyzed_at'),
            m.get('pipeline_version'),
            time_of_day_hour,
            dq.get('eeg_samples_recorded'),
            dq.get('eeg_duration_seconds'),
            dq.get('nback_erp_epochs_total'),
            dq.get('nback_erp_epochs_kept'),
            dq.get('nback_erp_artifact_rate'),
            dq.get('erd_artifact_rate'),
            dq.get('rt_erp_epochs_total'),
            dq.get('rt_erp_epochs_kept'),
            dq.get('rt_erp_artifact_rate'),
            dq.get('rt_beta_artifact_rate'),
            dq.get('overall_artifact_rate'),
        ))
    conn.commit()


def insert_covariates(conn, m):
    cov = m.get('covariates', {})
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO covariates (
                session_id, sleep_hours, sleep_quality,
                caffeine_last_2hr, caffeine_cups, alcohol_last_12hr,
                exercise_today, hours_since_meal, stress_level, mood
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            cov.get('sleep_hours'),
            cov.get('sleep_quality'),
            cov.get('caffeine_last_2hr'),
            cov.get('caffeine_cups_equivalent'),
            cov.get('alcohol_last_12hr'),
            cov.get('exercise_today'),
            cov.get('hours_since_meal'),
            cov.get('stress_level'),
            cov.get('mood'),
        ))
    conn.commit()


def insert_baseline_metrics(conn, m):
    baseline = m.get('baseline', {})
    channels = baseline.get('channels', {})

    for channel, powers in channels.items():
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO baseline_metrics (
                    session_id, channel,
                    delta_abs, delta_rel,
                    theta_abs, theta_rel,
                    alpha_abs, alpha_rel,
                    beta_abs,  beta_rel,
                    gamma_abs, gamma_rel
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (session_id, channel) DO NOTHING
            """, (
                m['session_id'],
                channel,
                powers.get('delta_abs'),
                powers.get('delta_rel'),
                powers.get('theta_abs'),
                powers.get('theta_rel'),
                powers.get('alpha_abs'),
                powers.get('alpha_rel'),
                powers.get('beta_abs'),
                powers.get('beta_rel'),
                powers.get('gamma_abs'),
                powers.get('gamma_rel'),
            ))
    conn.commit()


def insert_baseline_composites(conn, m):
    baseline = m.get('baseline', {})
    composite = baseline.get('composite', {})

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO baseline_composites (
                session_id, baseline_duration_seconds,
                frontal_alpha_asymmetry, frontal_theta_beta_ratio,
                mean_alpha_rel, mean_theta_rel
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            baseline.get('duration_seconds'),
            composite.get('frontal_alpha_asymmetry'),
            composite.get('frontal_theta_beta_ratio'),
            composite.get('mean_alpha_rel'),
            composite.get('mean_theta_rel'),
        ))
    conn.commit()


def insert_nback_eeg_metrics(conn, m):
    nback = m.get('nback', {})
    task  = nback.get('task_window', {})
    erd   = nback.get('alpha_erd_pct', {})
    p300  = nback.get('p300', {})
    ft    = task.get('frontal_theta_abs', {})
    ta    = task.get('theta_alpha_ratio', {})

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO nback_eeg_metrics (
                session_id,
                frontal_theta_af7, frontal_theta_af8,
                theta_alpha_af7,   theta_alpha_af8,
                alpha_erd_tp9,     alpha_erd_af7,
                alpha_erd_af8,     alpha_erd_tp10,
                p300_latency_ms,   p300_amplitude_uv
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            ft.get('AF7'),
            ft.get('AF8'),
            ta.get('AF7'),
            ta.get('AF8'),
            erd.get('TP9'),
            erd.get('AF7'),
            erd.get('AF8'),
            erd.get('TP10'),
            p300.get('latency_ms'),
            p300.get('amplitude_uv'),
        ))
    conn.commit()


def insert_rt_eeg_metrics(conn, m):
    rt   = m.get('reaction_time', {})
    beta = rt.get('beta_pre_stimulus_abs', {})

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO rt_eeg_metrics (
                session_id,
                beta_pre_stimulus_af7,
                beta_pre_stimulus_af8
            ) VALUES (%s, %s, %s)
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            beta.get('AF7'),
            beta.get('AF8'),
        ))
    conn.commit()


def insert_nback_behavioral(conn, m):
    nb = m.get('behavioral', {}).get('nback', {})

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO nback_behavioral (
                session_id, total_trials, total_targets,
                hits, misses, false_alarms, correct_rejections,
                accuracy_pct, d_prime, mean_rt_ms, std_rt_ms
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            nb.get('total_trials'),
            nb.get('total_targets'),
            nb.get('hits'),
            nb.get('misses'),
            nb.get('false_alarms'),
            nb.get('correct_rejections'),
            nb.get('accuracy_pct'),
            nb.get('d_prime'),
            nb.get('mean_rt_ms'),
            nb.get('std_rt_ms'),
        ))
    conn.commit()


def insert_rt_behavioral(conn, m):
    rt = m.get('behavioral', {}).get('reaction_time', {})

    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO rt_behavioral (
                session_id, total_trials, missed,
                mean_rt_ms, std_rt_ms, min_rt_ms, max_rt_ms, cv_rt
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO NOTHING
        """, (
            m['session_id'],
            rt.get('total_trials'),
            rt.get('missed'),
            rt.get('mean_rt_ms'),
            rt.get('std_rt_ms'),
            rt.get('min_rt_ms'),
            rt.get('max_rt_ms'),
            rt.get('cv_rt'),
        ))
    conn.commit()


def load_session(conn, path, overwrite=False):
    m = load_json_file(path)
    session_id = m.get('session_id')

    if not session_id:
        print(f"  SKIP {path.name} — no session_id found")
        return False

    if session_exists(conn, session_id):
        if overwrite:
            delete_session(conn, session_id)
        else:
            print(f"  SKIP {path.name} — already in database")
            return False

    insert_session(conn, m)
    insert_covariates(conn, m)
    insert_baseline_metrics(conn, m)
    insert_baseline_composites(conn, m)
    insert_nback_eeg_metrics(conn, m)
    insert_rt_eeg_metrics(conn, m)
    insert_nback_behavioral(conn, m)
    insert_rt_behavioral(conn, m)

    print(f"  LOADED {path.name}")
    return True


def delete_session(conn, session_id):
    """Delete all rows for a session in correct foreign key order."""
    tables = [
        'rt_behavioral',
        'nback_behavioral',
        'rt_eeg_metrics',
        'nback_eeg_metrics',
        'baseline_composites',
        'baseline_metrics',
        'covariates',
        'sessions',
    ]
    with conn.cursor() as cur:
        for table in tables:
            cur.execute(
                f"DELETE FROM {table} WHERE session_id = %s",
                (session_id,)
            )
    conn.commit()
    print(f"  DELETED existing data for {session_id}")


def main():
    parser = argparse.ArgumentParser(
        description='Load analyzed session JSONs into Postgres.')
    parser.add_argument(
        '--file', type=str, default=None,
        help='Load a single JSON file instead of scanning /data/analyzed/')
    parser.add_argument(
        '--overwrite', action='store_true',
        help='Delete and replace existing session data if session_id already exists')
    args = parser.parse_args()

    print("Connecting to database...")
    conn = connect()
    create_tables(conn)

    if args.file:
        files = [Path(args.file)]
    else:
        files = sorted(ANALYZED_DIR.glob('*_analyzed.json'))
        print(f"Found {len(files)} analyzed session files.")

    loaded  = 0
    skipped = 0

    for path in files:
        result = load_session(conn, path, overwrite=args.overwrite)
        if result:
            loaded += 1
        else:
            skipped += 1

    conn.close()
    print(f"\nDone. Loaded: {loaded}  Skipped: {skipped}")


if __name__ == '__main__':
    main()