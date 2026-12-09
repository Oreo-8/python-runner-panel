# Python Runner · 离线脚本管理面板

面向一名受信任的内网管理员。FastAPI 提供管理接口，Vue 3 静态资源由同一个进程提供。Python 3.12 的项目在独立 Linux 容器中运行。面板具备 Docker 管理权限，能登录面板的人应当与 VM 管理员具有同等级别的信任。

## Rocky Linux 离线安装

使用 Linux x86_64，预装 Docker Engine 26 或更新版本（卷子目录需要 API 1.45）及 Compose v2，确保 Docker 开机运行。复制发布目录中的压缩包和外层 SHA256SUMS 到 VM，在同一目录执行以下命令。

```bash
sha256sum -c SHA256SUMS
tar -xzf python-runner-panel-linux-amd64.tar.gz
cd python-runner-panel
bash install.sh
```

首次安装会提示设置管理员账号（默认 admin）和至少 12 个字符的密码。安装脚本校验文件、从 images.tar 导入两个镜像并启动面板。安装目录及 admin_password 请仅授权给管理员。打开 http://VM内网IP:8088，输入账号和密码登录。手动使用 Compose 的新部署可在 .env 中设置 ADMIN_USERNAME。账号和密码摘要首次初始化后存入 SQLite。

从仅使用密码的旧版升级时，在原部署目录解压覆盖发布文件并执行 bash install.sh，保留原 .env、admin_password 和命名卷。已有管理员的账号为 admin，密码沿用原值。旧登录会话在迁移后需要重新登录。

网页默认使用深色主题，可通过登录页右上角或登录后账号旁的太阳、月亮按钮切换浅色和深色。浏览器会记住上次选择。运行概览中的趋势图可按天进入运行记录，记录支持按项目名和状态筛选。项目文件编辑器提供行号、代码折叠、Python / JSON / YAML 语法高亮和 Ctrl+S（macOS 为 ⌘+S）保存。日志详情可关闭“跟随输出”以阅读前面的内容。编辑器及其资源随面板镜像提供。

可在安装目录的 .env 设置 PANEL_BIND（建议 VM 内网 IP）、PANEL_PORT、SERVICE_BIND 和 CAD_PORT。默认映射端口分别为 8088 和 5058，默认绑定所有网卡。CAD_PORT 用于首次创建 STEP 示例，已有项目可从网页修改映射端口，再重启服务。管理入口限制在管理网段；跨网段访问时在前方设置 HTTPS 反向代理。STEP HTTP 端口仅开放给调用方，例如 Java file 服务所在节点。

## 网页操作

1. **脚本项目**已有“文件处理任务”和“STEP 转 GLB”。新建项目后，在“文件”导入 .py 或 ZIP，可以浏览文件树及保存 UTF-8 Python、JSON、YAML、TOML、INI 等文本。ZIP 子目录会保留。打开“项目设置”，填写相对入口、参数数组、环境变量。服务脚本需监听 0.0.0.0，并设置对应的容器端口和 VM 端口。
2. **依赖管理**可多选 requirements.txt、wheel 和 wheel ZIP。清单每行填写一个标准包需求，例如 Flask==3.1.3。在可联网的 Linux amd64 Python 3.12 环境使用下方命令准备所有传递依赖，再把 wheel 和清单导入项目。点击“安装依赖”会打开本次 pip 日志；成功后供新启动的实例使用。失败时可补 wheel 后重试。目标 VM 安装时使用无网络容器以及 pip --no-index。需要额外系统库的包应当随运行镜像制作。
3. **运行**中可以填写参数数组（例如 `["--prefix","完成","--delay","5"]`）并选择多个输入文件。项目工作目录 /app 只读，脚本应当读取 RUN_INPUT_DIR 并写入 RUN_OUTPUT_DIR。运行详情显示合并的标准输出和错误输出、退出码、耗时及输出下载。关闭浏览器后任务继续运行。日志框保留最近 25 万字符用于显示，完整记录在卷内。
4. **常驻服务**使用 Docker 的 unless-stopped 策略。保存项目、安装依赖和启动是三个独立操作；已经运行的容器继续使用原代码和依赖。需要显式重启才能采用修改。服务进程应以前台方式运行。
5. **定时任务**支持每天、每周和五段 Cron（分 时 日 月 星期）。调度时区为 Asia/Shanghai。计划复用项目保存的参数，立即执行也计入该计划的历史。同一计划未结束时，后续触发记录为跳过；停机期间错过的触发不补跑。
6. **运行概览**可进入活动实例和最近失败的日志。“运行记录”保留历史结果。文件任务可以上传 UTF-8 文本并下载 result.txt；没有输入时会写出前缀，适合测试定时任务。

