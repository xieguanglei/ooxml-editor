# OOXML 工具

在同一个 GitHub Pages 站点使用 [编辑器](https://xieguanglei.github.io/ooxml-editor/) 和 [元素字典](https://xieguanglei.github.io/ooxml-editor/reference/)。

- **编辑器**在浏览器内打开 `.docx`、`.xlsx` 和 `.pptx`，浏览文件树、编辑 XML、预览图片，并重新打包下载。
- **元素字典**按名称或元素路径查找 Strict、Transitional 和 OPC 声明。词条包含子元素、父元素、属性、XSD 内容模型和原始定义。可以试试 `w:r/w:rPr`、`s:worksheet` 或 `ct:Types`。

## 本地开发

需要 Node.js、Python 3.11+ 和 `lxml`。仓库包含 pnpm 8 锁文件。

```sh
pnpm install --frozen-lockfile
python3 -m pip install -r tools/requirements.txt
pnpm dev
```

开发服务器提供 `/ooxml-editor/` 和 `/ooxml-editor/reference/`。运行 `pnpm build` 生成 `dist/`，再运行 `pnpm preview` 预览生产产物。

## XSD 语料与发布

[来源清单](schema/sources.json) 记录输入文件的 SHA-256、官方发布包和包内路径。普通开发和发布直接读取 `schema/sources/` 中检入的 XSD 和依赖。Python 校验这些文件并生成查询索引、来源清单和原始 XSD 静态资源，Vite 将它们与两个页面一起输出到 `dist/`。

更新 ECMA-376 语料时，把经过核对的官方 ZIP 放在同一个本地目录。若升级标准版本，同步更新 [生成器](tools/build_reference.py) 中的发布包文件名，然后运行：

```sh
python3 tools/build_reference.py --extract-from /path/to/ecma-zips
```

检查并提交 `schema/` 下的更新。推送 `main` 后，[部署工作流](.github/workflows/deploy.yml) 会构建并发布站点。工作流也会上传 `ooxml-reference-offline` 制品，内含独立字典、原始 XSD 和 SQLite 数据库。也可以在本地运行 `pnpm reference:offline`，然后打开 `reference-offline/index.html`。

元素字典查询的是 XSD 声明。字典的「发布包和编译诊断」记录原始语料在编译时产生的诊断。
