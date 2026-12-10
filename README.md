# 极趣应用指南

给使用 ZECTRIX NOTE4、NOTE4C 或 ZECTRIX NOTE 的用户。把这个 Skill 装进 Agent，再用平常说话的方式提问。Agent 会告诉你能做什么、要准备哪些东西，以及最先可以试哪一步。

它会从极趣开发者社区查找现成项目，也会参考设备的原厂功能、极趣云 API、本地推送 SDK、参考固件和 NOTE 本地 App 能力，为没有现成项目的需求给出实现方案。

## 安装到 Codex

把仓库克隆到你当前工作目录的 `.agents/skills/zectrix-app-guide`。

```sh
git clone https://github.com/itopinion/zectrix-app-guide.git .agents/skills/zectrix-app-guide
```

在这个目录对应的项目里开一个新对话。可以直接提问，也可以加上 `$zectrix-app-guide` 点名使用。使用其他 Agent 时，按客户端说明导入这个文件夹，保留 `SKILL.md`、`scripts/` 和 `references/` 的目录结构。

查询脚本使用 Python 3.8+ 标准库。支持网页浏览的 Agent 也可以直接从官网查找。查询公开项目不需要极趣云账号或 API Key。

## 可以这样问

- “这东西能养宠物吗？”
- “我的 NOTE4 有什么不刷机的玩法？”
- “我想用设备显示最近关注的股票新闻。”
- “新款 NOTE 可以离线背单词吗？”

以股票新闻为例，如果用的是原厂 NOTE4，可以先填一只股票，做一张带标题、来源和发布时间的新闻墨卡。准备已配网绑定的设备和对应市场的股票名称或代码。先用小程序试一张，要自动更新时再准备新闻源、定时任务和极趣云 API Key。 [极趣云 API 文档](https://wiki.zectrix.com/zh/software/api-docs)

## 查询工具

```sh
python3 scripts/catalog.py --device note4 --route lan 宠物
python3 scripts/catalog.py --refresh --limit 5
```

新查询读取[极趣开发者社区](https://www.zectrix.com/developer.html)或一小时内的本地缓存。用 `--refresh` 立即尝试同步，用 `--offline` 读取本地副本。返回结果会标记来源和读取时间。

```sh
python3 -m unittest discover -s tests -v
```