```bash
python -m pip download --only-binary=:all: -r requirements.txt -d wheels
```

## 任务重跑、日志与计划

在项目文件目录点「新建文件」可创建 Python 或文本配置文件，支持相对路径，例如 src/config.yaml。代码编辑区随窗口高度调整。已结束的一次性任务可点击「再次运行」，复用上次输入并调整参数，使用当前保存的代码和已安装依赖。日志查找检索最近 25 万字符，下载完整日志可取得下载时点前的全部内容。计划行的「编辑」保留暂停状态和历史，并按上海时间预览随后三次执行。

## 服务器放行规则

Rocky 宿主机使用已运行的 firewalld、nftables 命令行、iproute、Python 3 和 systemd。运行安装脚本会安装主机助手并挂载只读 socket 目录，首次安装没有托管端口。助手未连接时面板会提示原因。要在已有部署补装，在解压目录执行：

```bash
sudo bash host/install-firewall.sh
docker compose -f compose.yaml -f host/compose.firewall.yaml up -d --pull never
```

在「放行规则」选择宿主机监听或 Docker 发布端口。监听地址 * 同时匹配 IPv4 和 IPv6，0.0.0.0 与 :: 分别限定 IPv4、IPv6。宿主服务选择入口网卡所在的 firewalld 区域，Docker 发布端口选择 Docker 转发。预览并试用后，从实际调用方建立新连接，120 秒内确认保留；超时或助手重启会恢复已确认版本。已建立连接及本地回环保留。若流量经过反向代理，填写服务器网络层实际看到的来源。删除托管端口后恢复原有防火墙策略。外部防火墙的显式拒绝仍可能阻止访问。

查看助手：`systemctl status python-runner-firewall`。在 VM 控制台可用 `sudo python3 /usr/local/lib/python-runner-firewall/firewall.py rollback` 撤销当前试用。策略和最近 100 次变更保存在 /var/lib/python-runner-firewall/state.json。面板备份时一并备份该目录。

## Java file 调用 STEP

在“STEP 转 GLB → 运行”点击“启动运行”。示例已内置 cascadio、OCP 和 Gunicorn，可直接转换。包内 examples/cad/bracket-assembly.step 是本项目可再分发的 CC0 双实体样件。调用示例：

```bash
curl --fail-with-body -F 'file=@examples/cad/bracket-assembly.step' \
  'http://VM内网IP:5058/api/convert' -o preview.glb
```

Java 以 multipart/form-data 发送字段 file（.step 或 .stp），成功接收 model/gltf-binary。错误响应为 JSON，单文件上限 20 MiB，转换超时 120 秒。本工具只负责转换，原附件、GLB 和数据库关联仍由业务服务管理。

## 持久化与排查

- 命名卷 python_runner_data 保存 panel.db（WAL 模式）、projects/、runs/。服务和任务重启后通过容器标签关联原运行。备份整卷时先停止写入的项目及面板，保留各目录数字 UID/GID。不要对有数据的部署执行 docker compose down -v。
- 面板挂载 Docker socket。Compose 在面板容器上禁用 SELinux 标签隔离，以便连接宿主 Docker，工作容器使用 Docker 默认标签和命名卷子目录，运行用户为 10001。任务与安装容器禁用网络。宿主可保留 SELinux Enforcing。若挂载或权限报错，检查 docker compose logs panel、docker volume inspect python_runner_data 及 ausearch -m AVC -ts recent。验证输出目录可写、宿主映射端口可达。
- 容器限制为 2 GiB 内存、256 个进程和 768 MiB 临时目录。磁盘需要容纳镜像、wheel、每次运行的代码和输入输出；日志与历史持续保留，应监测卷剩余空间。
- 依赖安装和代码保存的生效范围仅限今后启动的运行。依赖以 pip --target 隔离，项目代码只读。pip 清单支持包名、版本及环境标记，离线安装仅接受 wheel。
- 运维检查可用 docker compose ps、docker compose logs --tail=100 panel、docker ps --filter label=prp.volume=python_runner_data。一次性任务的退出原因和程序输出在网页中查看。

## 开发机制作离线包

构建机需能访问 Python 基础镜像、Debian 系统包、npm 和 PyPI，具备 Linux amd64 Docker。以下命令在项目根目录执行。目标 VM 只执行上面的离线安装。

```bash
mkdir -p build/wheels build/panel-wheels
docker run --rm -v "$PWD:/src" -w /src python:3.12-slim-bookworm python -m pip download --only-binary=:all: -d build/wheels -r examples/cad/requirements.txt
docker run --rm -v "$PWD:/src" -w /src python:3.12-slim-bookworm python -m pip download --only-binary=:all: -d build/panel-wheels -r panel/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
bash scripts/package.sh
```
