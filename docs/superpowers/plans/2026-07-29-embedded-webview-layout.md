# 简化 Gradio 布局并支持鸿蒙/安卓 WebView 嵌入 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 `mini_dust3r/gradio_ui/dust3r_ui.py` 渲染的演示页面精简为"图片预览 + 3D 预览"两块区域，去掉项目介绍、Tab、样例图，并新增一个隐藏 Textbox 注入入口，让鸿蒙/安卓 App 的 WebView 能通过 JS 写入 base64 图片数据自动驱动上传 → 推理 → 3D 渲染，同时保留人工拖拽上传路径。

**Architecture:** 单一 `gr.Blocks`：`gr.Gallery`（图片预览+上传入口）在上，`Rerun`（3D 预览）在下占主体，一个 `visible=False` 的 `gr.Textbox` 作为注入通道。事件链为 `hidden_inject.change → decode_base64_to_gallery → gallery.value` 和 `gallery.change → predict → rerun_viewer`，两条数据入口（人工上传 / 程序注入）汇合到同一个 `gallery.change` 触发点，避免重复接推理逻辑。

**Tech Stack:** Gradio 6.20（`gr.Gallery`, `gr.Textbox`, `gr.Blocks`）、`gradio_rerun.Rerun`、Pillow（图片格式探测）、现有 `mini_dust3r.api.inferece_dust3r_from_rgb` 推理管线。

## Global Constraints

- 不引入独立 FastAPI 推理接口，WebView 与 Gradio 共享同一会话（spec: 架构概览）。
- 图片输入统一走 `gr.Gallery`，不保留 Single Image / Multi Image 分离 Tab（spec: 页面布局）。
- 页面顶部不保留任何标题/项目介绍/链接徽章/样例图（spec: 页面布局）。
- 隐藏注入通道协议：`hidden_inject` 的 value 是 JSON 字符串，内容为**纯 base64**（不带 `data:image/...;base64,` 前缀）图片数据组成的数组，即使只有一张图也是长度为 1 的数组（spec: 鸿蒙侧 JS 注入）。
- Gallery 高度约占屏幕 30-35%，Rerun 高度约占 60-65%，3D 预览是主要区域（spec: 页面布局）。
- 空输入或全部图片被清空时不得触发推理，需 `gr.Error` 提示而不是静默失败或崩溃（spec: 错误处理与边界情况）。
- 本仓库没有现成的 pytest 环境（`.pixi/envs/default` 中未安装 pytest），新增的纯函数级测试需要用标准库 `unittest` 编写并可用 `python -m unittest` 直接运行，不新增测试框架依赖。

---

## 文件结构总览

- **Modify** `mini_dust3r/gradio_ui/dust3r_ui.py`：核心改动。移除 Tab/Examples/`get_multi_example_files`，新增 `decode_base64_to_gallery`、`extract_gallery_paths`，调整 `predict()` 的输入解析，重建 Blocks 布局。
- **Modify** `tools/gradio_app.py`：删除 title/description 相关代码。
- **Create** `tests/test_dust3r_ui.py`：针对 `decode_base64_to_gallery` 和 `extract_gallery_paths` 两个新增/调整的纯函数做单元测试（不需要启动 Gradio 服务器，不需要加载模型）。

---

### Task 1: 实现并测试 base64 注入解码函数 `decode_base64_to_gallery`

**Files:**
- Modify: `mini_dust3r/gradio_ui/dust3r_ui.py`
- Test: `tests/test_dust3r_ui.py`

**Interfaces:**
- Consumes: 无（纯函数，仅依赖标准库 `base64`、`json`、`tempfile`、`pathlib.Path` 和 `PIL.Image`）。
- Produces: `decode_base64_to_gallery(json_str: str) -> list[str]`，供 Task 3 中的 `hidden_inject.change(...)` 事件绑定使用。返回值是可以直接赋给 `gr.Gallery` 的临时文件路径列表；空/非法输入时抛出 `gradio.Error`。

这个函数职责：把鸿蒙注入的 JSON 字符串（纯 base64 数组）解码，每张图写入一个临时文件，返回路径列表。

- [ ] **Step 1: 编写失败测试**

创建 `tests/test_dust3r_ui.py`：

