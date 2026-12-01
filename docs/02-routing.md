# 02 · 一个端口如何服务两个站点

同一台服务器上的两个应用都要响应 `GET /`。要判断请求最终读了哪个文件，可以依次记下四件事：TCP 连接到了哪里、HTTP 请求带了哪个站名、URL 映射到了哪个文件、访问这个资源需要满足什么条件。

在仓库根目录按 [README](../README.md) 启动实验。以下使用默认 HTTP 端口 `18080`。Windows PowerShell 可将 `curl` 写成 `curl.exe`。

## 从监听端口到站点

`Listen 127.0.0.1:18080` 让 httpd 在本机回环地址接受连接。`<VirtualHost>` 描述连接建立后的站点选择。Apache 先用连接实际到达的 IP 和端口选出最具体的一组候选，再用请求中的主机名匹配该组的 `ServerName` 或 `ServerAlias`。站名全部未命中时，该组中最先定义的虚拟主机接手。[监听地址与端口](https://httpd.apache.org/docs/2.4/bind.html) · [基于名称的虚拟主机及默认站点](https://httpd.apache.org/docs/2.4/vhosts/name-based.html#defaultvhost)

本实验在同一监听地址上先定义 `notes.test`，再定义 `alt.test`，并给后者增加别名 `mirror.alt.test`。以下四个请求的目标 IP、端口和路径完全相同。直接指定 HTTP 的 `Host` 头，在没有 DNS 记录的本机也能复现。[第二个站点的配置](../labs/conf/alternate.conf)

```sh
curl -sS -H "Host: notes.test"      http://127.0.0.1:18080/
curl -sS -H "Host: alt.test"        http://127.0.0.1:18080/
curl -sS -H "Host: mirror.alt.test" http://127.0.0.1:18080/
curl -sS -H "Host: unknown.test"    http://127.0.0.1:18080/
```

| 请求中的站名 | 在首页正文中查找 | 原因 |
| --- | --- | --- |
| `notes.test` | `apache-notes-home` | 命中第一个站点的主名称 |
| `alt.test` | `apache-notes-alternate` | 命中第二个站点的主名称 |
| `mirror.alt.test` | `apache-notes-alternate` | 命中第二个站点的别名 |
| `unknown.test` | `apache-notes-home` | 该地址和端口的第一个站点接手 |

## 从 URL 到文件

上面的两个站点都有各自的 `DocumentRoot`。对第二个站点，`/index.html` 对应 `labs/www/alternate/index.html`。请求目录 `/` 时，`DirectoryIndex index.html` 让 Apache 在目录里查找同一个首页。因此下面两个响应都包含 `apache-notes-alternate`。[URL 到文件系统的映射](https://httpd.apache.org/docs/2.4/urlmapping.html#documentroot) · [DirectoryIndex](https://httpd.apache.org/docs/2.4/mod/mod_dir.html#directoryindex)

```sh
curl -sS -H "Host: alt.test" http://127.0.0.1:18080/
curl -sS -H "Host: alt.test" http://127.0.0.1:18080/index.html
```

主站的章节文件放在站点根目录之外。下面两条指令分别决定“去哪里取文件”和“谁可以读这个目录”。`Alias` 将匹配的 URL 前缀换成磁盘目录，保留后面的文件名。这里左右两侧都保留尾部斜杠。[Alias](https://httpd.apache.org/docs/2.4/mod/mod_alias.html#alias) · [实验配置](../labs/conf/routes.conf)

```apache
Alias "/library/" "${LAB_ROOT}/labs/content/library/"
<Directory "${LAB_ROOT}/labs/content/library">
    Require all granted
</Directory>
```

```sh
curl -i http://127.0.0.1:18080/library/chapter-7.txt
curl -i http://127.0.0.1:18080/library/missing.txt
```

第一条返回 `200` 和 `apache-notes-chapter-7`。把文件名改成实验目录中不存在的 `missing.txt`，相同的映射和授权仍然生效，Apache 最终返回 `404`。

## 用磁盘目录或 URL 范围表达授权

编辑部的队列文件确实存在于 `library/staff` 子目录。主站给该子目录单独配置 `Require all denied`，父目录中的公开章节仍可读取。另一个例子是已经下线的 URL 前缀 `/retired/`，用 `<Location>` 就能统一拒绝该前缀下的请求。前者的匹配对象是磁盘路径，后者的匹配对象是网站的 URL 空间。[配置区段的匹配对象与合并顺序](https://httpd.apache.org/docs/2.4/sections.html#merging) · [Require](https://httpd.apache.org/docs/2.4/mod/mod_authz_core.html#require)

```apache
<Directory "${LAB_ROOT}/labs/content/library/staff">
    Require all denied
</Directory>
<Location "/retired/">
    Require all denied
</Location>
```

```sh
curl -i http://127.0.0.1:18080/library/staff/queue.txt
curl -i http://127.0.0.1:18080/retired/preview
```

两条请求都返回 `403`。第一条可以对照[磁盘上的队列文件](../labs/content/library/staff/queue.txt)确认“文件存在”和“获得访问许可”是两个判断。第二条在 URL 授权阶段已经被拒绝，无需为 `preview` 创建文件。

## 复习

1. 如果只能修改 `Host`，怎样验证第二个站点的别名已经生效？先预测响应正文，再用第一组命令检查。
2. `GET /library/missing.txt` 和 `GET /library/staff/queue.txt` 分别在哪一步无法继续？
3. 在 `alt.test` 上请求 `/library/chapter-7.txt` 会怎样？执行 `curl -i -H "Host: alt.test" http://127.0.0.1:18080/library/chapter-7.txt` 检验自己的判断。

<details>
<summary>核对答案</summary>

1. 让 `alt.test` 和 `mirror.alt.test` 分别请求同一地址，两份正文都应来自第二个站点。
2. 前者已获准读取公开目录，查找文件时返回 404。后者命中受限子目录，授权检查返回 403。
3. 返回 404。`Alias` 只配置在主站中；第二个站点会按自己的文档根目录寻找文件。

</details>
