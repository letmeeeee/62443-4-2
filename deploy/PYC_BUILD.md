# 当前 Python 代码保护方案与操作流程

## 当前选择与完成状态

当前采用 **CPython `.pyc` 无源码分发**，覆盖 `exec/app` 下的设备运行 Python，
包括 8000 主服务、9000 升级查询及证书、升级辅助模块。Shell 保留明文；
开发机 deploy/tools、测试代码和第三方源码不作为本次保护对象。

| 方案 | 当前使用情况 |
| --- | --- |
| Nuitka Standalone | 保留构建脚本，本轮因 C 编译耗时较长暂不采用 |
| PyArmor | 保留构建脚本，当前试用许可证遇到 `out of license`，未完成全量构建 |
| `.pyc` | 当前采用，已收到一次 66 个 Python、5 个 Shell 的构建成功日志；数量以每次扫描为准 |

已实现构建、构建副本路径适配、产物清单及设备校验工具。**尚未接入旧安装器、
源码版与字节码版之间的自动 OTA/回滚，尚无完整设备联调通过记录。**
因此目前可以重复生成和校验交付包，正式安装仍需维护窗口内人工迁移。

## 保护方式与边界

`build_pyc.py` 用标准库 `py_compile` 编译 `exec/app` 设备运行代码，Shell 保持
明文。不调用 Nuitka、PyArmor、C 编译器或 ARM64 仿真器，不导入设备服务。
这只是无源码分发，不是加密或强混淆；字节码仍能反汇编/反编译，字符串、SQL、
硬编码口令仍可能被提取。已有 Nuitka/PyArmor 构建器保持独立。

## 先获取设备 Python 信息

必须用 **systemd 服务实际使用的 Python** 检查，不默认等同于系统 python3。
在设备上执行，例如：

```bash
/home/zlg/myenv/bin/python -c 'import sys,importlib.util; print(sys.implementation.name); print(sys.version); print(importlib.util.MAGIC_NUMBER.hex())'
```

构建环境要使用相同的 CPython 主次版本，并匹配字节码 magic；推荐连补丁版本
也保持一致。CPU 架构可以不同，例如 x86_64 CPython 3.13 生成的纯 Python
字节码可在格式匹配的 ARM64 CPython 3.13 上运行。
构建器不会跨版本转换字节码；用本机 Python 3.8 不能生成 Python 3.13 字节码。
PyPy、自由线程等不同解释器/构建变体不能仅凭版本号假设兼容，应实际验证。

## 使用当前已有容器构建

现有容器名为 `ems-arm64-build`，镜像为 `ems-arm64-python:1.0`。
在开发主机执行：

```bash
sudo docker ps -a
# 仅当容器已停止时执行：
sudo docker start ems-arm64-build
sudo docker exec -it ems-arm64-build bash
```

进入容器后执行（虚拟环境路径按现有容器填写，重建容器后需重新确认）：

```bash
cd /workspace
source /tmp/ems-build-venv/bin/activate
python --version
python deploy/build_pyc.py \
  --target-python 3.13 \
  --output deploy/build-output/pyc-v002
```

上例假设设备已经确认为 CPython 3.13；建议再追加设备 magic。输出目录必须是
新目录，已经成功的 `pyc-v001` 不要重复覆盖。无需安装 PyArmor 或 C 编译器。
现有 ARM64 容器可以继续使用；另建原生 x86 容器可避免 ARM 仿真开销。

在主机确认 `/workspace` 是否挂载了当前仓库：

```bash
sudo docker inspect --format '{{range .Mounts}}{{println .Source "->" .Destination}}{{end}}' ems-arm64-build
```

有对应挂载时，主机可直接取得输出；否则在主机复制整个发布包：

```bash
sudo docker cp ems-arm64-build:/workspace/deploy/build-output/pyc-v002/ems-pyc-app.tar.gz ./ems-pyc-app.tar.gz
```

## 使用已有 x86 Python（替代构建方式）

设备为 CPython 3.13 时，项目根目录执行：

```bash
python3.13 deploy/build_pyc.py \
  --target-python 3.13 \
  --output deploy/build-output/pyc-v001
```

建议同时提供设备刚才输出的 magic，例如追加 `--target-magic <8位十六进制值>`。
如果 Python 版本或 magic 不匹配，构建会在创建输出目录前停止。
不需要安装业务 requirements 来生成字节码，构建只使用标准库；依赖仍需在
ARM64 运行设备上正确安装，不能把 x86 的虚拟环境、NumPy/cryptography 等
原生扩展复制给设备。

仅生成适配计划，不实际编译：

```bash
python3 deploy/build_pyc.py --plan --target-python 3.13 --output /tmp/ems-pyc-plan
```

## 使用原生 x86 Docker（不需要 QEMU）

在 x86 Docker 主机的项目根目录执行，不在已有 ARM64 容器里执行：