```python
import base64
import json
import unittest
from pathlib import Path

from mini_dust3r.gradio_ui.dust3r_ui import decode_base64_to_gallery

import gradio as gr

# 1x1 red pixel PNG, valid minimal image bytes for round-trip testing
_RED_PIXEL_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScy8ZoAAAAASUVORK5CYII="
)


class DecodeBase64ToGalleryTests(unittest.TestCase):
    def test_decodes_single_image_to_one_path(self):
        b64_str = base64.b64encode(_RED_PIXEL_PNG_BYTES).decode("ascii")
        json_str = json.dumps([b64_str])

        paths = decode_base64_to_gallery(json_str)

        self.assertEqual(len(paths), 1)
        written_path = Path(paths[0])
        self.assertTrue(written_path.exists())
        self.assertEqual(written_path.read_bytes(), _RED_PIXEL_PNG_BYTES)

    def test_decodes_multiple_images_to_multiple_paths(self):
        b64_str = base64.b64encode(_RED_PIXEL_PNG_BYTES).decode("ascii")
        json_str = json.dumps([b64_str, b64_str, b64_str])

        paths = decode_base64_to_gallery(json_str)

        self.assertEqual(len(paths), 3)
        for path in paths:
            self.assertTrue(Path(path).exists())

    def test_raises_gradio_error_on_invalid_json(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery("not valid json")

    def test_raises_gradio_error_on_invalid_base64(self):
        json_str = json.dumps(["not-valid-base64!!!"])
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery(json_str)

    def test_raises_gradio_error_on_empty_array(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery(json.dumps([]))

    def test_raises_gradio_error_on_empty_string(self):
        with self.assertRaises(gr.Error):
            decode_base64_to_gallery("")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.pixi/envs/default/python -m unittest tests.test_dust3r_ui -v`
Expected: `ImportError: cannot import name 'decode_base64_to_gallery'`（函数尚未定义）

- [ ] **Step 3: 实现最小代码**

在 `mini_dust3r/gradio_ui/dust3r_ui.py` 顶部导入区添加（保留现有导入，追加以下几行）：

```python
import base64
import binascii
import json

import PIL.Image
```

在文件中 `register_heif_opener()  # noqa` 之后、`def predict(...)` 之前添加：

```python
def decode_base64_to_gallery(json_str: str) -> list[str]:
    """Decode a JSON array of raw base64 image strings into temp file paths.

    Called when the hidden injection textbox changes (e.g. written by a
    HarmonyOS/Android WebView JS bridge). Each string must be plain base64
    image bytes with no ``data:image/...;base64,`` prefix.
    """
    try:
        b64_list: list[str] = json.loads(json_str)
    except json.JSONDecodeError as e:
        raise gr.Error(f"Invalid image payload: not valid JSON ({e})") from e

    if not isinstance(b64_list, list) or not b64_list:
        raise gr.Error("Invalid image payload: expected a non-empty JSON array")

    image_path_list: list[str] = []
    for b64_str in b64_list:
        try:
            image_bytes = base64.b64decode(b64_str, validate=True)
        except (binascii.Error, ValueError) as e:
            raise gr.Error(f"Invalid image payload: bad base64 data ({e})") from e

        temp = tempfile.NamedTemporaryFile(prefix="injected_", suffix=".bin", delete=False)
        temp.write(image_bytes)
        temp.close()

        try:
            with PIL.Image.open(temp.name) as img:
                img_format = (img.format or "PNG").lower()
        except PIL.UnidentifiedImageError as e:
            os.unlink(temp.name)
            raise gr.Error(f"Invalid image payload: not a decodable image ({e})") from e

        final_path = f"{temp.name}.{img_format}"
        os.rename(temp.name, final_path)
        image_path_list.append(final_path)

    return image_path_list
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.pixi/envs/default/python -m unittest tests.test_dust3r_ui -v`
Expected: 全部 6 个测试 PASS

- [ ] **Step 5: 提交**

```bash
git add mini_dust3r/gradio_ui/dust3r_ui.py tests/test_dust3r_ui.py
git commit -m "feat: add base64 image injection decoder for WebView embedding"
```

---

### Task 2: 实现并测试 `extract_gallery_paths`，调整 `predict()` 输入解析

**Files:**
- Modify: `mini_dust3r/gradio_ui/dust3r_ui.py`
- Test: `tests/test_dust3r_ui.py`

**Interfaces:**
- Consumes: 无新依赖。
- Produces: `extract_gallery_paths(gallery_value: list[tuple[str, str | None]] | None) -> list[str]`，供 `predict()` 内部调用；同时 `predict()` 的 `image_name_list` 参数类型注解更新为接受 Gallery 的 value 格式。这个签名变化是后续 Task 3 把 `gallery` 直接接到 `predict` 的 `inputs` 所依赖的接口。

