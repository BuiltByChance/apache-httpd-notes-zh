# 08 · 看懂并发、连接复用与请求日志

后端接口偶尔变慢时，先分清想测的量。同一条 TCP 连接可以先后承载多次 HTTP/1.1 请求；某个时刻正在处理请求的线程数、已经打开的连接数、累计请求数各自回答不同的问题。下面用一个状态页和两份日志逐项观察。

按 [README](../README.md) 在一个终端启动服务，在第二个终端运行以下命令。示例使用默认 HTTP 端口，Windows PowerShell 中可写 `curl.exe`。所有并发和日志指令都能在[实验配置](../labs/httpd.conf)中找到。

## 确认 MPM 和当下的工作线程

Apache 运行时选用一个多路处理模块（MPM），由它组织进程、线程和连接。先检查实际加载的模块，再用状态页将模块名称与运行中的实例对应起来。实验的 `/server-status` 由 `mod_status` 生成，设置了 `Require local`；查询参数 `?auto` 切换为便于解析的文本。[MPM 的职责与选择](https://httpd.apache.org/docs/2.4/mpm.html) · [mod_status](https://httpd.apache.org/docs/2.4/mod/mod_status.html)

```sh
python lab.py modules
curl -sS "http://127.0.0.1:18080/server-status?auto"
```

| 在实验里观察 | Debian / Ubuntu | Windows |
| --- | --- | --- |
| 模块列表与 `ServerMPM` 字段 | `mpm_event_module`、`event` | `mpm_winnt_module`、`WinNT` |
| 请求如何分工 | 子进程内的工作线程处理请求。连接空闲等待下一次请求时，event 可以把等待交给监听线程 | WinNT 通常由控制进程管理一个多线程子进程。本实验用 `-X` 在一个进程内运行 |
| 配置容量 | `StartServers 1` 启动一个子进程，`ThreadsPerChild 16` 为每个子进程配置 16 个工作线程，`MaxRequestWorkers 32` 给出同时处理请求的上限 | `ThreadsPerChild 32` 配置处理连接的线程数 |

例如 event 平稳运行时，配满 32 个请求工作线程需要两个各有 16 个线程的子进程。实际进程数可按负载调整。在状态页中重复观察 `BusyWorkers`（忙碌）和 `IdleWorkers`（空闲），数值是采样时刻的结果。WinNT 的 `-X` 实验中可以看到两者同时为 0，而该请求已拿到 200，`Scoreboard` 仍会显示工作槽状态。符号 `_` 表示等待连接，`W` 表示正在发送响应。[event 的连接处理](https://httpd.apache.org/docs/2.4/mod/event.html#how-it-works) · [WinNT 的容量配置](https://httpd.apache.org/docs/2.4/mod/mpm_winnt.html) · [MaxRequestWorkers](https://httpd.apache.org/docs/2.4/mod/mpm_common.html#maxrequestworkers)

## 用两条记录证明 HTTP/1.1 复用

`KeepAlive On` 允许同一连接连续处理多个请求。本实验中 `KeepAliveTimeout 5` 指定响应结束后等待同一连接上下一个请求的秒数，`MaxKeepAliveRequests 100` 给出一条持久连接可处理的请求数上限。验证复用要在同一客户端进程内发出请求，并读完第一个响应。[KeepAlive](https://httpd.apache.org/docs/2.4/mod/core.html#keepalive) · [KeepAliveTimeout](https://httpd.apache.org/docs/2.4/mod/core.html#keepalivetimeout) · [MaxKeepAliveRequests](https://httpd.apache.org/docs/2.4/mod/core.html#maxkeepaliverequests)

```sh
python lab.py keepalive
```

[实验代码](../labs/checks/operations.py)创建一个 Python `HTTPConnection`，先后请求两次 `/index.html`，给两个 URL 加上同一个批次标记和不同序号，再等待对应的访问日志。下面是输出形状。标记、字节数和微秒数以实际记录为准。

```text
notes.test 127.0.0.1 "GET /index.html?reuse=<批次>-0 HTTP/1.1" 200 144 1038 0
notes.test 127.0.0.1 "GET /index.html?reuse=<批次>-1 HTTP/1.1" 200 144 1054 1
```

最后一列是 `%k`。新连接的首条请求为 0，复用这条连接的下一条请求为 1。分别启动两次独立的 curl 进程访问同一 URL 时，两边都会各自创建连接。可用下面两条命令做对照，再检查日志中 `?separate=` 的两行，末列应都是 0。[日志格式字段表](https://httpd.apache.org/docs/2.4/mod/mod_log_config.html#formats)

```sh
curl -sS "http://127.0.0.1:18080/index.html?separate=one"
curl -sS "http://127.0.0.1:18080/index.html?separate=two"
python -c "from pathlib import Path; print(''.join(x for x in Path('.lab/access.log').read_text(encoding='utf-8', errors='replace').splitlines(True) if '?separate=' in x)[-1000:])"
```

## 将 HTTP 状态码对应到日志

`LogFormat` 给格式命名为 `review`，`CustomLog` 将它用于 `.lab/access.log`。依次读一行的七列即可还原一次请求。用上面的 `keepalive` 输出逐列对照。[LogFormat 与字段](https://httpd.apache.org/docs/2.4/mod/mod_log_config.html#formats)

| 字段 | 含义 |
| --- | --- |
| `%v` | 实际服务请求的虚拟主机的规范名称 |
| `%a` | 客户端 IP 地址 |
| `"%r"` | 请求行，含方法、请求目标与协议版本 |
| `%>s` | 最终响应状态码，包含内部重定向后的结果 |
| `%B` | 响应正文字节数，不计响应头 |
| `%D` | 服务端处理本次请求的用时，单位为微秒 |
| `%k` | 同一连接上的请求复用序号，从 0 开始 |

分别访问受限文件和缺失文件，并对照客户端、访问日志和错误日志三处的证据。

```sh
curl -i "http://127.0.0.1:18080/library/staff/queue.txt?probe=manual"
curl -i "http://127.0.0.1:18080/library/missing-manual.txt"
python -c "from pathlib import Path; print(*Path('.lab/access.log').read_text(encoding='utf-8', errors='replace').splitlines()[-8:], sep='\n')"
python -c "from pathlib import Path; print(*Path('.lab/error.log').read_text(encoding='utf-8', errors='replace').splitlines()[-8:], sep='\n')"
```

受限文件返回 `403`，访问日志包含相应请求行和 `403`，错误日志有 `authz_core`、`AH01630` 和 `queue.txt`。缺失文件返回 `404`，访问日志能查到它。Apache 把普通文件缺失的诊断记为 `core:info` 级别。实验的 `LogLevel warn authz_core:info` 单独调整了授权模块的日志级别，因此这次缺失通常只在访问日志留下记录。[错误日志与分模块级别](https://httpd.apache.org/docs/2.4/logs.html#errorlog)

## 更改配置后确认重新加载

在使用 event 的 Debian / Ubuntu 实验中，普通用户可以向自己启动的 httpd 发起优雅重启。先检查配置，再比较重载前后的状态页：`ParentServerConfigGeneration` 会递增，旧进程完成手头请求，新进程按重新读取的配置工作。Windows 的单进程实验用 `python lab.py stop`，然后在第一个终端重新执行 `python lab.py start`。[Unix 上的优雅重启](https://httpd.apache.org/docs/2.4/stopping.html#graceful)

```sh
# Debian / Ubuntu，在第二个终端执行
curl -sS "http://127.0.0.1:18080/server-status?auto"
python lab.py configtest
python lab.py graceful
curl -sS "http://127.0.0.1:18080/server-status?auto"
```

如果紧接重载的首次采样仍是旧值，稍等片刻再次读取状态页。父进程收到信号与新一代工作进程开始应答之间存在时间差。

## 排障复习

1. 两条请求都返回了 200，能用哪个字段区分“复用了连接”和“各自建立连接”？
2. 调用端收到 404，错误日志里找不到它，你先读哪个文件，如何确认请求命中了预期站点？
3. 同事看到 event 的 `IdleWorkers` 为 0，认定有 32 条连接。还需要区分哪两种计数？

<details>
<summary>核对答案</summary>

1. 对照同批两个请求末列的 `%k`。从 0 变为 1 证明第二个请求复用了连接；两个独立进程的首条请求都为 0。
2. 到 `.lab/access.log` 查请求目标、`%>s` 与 `%v`，核对路径、最终状态和虚拟主机名称，并根据 `LogLevel` 判断错误日志中会出现哪些诊断。
3. 工作线程数与打开的 TCP 连接数有不同口径。event 可以把空闲持久连接交给监听线程；复核 `BusyWorkers`、MPM 类型及连续几次采样，再判断线程是否持续耗尽。

</details>
