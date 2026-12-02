# 追知工科智采平台（极简版）

西门子 PLC 数据采集与可视化平台，**仅需 Python3 即可运行**，不需要安装 InfluxDB、Node.js、MySQL 等任何额外数据库或运行时。

## 核心优势

- **零额外依赖**：时序数据存在 SQLite 单文件，前端预构建好直接托管
- **50ms 高频采集**：批量缓冲写入，WAL 模式，单机性能足够
- **一条命令启动**：`bash deploy/start.sh` 即可
- **完整功能**：实时曲线、历史查询、Excel导出、PLC配置、权限管理

## 功能特性

- **PLC 数据采集**：S7 协议读写西门子 PLC，50ms 高频轮询
- **信号触发记录**：开始采集信号 = 1 时自动记录数据
- **实时监控**：WebSocket 推送，多 Y 轴自适应曲线（解决 0-30000 数值跨度）
- **历史数据**：按时间段查询，历史曲线回放，Excel 导出
- **PLC 配置**：Web 页面配置 IP、机架号、槽号、DB 块、各变量偏移
- **权限管理**：三级角色（管理员/操作员/查看者），JWT 认证
- **精美界面**：深色工业风 UI

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.10+ / FastAPI / Uvicorn |
| PLC 通信 | python-snap7 (S7 协议) |
| 数据库 | SQLite（单文件，用户+配置+时序数据） |
| 前端 | Vue3 + Element Plus + ECharts（预构建，无需 Node.js） |
| 实时通信 | WebSocket |

## 快速开始

### 方式一：统一部署脚本（推荐，支持全新安装/旧设备升级/环境检查/回滚）

```bash
cd 追知工科

# 自动检测：有旧版本则升级，无则全新安装
bash deploy/deploy.sh

# 或指定模式
bash deploy/deploy.sh install    # 强制全新安装
bash deploy/deploy.sh upgrade    # 强制升级（自动备份旧版本）
bash deploy/deploy.sh check      # 仅检查环境，不安装
bash deploy/deploy.sh rollback   # 回滚到上一个备份
```

脚本自动完成：环境检查 → 依赖冲突检测 → 旧服务停止 → 数据备份 → 程序替换 → 依赖安装 → 数据库升级 → 服务启动 → 健康验证。升级模式会自动备份旧程序和数据库，出问题可一键回滚。

### 方式二：手动分步安装

- Ubuntu 20.04/22.04（或其他 Linux）
- Python 3.10+
- pip

```bash
cd 追知工科
bash deploy/install.sh
bash deploy/start.sh
```

浏览器打开 `http://localhost:8021/dashboard`，默认账号：`admin` / `admin123`

---

## 手动安装（如果脚本有问题）

```bash
cd 追知工科/backend

# 创建虚拟环境
python3 -m venv venv
source venv/bin/activate

# 安装依赖（8个包）
pip install -r requirements.txt

# 启动
uvicorn app.main:app --host 0.0.0.0 --port 8021
```

## 目录结构

```
追知工科/
├── backend/                 # 后端服务
│   ├── app/
│   │   ├── main.py          # FastAPI 入口（托管前端）
│   │   ├── config.py        # 配置
│   │   ├── database.py      # SQLite 数据库（含批量写入缓冲）
│   │   ├── schemas.py       # Pydantic 模型
│   │   ├── auth.py          # JWT 认证
│   │   ├── plc_collector.py # PLC 采集核心
│   │   ├── websocket_manager.py
│   │   └── routers/         # API 路由
│   ├── data/                # SQLite 数据库文件（自动生成）
│   ├── requirements.txt     # 仅8个依赖
│   └── .env                 # 配置文件
├── frontend/
│   ├── dist/                # 预构建前端（直接用，不需要Node.js）
│   └── src/                 # 前端源码（如需二次开发）
├── deploy/
│   ├── install.sh           # 一键安装
│   ├── start.sh             # 启动
│   └── stop.sh              # 停止
└── README.md
```

## 采集数据点

| 序号 | 名称 | 类型 | 默认偏移 |
|------|------|------|----------|
| 1 | 开始采集信号 | INT | 0 |
| 2 | 电源电压 | INT | 2 |
| 3 | 实时 PWM 值 | INT | 4 |
| 4 | 实时换相频率 | INT | 6 |
| 5 | 电机转速 | INT | 8 |
| 6 | 状态 | INT | 10 |
| 7 | 程序号 | BYTE | 12 |
| 8 | 下压力 | INT | 14 |
| 9 | 线速度 | INT | 16 |
| 10 | 打磨往复次数 | INT | 18 |
| 11 | 摆浮参数-横向 | INT | 20 |
| 12 | 摆浮参数-纵向 | INT | 22 |
| 13 | 修锐角度 | INT | 24 |
| 14 | 修锐时间 | INT | 26 |

> 偏移地址在 Web 页面「PLC配置」中根据实际 PLC 程序修改。

## 权限说明

| 角色 | 实时监控 | 历史数据 | PLC配置 | 用户管理 |
|------|----------|----------|---------|----------|
| 管理员 | ✅ | ✅ | ✅ | ✅ |
| 操作员 | ✅ | ✅ | ✅ | ❌ |
| 查看者 | ✅ | ✅ | ❌ | ❌ |

## 常见问题

### Q: PLC 连接失败？
- 确认 PLC IP 可达：`ping 192.168.0.1`
- S7-1200/1500 需在 TIA Portal 启用「PUT/GET 通信」
- DB 块取消「优化的块访问」
- S7-1200 通常 rack=0, slot=1

### Q: 50ms 采集达不到？
- 工控机与 PLC 用有线连接，同一局域网
- 关闭不必要的后台进程
- 可在 PLC配置页面调整间隔

### Q: 数据存在哪里？
- 所有数据存在 `backend/data/app.db` 单个 SQLite 文件
- 备份直接复制这个文件即可

### Q: 如何开机自启？

```bash
sudo tee /etc/systemd/system/zhui-zhi.service << 'EOF'
[Unit]
Description=追知工科智采平台
After=network.target

[Service]
Type=simple
User=wfae001
WorkingDirectory=/home/wfae001/追知工科/backend
ExecStart=/home/wfae001/追知工科/backend/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8021
Restart=always

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now zhui-zhi
```

## License

MIT
