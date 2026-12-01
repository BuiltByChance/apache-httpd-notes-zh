# 06 缓存、条件请求与压缩

接口排障时，先确定响应由谁提供。新鲜的本地副本可以直接满足请求，过期或要求重新验证的副本可以向源站发出条件请求，源站还会根据客户端能力选择压缩格式。这三个决定分别看 `Cache-Control`、`If-None-Match` 和 `Accept-Encoding`。本章把 curl 直接连到源站，以便每次都能看到 Apache 的响应。

在仓库根目录运行 `python lab.py start`，保留该终端，在第二个终端进入仓库根目录做实验。以下使用默认端口和 curl 7.68 或更新版本，Windows PowerShell 可将 `curl` 写成 `curl.exe`。完整配置和测试见[响应配置](../labs/conf/delivery.conf)与[自动检查](../labs/checks/delivery.py)。

## 一份资源可以复用多久

```apache
<Files "guide.txt">
    Header set Cache-Control "public, max-age=60"
    SetOutputFilter DEFLATE
</Files>
<Files "release.txt">
    Header set Cache-Control "no-cache"
</Files>
```

以上配置作用于 `assets` 目录。说明文本可由共享缓存保存，新鲜期为 60 秒。当前版本号允许缓存保存，但每次复用前都要成功验证。`Header set` 负责写出策略，浏览器或共享缓存负责执行。 [Apache Header 指令](https://httpd.apache.org/docs/2.4/mod/mod_headers.html#header) · [RFC 9111 响应缓存指令](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2)

```sh
curl -sSI http://127.0.0.1:18080/assets/guide.txt
curl -sSI http://127.0.0.1:18080/assets/release.txt
```

两次都返回 `200`。第一份响应包含 `Cache-Control: public, max-age=60`，第二份包含 `Cache-Control: no-cache`。普通 curl 每次都会联网。要直接观察浏览器复用，在新开标签页打开下列实验页，在开发者工具的 Network 面板保持“停用缓存”未勾选，连点两次“读取资源”。第二次读取说明文本时通常会显示内存或磁盘缓存，版本号则仍需向源站验证。

```text
http://127.0.0.1:18080/assets/cache.html
```

## 用服务器刚给的 ETag 构造条件 GET

`FileETag MTime Size` 用静态文件的修改时间和字节数生成实体标签，客户端按原样保存，包括引号。下面固定 `identity` 编码，让两次请求使用相同表示。 [Apache FileETag](https://httpd.apache.org/docs/2.4/mod/core.html#fileetag) · [RFC 9110 If-None-Match](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2)

```sh
curl -sS -D - -H "Accept-Encoding: identity" --etag-save .lab/guide.etag -o .lab/guide.copy http://127.0.0.1:18080/assets/guide.txt
curl -sS -i -H "Accept-Encoding: identity" --etag-compare .lab/guide.etag http://127.0.0.1:18080/assets/guide.txt
curl -sS -i --etag-compare .lab/guide.etag http://127.0.0.1:18080/assets/release.txt
```

1. 第一次返回 `200`、`ETag` 和 `Last-Modified`，正文保存在 `.lab/guide.copy`。
2. 第二次 curl 将保存的标签放入 `If-None-Match`。Apache 返回 `304 Not Modified`，响应头后的正文为空。客户端可以继续使用已有副本。
3. 第三次故意把标签用于另一份长度不同的文件。条件不匹配，返回 `200` 和正文 `release=lab-1`。这也解释了为什么观察到 `304` 仍然意味着客户端进行了一次 HTTP 往返。 [RFC 9110 的 304 语义](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.5) · [curl 读取实体标签](https://curl.se/docs/manpage.html#--etag-compare)

## 同一个 URL，比较两种传输表示

```sh
curl -sS -D - -H "Accept-Encoding: identity" -o .lab/plain.txt http://127.0.0.1:18080/assets/guide.txt
curl -sS -D - -H "Accept-Encoding: gzip" -o .lab/guide.gz http://127.0.0.1:18080/assets/guide.txt
python -c "import gzip,pathlib; p=pathlib.Path('.lab/plain.txt').read_bytes(); z=pathlib.Path('.lab/guide.gz').read_bytes(); print(len(p),len(z),gzip.decompress(z)==p)"
```

第一条响应传输原文，第二条含 `Content-Encoding: gzip`。Python 输出原文字节数、压缩字节数和 `True`，本例第二个数更小。两次响应的 `Vary` 都包含 `Accept-Encoding`。缓存据此区分不同编码能力的请求，否则可能把 gzip 字节发给只接收原文的客户端。这里让 curl 保存线上字节，因此可以独立核对解压结果。 [Apache mod_deflate 与代理缓存](https://httpd.apache.org/docs/2.4/mod/mod_deflate.html#proxies) · [RFC 9111 的 Vary 匹配规则](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.1)

## 合上笔记再答

| 问题 | 用实验核对答案 |
| --- | --- |
| 版本号配置了 `no-cache`，为什么浏览器还能收到 304？ | 浏览器可以保存正文；成功验证后可以复用它。用版本号自己的 ETag 重做第二组实验。 |
| 返回 304 能直接让一个从未下载过文件的客户端显示正文吗？ | 304 的响应体为空。这里的客户端需要第一次请求保存的副本。 |
| 两次 GET 使用相同 URL，缓存如何知道其压缩格式可能不同？ | 查两次响应的 `Vary`，再对照请求的 `Accept-Encoding`。 |
