"""
PLC 数据采集器 - 动态数据点版（24小时连续采集 + 高精度优化）
优化点：
1. 采集线程与写入线程分离，数据库写入不阻塞采集
2. 高精度周期控制（perf_counter + 动态sleep补偿）
3. 预计算DB块读取分组，减少每帧开销
4. 大缓冲队列，应对突发写入
"""
import time
import struct
import queue
import threading
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from app.database import (
    get_plc_config, get_plc_points,
    buffer_data_frame, flush_buffer
)

logger = logging.getLogger("plc_collector")

TYPE_SIZE = {
    "BOOL": 1,
    "BYTE": 1,
    "INT": 2,
    "REAL": 4,
}


class PlcCollector:
    def __init__(self):
        self._running = False
        self._collect_thread: Optional[threading.Thread] = None
        self._write_thread: Optional[threading.Thread] = None
        self._client = None
        self._conn_config: Optional[dict] = None
        self._points: List[dict] = []
        self._latest_data: Dict[str, Any] = {}
        self._connected = False
        # 双锁分离：_client_lock 保护 snap7 客户端读写（耗时操作），_data_lock 保护 _latest_data（轻量）
        # 避免广播线程读最新数据时被PLC读取阻塞，提升WS推送实时性
        self._client_lock = threading.Lock()
        self._data_lock = threading.Lock()
        self._reconnect_interval = 5

        # 写入队列（采集线程 -> 写入线程）
        self._write_queue: "queue.Queue[Tuple[str, List[dict], Dict[int, Any]]]" = queue.Queue(maxsize=20000)

        # 性能统计
        self._actual_interval_ms = 0.0
        self._read_elapsed_ms = 0.0
        self._frame_count = 0
        self._drop_count = 0
        # 去重（变化触发存储）：与上一入库帧完全相同则跳过，
        # 但连续不变超过 _max_unchanged_ms 时强制存一帧（心跳），保留稳态信息
        self._dedup_enabled = True
        self._max_unchanged_ms = 500
        self._last_saved_values: Optional[Dict[int, Any]] = None
        self._last_save_time = 0.0
        self._skip_count = 0
        # 采集完成回调：每采集到一帧新数据后调用，用于触发即时广播（消除轮询延迟）
        self.on_frame_collected = None
        # 记录状态跟踪：开始采集信号为1时才写入数据库，为0时仅更新实时数据不入库
        self._recording = False
        self._start_signal_point_id = None  # 缓存"开始采集信号"对应的数据点ID

        # 预计算的读取分组（避免每帧重新分组）
        self._read_groups: List[Tuple[int, int, int, List[dict]]] = []  # (db_number, min_offset, read_len, points)

    @property
    def latest_data(self) -> Dict[str, Any]:
        with self._data_lock:
            return dict(self._latest_data)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def actual_interval_ms(self) -> float:
        return self._actual_interval_ms

    @property
    def read_elapsed_ms(self) -> float:
        return self._read_elapsed_ms

    @property
    def stats(self) -> dict:
        return {
            "actual_interval_ms": round(self._actual_interval_ms, 2),
            "read_elapsed_ms": round(self._read_elapsed_ms, 2),
            "frame_count": self._frame_count,
            "drop_count": self._drop_count,
            "skip_count": self._skip_count,
            "queue_size": self._write_queue.qsize(),
            "recording": self._recording,
        }

    def load_config(self):
        self._conn_config = get_plc_config()
        self._points = get_plc_points(only_enabled=True)
        self._precompute_read_groups()
        # 缓存"开始采集信号"对应的数据点ID，用于采集时判断是否入库
        self._start_signal_point_id = None
        for p in self._points:
            name = p.get("name", "")
            if "开始采集" in name or "采集信号" in name or name == "开始采集信号":
                self._start_signal_point_id = p["id"]
                logger.info(f"识别到开始采集信号点: {name} (id={p['id']})")
                break
        if self._start_signal_point_id is None:
            logger.warning("未找到'开始采集信号'数据点，将退化为24小时连续采集模式")
        # 配置变更后重置去重缓存，避免新旧数据点不一致导致误判
        self._last_saved_values = None
        self._last_save_time = 0.0
        self._recording = False
        logger.info(f"加载配置: {len(self._points)}个数据点, {len(self._read_groups)}个DB块分组（开始采集信号控制入库模式）")

    def _precompute_read_groups(self):
        """预计算DB块读取分组，避免每帧重新分组"""
        groups: Dict[int, List[dict]] = {}
        for p in self._points:
            db = p["db_number"]
            if db not in groups:
                groups[db] = []
            groups[db].append(p)
        self._read_groups = []
        for db_number, points in groups.items():
            max_end = max(p["offset"] + TYPE_SIZE.get(p["data_type"], 2) for p in points)
            min_offset = min(p["offset"] for p in points)
            read_len = max_end - min_offset
            # 预计算每个点的本地偏移和类型大小
            for p in points:
                p["_local_off"] = p["offset"] - min_offset
                p["_size"] = TYPE_SIZE.get(p["data_type"], 2)
            self._read_groups.append((db_number, min_offset, read_len, points))

    def _connect(self) -> bool:
        if self._conn_config is None:
            return False
        try:
            import snap7
            # 掉线后强制销毁旧 client 再重连，避免 snap7 get_connected()
            # 在 TCP 半开时返回 True 的假阳性，导致"已连接"但实际读不到数据
            if not self._connected and self._client is not None:
                try:
                    self._client.disconnect()
                except Exception:
                    pass
                try:
                    self._client.destroy()
                except Exception:
                    pass
                self._client = None
            if self._client is None:
                self._client = snap7.client.Client()
            if not self._client.get_connected():
                self._client.connect(
                    self._conn_config["ip"],
                    self._conn_config["rack"],
                    self._conn_config["slot"]
                )
            self._connected = True
            logger.info(f"PLC连接成功: {self._conn_config['ip']}")
            return True
        except Exception as e:
            self._connected = False
            # 连接失败也销毁 client，下次重连时新建
            if self._client is not None:
                try:
                    self._client.disconnect()
                except Exception:
                    pass
                try:
                    self._client.destroy()
                except Exception:
                    pass
                self._client = None
            logger.warning(f"PLC连接失败: {e}")
            return False

    def _read_all_points(self) -> Dict[int, Any]:
        """按预计算的DB块分组读取，返回 {point_id: value}"""
        result = {}
        fail_count = 0
        total_groups = len(self._read_groups)
        for db_number, min_offset, read_len, points in self._read_groups:
            try:
                if read_len <= 0:
                    logger.warning(f"DB{db_number} 读取长度无效: {read_len}，跳过")
                    for p in points:
                        result[p["id"]] = 0
                    continue
                # 读取时加客户端锁，避免与写入操作并发冲突（Job pending错误）
                with self._client_lock:
                    buffer = self._client.db_read(db_number, min_offset, read_len)
                if not buffer or len(buffer) < read_len:
                    logger.warning(f"DB{db_number} 读取数据不完整: 期望{read_len}字节, 实际{len(buffer) if buffer else 0}字节")
                for p in points:
                    local_off = p["_local_off"]
                    size = p["_size"]
                    if local_off + size > len(buffer):
                        logger.warning(f"点位 {p['name']} 越界: offset={p['offset']}, local_off={local_off}, size={size}, buffer_len={len(buffer)}")
                        result[p["id"]] = 0
                        continue
                    raw = buffer[local_off:local_off + size]
                    dt = p["data_type"]
                    if dt == "BOOL":
                        bit_off = p.get("bit_offset", 0)
                        result[p["id"]] = 1 if (raw[0] >> bit_off) & 1 else 0
                    elif dt == "BYTE":
                        result[p["id"]] = raw[0]
                    elif dt == "INT":
                        result[p["id"]] = struct.unpack(">h", raw)[0]
                    elif dt == "REAL":
                        result[p["id"]] = round(struct.unpack(">f", raw)[0], 4)
                    else:
                        result[p["id"]] = 0
            except Exception as e:
                logger.error(f"DB{db_number} 读取失败 (offset={min_offset}, len={read_len}): {type(e).__name__}: {e}")
                fail_count += 1
                for p in points:
                    result[p["id"]] = 0
        # 如果所有DB块都读取失败，判定为PLC掉线
        if total_groups > 0 and fail_count == total_groups:
            self._connected = False
            logger.warning("所有DB块读取失败，判定PLC已掉线")
        return result

    def _write_loop(self):
        """写入线程：从队列批量取数据帧，写入数据库"""
        logger.info("写入线程启动")
        while self._running:
            try:
                # 阻塞等待第一帧
                try:
                    first = self._write_queue.get(timeout=0.1)
                except queue.Empty:
                    continue

                batch = [first]
                # 非阻塞尽量多取，最多1000帧一批
                while len(batch) < 1000:
                    try:
                        batch.append(self._write_queue.get_nowait())
                    except queue.Empty:
                        break

                # 批量写入
                for timestamp, points, values in batch:
                    buffer_data_frame(timestamp, points, values)
                flush_buffer()

            except Exception as e:
                logger.error(f"写入线程异常: {e}")
                time.sleep(0.1)

        # 退出前清空队列
        logger.info("写入线程退出，清空剩余队列")
        remaining = []
        while not self._write_queue.empty():
            try:
                remaining.append(self._write_queue.get_nowait())
            except queue.Empty:
                break
        if remaining:
            for timestamp, points, values in remaining:
                buffer_data_frame(timestamp, points, values)
            flush_buffer()
        logger.info("写入线程已停止")

    def _collect_loop(self):
        logger.info("PLC采集线程启动（开始采集信号控制入库，高精度模式）")
        last_reconnect_attempt = 0

        while self._running:
            cycle_start = time.perf_counter()
            try:
                if self._conn_config is None or not self._points:
                    self.load_config()
                if self._conn_config is None or not self._points:
                    time.sleep(0.5)
                    continue

                interval = self._conn_config["collect_interval_ms"] / 1000.0

                if not self._connected:
                    now = time.time()
                    if now - last_reconnect_attempt > self._reconnect_interval:
                        self._connect()
                        last_reconnect_attempt = now
                    time.sleep(0.2)
                    continue

                # === 读取PLC（计时） ===
                read_start = time.perf_counter()
                values = self._read_all_points()
                self._read_elapsed_ms = (time.perf_counter() - read_start) * 1000

                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]

                # === 更新最新数据 ===
                latest = {"timestamp": timestamp}
                for p in self._points:
                    latest[p["name"]] = values.get(p["id"], 0)
                with self._data_lock:
                    self._latest_data = latest

                # 采集完成回调：立即触发广播，消除轮询等待延迟
                if self.on_frame_collected is not None:
                    try:
                        self.on_frame_collected()
                    except Exception as e:
                        logger.error(f"采集回调异常: {e}")

                # === 开始采集信号判断：为1时才写入数据库，为0时仅更新实时数据不入库 ===
                start_signal = 1  # 默认1，未配置信号点时退化为连续采集
                if self._start_signal_point_id is not None:
                    start_signal = values.get(self._start_signal_point_id, 0)
                if start_signal == 0:
                    # 开始采集信号为0：不记录到数据库
                    if self._recording:
                        logger.info(f"开始采集信号变为0，停止入库 (timestamp={timestamp})")
                        self._recording = False
                        self._last_saved_values = None
                        self._last_save_time = 0.0
                    self._frame_count += 1
                    # 高精度周期补偿（即使不入库也要保持采集周期稳定）
                    elapsed = time.perf_counter() - cycle_start
                    sleep_time = interval - elapsed
                    if sleep_time > 0:
                        time.sleep(sleep_time)
                    self._actual_interval_ms = (time.perf_counter() - cycle_start) * 1000
                    continue
                # 开始采集信号为1：记录到数据库
                if not self._recording:
                    # 从停止状态切换为记录状态，新采集周期开始，重置去重缓存确保第一帧入库
                    logger.info(f"开始采集信号变为1，开始入库 (timestamp={timestamp})")
                    self._recording = True
                    self._last_saved_values = None
                    self._last_save_time = 0.0

                # === 去重判断：变化触发存储 + 最大不变间隔兜底 ===
                should_save = True
                if self._dedup_enabled and self._last_saved_values is not None:
                    # 只要有任意一个点的值发生变化，就需要入库
                    changed = False
                    for pid, val in values.items():
                        if self._last_saved_values.get(pid) != val:
                            changed = True
                            break
                    if not changed:
                        # 所有点值未变，检查是否超过最大不变间隔（心跳兜底，保留稳态信息）
                        elapsed_ms = (time.time() - self._last_save_time) * 1000
                        if elapsed_ms < self._max_unchanged_ms:
                            should_save = False
                            self._skip_count += 1

                # === 放入写入队列（非阻塞，不影响采集周期） ===
                if should_save:
                    try:
                        # 传入 points 的浅拷贝，避免 reload_config 时引用变化
                        self._write_queue.put_nowait((timestamp, list(self._points), values))
                        self._last_saved_values = dict(values)
                        self._last_save_time = time.time()
                    except queue.Full:
                        self._drop_count += 1
                        if self._drop_count % 100 == 0:
                            logger.warning(f"写入队列已满，已丢弃 {self._drop_count} 帧数据")

                self._frame_count += 1

                # === 高精度周期补偿 ===
                elapsed = time.perf_counter() - cycle_start
                sleep_time = interval - elapsed
                if sleep_time > 0:
                    time.sleep(sleep_time)
                # 记录实际周期（包含sleep）
                self._actual_interval_ms = (time.perf_counter() - cycle_start) * 1000

            except Exception as e:
                logger.error(f"采集循环异常: {e}")
                self._connected = False
                time.sleep(0.1)

        logger.info("PLC采集线程停止")

    def start(self):
        if self._running:
            return
        self.load_config()
        self._running = True
        self._write_thread = threading.Thread(target=self._write_loop, daemon=True)
        self._write_thread.start()
        self._collect_thread = threading.Thread(target=self._collect_loop, daemon=True)
        self._collect_thread.start()
        logger.info("PLC采集器已启动（采集+写入双线程）")

    def stop(self):
        self._running = False
        if self._collect_thread:
            self._collect_thread.join(timeout=3)
        if self._write_thread:
            self._write_thread.join(timeout=5)
        if self._client:
            try:
                self._client.disconnect()
            except Exception:
                pass
        self._connected = False
        logger.info("PLC采集器已停止")

    def _value_to_bytes(self, data_type: str, value) -> bytes:
        """将值按数据类型转换为大端字节序"""
        if data_type == "BOOL":
            return bytes([1 if int(value) != 0 else 0])
        elif data_type == "BYTE":
            v = int(value)
            v = max(0, min(255, v))
            return bytes([v])
        elif data_type == "INT":
            v = int(value)
            v = max(-32768, min(32767, v))
            return struct.pack(">h", v)
        elif data_type == "REAL":
            return struct.pack(">f", float(value))
        else:
            raise ValueError(f"不支持的数据类型: {data_type}")

    def write_point(self, point_name: str, value, max_retries: int = 3) -> dict:
        """按数据点名称写入单个值到PLC，遇连接错误自动重连重试"""
        point = None
        for p in self._points:
            if p["name"] == point_name:
                point = p
                break
        if point is None:
            self.load_config()
            for p in self._points:
                if p["name"] == point_name:
                    point = p
                    break
        if point is None:
            raise ValueError(f"数据点不存在: {point_name}")
        # 确保连接可用（同时检查 _connected 和 _client，避免假阳性）
        if not self._connected or self._client is None:
            if not self._connect():
                raise ConnectionError("PLC未连接，无法写入")
        last_error = None
        for attempt in range(max_retries):
            try:
                with self._client_lock:
                    if point["data_type"] == "BOOL":
                        bit_off = point.get("bit_offset", 0)
                        if not isinstance(bit_off, int) or bit_off < 0 or bit_off > 7:
                            raise ValueError(f"位偏移无效: {bit_off}，必须在0-7之间")
                        # 读-改-写：先读整个字节，修改对应位，再写回
                        byte_buf = self._client.db_read(point["db_number"], point["offset"], 1)
                        if not byte_buf or len(byte_buf) < 1:
                            raise RuntimeError("读取字节失败，返回数据为空")
                        current_byte = byte_buf[0]
                        if int(value) != 0:
                            new_byte = current_byte | (1 << bit_off)
                        else:
                            new_byte = current_byte & ~(1 << bit_off) & 0xFF
                        self._client.db_write(point["db_number"], point["offset"], bytearray([new_byte]))
                        logger.info(
                            f"BOOL写入成功: {point_name}={int(value)} "
                            f"DB{point['db_number']}.DBX{point['offset']}.{bit_off} "
                            f"字节 0x{current_byte:02X}->0x{new_byte:02X}"
                        )
                    else:
                        raw = self._value_to_bytes(point["data_type"], value)
                        self._client.db_write(point["db_number"], point["offset"], bytearray(raw))
                        logger.info(f"写入成功: {point_name}={value} (DB{point['db_number']}.{point['offset']} {point['data_type']})")
                return {"success": True, "name": point_name, "value": value, "data_type": point["data_type"]}
            except Exception as e:
                last_error = e
                err_msg = str(e)
                # Job pending 是并发冲突，短暂等待后重试
                if "Job pending" in err_msg and attempt < max_retries - 1:
                    logger.warning(f"写入重试 {attempt+1}/{max_retries}: {point_name} - {err_msg}")
                    time.sleep(0.05)
                    continue
                # 连接类错误：断开后重连再重试
                conn_keywords = ["unreachable", "connection", "disconnect", "timeout",
                                 "reset", "broken pipe", "not connected", "errno"]
                is_conn_error = any(k in err_msg.lower() for k in conn_keywords)
                if is_conn_error and attempt < max_retries - 1:
                    logger.warning(f"连接错误，重连后重试 {attempt+1}/{max_retries}: {err_msg}")
                    self._connected = False
                    if self._client is not None:
                        try:
                            self._client.disconnect()
                        except Exception:
                            pass
                        try:
                            self._client.destroy()
                        except Exception:
                            pass
                        self._client = None
                    if self._connect():
                        time.sleep(0.1)
                        continue
                self._connected = False
                logger.error(f"写入失败 {point_name}: {e}")
                raise RuntimeError(f"写入失败: {str(e)}")
        raise RuntimeError(f"写入失败（重试{max_retries}次）: {last_error}")

    def write_points_batch(self, items: List[dict]) -> dict:
        """批量写入多个数据点，items格式: [{"name": "xxx", "value": 123}, ...]"""
        results = []
        success_count = 0
        fail_count = 0
        for item in items:
            try:
                r = self.write_point(item["name"], item["value"])
                results.append(r)
                success_count += 1
            except Exception as e:
                results.append({"success": False, "name": item["name"], "value": item.get("value"), "error": str(e)})
                fail_count += 1
        return {
            "total": len(items),
            "success": success_count,
            "failed": fail_count,
            "results": results
        }

    def reload_config(self):
        self._conn_config = None
        self._points = []
        self._connected = False
        if self._client:
            try:
                self._client.disconnect()
            except Exception:
                pass
        self.load_config()


collector = PlcCollector()
