# arXiv 雷达 · Research Atlas

在线阅读：**https://ji-xuanhe.github.io/arxiv-radar/**

按研究领域、方法路线与入选周浏览精选论文、中文摘要和论文配图。支持跨期搜索、图册、论文比较、原文阅读与个人阅读清单；手机和电脑均可访问，无需登录。

收藏、笔记和阅读进度仅保存在访问者自己的浏览器，可导出 / 导入 JSON 备份。

论文、摘要和配图的权利归原作者或相应权利人所有，论文均附 arXiv 原文链接。中文摘要、图说和领域归类仅辅助阅读，细节应以原论文为准。

## 更新分享版

本地研究工具每天定时检查，有新一期就自动导出、推送并核对线上页面。也可以在本仓库手动执行：

```sh
python3 -m pip install -r requirements.txt
python3 scripts/export.py --source "$HOME/Obsidian/ResearchKB/08-arXiv雷达"
git add docs
git commit -m "Update radar snapshot"
git push
```

导出器移除私人研究计划及关联提示，相关论文的推荐理由改用摘要原句，重新按公开领域分组，只复制实际引用的论文图片，并将图片优化为最长边 1800 像素的 WebP。导出不修改本地雷达或阅读记录。公开版本没有上传个人阅读数据或原始知识库。

GitHub Pages 从 `main` 分支的 `docs/` 发布。首次发布及每次推送后可在仓库 Actions 查看部署状态。
