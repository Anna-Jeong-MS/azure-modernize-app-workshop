import logging
import os
import socket
import threading
from datetime import date, timedelta

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

log = logging.getLogger("signage-hub.db")

# Connection settings come from libpq env vars: PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD, PGSSLMODE.
PGHOST = os.getenv("PGHOST", "")
# Keep replicas x pool size below the server's usable max_connections.
POOL_MAX_SIZE = max(1, int(os.getenv("PG_POOL_MAX_SIZE", "3")))
_INIT_LOCK_ID = 724001


class DatabaseUnavailable(Exception):
    pass


class _State:
    ready = False
    last_error: str | None = None


state = _State()
_pool: ConnectionPool | None = None
_stop = threading.Event()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS screens (
    screen_id     VARCHAR(16)  PRIMARY KEY,
    site_name     VARCHAR(100) NOT NULL,
    location_type VARCHAR(16)  NOT NULL CHECK (location_type IN ('ELEVATOR', 'OUTDOOR', 'STORE')),
    region        VARCHAR(50)  NOT NULL,
    status        VARCHAR(16)  NOT NULL DEFAULT 'ONLINE'
);
CREATE TABLE IF NOT EXISTS campaigns (
    id         SERIAL       PRIMARY KEY,
    advertiser VARCHAR(100) NOT NULL,
    title      VARCHAR(200) NOT NULL,
    category   VARCHAR(50)  NOT NULL,
    start_date DATE         NOT NULL,
    end_date   DATE         NOT NULL,
    budget_krw BIGINT       NOT NULL DEFAULT 0,
    status     VARCHAR(16)  NOT NULL DEFAULT 'ACTIVE'
);
CREATE TABLE IF NOT EXISTS impressions (
    id           BIGSERIAL   PRIMARY KEY,
    screen_id    VARCHAR(16) NOT NULL REFERENCES screens (screen_id),
    campaign_id  INT         NOT NULL REFERENCES campaigns (id),
    played_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    duration_sec INT         NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_impressions_played_at ON impressions (played_at);
"""

SCREENS = [
    ("SCR-0001", "강남 A오피스타워", "ELEVATOR", "서울 강남", "ONLINE"),
    ("SCR-0002", "강남 A오피스타워", "ELEVATOR", "서울 강남", "ONLINE"),
    ("SCR-0003", "역삼 B파이낸스센터", "ELEVATOR", "서울 강남", "ONLINE"),
    ("SCR-0004", "여의도 C트윈타워", "ELEVATOR", "서울 영등포", "ONLINE"),
    ("SCR-0005", "여의도 C트윈타워", "ELEVATOR", "서울 영등포", "OFFLINE"),
    ("SCR-0006", "광화문 D빌딩", "ELEVATOR", "서울 종로", "ONLINE"),
    ("SCR-0007", "판교 테크노밸리 E동", "ELEVATOR", "경기 성남", "ONLINE"),
    ("SCR-0008", "판교 테크노밸리 F동", "ELEVATOR", "경기 성남", "ONLINE"),
    ("SCR-0009", "목동 G아파트 101동", "ELEVATOR", "서울 양천", "ONLINE"),
    ("SCR-0010", "목동 G아파트 102동", "ELEVATOR", "서울 양천", "MAINTENANCE"),
    ("SCR-0011", "송도 H아파트 201동", "ELEVATOR", "인천 연수", "ONLINE"),
    ("SCR-0012", "해운대 I레지던스", "ELEVATOR", "부산 해운대", "ONLINE"),
    ("SCR-0013", "강남역 사거리 미디어폴", "OUTDOOR", "서울 강남", "ONLINE"),
    ("SCR-0014", "삼성역 대형 전광판", "OUTDOOR", "서울 강남", "ONLINE"),
    ("SCR-0015", "홍대입구역 미디어월", "OUTDOOR", "서울 마포", "ONLINE"),
    ("SCR-0016", "서면 교차로 전광판", "OUTDOOR", "부산 부산진", "OFFLINE"),
    ("SCR-0017", "여의도 쇼핑몰 1F 아트리움", "STORE", "서울 영등포", "ONLINE"),
    ("SCR-0018", "판교 쇼핑몰 B1 푸드홀", "STORE", "경기 성남", "ONLINE"),
    ("SCR-0019", "대구 쇼핑몰 정문", "STORE", "대구 중구", "ONLINE"),
    ("SCR-0020", "울산 쇼핑몰 스카이가든", "STORE", "울산 남구", "ONLINE"),
]

# (advertiser, title, category, start offset days, end offset days, budget KRW, status)
CAMPAIGNS = [
    ("더블루 백화점", "겨울 정기세일 프로모션", "유통", -10, 20, 50_000_000, "ACTIVE"),
    ("그린리빙 렌탈", "정수기 렌탈 신규 고객 이벤트", "렌탈", -30, 30, 30_000_000, "ACTIVE"),
    ("모빌리티원", "전기차 시승 캠페인", "자동차", -5, 25, 80_000_000, "ACTIVE"),
    ("헬시푸드", "새해 건강식 정기배송", "식품", -3, 40, 15_000_000, "ACTIVE"),
    ("넥스트뱅크", "모바일 적금 출시 기념", "금융", -14, 14, 60_000_000, "ACTIVE"),
    ("시티컬처", "연말 뮤지컬 얼리버드 예매", "문화", -20, 10, 20_000_000, "ACTIVE"),
    ("스마트홈랩", "AI 스피커 신제품 런칭", "가전", -60, -1, 40_000_000, "ENDED"),
    ("트래블온", "봄 시즌 항공권 사전 예약", "여행", 15, 60, 35_000_000, "SCHEDULED"),
]

SEED_IMPRESSIONS_SQL = """
WITH s AS (SELECT array_agg(screen_id) AS a FROM screens WHERE status = 'ONLINE'),
     c AS (SELECT array_agg(id) AS a FROM campaigns WHERE status = 'ACTIVE')
INSERT INTO impressions (screen_id, campaign_id, played_at, duration_sec)
SELECT s.a[1 + floor(random() * array_length(s.a, 1))::int],
       c.a[1 + floor(random() * array_length(c.a, 1))::int],
       now() - random() * interval '24 hours',
       (ARRAY[15, 20, 30])[1 + floor(random() * 3)::int]
FROM generate_series(1, 3000), s, c
"""


def resolve_host() -> list[str]:
    if not PGHOST:
        return []
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(PGHOST, None, proto=socket.IPPROTO_TCP)})
    except OSError:
        return []


def start() -> None:
    global _pool
    if not PGHOST:
        state.last_error = "PGHOST is not set"
        log.warning("PGHOST is not set; running without database")
        return
    _pool = ConnectionPool(
        conninfo="connect_timeout=5 application_name=hfn-signage-hub",
        min_size=1,
        max_size=POOL_MAX_SIZE,
        timeout=5,
        kwargs={"row_factory": dict_row},
        open=False,
    )
    _pool.open(wait=False)
    threading.Thread(target=_init_loop, name="db-init", daemon=True).start()


def stop() -> None:
    _stop.set()
    if _pool is not None:
        _pool.close()


def connection():
    if _pool is None or not state.ready:
        raise DatabaseUnavailable(state.last_error or "database is initializing")
    return _pool.connection()


def _init_loop() -> None:
    while not _stop.is_set():
        try:
            with _pool.connection() as conn:
                log.info("DB connected: %s (%s)", PGHOST, ", ".join(resolve_host()) or "unresolved")
                # Serialize schema/seed when several replicas start at once.
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (_INIT_LOCK_ID,))
                conn.execute(SCHEMA_SQL)
                log.info("schema initialized")
                if conn.execute("SELECT count(*) AS n FROM campaigns").fetchone()["n"] == 0:
                    _seed(conn)
                    log.info("seed completed")
                else:
                    log.info("seed skipped (data exists)")
            state.ready = True
            state.last_error = None
            return
        except Exception as exc:  # keep retrying until DB/network/secret is fixed
            message = str(exc).strip()
            state.last_error = message.splitlines()[0] if message else type(exc).__name__
            log.warning("DB init failed, retrying in 5s: %s", state.last_error)
            _stop.wait(5)


def _seed(conn) -> None:
    today = date.today()
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO screens (screen_id, site_name, location_type, region, status) VALUES (%s, %s, %s, %s, %s)",
            SCREENS,
        )
        cur.executemany(
            "INSERT INTO campaigns (advertiser, title, category, start_date, end_date, budget_krw, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [
                (adv, title, cat, today + timedelta(days=s), today + timedelta(days=e), budget, status)
                for adv, title, cat, s, e, budget, status in CAMPAIGNS
            ],
        )
        cur.execute(SEED_IMPRESSIONS_SQL)


# ---------- queries ----------

def ping() -> str:
    with connection() as conn:
        return conn.execute("SELECT version() AS v").fetchone()["v"]


def get_summary() -> dict:
    with connection() as conn:
        return conn.execute(
            """
            SELECT
              (SELECT count(*) FROM impressions
                WHERE played_at >= date_trunc('day', now() AT TIME ZONE 'Asia/Seoul') AT TIME ZONE 'Asia/Seoul') AS today_impressions,
              (SELECT count(*) FROM campaigns
                WHERE status = 'ACTIVE' AND current_date BETWEEN start_date AND end_date) AS active_campaigns,
              (SELECT count(*) FROM screens WHERE status = 'ONLINE') AS online_screens,
              (SELECT count(*) FROM screens) AS total_screens
            """
        ).fetchone()


def top_campaigns(limit: int = 5) -> list[dict]:
    with connection() as conn:
        return conn.execute(
            """
            SELECT c.id, c.advertiser, c.title, c.category, count(i.id) AS impressions
            FROM campaigns c
            LEFT JOIN impressions i ON i.campaign_id = c.id AND i.played_at > now() - interval '24 hours'
            GROUP BY c.id
            ORDER BY impressions DESC, c.id
            LIMIT %s
            """,
            (limit,),
        ).fetchall()


def hourly_stats() -> list[dict]:
    with connection() as conn:
        return conn.execute(
            """
            SELECT to_char(g.h, 'HH24') AS hour, coalesce(x.cnt, 0) AS impressions
            FROM generate_series(
                   date_trunc('hour', now() AT TIME ZONE 'Asia/Seoul') - interval '23 hours',
                   date_trunc('hour', now() AT TIME ZONE 'Asia/Seoul'),
                   interval '1 hour') AS g(h)
            LEFT JOIN (
                SELECT date_trunc('hour', played_at AT TIME ZONE 'Asia/Seoul') AS hh, count(*) AS cnt
                FROM impressions
                WHERE played_at > now() - interval '24 hours'
                GROUP BY 1
            ) x ON x.hh = g.h
            ORDER BY g.h
            """
        ).fetchall()


def search_campaigns(search: str) -> list[dict]:
    with connection() as conn:
        return conn.execute(
            """
            SELECT id, advertiser, title, category, start_date, end_date, budget_krw, status
            FROM campaigns
            WHERE %(q)s = '' OR advertiser ILIKE %(p)s OR title ILIKE %(p)s OR category ILIKE %(p)s
            ORDER BY id
            """,
            {"q": search, "p": f"%{search}%"},
        ).fetchall()


def create_campaign(data: dict) -> dict:
    with connection() as conn:
        return conn.execute(
            """
            INSERT INTO campaigns (advertiser, title, category, start_date, end_date, budget_krw, status)
            VALUES (%(advertiser)s, %(title)s, %(category)s, %(start_date)s, %(end_date)s, %(budget_krw)s,
                    CASE WHEN %(start_date)s > current_date THEN 'SCHEDULED'
                         WHEN %(end_date)s < current_date THEN 'ENDED'
                         ELSE 'ACTIVE' END)
            RETURNING id, advertiser, title, category, start_date, end_date, budget_krw, status
            """,
            data,
        ).fetchone()


def list_screens() -> list[dict]:
    with connection() as conn:
        return conn.execute(
            """
            SELECT s.screen_id, s.site_name, s.location_type, s.region, s.status, count(i.id) AS impressions_24h
            FROM screens s
            LEFT JOIN impressions i ON i.screen_id = s.screen_id AND i.played_at > now() - interval '24 hours'
            GROUP BY s.screen_id
            ORDER BY s.screen_id
            """
        ).fetchall()


def playlist(screen_id: str) -> tuple[dict | None, list[dict]]:
    """Return the screen and its playlist, recording one impression for the first item."""
    with connection() as conn:
        screen = conn.execute(
            "SELECT screen_id, site_name, location_type, region FROM screens WHERE screen_id = %s",
            (screen_id,),
        ).fetchone()
        if screen is None:
            return None, []
        items = conn.execute(
            """
            SELECT id, advertiser, title, category
            FROM campaigns
            WHERE status = 'ACTIVE' AND current_date BETWEEN start_date AND end_date
            ORDER BY random()
            LIMIT 5
            """
        ).fetchall()
        if items:
            conn.execute(
                "INSERT INTO impressions (screen_id, campaign_id, duration_sec) VALUES (%s, %s, %s)",
                (screen_id, items[0]["id"], 15),
            )
        return screen, items