`gr.Gallery` 的 value 格式是 `list[tuple[str, str | None]]`（路径, 可选 caption），跟原来 `predict()` 接受的 `list[str] | str` 不同，需要一层适配，并处理空值情况（对应 spec 的"空输入"边界要求）。

- [ ] **Step 1: 编写失败测试**

在 `tests/test_dust3r_ui.py` 中追加（在已有 import 之后，新增一个 import，并在文件末尾 `if __name__` 之前追加新的 TestCase 类）：

```python
from mini_dust3r.gradio_ui.dust3r_ui import extract_gallery_paths
```

追加测试类：

```python
class ExtractGalleryPathsTests(unittest.TestCase):
    def test_extracts_paths_from_tuples(self):
        gallery_value = [("/tmp/a.png", None), ("/tmp/b.jpg", "caption")]

        result = extract_gallery_paths(gallery_value)

        self.assertEqual(result, ["/tmp/a.png", "/tmp/b.jpg"])

    def test_returns_empty_list_for_none(self):
        self.assertEqual(extract_gallery_paths(None), [])

    def test_returns_empty_list_for_empty_list(self):
        self.assertEqual(extract_gallery_paths([]), [])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.pixi/envs/default/python -m unittest tests.test_dust3r_ui -v`
Expected: `ImportError: cannot import name 'extract_gallery_paths'`

- [ ] **Step 3: 实现最小代码**

在 `mini_dust3r/gradio_ui/dust3r_ui.py` 中，紧跟 `decode_base64_to_gallery` 函数之后添加：

```python
def extract_gallery_paths(
    gallery_value: list[tuple[str, str | None]] | None,
) -> list[str]:
    """Extract file paths from a gr.Gallery value (list of (path, caption) tuples)."""
    if not gallery_value:
        return []
    return [path for path, _caption in gallery_value]
```

然后修改现有 `predict()` 函数签名和开头的输入校验/解析部分。当前代码是：

```python
def predict(
    image_name_list: list[str] | str,
    pending_cleanup: list[str] = [],
    progress=gr.Progress(track_tqdm=True),
) -> str:
    # check if is list or string and if not raise error
    if not isinstance(image_name_list, list) and not isinstance(image_name_list, str):
        raise gr.Error(
            f"Input must be a list of strings or a string, got: {type(image_name_list)}"
        )

    temp = tempfile.NamedTemporaryFile(prefix="dust3r_", suffix=".rrd", delete=False)
    pending_cleanup.append(temp.name)

    parent_log_path = PurePosixPath("world")

    if isinstance(image_name_list, str):
        image_name_list = [image_name_list]

    # Extract the parent directory of the images
    if isinstance(image_name_list, str):
        image_name_list = [image_name_list]

    image_path_list: list[Path] = [Path(image) for image in image_name_list]
```

替换为：

```python
def predict(
    gallery_value: list[tuple[str, str | None]] | None,
    pending_cleanup: list[str] = [],
    progress=gr.Progress(track_tqdm=True),
) -> str:
    image_name_list: list[str] = extract_gallery_paths(gallery_value)
    if not image_name_list:
        raise gr.Error("No images provided, cannot run inference")

    temp = tempfile.NamedTemporaryFile(prefix="dust3r_", suffix=".rrd", delete=False)
    pending_cleanup.append(temp.name)

    parent_log_path = PurePosixPath("world")

    image_path_list: list[Path] = [Path(image) for image in image_name_list]
```

（保留函数体剩余部分 `rgb_list = load_images_from_dir_or_list(...)` 及之后逻辑不变。）

- [ ] **Step 4: 运行测试确认通过**

Run: `.pixi/envs/default/python -m unittest tests.test_dust3r_ui -v`
Expected: 全部（此前 6 个 + 新增 3 个 = 9 个）测试 PASS

- [ ] **Step 5: 提交**

```bash
git add mini_dust3r/gradio_ui/dust3r_ui.py tests/test_dust3r_ui.py
git commit -m "feat: adapt predict() to consume gr.Gallery value format"
```

---

### Task 3: 重建 Blocks 布局（Gallery + Rerun + 隐藏注入 Textbox），接好事件链

**Files:**
- Modify: `mini_dust3r/gradio_ui/dust3r_ui.py`

