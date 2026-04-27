import base64
import requests
import json
from config import settings

def call_ai(prompt, image_bytes=None, response_mime_type="application/json"):
    """
    Call OpenAI API via raw HTTP request.
    
    This utility replaces the Gemini client to use OpenAI's GPT-4o models.
    It supports both text-only and vision (image) inputs, and enforces JSON mode.
    """
    api_key = settings.OPENAI_API_KEY
    if not api_key:
        raise ValueError("OPENAI_API_KEY is missing from configuration")
        
    # Use vision model if image is provided, otherwise use smaller text model
    model = settings.OPENAI_VISION_MODEL if image_bytes else settings.OPENAI_TEXT_MODEL
    url = "https://api.openai.com/v1/chat/completions"
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    
    # Prepare message content
    user_content = [{"type": "text", "text": prompt}]
    
    if image_bytes:
        b64_image = base64.b64encode(image_bytes).decode("utf-8")
        # OpenAI requires the data URL format for base64 images
        user_content.append({
            "type": "image_url",
            "image_url": {
                "url": f"data:image/jpeg;base64,{b64_image}"
            }
        })
        
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "You are a high-precision data extraction and classification engine. You must ALWAYS respond in valid JSON format." if response_mime_type == "application/json" else "You are a helpful assistant."
            },
            {
                "role": "user",
                "content": user_content
            }
        ],
        "temperature": 0.0,
        "max_tokens": 4096,
    }
    
    # Enable JSON mode if requested
    if response_mime_type == "application/json":
        payload["response_format"] = {"type": "json_object"}
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=120)
        response.raise_for_status()
        result = response.json()
        
        # Extract text from OpenAI response structure
        return result["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"  [AI CLIENT ERROR] {str(e)}")
        if 'response' in locals() and response is not None:
             try:
                 print(f"  [AI CLIENT DETAILS] {response.text}")
             except:
                 pass
        raise e

async def call_ai_async(prompt, image_bytes=None, response_mime_type="application/json"):
    """
    Async wrapper for call_ai.
    Uses synchronous requests internally to avoid complex async overhead in this environment.
    """
    return call_ai(prompt, image_bytes, response_mime_type)
