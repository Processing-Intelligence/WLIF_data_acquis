#!/usr/bin/env python3
"""
PLC读取诊断脚本
用法: cd backend && source venv/bin/activate && python diagnose_read.py
作用: 连接PLC，打印每个DB块的原始字节和各点位解析值，定位读取为0的原因
"""
import sys
import os
import struct

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.database import get_plc_config, get_plc_points

TYPE_SIZE = {
    "BOOL": 1,
    "BYTE": 1,
    "INT": 2,
    "REAL": 4,
}


def main():
    print("=" * 60)
    print("  PLC读取诊断工具")
    print("=" * 60)

    # 1. 读取配置
    cfg = get_plc_config()
    if not cfg:
        print("错误: 未找到PLC配置，请先在Web页面配置PLC连接")
        return
    points = get_plc_points(only_enabled=True)
    if not points:
        print("错误: 没有启用的数据点，请先在Web页面配置数据点")
        return

    print(f"\n[配置信息]")
    print(f"  IP: {cfg['ip']}")
    print(f"  机架号: {cfg['rack']}")
    print(f"  槽号: {cfg['slot']}")
    print(f"  采集间隔: {cfg['collect_interval_ms']}ms")
    print(f"  启用数据点: {len(points)}个")
    for p in points:
        print(f"    - {p['name']}: DB{p['db_number']}.DB{p['data_type'][0]}{p['offset']} ({p['data_type']})")

    # 2. 连接PLC
    print(f"\n[连接PLC]")
    try:
        import snap7
    except ImportError:
        print("错误: 未安装python-snap7，请执行: pip install python-snap7")
        return

    try:
        client = snap7.client.Client()
        client.connect(cfg['ip'], cfg['rack'], cfg['slot'])
        connected = client.get_connected()
        print(f"  连接状态: {'成功' if connected else '失败'}")
        if not connected:
            print("  提示: 检查IP/机架号/槽号，以及PLC是否启用PUT/GET通信")
            return
    except Exception as e:
        print(f"  连接异常: {type(e).__name__}: {e}")
        print("  提示: 检查网络是否通，PLC是否开机，IP是否正确")
        return

    # 3. 按DB块分组读取
    print(f"\n[读取数据]")
    groups = {}
    for p in points:
        db = p['db_number']
        if db not in groups:
            groups[db] = []
        groups[db].append(p)

    all_zero = True
    for db_number, pts in sorted(groups.items()):
        max_end = max(p['offset'] + TYPE_SIZE.get(p['data_type'], 2) for p in pts)
        min_offset = min(p['offset'] for p in pts)
        read_len = max_end - min_offset
        print(f"\n  DB{db_number}: 读取 offset={min_offset}, length={read_len}字节")
        try:
            buffer = client.db_read(db_number, min_offset, read_len)
            if not buffer:
                print(f"    读取返回空! DB块可能不存在或未取消优化访问")
                continue
            print(f"    原始字节: {buffer.hex()}")
            if all(b == 0 for b in buffer):
                print(f"    ⚠️  原始字节全为0! 可能原因:")
                print(f"       1. DB块设置了'优化的块访问'（最常见）")
                print(f"       2. DB块号不对，读到了空DB块")
                print(f"       3. PLC程序未运行，变量未赋值")
            else:
                all_zero = False

            for p in pts:
                local_off = p['offset'] - min_offset
                size = TYPE_SIZE.get(p['data_type'], 2)
                if local_off + size > len(buffer):
                    print(f"    {p['name']}: 越界! offset={p['offset']}, local_off={local_off}, size={size}, buffer_len={len(buffer)}")
                    continue
                raw = buffer[local_off:local_off + size]
                dt = p['data_type']
                if dt == 'INT':
                    val = struct.unpack('>h', raw)[0]
                elif dt == 'REAL':
                    val = struct.unpack('>f', raw)[0]
                elif dt == 'BYTE':
                    val = raw[0]
                elif dt == 'BOOL':
                    val = 1 if raw[0] != 0 else 0
                else:
                    val = 0
                status = "✓" if val != 0 else "✗"
                print(f"    {status} {p['name']}: raw={raw.hex()}, value={val}")
                if val != 0:
                    all_zero = False

        except Exception as e:
            print(f"    读取失败: {type(e).__name__}: {e}")
            print(f"    提示: DB块可能不存在，或偏移越界，或DB块受保护")

    # 4. 总结
    print(f"\n[诊断总结]")
    if all_zero:
        print("  所有读取值均为0，请按以下顺序排查:")
        print("  1. ★ 最常见: TIA Portal中打开DB块 → 右键属性 → 取消'优化的块访问' → 重新下载")
        print("  2. 确认DB块号和PLC程序一致")
        print("  3. 确认PLC程序正在运行，变量已被赋值")
        print("  4. 确认PLC属性中启用了'允许PUT/GET通信'")
    else:
        print("  部分点位有值，部分为0，请检查:")
        print("  1. 为0的点位偏移地址是否正确")
        print("  2. 数据类型是否匹配（INT=2字节, REAL=4字节）")
        print("  3. PLC程序中该变量是否被赋值")

    try:
        client.disconnect()
    except Exception:
        pass
    print("\n诊断完成。")


if __name__ == '__main__':
    main()