```bash
# 使用 stdin 构建，无需发送仓库或历史编译产物作为 Docker context。
docker build --platform linux/amd64 \
  --build-arg PYTHON_IMAGE=python:3.13-slim \
  -t ems-pyc:3.13 - < deploy/pyc.Dockerfile

docker run --rm --platform linux/amd64 \
  --user "$(id -u):$(id -g)" \
  -v "$PWD:/workspace" \
  ems-pyc:3.13 \
  --target-python 3.13 \
  --output deploy/build-output/pyc-v001
```

正式发布应固定经过验证的镜像补丁版本/digest，并追加设备 magic。
Dockerfile 不安装编译工具、业务依赖或许可证，不将源码复制进镜像；仓库
运行时挂载，输出按主机用户 UID/GID 写入。当前不自动安装 Docker 或拉取镜像。

## 输出与执行

```text
pyc-v001/
├── build-plan.json
├── ems-pyc-app.tar.gz
├── release/
│   ├── manifest.json           # Python/magic/源文件摘要/产物摘要
│   ├── verify_pyc.py           # 公开的部署校验工具，不含业务代码
│   └── app/
│       ├── __init__.pyc
│       ├── main.pyc
│       ├── upgrade/upgrade.pyc
│       ├── script/*.pyc
│       ├── script/*.sh         # 明文、可执行
│       └── utils/*.pyc
└── work/source/app/            # 明文临时副本，绝不能部署
```

使用传统 `module.pyc` 布局，不把字节码只放进 `__pycache__`，支持删除源码后的
普通 `import`。优化级别固定为 0，保留 assert、docstring 和原业务语义。
构建器直接向 release 输出字节码，不通过删除仓库 `.py` 来生成无源码目录。

只发布 release 或其压缩包，保留设备本地配置、密钥、前端、原生工具和依赖。
在临时解压目录、安装前先验证：

```bash
/home/zlg/myenv/bin/python /path/to/ems-pyc/verify_pyc.py /path/to/ems-pyc
```

它只检查解释器/magic、清单及文件摘要，不启动服务。清单不能替代可信签名。
成功只表示字节码格式和文件完整性通过，不代表实际业务联调通过。

8000/9000 的 systemd ExecStart 需要分别改为使用原 Python 执行：

```text
/home/zlg/myenv/bin/python /home/zlg/app/main.pyc
/home/zlg/myenv/bin/python /home/zlg/app/upgrade/upgrade.pyc
```

原用户、环境变量、工作目录等配置继续保留。Shell 仍按原解释器启动。
本次不自动修改设备 unit 或重启服务。

## 构建副本适配范围

- 证书接口子进程路径改为 `modbus_certs.pyc`、`https_certificates.pyc`；
  原来的 `sys.executable` 仍是真实 Python。
- HTTPS 脚本的启动、独立复制路径及 main 文件存在性检查改为 `.pyc`。
- 升级前保存旧数据库工具的 `.pyc` 文件，再用 `python3 文件.pyc` 执行，
  避免把二进制文件交给 `cat`/`python3 -c`；正常退出时清理私有临时目录。
- 点表生成器使用编译时的点定义快照，不能扫描发布后的源码 AST；修改点定义
  后需重新构建。默认 XLSX 不包含在包内。
- 其他 Python 的模块名、`__main__`、`__file__` 层级及导入关系保持原样。
  身份轮换 Shell 的明文内联 Python 可照常导入相邻 `.pyc` 模块。

所有改动均发生在 work 构建副本，仓库业务源码保持不变。

## 尚未接入的部署流程

旧 `deploy.py`/`install.py` 按 `.py/.sh` 打包和校验，不能直接接收这个包；
旧源代码版本与 `.pyc` 版本的 OTA、回滚和服务入口迁移还需统一适配。
不能直接覆盖运行目录，也不能混放新 `.pyc` 与旧 `.py`（旧源码可能优先被导入）。
升级期间继续保留 9000 和其旧版本文件，终态写入后再切换 9000。

上线前仍需实机验证登录/Session/权限/Socket.IO、MySQL、Modbus、证书和 HTTPS
独立服务，以及主服务停止后的升级查询、升级失败回滚。

## 设备操作顺序

以下是人工迁移顺序，不是已实现的一键安装功能；构建主机和设备命令不要混用。

1. **记录与备份。** 确认实际 8000/9000 unit、解释器、工作目录和文件路径。
   备份代码、unit/drop-in 与 `/usr/local/lib/g3-https/`，记录回退版本；
   数据库、运行状态、设备配置、证书和私钥按原管理方式保留。
2. **传输发布包。** 只传 `ems-pyc-app.tar.gz` 或 `release/`，不传整个输出目录，
   尤其不传含明文的 `work/`。传输目标地址、账号按实际设备填写。
