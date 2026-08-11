from mini_dust3r.gradio_ui.dust3r_ui import DUST3R_LAYOUT_CSS, mini_dust3r_ui
import gradio as gr

with gr.Blocks() as demo:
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
        css=DUST3R_LAYOUT_CSS,
    )
