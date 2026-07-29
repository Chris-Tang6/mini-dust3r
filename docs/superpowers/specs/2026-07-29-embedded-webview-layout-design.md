# Mini-DUSt3R Gradio App: 精简布局与鸿蒙/安卓 App 嵌入设计

## Context

当前 `tools/gradio_app.py` + `mini_dust3r/gradio_ui/dust3r_ui.py` 渲染的是一个面向浏览器独立访问的演示页面：顶部有项目介绍、GitHub/社交链接徽章，主体是 Single Image / Multi Image 两个 Tab，各自包含上传控件、Run 按钮、Rerun 3D 查看器和样例图展示区。

现在需要把这个页面改造成可以被鸿蒙/安卓 App 用 WebView 嵌入的组件：

1. 去掉顶部项目介绍，页面只保留图片预览与 3D 模型预览，3D 预览占主要视觉区域，适配手机竖屏。
2. App 原生层通过 WebView 与该页面共享同一个 Gradio 会话，把图片数据（base64 编码）注入到页面里的一个隐藏输入控件，触发页面自动完成上传 → 推理 → 3D 结果渲染的全过程，无需用户在页面上手动选择文件。

改造后这个页面既可以被人正常拖拽图片使用（用于本地调试），也可以被 App 原生层注入图片自动驱动，两条路径复用同一套推理与渲染逻辑。

## 架构概览

- 保持现有技术栈不变：Gradio Blocks + `gradio_rerun.Rerun` 组件 + `mini_dust3r/api/inference.py` 里的 `inferece_dust3r_from_rgb`。不引入独立 FastAPI 推理接口，也不做前后端分离。
- App 与 WebView 共享同一个 Gradio 会话：WebView 加载的就是这个 Gradio 页面本身，鸿蒙原生层通过 JS bridge 直接操作页面 DOM 完成"自动上传"，而不是通过独立 HTTP API 触发推理。
- 图片输入控件与图片预览区域合一：使用一个可见的 `gr.Gallery` 控件，它既是人工拖拽上传的入口，也是鸿蒙注入的目标，也是预览展示区域。单图和多图统一走同一个 Gallery（Gallery 天然支持单张或多张）。

## 页面布局

去掉所有标题、项目介绍、链接徽章、样例图展示区。页面自顶向下：

1. `gr.Gallery`：图片预览区，高度占屏幕较小比例（如 30%），支持人工拖拽上传，也作为程序化注入的目标。
2. `Rerun` 组件：3D 模型预览区，占据主要视觉空间（如 60-65%），适配竖屏为主的手机 WebView。

不再有 Single Image / Multi Image 两个独立 Tab，合并为单一流程。

## 组件与数据流

### `tools/gradio_app.py`

删除 `title` / `description1` / `description2` 三个 markdown 变量及对应的 `gr.Markdown` 调用。`gr.Blocks()` 容器内只保留 `mini_dust3r_ui.render()`。其余启动逻辑（HTTPS 自签名证书、`demo.launch` 参数）不变。

### `mini_dust3r/gradio_ui/dust3r_ui.py`

重构为单一 `gr.Blocks`，移除两个 `gr.Tab`、两处 `gr.Examples`、`get_multi_example_files` 辅助函数（不再被使用）。新增组件：

- `gallery = gr.Gallery(file_types=["image"], height=<屏幕高度的约30-35%>, interactive=True)`：图片预览 + 上传入口，替代原来分离的 `gr.Image` / `gr.File`。
- `rerun_viewer = Rerun(height=<屏幕高度的约60-65%>)`：3D 预览，保留原有组件类型。
- `hidden_inject = gr.Textbox(visible=False, elem_id="hidden_image_inject")`：接收 App 原生层注入的图片数据，值为 JSON 字符串，内容是 base64 编码图片的数组（单图时数组长度为 1）。
- `pending_cleanup` state 保留不变（现有 rrd 临时文件清理机制）。

事件链（单向，不重复绑定 predict）：

