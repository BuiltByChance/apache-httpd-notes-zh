# Apache HTTP Server 2.4 后端开发复习笔记

同一个 `GET /`，为什么换个 `Host` 就读到另一份文件？为什么浏览器跟随代理返回的 302 后，地址里会露出后端端口？这套笔记沿着请求从客户端到 Apache、再到应用和日志的路径组织。每章给出实际配置、可复制的请求、要观察的响应，以及带答案的复习题。指令语义以 Apache HTTP Server 2.4 官方手册为主，HTTP 缓存和证书身份等协议细节另引 RFC。[Apache HTTP Server 2.4 官方手册](https://httpd.apache.org/docs/2.4/)

## 按问题选章节

| 章 | 复习问题 | 动手验证 |
| --- | --- | --- |
| [01 配置、模块与生效时机](docs/01-foundations.md) | 运行的实例究竟读取了什么？ | 列出模块和 vhost，检测错误指令，在 Linux 观察平滑重载前后的响应头 |
| [02 虚拟主机与资源映射](docs/02-routing.md) | 同一端口如何服务两个站点？ | 只改 `Host` 检查首页，再用同一条 `Alias` 对照 200、403、404 |
| [03 重定向与内部改写](docs/03-rewrite.md) | 浏览器何时要重新请求？原查询串去了哪里？ | 比较首个响应的状态码、`Location` 和正文 |
| [04 反向代理](docs/04-proxy.md) | 应用收到了什么路径和主机名？ | 对照直连与代理的 JSON，检查 302 暴露给客户端的地址 |
| [05 认证与授权](docs/05-auth.md) | 密码正确为什么仍然被拒绝？ | 用同一 HTTPS URL 得到 401、403 和 200 |
| [06 缓存与压缩](docs/06-delivery.md) | 304 节省了什么？哪些请求可以共用缓存？ | 重放实际 ETag，再对比两种编码的字节及 `Vary` |
| [07 TLS 与 HTTP/2](docs/07-tls.md) | 客户端信任谁，最终协商了哪个协议？ | 改主机名、信任证书与 ALPN，读取实际 HTTP 版本 |
| [08 日志、MPM 与连接复用](docs/08-operations.md) | 一条请求由哪个站点处理？两次请求共用了连接吗？ | 对照错误日志与访问日志，在同一连接上观察请求计数 |
| [09 负载均衡](docs/09-balancing.md) | 一个 URL 如何把请求分给两个应用进程？ | 请求同一个代理入口，按 JSON 中的节点地址统计结果 |

初学时顺序读 01–08，再接 09。复习网关问题时可以按 02 → 04 → 09 → 08 重走一次请求。每章先预测状态码、响应头或后端看到的路径，再运行命令核对。

## 跑起第一个请求

实验需要 Python 3.9+、Git、Apache HTTP Server 2.4（包含 `mod_ssl`、`mod_http2` 等随包模块）、`htpasswd`、支持 TLS 1.3 的 OpenSSL 和 curl。Python 代码只用标准库。Windows 和 Debian/Ubuntu 使用同一组配置与 HTTP 断言。

**Windows PowerShell**　安装 Python 和 Git。按照 Apache 项目的 Windows 页面选择带模块的二进制发行包；本实验使用过 Apache Lounge 的 Win64 包。按发行包说明准备对应的 Visual C++ 运行库，解压后把下面路径改为实际含有 `bin/httpd.exe`、`bin/openssl.exe`、`bin/htpasswd.exe` 与 `modules/` 的目录。**在两个终端都执行这两行**，后续章节里的 `curl` 在 Windows PowerShell 5.1 中写成 `curl.exe`。[Apache 的 Windows 安装说明](https://httpd.apache.org/docs/2.4/platform/windows.html#down) · [Apache Lounge 二进制发行包](https://www.apachelounge.com/download/)

```powershell
$env:HTTPD_ROOT = 'C:\Apache24'
$env:Path = "$env:HTTPD_ROOT\bin;$env:Path"
```

**Debian / Ubuntu**　在终端安装依赖。后面的实验命令以普通用户运行。启动脚本直接指定本仓库的配置文件与高位端口，独立于系统 Apache 服务。

```sh
sudo apt-get update
sudo apt-get install apache2 apache2-utils openssl curl python3 python-is-python3 git
```

**终端 1**　克隆后从仓库根目录启动。启动器生成实验专用的证书、用户文件与 Apache 配置，再启用 httpd 和两个回环地址上的 Python 后端。看到 `Syntax OK` 和 `Ready` 后保留此终端。

```sh
git clone https://github.com/BuiltByChance/apache-httpd-notes-zh.git
cd apache-httpd-notes-zh
python lab.py version
python lab.py start
```

**终端 2**　进入同一个仓库根目录。先查看一条请求，再让程序核对整套实验。第一条返回 `200`、正文 `apache-notes-chapter-7`，并且没有 `Location`。自动检查成功会输出各组 `PASS`，断言失败时以非零状态退出。

```sh
curl -i http://127.0.0.1:18080/read/7
python lab.py check
```

读完后在终端 2 运行 `python lab.py stop`，也可以在终端 1 按 Ctrl+C。运行时文件位于已被 Git 忽略的 `.lab/`，包括 `access.log`、`error.log` 和只在本次启动中使用的 TLS 私钥。每次启动会重新生成证书。

## 实验里的请求去哪了

| 地址（默认值） | 入口或服务 | 可观察的请求 |
| --- | --- | --- |
| `127.0.0.1:18080` | HTTP，主站 `notes.test` 与第二站 `alt.test` | `/read/7` 返回本地章节，`/api/echo` 返回第一个后端的 JSON，`/pool/echo` 用于均衡实验 |
| `127.0.0.1:18443` | HTTPS，证书包含 `notes.test`、`localhost` 与回环 IP | `/` 可用于协议协商，`/private-api/report.json` 需要认证 |
| `127.0.0.1:18081`、`127.0.0.1:18082` | 两个独立的应用进程 | 直连各自的 `/echo`，对照 Apache 送达的请求 |

端口冲突时，分别用 `LAB_HTTP_PORT`、`LAB_HTTPS_PORT`、`LAB_BACKEND_PORT`、`LAB_SECONDARY_PORT` 覆盖默认值。**两个终端使用同样的环境变量**，并替换章节命令中对应端口。例如 PowerShell 中用 `$env:LAB_HTTP_PORT = '28080'`，Bash 中用 `export LAB_HTTP_PORT=28080`。HTTP 站名通过请求头指定，HTTPS 实验通过 curl 的 `--resolve` 传入解析结果。

## 遇到问题时从哪里查

| 现象 | 第一项检查 | 能回答的问题 |
| --- | --- | --- |
| 启动时报 `Invalid command` 或模块文件缺失 | 查看报错中的文件和行号，核对 `.lab/httpd.conf` 中的 `LoadModule` | 指令拼写、所在上下文、模块路径是否正确？ |
| 同一 URL 返回了另一个站点的首页 | `python lab.py vhosts`，再带预期的 `Host` 重试 | 地址和端口相同时哪个站点负责兜底？ |
| 资源读不到 | `curl -i` 看状态和质询头，观察 `.lab/access.log` 和 `.lab/error.log` | 查找文件、身份验证、授权分别走到了哪一步？ |
| 代理结果异常 | 先直连 `18081/echo`，再访问 `18080/api/echo` | 应用看到的路径、主机与入口的预期一致吗？ |
| 浏览器或 curl 报证书错 | 用本次启动生成的 `.lab/tls.crt` 和第 07 章的主机名重试 | 签发依据、有效期和 SAN 是否匹配？ |

配置从 [主配置](labs/httpd.conf) 顺着 `Include` 阅读；各章的实际断言集中在 [labs/checks](labs/checks)。[Linux 验证工作流](.github/workflows/labs.yml) 会从干净检出启动服务，执行相同实验，并用支持 HTTP/2 的 curl 检查实际响应版本。