3. **先校验。** 在设备新建临时目录解压，用服务实际解释器校验：

   ```bash
   # 使用全新的临时目录，避免混入上次解压文件。
   PYC_CHECK_DIR=$(mktemp -d /tmp/ems-pyc-check.XXXXXX)
   tar -xzf /path/to/ems-pyc-app.tar.gz -C "$PYC_CHECK_DIR"
   /home/zlg/myenv/bin/python "$PYC_CHECK_DIR/ems-pyc/verify_pyc.py" "$PYC_CHECK_DIR/ems-pyc"
   echo "校验目录：$PYC_CHECK_DIR/ems-pyc"
   ```

4. **准备新的运行目录。** 以校验通过的 `app/` 为代码基础，迁入设备实际需要的
   非代码资源。产物不是整机备份，不包含全部配置、私钥、前端及原生工具；
   不要直接用它替换整个旧目录，也不要把旧业务 `.py` 混进新目录。
5. **在维护窗口切换。** 确认没有升级任务运行，停止相关服务后切换准备好的代码，
   将 8000/9000 的 ExecStart 改为上文 `.pyc` 入口，保留原用户、环境和工作目录。
   修改 unit 后执行 `systemctl daemon-reload`，再按实际 unit 启动服务。
   正在执行 OTA 时不能按这个人工首次迁移步骤操作。
6. **同步 HTTPS 独立副本。** 按下一节迁移，避免重启后使用旧 Python 文件。
7. **实机验收。** 检查服务日志、登录和权限、数据库、Modbus、证书/HTTPS、
   Socket.IO、9000 独立查询以及开机恢复。自动升级与失败回滚需完成适配并单独验收，
   不能因两个进程能够启动就判定已支持。

校验失败时不要安装。业务验收失败时，恢复同一旧版本的代码、入口 unit 和 HTTPS
副本，重新加载 unit 并恢复服务；不要用旧代码备份覆盖最新数据库、配置和密钥。

## 同步 `/usr/local/lib/g3-https/` 独立副本

这份目录由 HTTPS 安装流程复制，更新 `/home/zlg/app/` 不会自动更新它。
四个 `.pyc` 都来自同次构建的 `release/app/script/`，不是设备另外生成的业务代码：

| 构建产物 | 独立副本目标文件 | 权限 |
| --- | --- | --- |
| `script/enable_https.sh` | `/usr/local/lib/g3-https/enable_https.sh` | 755 |
| `script/https_config.pyc` | `/usr/local/lib/g3-https/https_config.pyc` | 644 |
| `script/https_certificates.pyc` | `/usr/local/lib/g3-https/https_certificates.pyc` | 644 |
| `script/pki_common.pyc` | `/usr/local/lib/g3-https/pki_common.pyc` | 644 |
| `script/crl_store.pyc` | `/usr/local/lib/g3-https/crl_store.pyc` | 644 |

操作前先确认 `/home/zlg/app/main.pyc` 已安装，且脚本 PATH 指向的 Python 能通过
本次包的校验。独立脚本保留原 `enable_https.sh` 名称，因此已有 unit 的 Shell
入口无需仅因扩展名迁移而更改。

维护窗口内，先备份独立目录，记录并暂停 `g3-cert-renew.timer`，确认
`g3-cert-renew.service` 和 HTTPS 初始化/人工证书操作均未运行。在旁边创建新的
暂存目录，按表复制五个文件，运行 `bash -n 暂存目录/enable_https.sh` 检查语法，
再整体切换目录；目录内不要保留旧 `.py`、旧 `__pycache__` 或仅改后缀的旧文件。
完成后恢复 timer 原先的启停状态。此同步步骤本身无需更换证书或重启 Nginx。

不要仅为同步文件就直接运行 `--install-service`：它还会安装/调整 systemd、
Nginx 等配置。`--prepare`、`--apply` 也会触发真实证书/HTTPS 操作，应在相应
验收步骤执行。备份中仍有明文源码，验收后按保留策略离线保存或清理，避免
设备上长期留下可读源码副本。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `python3.13：未找到命令` | 进入已具备正确解释器的容器，或使用上面的原生 x86 镜像 |
| Docker Hub 拉取出现 `EOF` | 镜像尚未拉取成功；可先使用已有容器，非项目编译错误 |
| 输出目录已存在 | 更换新版本目录，不覆盖已留存的发布产物 |
| `bad magic number` / 设备校验不通过 | 用设备服务对应 CPython 版本/magic 重新构建，不能靠重命名修复 |
| `.pyc` 已更新但行为仍旧 | 检查旧 `.py`、独立安装副本、unit 实际入口和进程是否已重启 |
| 缺少 NumPy、cryptography 或原生库 | 为设备解释器和 ARM64 安装依赖；构建字节码不会打包这些依赖 |

`.pyc` 能减少直接阅读源码的便利性，不能单独作为 IEC 62443-4-2 代码完整性、
真实性或保密性要求已满足的证明；清单摘要也不能替代可信签名。

官方资料：[compileall 的 legacy 布局](https://docs.python.org/3/library/compileall.html)、
[无源码字节码加载及版本限制](https://docs.python.org/3/library/importlib.html#importlib.machinery.SourcelessFileLoader)。