1. `hidden_inject.change(fn=decode_base64_to_gallery, inputs=[hidden_inject], outputs=[gallery])`：解析 JSON 数组，把每个 base64 字符串解码后写入临时图片文件（`tempfile`，扩展名根据 data URL 前缀或默认 `.png` 判断），返回文件路径列表赋值给 `gallery`。
2. `gallery.change(fn=predict, inputs=[gallery, pending_cleanup], outputs=[rerun_viewer])`：人工拖拽上传和程序注入都会更新 `gallery.value`，统一由这一个 `change` 事件触发推理。

`predict()` 函数保留现有签名和内部逻辑（`inferece_dust3r_from_rgb` 调用、rrd 生成），只需调整输入解析：`gr.Gallery` 的 value 是 `list[tuple[str, str | None]]`（路径, 可选 caption），在 `predict` 开头加一层适配，从元组列表中提取路径字符串列表，再走原有的 `load_images_from_dir_or_list` 逻辑。原有对 `str`/`list[str]` 输入的类型检查逻辑相应更新以匹配 Gallery 的实际输出格式。

### 鸿蒙侧 JS 注入（设计说明，非本次实现范围内的原生代码)

App 的 WebView 在页面加载完成后，通过 `evaluateJavascript`（或等价 API）执行一段脚本：定位 `elem_id="hidden_image_inject"` 对应的 `<textarea>` 元素，设置其 `value` 为一个 JSON 字符串，内容是纯 base64 编码图片数据的数组，不带 `data:image/...;base64,` 前缀（例如 `["/9j/4AAQSkZJ...", "iVBORw0KGgo..."]`），然后 dispatch 一个 `input` 事件（Gradio 前端监听 `input`/`change` 来同步状态到后端）。`decode_base64_to_gallery` 按此约定解析：JSON 解码得到字符串数组，对每个元素直接做 base64 解码（不处理 data URL 前缀），再用 Pillow 探测实际图片格式写入对应扩展名的临时文件。这段脚本是否封装为独立 `.js` 资源、注入时机如何与图片准备状态同步，属于 App 原生层实现细节，不在本次 Python/Gradio 侧改动范围内。

## 错误处理与边界情况

- **Base64 解码失败**（格式错误、数据损坏）：`decode_base64_to_gallery` 捕获解码异常，`raise gr.Error(...)` 提示错误，不更新 `gallery`，避免脏数据触发下游推理。
- **空输入**：`hidden_inject` 收到空字符串或空数组、或用户手动清空 Gallery，导致 `gallery.change` 以空 value 触发 — `predict()` 在开头判断输入为空列表时直接 `raise gr.Error("no images provided")` 并跳过推理调用，不复用现有对 `str`/`list` 类型的检查逻辑之外的处理。
- **单图输入**：不需要特殊分支，`inferece_dust3r_from_rgb` 内部已有"仅一张图时复制为双视角"的逻辑，Gallery 无论是 1 张还是多张图都统一走 list 路径传入 `predict`。
- **推理耗时**：现有 `gr.Progress(track_tqdm=True)` 进度提示机制保留不变，App 侧感知推理进度不在本次范围内。

## 测试与验证

- **回归测试（人工路径）**：手动拖拽单张 / 多张图片到 Gallery，确认自动触发推理并在 Rerun 组件中正确显示 3D 结果，功能与现有 Single Image / Multi Image Tab 行为等价。
- **注入路径模拟测试**：在浏览器开发者工具 Console 中手动定位隐藏 Textbox 的 DOM 元素，设置其 value 为一段 base64 图片数组的 JSON 字符串并 dispatch `input` 事件，验证 Gallery 被正确填充、推理被自动触发、Rerun 组件展示结果 — 用于在没有真实鸿蒙 App 环境时验证注入链路是否工作。
- **异常路径**：向隐藏 Textbox 注入格式错误的字符串，确认页面报错提示而不是崩溃或静默失败；清空 Gallery 后确认不会残留触发推理。
- 启动方式沿用现有 `pixi run app` / `pixi run dev-app`（热重载）。
