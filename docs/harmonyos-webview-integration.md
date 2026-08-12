# 鸿蒙/安卓 WebView 图片注入集成说明

本文档说明鸿蒙（或安卓）App 如何通过 WebView 把图片自动注入到 `mini_dust3r` 的 Gradio 页面，驱动自动上传 → 推理 → 3D 渲染的全流程，无需用户在页面上手动选择文件。

对应实现：`mini_dust3r/gradio_ui/dust3r_ui.py`。设计背景见 `docs/superpowers/specs/2026-07-29-embedded-webview-layout-design.md`，实现计划见 `docs/superpowers/plans/2026-07-29-embedded-webview-layout.md`。

## 架构前提

App 的 WebView 加载的就是这个 Gradio 页面本身（与 App 后端共享同一个 Gradio 会话），鸿蒙原生层通过 JS bridge 直接操作页面 DOM 完成"自动上传"，而不是通过独立 HTTP API 触发推理。写入并触发注入元素后，页面内部的事件链会自动完成剩余流程，鸿蒙侧不需要额外调用或轮询。

## 注入协议

- **目标元素**：`elem_id="hidden_image_inject"` 对应的 `<textarea>`（Gradio `Textbox` 组件渲染为 textarea，`visible="hidden"` 使其存在于 DOM 但视觉隐藏）。选择器：`document.querySelector('#hidden_image_inject textarea')`。
- **写入内容**：一个 JSON 字符串，内容是**纯 base64** 编码的图片数据数组，**不带** `data:image/jpeg;base64,` 之类的 data URI 前缀。即使只有一张图，也要包成长度为 1 的数组：
  ```json
  ["<纯base64字符串1>", "<纯base64字符串2>"]
  ```
- **触发方式**：写入 `value` 后必须手动 dispatch 一个 `input` 事件（`bubbles: true`），Gradio 前端才会感知到变化并同步到后端：
  ```js
  const textarea = document.querySelector('#hidden_image_inject textarea');
  textarea.value = JSON.stringify(base64ImageArray);
  textarea.dispatchEvent(new Event('input', { bubbles: true }));
  ```
- **自动化程度**：写入并触发后，后端自动完成：解码 base64 → 写入图片预览 Gallery → 自动触发推理 → 推理完成后自动在 Rerun 3D 查看器里渲染结果。

## 后端容错行为（鸿蒙侧无需额外处理，但需知晓）

- base64 允许包含换行符（兼容 Android `Base64.DEFAULT` 的默认换行编码），无需在鸿蒙侧手动去除换行。
- 图片格式不限于 jpg/png——后端会把任何 Pillow 能识别的格式（webp、bmp、gif 等）自动重新编码为 PNG，鸿蒙侧不需要预先转换格式。
- 传入的字符串不是合法 base64、不是合法图片、或数组为空时，后端会弹出 Gradio 的错误提示（页面内可见），不会崩溃或卡死。
- 注入产生的临时图片文件目前不会被自动清理（已知限制，长时间高频注入会在服务端积累临时文件）；长驻服务场景建议后续加定期清理策略，鸿蒙侧无需处理。

## 示例：鸿蒙侧调用代码（ArkTS，Web 组件内）

```ts
// 假设 webviewController 是页面里 Web 组件绑定的 WebviewController
// base64ImageList: string[] 是从相机/相册/拍照回调里拿到的纯base64图片数据（不带data:前缀）
function injectImagesAndTriggerReconstruction(
  webviewController: webview.WebviewController,
  base64ImageList: string[]
) {
  const payload = JSON.stringify(base64ImageList);
  const script = `
    (function() {
      const textarea = document.querySelector('#hidden_image_inject textarea');
      if (!textarea) {
        console.error('hidden_image_inject textarea not found - page may not be fully loaded yet');
        return false;
      }
      textarea.value = ${JSON.stringify(payload)};
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })();
  `;
  webviewController.runJavaScript(script, (error, result) => {
    if (error) {
      console.error('inject script failed: ' + JSON.stringify(error));
    }
  });
}
```

## 注意事项

1. **页面必须先完全加载完成**（`onPageEnd` 回调之后）才能执行注入脚本，否则 `querySelector` 会拿不到元素。
2. **一次注入 = 一次完整的建模流程**。需要重新建模（比如换一批图）时，直接再调用一次注入函数即可，Gallery 的值会被新数组覆盖并重新触发推理。
3. **图片来源转 base64**：鸿蒙侧从相机/相册拿到的图片（`PixelMap` 或文件），需要先编码为纯 base64 字符串（不加 data URI 前缀）再传入。
4. **多图一次性注入**：多视角重建时，把所有图的 base64 都放进同一个数组一次性注入，不要分多次注入——多次注入会分别触发多次独立的单批推理，而不是合并成一次多图重建。

## 性能优化：鸿蒙端二次进度指示

后端进度条反映的是模型推理阶段（约 0-80%），但 Rerun 组件的加载和渲染还需要额外时间。为了提升用户体验，鸿蒙端应在以下两个阶段分别显示进度：

1. **第一阶段（0-100%）**：后端推理 + 序列化，由后端进度条驱动
2. **第二阶段（100%+）**：Rerun 组件的加载和渲染，由前端 `RERUN_READY` 信号驱动

### 改进的鸿蒙侧代码

```ts
function injectImagesAndWaitForVisualization(
  webviewController: webview.WebviewController,
  base64ImageList: string[],
  onReady: () => void
) {
  // 监听前端的 RERUN_READY 信号
  webviewController.registerJsEventReceiver('messageReceiver', (data) => {
    const msg = JSON.parse(data);
    if (msg.type === 'RERUN_READY') {
      console.log('Rerun visualization ready');
      onReady();  // 隐藏加载动画，显示结果
    }
  });

  // 注入图片并触发推理
  const payload = JSON.stringify(base64ImageList);
  const script = `
    (function() {
      const textarea = document.querySelector('#hidden_image_inject textarea');
      if (!textarea) {
        console.error('hidden_image_inject textarea not found');
        return false;
      }
      textarea.value = ${JSON.stringify(payload)};
      textarea.dispatchEvent(new Event('input', { bubbles: true }));
      return true;
    })();
  `;
  webviewController.runJavaScript(script, (error, result) => {
    if (error) {
      console.error('inject script failed: ' + JSON.stringify(error));
    }
  });
}
```

### 用法

```ts
// 调用时显示进度动画
showProgressBar("Processing images...");

injectImagesAndWaitForVisualization(
  webviewController,
  base64ImageList,
  () => {
    hideProgressBar();
    showVisualization();  // 现在 Rerun 已完全加载
  }
);
```

这样鸿蒙用户会看到：
- 后端进度条从 0→100%（推理 + 序列化）
- 然后看到"正在加载 3D 可视化..."
- 最后 Rerun 组件完全渲染并显示

## 手动验证（无鸿蒙环境时）

可以在浏览器 DevTools Console 里模拟注入行为，验证链路是否工作：

```js
const textarea = document.querySelector('#hidden_image_inject textarea');
textarea.value = JSON.stringify(["<替换为一张图片的纯base64字符串，不带data:前缀>"]);
textarea.dispatchEvent(new Event('input', { bubbles: true }));
```

预期：Gallery 出现注入的图片，随即自动触发推理，Rerun 组件展示 3D 结果。
