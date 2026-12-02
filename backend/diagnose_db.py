#!/usr/bin/env python3
"""
数据库数据一致性诊断脚本
用法: cd backend && python diagnose_db.py [日期 YYYY-MM-DD]
作用: 分析历史数据库中是否存在时间戳重复、数据覆盖、采集间隔异常等问题
      定位"500ms内数据一致"的根本原因
"""
import sys
import os
import sqlite3
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.database import get_history_db_path, HISTORY_DIR


def parse_ts(ts_str):
    """解析时间戳字符串为 datetime 对象（支持毫秒和微秒）"""
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(ts_str, fmt)
        except ValueError:
            continue
    return None


def diagnose_date(date_str):
    """诊断指定日期的数据库"""
    db_path = get_history_db_path(date_str)
    if not os.path.exists(db_path):
        print(f"  数据库文件不存在: {db_path}")
        return

    print(f"\n{'='*60}")
    print(f"  诊断日期: {date_str}")
    print(f"  数据库: {db_path}")
    print(f"  文件大小: {os.path.getsize(db_path) / 1024 / 1024:.2f} MB")
    print(f"{'='*60}")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    # 1. 基本统计
    total = conn.execute("SELECT COUNT(*) as c FROM plc_data").fetchone()["c"]
    if total == 0:
        print("  该数据库无数据")
        conn.close()
        return

    distinct_ts = conn.execute("SELECT COUNT(DISTINCT timestamp) as c FROM plc_data").fetchone()["c"]
    distinct_points = conn.execute("SELECT COUNT(DISTINCT point_name) as c FROM plc_data").fetchone()["c"]
    point_names = [r["point_name"] for r in conn.execute(
        "SELECT DISTINCT point_name FROM plc_data ORDER BY point_name"
    ).fetchall()]

    print(f"\n[基本统计]")
    print(f"  总记录数: {total}")
    print(f"  唯一时间戳数: {distinct_ts}")
    print(f"  数据点数: {distinct_points}")
    print(f"  平均每时间戳记录数: {total / distinct_ts:.1f}")
    print(f"  数据点列表: {', '.join(point_names)}")

    # 2. 时间戳重复检查
    print(f"\n[时间戳重复检查]")
    dup_rows = conn.execute("""
        SELECT timestamp, COUNT(*) as cnt
        FROM plc_data
        GROUP BY timestamp
        HAVING cnt > ?
        ORDER BY cnt DESC
        LIMIT 20
    """, (distinct_points,)).fetchall()

    if dup_rows:
        print(f"  ⚠️  发现 {len(dup_rows)} 个时间戳的记录数超过数据点数（可能存在重复写入）:")
        for r in dup_rows[:10]:
            print(f"    - {r['timestamp']}: {r['cnt']} 条记录（期望 {distinct_points} 条）")
    else:
        print(f"  ✓ 每个时间戳的记录数正常（均为 {distinct_points} 条）")

    # 检查同一时间戳同一数据点是否有多条记录（真正的重复/覆盖证据）
    true_dup = conn.execute("""
        SELECT timestamp, point_name, COUNT(*) as cnt, GROUP_CONCAT(value) as vals
        FROM plc_data
        GROUP BY timestamp, point_name
        HAVING cnt > 1
        ORDER BY cnt DESC
        LIMIT 20
    """).fetchall()

    if true_dup:
        print(f"\n  ⚠️  发现 {len(true_dup)} 组 (时间戳+数据点) 重复记录（这是真正的重复写入）:")
        for r in true_dup[:10]:
            print(f"    - {r['timestamp']} | {r['point_name']}: {r['cnt']}条, 值=[{r['vals']}]")
    else:
        print(f"  ✓ 无 (时间戳+数据点) 重复记录")

    # 3. 采集间隔分析
    print(f"\n[采集间隔分析]")
    timestamps = [r["timestamp"] for r in conn.execute(
        "SELECT DISTINCT timestamp FROM plc_data ORDER BY timestamp ASC"
    ).fetchall()]

    if len(timestamps) < 2:
        print("  时间戳不足，无法分析间隔")
    else:
        intervals = []
        for i in range(1, len(timestamps)):
            t1 = parse_ts(timestamps[i-1])
            t2 = parse_ts(timestamps[i])
            if t1 and t2:
                intervals.append((t2 - t1).total_seconds() * 1000)

        if intervals:
            avg_interval = sum(intervals) / len(intervals)
            min_interval = min(intervals)
            max_interval = max(intervals)
            # 统计间隔分布
            zero_count = sum(1 for x in intervals if x == 0)
            under_10ms = sum(1 for x in intervals if 0 < x < 10)
            ten_50ms = sum(1 for x in intervals if 10 <= x < 50)
            fifty_100ms = sum(1 for x in intervals if 50 <= x < 100)
            over_100ms = sum(1 for x in intervals if x >= 100)

            print(f"  时间戳数量: {len(timestamps)}")
            print(f"  平均间隔: {avg_interval:.2f} ms")
            print(f"  最小间隔: {min_interval:.2f} ms")
            print(f"  最大间隔: {max_interval:.2f} ms")
            print(f"  间隔分布:")
            print(f"    0ms (重复时间戳): {zero_count} 次")
            print(f"    0~10ms: {under_10ms} 次")
            print(f"    10~50ms: {ten_50ms} 次")
            print(f"    50~100ms: {fifty_100ms} 次")
            print(f"    >100ms: {over_100ms} 次")

            if zero_count > 0:
                print(f"\n  ⚠️  存在 {zero_count} 个0ms间隔（重复时间戳），可能导致查询时宽表转换覆盖")
                # 找出前几个重复的时间戳
                dup_ts = [timestamps[i] for i in range(1, len(timestamps)) if timestamps[i] == timestamps[i-1]]
                print(f"     重复时间戳示例: {dup_ts[:5]}")

    # 4. 500ms窗口内数据变化分析
    print(f"\n[500ms窗口数据变化分析]")
    # 取每个数据点，按时间排序，检查相邻值是否变化
    for point_name in point_names[:5]:  # 只分析前5个点，避免输出过多
        rows = conn.execute(
            "SELECT timestamp, value FROM plc_data WHERE point_name = ? ORDER BY timestamp ASC",
            (point_name,)
        ).fetchall()
        if len(rows) < 2:
            continue

        # 统计值变化次数
        change_count = 0
        same_count = 0
        for i in range(1, len(rows)):
            if rows[i]["value"] != rows[i-1]["value"]:
                change_count += 1
            else:
                same_count += 1

        # 找连续相同值的最大长度
        max_streak = 1
        current_streak = 1
        max_streak_start = rows[0]["timestamp"]
        current_start = rows[0]["timestamp"]
        for i in range(1, len(rows)):
            if rows[i]["value"] == rows[i-1]["value"]:
                current_streak += 1
            else:
                if current_streak > max_streak:
                    max_streak = current_streak
                    max_streak_start = current_start
                current_streak = 1
                current_start = rows[i]["timestamp"]
        if current_streak > max_streak:
            max_streak = current_streak
            max_streak_start = current_start

        change_rate = change_count / (len(rows) - 1) * 100 if len(rows) > 1 else 0
        print(f"\n  「{point_name}」:")
        print(f"    总记录: {len(rows)}, 值变化: {change_count}次 ({change_rate:.1f}%), 值未变: {same_count}次")
        print(f"    最长连续相同值: {max_streak} 帧, 起始时间: {max_streak_start}")
        if max_streak > 10:
            # 估算这段持续时间
            start_idx = None
            for i, r in enumerate(rows):
                if r["timestamp"] == max_streak_start:
                    start_idx = i
                    break
            if start_idx is not None and start_idx + max_streak - 1 < len(rows):
                t_start = parse_ts(rows[start_idx]["timestamp"])
                t_end = parse_ts(rows[start_idx + max_streak - 1]["timestamp"])
                if t_start and t_end:
                    duration = (t_end - t_start).total_seconds() * 1000
                    print(f"    持续时间约: {duration:.0f} ms, 值={rows[start_idx]['value']}")

    # 5. 时间范围
    print(f"\n[数据时间范围]")
    min_ts = conn.execute("SELECT MIN(timestamp) as t FROM plc_data").fetchone()["t"]
    max_ts = conn.execute("SELECT MAX(timestamp) as t FROM plc_data").fetchone()["t"]
    print(f"  起始: {min_ts}")
    print(f"  结束: {max_ts}")

    conn.close()

    # 6. 诊断结论
    print(f"\n{'='*60}")
    print(f"  诊断结论与建议")
    print(f"{'='*60}")
    print("""
  「500ms内数据一致」的可能原因（按可能性排序）:

  1. PLC数据本身在该时间段内没有变化（最常见）
     - 如果PLC程序循环周期较长，或变量未被程序修改，多次采集到相同值是正常的
     - 验证: 用 diagnose_read.py 连续快速读取，看PLC返回值是否在变化

  2. 时间戳精度不足导致查询时宽表转换覆盖
     - 当前时间戳精度为毫秒级，若系统时钟分辨率低（Windows约15ms），
       可能多帧生成相同时间戳
     - query_history() 的 EAV→宽表转换中，相同timestamp+point_name会被后写入的覆盖
     - 但数据库中原始记录是完整的，只是查询结果被合并了
     - 验证: 看上面的「时间戳重复检查」是否有0ms间隔

  3. API查询降采样
     - /api/data/history 接口在数据超过5000条时会按步长降采样
     - 可能导致看起来数据"跳跃"或"一致"
     - 验证: 直接查数据库，不通过API

  4. 读取失败返回0（较少见）
     - 若DB块读取异常，该帧所有点会被设为0
     - 但所有DB块都失败时会判定PLC掉线，应伴随连接状态变化

  代码层面确认: 数据库写入使用的是 INSERT（不是UPDATE），
  采集-写入双线程通过队列解耦，不存在"高速读取覆盖"的bug。
  每帧数据都会作为新行插入数据库。
    """)


def main():
    print("=" * 60)
    print("  数据库数据一致性诊断工具")
    print("  定位: 500ms内数据一致 / 时间戳重复 / 数据覆盖")
    print("=" * 60)

    if len(sys.argv) > 1:
        date_str = sys.argv[1]
        diagnose_date(date_str)
    else:
        # 诊断所有可用日期
        if not os.path.exists(HISTORY_DIR):
            print(f"  历史数据目录不存在: {HISTORY_DIR}")
            return
        dates = []
        for f in sorted(os.listdir(HISTORY_DIR)):
            if f.startswith("data_") and f.endswith(".db"):
                d = f[5:13]
                dates.append(f"{d[:4]}-{d[4:6]}-{d[6:8]}")
        if not dates:
            print("  未找到任何历史数据库文件")
            return
        print(f"\n找到 {len(dates)} 个历史数据库: {', '.join(dates)}")
        for date_str in dates:
            diagnose_date(date_str)


if __name__ == "__main__":
    main()