**Interfaces:**
- Consumes: `decode_base64_to_gallery`（Task 1）、`predict`（Task 2 已适配 Gallery 输入格式）。
- Produces: 顶层 `gr.Blocks` 对象 `mini_dust3r_ui`（变量名不变，供 `tools/gradio_app.py` 的 `mini_dust3r_ui.render()` 继续使用），内部包含 `elem_id="hidden_image_inject"` 的隐藏 Textbox，供鸿蒙 WebView 侧的 JS 定位。

这一步移除现有的双 Tab + Examples 布局，替换为单一布局，并把事件链接好：`hidden_inject.change → decode_base64_to_gallery → gallery`，`gallery.change → predict → rerun_viewer`。

- [ ] **Step 1: 替换 Blocks 定义**

当前 `mini_dust3r/gradio_ui/dust3r_ui.py` 从 `with gr.Blocks() as mini_dust3r_ui:` 开始到文件末尾的内容（包括 `get_multi_example_files` 函数定义）需要整体替换。

先删除 `get_multi_example_files` 函数定义（在 `predict` 之后、`with gr.Blocks()` 之前的那个函数，因为它只被 Multi Image Tab 的 examples 使用，现在被移除）：

```python
def get_multi_example_files(
    example_parent_dir: Path, patterns: list[str]
) -> list[list[list[str]]]:
    final_example_files: list[list[str]] = []
    example_multi_dirs: list[Path] = sorted(
        directory for directory in example_parent_dir.glob("*")
    )
    for directory in example_multi_dirs:
        example_multi_files: list[str] = sorted(
            str(file) for pattern in patterns for file in directory.glob(pattern)
        )
        final_example_files.append([example_multi_files])

    return final_example_files
```

删除整个这个函数（连同它前后的空行按 diff 自然处理）。

然后把从 `with gr.Blocks() as mini_dust3r_ui:` 到文件结尾的全部内容替换为：

```python
with gr.Blocks() as mini_dust3r_ui:
    pending_cleanup = gr.State([], time_to_live=10, delete_callback=cleaup_rrds)

    hidden_inject = gr.Textbox(visible=False, elem_id="hidden_image_inject")
    gallery = gr.Gallery(
        label=None,
        show_label=False,
        file_types=["image"],
        interactive=True,
        height=300,
        columns=4,
    )
    rerun_viewer = Rerun(height=550)

    hidden_inject.change(
        fn=decode_base64_to_gallery,
        inputs=[hidden_inject],
        outputs=[gallery],
    )
    gallery.change(
        fn=predict,
        inputs=[gallery, pending_cleanup],
        outputs=[rerun_viewer],
    )
```

- [ ] **Step 2: 静态检查导入是否还有未使用的引用**

`Path` 和 `PurePosixPath` 仍在 `predict()` 中使用，无需清理。`example_single_dir`/`example_multi_dir`/`patterns` 等变量已随替换一起移除，检查文件顶部导入的 `Path` 是否仍被使用（`predict` 里的 `image_path_list: list[Path] = [Path(image) for image in image_name_list]` 仍使用），保留 `from pathlib import Path, PurePosixPath` 不变。

Run: `.pixi/envs/default/python -c "import ast; ast.parse(open('mini_dust3r/gradio_ui/dust3r_ui.py', encoding='utf-8').read())"`
Expected: 无输出（语法解析通过）

- [ ] **Step 3: 运行既有单元测试确认没有破坏 Task 1/2 的函数**

Run: `.pixi/envs/default/python -m unittest tests.test_dust3r_ui -v`
Expected: 全部 9 个测试 PASS（这一步不涉及 UI 渲染，纯函数测试应不受影响）

- [ ] **Step 4: 手动启动应用做布局验收**

Run: `cd "C:\Users\media\Documents\codes\mini_dust3r" && pixi run app`

打开浏览器访问输出的 HTTPS 地址（接受自签名证书警告），确认：
- 页面顶部没有标题/介绍/链接徽章
- 只看到一个图片 Gallery（较小，约 300px 高）在上方，一个 Rerun 3D 查看器（约 550px 高）在下方占主要区域
- 没有 Tab，没有样例图区域
- 手动拖拽一张图片到 Gallery，确认自动触发推理并在 Rerun 组件里显示 3D 结果（无需点击任何 Run 按钮）
- 拖拽多张图片，确认同样自动触发并正确显示多视角结果

停止服务（Ctrl+C）。

- [ ] **Step 5: 提交**

