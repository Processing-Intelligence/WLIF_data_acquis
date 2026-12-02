"""
纯 SQLite 数据库管理（用户 + PLC连接配置 + 动态数据点 + 按天分文件时序数据）
- 主库 app.db：用户、PLC配置、数据点配置
- 时序库 data/history/data_YYYYMMDD.db：每天一个文件，存储当日采集数据
- 24小时连续采集，无触发信号
"""
import sqlite3
import os
from contextlib import contextmanager
from threading import Lock
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
MAIN_DB_PATH = os.path.join(DATA_DIR, "app.db")
HISTORY_DIR = os.path.join(DATA_DIR, "history")

_lock = Lock()

# ============ 主数据库连接 ============
def get_conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(MAIN_DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA cache_size=-64000")
    return conn

@contextmanager
def get_db():
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

# ============ 历史时序数据库连接（按天） ============
def get_history_db_path(date_str=None):
    """获取指定日期的历史数据库路径，date_str格式 YYYY-MM-DD，默认今天"""
    if date_str is None:
        date_str = datetime.now().strftime("%Y-%m-%d")
    os.makedirs(HISTORY_DIR, exist_ok=True)
    safe_date = date_str.replace("-", "")
    return os.path.join(HISTORY_DIR, f"data_{safe_date}.db")

def get_history_conn(date_str=None):
    """获取指定日期的历史数据库连接，自动建表建索引"""
    path = get_history_db_path(date_str)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA cache_size=-64000")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS plc_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            point_id INTEGER NOT NULL,
            point_name TEXT NOT NULL,
            value REAL
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_plc_data_ts ON plc_data(timestamp)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_plc_data_point ON plc_data(point_id)")
    conn.commit()
    return conn

def list_history_dates():
    """列出所有有数据的历史日期"""
    if not os.path.exists(HISTORY_DIR):
        return []
    dates = []
    for f in os.listdir(HISTORY_DIR):
        if f.startswith("data_") and f.endswith(".db"):
            # data_20260818.db -> 2026-08-18
            d = f[5:13]
            dates.append(f"{d[:4]}-{d[4:6]}-{d[6:8]}")
    return sorted(dates)

# 默认数据点（去掉触发信号，24小时连续采集）
DEFAULT_POINTS = [
    {"name": "电源电压", "db_number": 1, "offset": 2, "data_type": "INT", "sort_order": 1},
    {"name": "实时PWM值", "db_number": 1, "offset": 4, "data_type": "INT", "sort_order": 2},
    {"name": "实时换相频率", "db_number": 1, "offset": 6, "data_type": "INT", "sort_order": 3},
    {"name": "电机转速", "db_number": 1, "offset": 8, "data_type": "INT", "sort_order": 4},
    {"name": "状态", "db_number": 1, "offset": 10, "data_type": "INT", "sort_order": 5},
    {"name": "程序号", "db_number": 1, "offset": 12, "data_type": "BYTE", "sort_order": 6},
    {"name": "下压力", "db_number": 1, "offset": 14, "data_type": "INT", "sort_order": 7},
    {"name": "线速度", "db_number": 1, "offset": 16, "data_type": "INT", "sort_order": 8},
    {"name": "打磨往复次数", "db_number": 1, "offset": 18, "data_type": "INT", "sort_order": 9},
    {"name": "摆浮参数-横向", "db_number": 1, "offset": 20, "data_type": "INT", "sort_order": 10},
    {"name": "摆浮参数-纵向", "db_number": 1, "offset": 22, "data_type": "INT", "sort_order": 11},
    {"name": "修锐角度", "db_number": 1, "offset": 24, "data_type": "INT", "sort_order": 12},
    {"name": "修锐时间", "db_number": 1, "offset": 26, "data_type": "INT", "sort_order": 13},
]

def init_db():
    with get_db() as conn:
        # 用户表
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                hashed_password TEXT NOT NULL,
                full_name TEXT DEFAULT '',
                role TEXT DEFAULT 'viewer',
                is_active INTEGER DEFAULT 1,
                created_at TEXT DEFAULT (datetime('now', 'localtime'))
            )
        """)
        # PLC连接配置表（单行）
        conn.execute("""
            CREATE TABLE IF NOT EXISTS plc_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                name TEXT DEFAULT '默认PLC',
                ip TEXT NOT NULL DEFAULT '192.168.0.1',
                rack INTEGER DEFAULT 0,
                slot INTEGER DEFAULT 1,
                collect_interval_ms INTEGER DEFAULT 50,
                updated_at TEXT DEFAULT (datetime('now', 'localtime'))
            )
        """)
        # 动态数据点配置表（去掉 is_trigger 字段，但保留列兼容旧数据）
        conn.execute("""
            CREATE TABLE IF NOT EXISTS plc_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                db_number INTEGER NOT NULL DEFAULT 1,
                offset INTEGER NOT NULL DEFAULT 0,
                bit_offset INTEGER NOT NULL DEFAULT 0,
                data_type TEXT NOT NULL DEFAULT 'INT',
                is_trigger INTEGER DEFAULT 0,
                sort_order INTEGER DEFAULT 0,
                enabled INTEGER DEFAULT 1
            )
        """)
        # 旧表升级：增加 bit_offset 字段（兼容已有数据库）
        try:
            conn.execute("ALTER TABLE plc_points ADD COLUMN bit_offset INTEGER NOT NULL DEFAULT 0")
        except Exception:
            pass  # 字段已存在则忽略
        # 初始化默认连接配置
        if conn.execute("SELECT COUNT(*) as c FROM plc_config WHERE id=1").fetchone()["c"] == 0:
            conn.execute("INSERT INTO plc_config (id, ip) VALUES (1, '192.168.0.1')")
        # 初始化默认数据点
        if conn.execute("SELECT COUNT(*) as c FROM plc_points").fetchone()["c"] == 0:
            for p in DEFAULT_POINTS:
                conn.execute(
                    "INSERT INTO plc_points (name, db_number, offset, data_type, is_trigger, sort_order) VALUES (?,?,?,?,0,?)",
                    (p["name"], p["db_number"], p["offset"], p["data_type"], p["sort_order"])
                )
            print("[DB] 默认13个数据点已初始化（连续采集模式）")
        # 初始化默认管理员
        if conn.execute("SELECT COUNT(*) as c FROM users WHERE username='admin'").fetchone()["c"] == 0:
            from app.auth import hash_password
            conn.execute(
                "INSERT INTO users (username, hashed_password, full_name, role) VALUES (?,?,?,?)",
                ("admin", hash_password("admin123"), "系统管理员", "admin")
            )
            print("[DB] 默认管理员已创建: admin / admin123")
    # 确保历史数据目录存在
    os.makedirs(HISTORY_DIR, exist_ok=True)

def get_plc_config():
    with get_db() as conn:
        row = conn.execute("SELECT * FROM plc_config WHERE id=1").fetchone()
        return dict(row) if row else None

def get_plc_points(only_enabled=True):
    """获取所有数据点配置"""
    with get_db() as conn:
        sql = "SELECT * FROM plc_points"
        if only_enabled:
            sql += " WHERE enabled=1"
        sql += " ORDER BY sort_order ASC, id ASC"
        return [dict(row) for row in conn.execute(sql).fetchall()]

def get_trigger_point():
    """兼容旧接口，连续采集模式下返回 None"""
    return None

# ============ EAV时序数据批量写入（按天分文件） ============
_write_buffer = []  # [(date_str, timestamp, point_id, point_name, value), ...]
BUFFER_MAX = 200  # 一帧约13个点，200条约15帧，约0.75秒flush一次，降低查询延迟

def buffer_data_frame(timestamp: str, points: list, values: dict):
    """
    缓冲一帧数据（EAV展开为多行），按日期分文件写入
    timestamp: "YYYY-MM-DD HH:MM:SS.xxx"
    points: 数据点配置列表
    values: {point_id: value}
    """
    global _write_buffer
    date_str = timestamp[:10]  # YYYY-MM-DD
    for p in points:
        pid = p["id"]
        _write_buffer.append((date_str, timestamp, pid, p["name"], values.get(pid, 0)))
    if len(_write_buffer) >= BUFFER_MAX:
        flush_buffer()

def flush_buffer():
    """将缓冲数据按日期分组写入对应日期的数据库文件"""
    global _write_buffer
    if not _write_buffer:
        return
    batch = _write_buffer
    _write_buffer = []
    # 按日期分组
    by_date = {}
    for item in batch:
        date_str = item[0]
        if date_str not in by_date:
            by_date[date_str] = []
        by_date[date_str].append((item[1], item[2], item[3], item[4]))
    try:
        with _lock:
            for date_str, rows in by_date.items():
                conn = get_history_conn(date_str)
                try:
                    conn.executemany(
                        "INSERT INTO plc_data (timestamp, point_id, point_name, value) VALUES (?,?,?,?)",
                        rows
                    )
                    conn.commit()
                finally:
                    conn.close()
    except Exception as e:
        print(f"[DB] 批量写入失败: {e}")

def _date_range(start_date: str, end_date: str):
    """生成日期范围内的所有日期"""
    current = datetime.strptime(start_date, "%Y-%m-%d")
    end = datetime.strptime(end_date, "%Y-%m-%d")
    while current <= end:
        yield current.strftime("%Y-%m-%d")
        current += timedelta(days=1)

def query_history(start_time: str, end_time: str, point_ids=None, limit=500000):
    """
    跨天查询历史数据，返回宽表格式 [{time: "...", point_name1: val1, ...}, ...]
    limit 为 EAV 行数上限（= 时间戳数 × 数据点数），超出时保留最新数据
    """
    start_date = start_time[:10]
    end_date = end_time[:10]
    all_rows = []
    for date_str in _date_range(start_date, end_date):
        path = get_history_db_path(date_str)
        if not os.path.exists(path):
            continue
        conn = get_history_conn(date_str)
        try:
            sql = "SELECT timestamp, point_name, value FROM plc_data WHERE timestamp >= ? AND timestamp <= ?"
            params = [start_time, end_time]
            if point_ids:
                placeholders = ",".join(["?"] * len(point_ids))
                sql += f" AND point_id IN ({placeholders})"
                params.extend(point_ids)
            sql += " ORDER BY timestamp ASC"
            rows = conn.execute(sql, params).fetchall()
            all_rows.extend([dict(r) for r in rows])
        finally:
            conn.close()
    # 全局排序（升序）
    all_rows.sort(key=lambda x: x["timestamp"])
    # 超出上限时保留最新的 N 条（而非最旧的），避免最新数据被截断
    if len(all_rows) > limit:
        all_rows = all_rows[-limit:]
    # EAV -> 宽表
    result = {}
    order = []
    for row in all_rows:
        ts = row["timestamp"]
        if ts not in result:
            result[ts] = {"time": ts}
            order.append(ts)
        result[ts][row["point_name"]] = row["value"]
    return [result[ts] for ts in order]

def get_distinct_point_names(start_time=None, end_time=None):
    """获取历史数据中出现过的数据点名称（跨天查询）"""
    names = set()
    if start_time and end_time:
        start_date = start_time[:10]
        end_date = end_time[:10]
        dates = list(_date_range(start_date, end_date))
    else:
        dates = list_history_dates()
    for date_str in dates:
        path = get_history_db_path(date_str)
        if not os.path.exists(path):
            continue
        conn = get_history_conn(date_str)
        try:
            rows = conn.execute("SELECT DISTINCT point_name FROM plc_data ORDER BY point_name").fetchall()
            for r in rows:
                names.add(r["point_name"])
        finally:
            conn.close()
    return sorted(names)
