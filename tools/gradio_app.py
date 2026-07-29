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

if __name__ == "__main__":
    import os
    from pathlib import Path

    from local_https import ensure_self_signed_cert

    os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

    # Rerun's web viewer needs a secure context (WebGPU is unavailable on plain
    # http://<lan-ip>), so LAN devices need https:// even on an offline network.
    cert_dir = Path(__file__).resolve().parent.parent / ".gradio_ssl"
    cert_path, key_path = ensure_self_signed_cert(cert_dir)
    print(f"Serving over HTTPS with a self-signed cert (accept the browser warning once): {cert_path}")

    share = os.environ.get("MINI_DUST3R_SHARE", "false").lower() == "true"
    demo.launch(
        server_name="0.0.0.0",
        share=share,
        ssl_certfile=str(cert_path),
        ssl_keyfile=str(key_path),
        ssl_verify=False,
    )
