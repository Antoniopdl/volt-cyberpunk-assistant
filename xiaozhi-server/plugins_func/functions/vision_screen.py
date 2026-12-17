"""PC screen capture + Gemini multimodal vision analysis."""
import base64
import io
from PIL import ImageGrab
import openai
from plugins_func.register import register_function, ToolType, ActionResponse, Action


def analyze_image_bytes(img_bytes: bytes, question: str, api_key: str, base_url: str, model_name: str) -> str:
    b64 = base64.b64encode(img_bytes).decode("ascii")
    client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=20.0)
    resp = client.chat.completions.create(
        model=model_name,
        max_tokens=220,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Responde en español de forma breve y clara: {question}"},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
    )
    return resp.choices[0].message.content or "No pude analizar la imagen."


analyze_pc_screen_desc = {
    "type": "function",
    "function": {
        "name": "analyze_pc_screen",
        "description": "Toma una captura de la pantalla actual de la PC y la analiza con Gemini Vision para responder preguntas sobre lo que aparece.",
        "parameters": {
            "type": "object",
            "properties": {"question": {"type": "string", "description": "Qué quieres saber de la pantalla"}},
            "required": ["question"],
        },
    },
}


@register_function("analyze_pc_screen", analyze_pc_screen_desc, ToolType.SYSTEM_CTL)
def analyze_pc_screen(conn, question: str = "¿Qué ves en mi pantalla?"):
    llm_name = conn.config.get("selected_module", {}).get("LLM", "GeminiLLM")
    llm_cfg = conn.config.get("LLM", {}).get(llm_name, {})
    shot = ImageGrab.grab()
    shot.thumbnail((1280, 720))
    buf = io.BytesIO()
    shot.convert("RGB").save(buf, format="JPEG", quality=75)
    ans = analyze_image_bytes(
        buf.getvalue(),
        question,
        llm_cfg.get("api_key", ""),
        llm_cfg.get("base_url"),
        llm_cfg.get("model_name", "gemini-3.1-flash-lite"),
    )
    return ActionResponse(Action.REQLLM, ans, None)
