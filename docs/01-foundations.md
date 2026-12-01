# 01 · 从一次请求倒查正在生效的配置

后端服务发布前常要回答三个问题：运行的是哪个 Apache？路由所需的模块装载了吗？改过的配置已经接流量了吗？下面用同一份实验配置，分别从进程、配置解析器和 HTTP 客户端取证。

## 1. 辨认实验实例

按[仓库首页](../README.md)准备依赖，在仓库根目录运行：

```sh
python lab.py version
python lab.py start
```

第一条调用 Apache 的 `-v`，应显示 `Apache/2.4.x` 和构建信息。第二条在前台启动实验，出现 `Ready` 后保持这个终端打开。在**第二个终端**进入同一目录，执行本章剩余命令。这里的 curl 是原生程序，Windows PowerShell 5.1 用户请写作 `curl.exe`。

```sh
curl -i http://127.0.0.1:18080/
```

预期是 200，正文含 `apache-notes-home`。在 Debian/Ubuntu 上，发行版的可执行文件通常名为 `apache2`，Windows 上名为 `httpd.exe`。启动器给该程序传入 `-d` 和 `-f`，分别指定当前实验的 ServerRoot 与主配置文件。诊断命令也复用这两个参数，防止检查到机器上的另一套站点配置。[httpd 命令行参数](https://httpd.apache.org/docs/2.4/programs/httpd.html#options)

## 2. 选对检查命令

```sh
python lab.py configtest
python lab.py modules
python lab.py vhosts
```

| 想确认什么 | 实际参数 | 在这套实验中应看到什么 |
| --- | --- | --- |
| 配置能否解析 | `-t` | `Syntax OK`，成功退出 |
| 某指令的模块是否已装载 | `-M` | `headers_module`、`rewrite_module`、`proxy_http_module` 等；条目后标注 `static` 或 `shared` |
| 哪些站点共用一个地址和端口 | `-S` | 默认 HTTP 端口 18080 上有 `notes.test` 与 `alt.test`，前者为该地址的默认站点；另有 TLS 端口 18443 |

`-t` 通过只说明候选配置通过了解析。用 `-M` 把模块名与指令联系起来，再用 `-S` 缩小到虚拟主机，最后发请求确认实际行为。例如上节响应的正文同时验证了监听、站点选择和文件访问。[httpd 参数手册](https://httpd.apache.org/docs/2.4/programs/httpd.html#options) · [配置文件与模块](https://httpd.apache.org/docs/2.4/configuring.html#modules)

## 3. Include 的位置决定配置上下文

启动器生成的 `.lab/httpd.conf` 装载模块，再包含版本库中的 `labs/httpd.conf`。其中主站的 `<VirtualHost>` 包含 `labs/conf/proxy.conf`，所以 `/api/` 代理映射属于主站。独立的 `alt.test` 虚拟主机有自己的文档根。可以直接比较同一连接地址、同一路径、不同 Host 的结果。[实验主配置](../labs/httpd.conf) · [Include](https://httpd.apache.org/docs/2.4/mod/core.html#include)

```sh
curl -i -H "Host: notes.test" http://127.0.0.1:18080/api/echo
curl -i -H "Host: alt.test" http://127.0.0.1:18080/api/echo
```

主站返回 200 和后端 JSON，另一站点返回 404。跟踪配置时，从启动参数找到主文件，再顺着 `Include` 找到指令及其外层区段，能解释为什么相同的 URL 路径在两个站点具有不同含义。各指令可出现的位置以官方指令页中的 `Context` 为准。[配置区段](https://httpd.apache.org/docs/2.4/sections.html)

## 4. 验证目录里的 .htaccess 会不会生效

示例目录中的 `.htaccess` 写了 `Header set X-Lab-Directory "enabled"`。主配置在文件系统根目录的 `<Directory "/">` 中设置了 `AllowOverride None`，实验也未开放 `AllowOverrideList`。子目录继承这项设置，Apache 处理请求时会忽略其中的 `.htaccess`。[目录中的 .htaccess](../labs/www/main/override-demo/.htaccess) · [AllowOverride](https://httpd.apache.org/docs/2.4/mod/core.html#allowoverride)

```sh
curl -i http://127.0.0.1:18080/override-demo/page.txt
```

预期状态为 200、正文为 `override-demo-page`，响应头中没有 `X-Lab-Directory`。本例既核对了文件确实位于请求路径下，也核对了分布式配置是否有权修改响应。[.htaccess 的生效条件](https://httpd.apache.org/docs/2.4/howto/htaccess.html#what)

## 5. 让配置检查失败一次

```sh
python -m labs.checks.foundations
```

脚本先向当前站点读取上节的文本文件，再另起一个 Apache 进程，带上同一组 `-d`、`-f` 参数和 `-t -c "LabUnknownDirective On"`。`-c` 在读取配置文件后追加一条临时候选指令，`-t` 只检查配置。预期诊断输出提到 `LabUnknownDirective` 且子进程非零退出。随后真实站点仍返回原来的 200 响应。脚本把这个**预期的失败**和随后成功的请求都核对完才以零退出。[检查脚本](../labs/checks/foundations.py) · [配置测试参数](https://httpd.apache.org/docs/2.4/programs/httpd.html#options)

## 6. 用可见的变化验证平滑重载

在 **Debian/Ubuntu** 的第二个终端执行：

```sh
python -m labs.reload_demo
```

脚本在主站 `IncludeOptional` 指向的 `.lab/reload-demo/header.conf` 中临时写入一行 `Header set X-Lab-Revision "review-v2"`。它按下表依次检查真实响应，并在最后移除自己创建的配置，重新验证并重载。[演示脚本](../labs/reload_demo.py) · [IncludeOptional](https://httpd.apache.org/docs/2.4/mod/core.html#includeoptional) · [Header](https://httpd.apache.org/docs/2.4/mod/mod_headers.html#header)

| 操作完成后 | 新请求的状态 | `X-Lab-Revision` |
| --- | --- | --- |
| 写入前 | 200 | 无 |
| 已写入，且 `-t` 返回 `Syntax OK` | 200 | 仍然无 |
| 执行 `-k graceful` | 200 | `review-v2` |
| 移除片段，再检查并重载 | 200 | 再次消失 |

Linux 上，平滑重载让父进程重读配置，旧子进程完成正在处理的请求，新一代子进程接手新请求。脚本每次建立新连接，轮询直到看到预期标记。本实验观察的是**新配置何时对新请求生效**。日常手动操作对应 `python lab.py configtest` 和 `python lab.py graceful`。本仓库的 Windows 模式用单进程 `-X` 运行，应用配置改动时，在第二个终端运行 `python lab.py stop`，第一个终端返回后再次执行 `python lab.py start`，再发请求验证。[Unix 平滑重载](https://httpd.apache.org/docs/2.4/stopping.html#graceful) · [Windows 下运行 Apache](https://httpd.apache.org/docs/2.4/platform/windows.html)

## 合上笔记再答

1. 为什么直接运行系统默认的 `apache2 -S` 可能得到与浏览器现象无关的结果？
2. 新增了 `Header` 指令，候选配置通过语法检查，客户端却还看不到响应头。应区分哪两个状态？
3. 目录中存在 `.htaccess`，怎样区分“访问路径错了”和“配置被忽略”？

<details>
<summary>核对答案</summary>

1. 主配置由编译默认值或 `-f` 决定。检查进程应读取与实验相同的 ServerRoot 和配置文件。
2. 磁盘上的候选配置已经可解析，正在处理请求的进程可能仍在使用上一次装载的配置。
3. 同时检查已知资源的 200 和正文标记，再检查预期响应头，并核对该目录继承的 `AllowOverride` 设置。

</details>
