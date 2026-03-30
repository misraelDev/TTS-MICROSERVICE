# Chatterbox TTS Microservice

Microservicio en **FastAPI** para generar audio WAV con **Chatterbox**.

## Endpoint

- `POST /tts`

Body JSON:

```json
{
  "text": "Hola, soy Lucia",
  "modelVariant": "multilingual",
  "languageId": "es",
  "referenceAudioPath": "voices/lucia-reference.wav",
  "exaggeration": 0.5,
  "cfg_weight": 0.5
}
```

Notas:
- `turbo`: requiere `referenceAudioPath`
- `multilingual`: requiere `languageId`
- Devuelve `audio/wav` (bytes)

## Variables de entorno

- `CHATTERBOX_REFERENCE_DIR` (default: `audio_prompts`)
  - Si `referenceAudioPath` es relativa, se resuelve contra este directorio.
- `CHATTERBOX_DEVICE` (default: `cpu`)
  - Si hay CUDA, por defecto se intenta usar `cuda`.

## Ejecutar localmente

```bash
cd tts-microservice
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8001
```

Luego prueba:

```bash
curl -X POST http://localhost:8001/tts \
  -H "Content-Type: application/json" \
  -d "{\"text\":\"Hola\",\"modelVariant\":\"multilingual\",\"languageId\":\"es\"}" \
  --output out.wav
```

## Ejemplo usando Turbo

```bash
curl -X POST http://localhost:8001/tts \
  -H "Content-Type: application/json" \
  -d "{\"text\":\"Hola\",\"modelVariant\":\"turbo\",\"referenceAudioPath\":\"voices/lucia-reference.wav\"}" \
  --output out.wav
```