```bash
git add mini_dust3r/gradio_ui/dust3r_ui.py
git commit -m "feat: simplify UI to single gallery+3D layout with hidden injection textbox"
```

---

### Task 4: 移除 `tools/gradio_app.py` 中的标题与项目介绍

**Files:**
- Modify: `tools/gradio_app.py`

**Interfaces:**
- Consumes: `mini_dust3r_ui`（Task 3 产出的 Blocks 对象），无签名变化，只是渲染方式不带 markdown 头部。
- Produces: 无新增接口，`demo` 顶层 `gr.Blocks` 对象供 `demo.launch(...)` 使用，不变。

**Files 说明：** 当前 `tools/gradio_app.py:4-25` 定义了 `title`/`description1`/`description2` 三个变量并用 `gr.Markdown` 渲染，这部分要整体删除，只保留 `mini_dust3r_ui.render()`。

- [ ] **Step 1: 编辑文件**

把 `tools/gradio_app.py` 开头部分：

```python
from mini_dust3r.gradio_ui.dust3r_ui import mini_dust3r_ui
import gradio as gr

title = """# Mini-DUSt3R: Unofficial Demo of Dust3r Geometric 3D Vision Made Easy"""
description1 = """
    <a title="Github" href="https://github.com/pablovela5620/mini-dust3r" target="_blank" rel="noopener noreferrer" style="display: inline-block;">
        <img src="https://img.shields.io/github/stars/pablovela5620/mini-dust3r?label=GitHub%20%E2%98%85&logo=github&color=C8C" alt="badge-github-stars">
    </a>
    <a title="Social" href="https://x.com/pablovelagomez1" target="_blank" rel="noopener noreferrer" style="display: inline-block;">
        <img src="https://www.obukhov.ai/img/badges/badge-social.svg" alt="social">
    </a>
    <a title="Website" href="https://pablovela.dev/" target="_blank" rel="noopener noreferrer" style="display: inline-block;">
        <img src="https://img.shields.io/badge/website-000000?style=for-the-badge&logo=About.me&logoColor=white">
    </a>
    <a title="arXiv" href="https://arxiv.org/abs/2312.14132" target="_blank" rel="noopener noreferrer" style="display: inline-block;">
        <img src="https://www.obukhov.ai/img/badges/badge-pdf.svg">
    </a>
"""
description2 = "Using Rerun to visualize the results of InstantSplat"

with gr.Blocks() as demo:
    gr.Markdown(title)
    gr.Markdown(description1)
    gr.Markdown(description2)
    mini_dust3r_ui.render()
```

替换为：

```python
from mini_dust3r.gradio_ui.dust3r_ui import mini_dust3r_ui
import gradio as gr

with gr.Blocks() as demo:
    mini_dust3r_ui.render()
```

文件剩余的 `if __name__ == "__main__":` 及以下的 HTTPS/launch 逻辑保持不变。

- [ ] **Step 2: 语法检查**

Run: `.pixi/envs/default/python -c "import ast; ast.parse(open('tools/gradio_app.py', encoding='utf-8').read())"`
Expected: 无输出（语法解析通过）

- [ ] **Step 3: 启动应用最终验收**

Run: `cd "C:\Users\media\Documents\codes\mini_dust3r" && pixi run app`

确认页面加载无报错，标题/介绍彻底消失，Gallery + Rerun 布局与 Task 3 验收时一致。拖拽一张图片确认端到端流程（自动上传 → 推理 → 3D 渲染）仍然工作。停止服务。

- [ ] **Step 4: 提交**

```bash
git add tools/gradio_app.py
git commit -m "feat: remove project intro header from gradio app entrypoint"
```

---

## 关于鸿蒙侧注入的验证（非本计划实现范围，仅供人工验证参考）

Task 3 完成后，可以在浏览器 DevTools Console 里模拟鸿蒙 WebView 的注入行为，验证 `hidden_image_inject` 链路是否工作（这一步不写入代码，只是手动验证步骤，供实现完成后自行操作，不需要写测试）：

```js
// 在页面打开后，浏览器 Console 执行：
const textarea = document.querySelector('#hidden_image_inject textarea');
textarea.value = JSON.stringify(["<替换为一张图片的纯base64字符串，不带data:前缀>"]);
textarea.dispatchEvent(new Event('input', { bubbles: true }));
```

预期：Gallery 出现注入的图片，随即自动触发推理，Rerun 组件展示 3D 结果。
