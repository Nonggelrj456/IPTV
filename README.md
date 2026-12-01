# 每日自动更新的直播源（Apple TV / APTV）

每天巴黎时间清晨（冬令时 5:00、夏令时 6:00）GitHub 自动跑一遍：

1. **抓源**：iptv-org 公开整理的大陆 / 香港 / 澳门 / 台湾列表，加上 `sources.txt` 里你自己加的链接
2. **测速**：每个地址真下载两个视频分片，量速率和首包延迟；打不开的直接去掉
3. **筛选**：只差参数的地址算同一路流；每个台按速率留最多 3 条，同一台服务器只算 1 条
4. **生成**：写成 `live.m3u`，有变化就自动提交

分组：央视 / 卫视 / 香港 / 澳门 / 台湾 /（你加的源里的其他台）自选。

## 第一次设置（约 5 分钟）

1. 登录 GitHub → 右上角 **+** → **New repository**，名字随便（如 `iptv`），选 **Public**（APTV 才能不登录直接读），创建。
2. 在新仓库页面点 **uploading an existing file**，把这个文件夹里的全部内容拖进去（包括 `.github` 文件夹），点 **Commit changes**。
   - 如果 `.github` 文件夹没传上去：点 **Add file → Create new file**，文件名填 `.github/workflows/update.yml`，把 `update.yml` 的内容粘进去提交。
3. 仓库 **Settings → Actions → General → Workflow permissions**，选 **Read and write permissions**，保存。
4. 仓库 **Actions** 页 → 左边 **每日更新直播源** → **Run workflow**，手动跑第一次（约 2–5 分钟）。跑完仓库里会出现 `live.m3u`，日志里能看到每个分组留下了哪些台。

## 在 APTV 里添加

APTV → 播放列表 → 添加 → 填订阅地址（把 `用户名` 和 `iptv` 换成你的）：

```
https://raw.githubusercontent.com/用户名/iptv/main/live.m3u
```

建议在 APTV 里打开「启动时自动刷新」。之后每天打开就是当天测过的源。同一个台有多条源时，APTV 会把同名频道当作多个线路，卡了可以换线。

## 想加更多源

在 `sources.txt` 里每行贴一个 m3u 链接（比如小红书笔记里提到的社区源），提交即可。台名会自动统一（`CCTV1`、`CCTV-1 综合`、`CCTV-1 HD` 都算 `CCTV-1`），和已有源一起测速排序。

## 注意

- 测速是在 GitHub 的服务器（美国）上做的，不是在你家。能打开的源在法国一般也能打开，但速率排序会有偏差。
- 很多大陆卫视的公开源只在国内能看，海外能留下的台数会比小红书那篇（在国内跑）少。
- 留空了节目单（EPG）。需要的话把 `update.py` 里的 `EPG_URL` 填成一个 XMLTV 地址。
