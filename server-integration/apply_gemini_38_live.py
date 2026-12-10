#!/usr/bin/env python3
"""Safely enable Gemini 3.8 Live in 5ch4um1/xiaozhi-server-nodejs.

Run from the server directory:
    python3 /path/to/apply_gemini_38_live.py .
The script is idempotent and keeps timestamped .bak copies.
"""
from pathlib import Path
import sys
from datetime import datetime

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
config_path = root / "providers" / "config.js"
app_path = root / "app.js"
env_path = root / ".env.example"
gemini_provider_path = root / "providers" / "gemini.js"
prompt_path = root / "hajali_voice_prompt.fa.txt"

required = [config_path, app_path, env_path, gemini_provider_path, prompt_path]
missing = [str(p) for p in required if not p.is_file()]
if missing:
    raise SystemExit("ERROR: not an xiaozhi-server-nodejs root or required files missing:\n" + "\n".join(missing))

config = config_path.read_text(encoding="utf-8")
app = app_path.read_text(encoding="utf-8")
env = env_path.read_text(encoding="utf-8")
gemini_provider = gemini_provider_path.read_text(encoding="utf-8")
hajali_prompt = prompt_path.read_text(encoding="utf-8").strip()

old_timeout_response = 'resolve({ result: { success: true, note: "Action dispatched, but no confirmation received (timeout)." } });'
new_timeout_response = """resolve({
            result: {
              success: false,
              status: "timeout",
              retryable: false,
              message: "No response from the device. The physical result is unknown; do not report the action as successful."
            }
          });"""

old_tool_response = """                this.session.sendToolResponse({
                    functionResponses: [{
                        id: callId,
                        name: name,
                        response: { result: resultText }
                    }]
                });"""
old_response_modalities = "responseModalities: ['audio']"
new_response_modalities = "responseModalities: ['AUDIO']"

new_tool_response = """                // Gemini 3.8 Live expects structured function responses. Preserve
                // device JSON fields and always include status/retryable/message.
                let structuredResponse = {
                    status: "device_response",
                    retryable: false,
                    message: String(resultText ?? "")
                };
                try {
                    const parsed = JSON.parse(String(resultText ?? ""));
                    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                        structuredResponse = { ...structuredResponse, ...parsed };
                        if (typeof structuredResponse.status !== "string") {
                            structuredResponse.status = "device_response";
                        }
                        if (typeof structuredResponse.retryable !== "boolean") {
                            structuredResponse.retryable = false;
                        }
                        if (typeof structuredResponse.message !== "string") {
                            structuredResponse.message = JSON.stringify(parsed);
                        }
                    }
                } catch (_) {
                    // Plain-text device responses remain available as message.
                }

                this.session.sendToolResponse({
                    functionResponses: [{
                        id: callId,
                        name: name,
                        response: structuredResponse
                    }]
                });"""

old_model_entry = "{ id: 'gemini-2.5-flash-native-audio-preview-12-2025', name: 'Gemini 2.5 Flash Native Audio' },"
new_model_entry = "{ id: 'gemini-3.8-live', name: 'Gemini 3.8 Live (Haj Ali multilingual audio)' },\n            " + old_model_entry
old_default = "const GEMINI_MODEL = process.env.GEMINI_MODEL || 'gemini-2.5-flash-native-audio-preview-12-2025';"
new_default = "const GEMINI_MODEL = process.env.GEMINI_MODEL || 'gemini-3.8-live';"
old_device_prompt = 'prompt: "You are a helpful assistant. Keep responses short.",'
new_device_prompt = 'prompt: "You are a helpful assistant. Keep responses short.\\n\\n" + HAJALI_VOICE_PROMPT,'

if 'status: "timeout"' not in app:
    if old_timeout_response not in app:
        raise SystemExit("ERROR: Could not find MCP timeout response handler. No files changed.")
    app = app.replace(old_timeout_response, new_timeout_response, 1)

if "HAJALI_VOICE_PROMPT" not in app:
    marker = "const INVALID_TEST_TOKEN = process.env.INVALID_TEST_TOKEN || 'invalid_token';"
    if marker not in app:
        raise SystemExit("ERROR: Could not find server configuration insertion point. No files changed.")
    app = app.replace(
        marker,
        marker + chr(10) + "const HAJALI_VOICE_PROMPT = fs.readFileSync(path.join(__dirname, 'hajali_voice_prompt.fa.txt'), 'utf8').trim();",
        1,
    )

if "HAJALI_VOICE_PROMPT," not in app:
    if old_device_prompt not in app:
        raise SystemExit("ERROR: Could not find new-device default prompt. No files changed.")
    app = app.replace(old_device_prompt, new_device_prompt, 1)

if "responseModalities: ['AUDIO']" not in gemini_provider:
    if old_response_modalities not in gemini_provider:
        raise SystemExit("ERROR: Could not find the expected Gemini audio response configuration. No files changed.")
    gemini_provider = gemini_provider.replace(old_response_modalities, new_response_modalities, 1)

if 'status: "device_response"' not in gemini_provider:
    if old_tool_response not in gemini_provider:
        raise SystemExit("ERROR: Could not find the expected Gemini tool-response handler. No files changed.")
    gemini_provider = gemini_provider.replace(old_tool_response, new_tool_response, 1)

if "gemini-3.8-live" not in config:
    if old_model_entry not in config:
        raise SystemExit("ERROR: Could not find the expected Gemini model list in providers/config.js. No files changed.")
    config = config.replace(old_model_entry, new_model_entry, 1)

if "gemini-3.8-live" not in app:
    if old_default not in app:
        raise SystemExit("ERROR: Could not find the expected GEMINI_MODEL default in app.js. No files changed.")
    app = app.replace(old_default, new_default, 1)


def patch_once(source, old, new, label):
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit("ERROR: " + label + ": expected one insertion point, found " + str(count) + ". No files written.")
    return source.replace(old, new, 1)

weather_helper_old = """function saveMcpDevices() {
  fs.writeFileSync(MCP_DEVICES_FILE_PATH, JSON.stringify(mcpDevices, null, 2));
}"""
weather_helper_new = r"""function saveMcpDevices() {
  fs.writeFileSync(MCP_DEVICES_FILE_PATH, JSON.stringify(mcpDevices, null, 2));
}

async function getWeatherForCity(city) {
  if (typeof city !== 'string' || !city.trim() || city.trim().length > 100) {
    throw new Error('نام شهر معتبر نیست.');
  }
  const geoUrl = new URL('https://geocoding-api.open-meteo.com/v1/search');
  geoUrl.search = new URLSearchParams({
    name: city.trim(), count: '1', language: 'fa', format: 'json'
  }).toString();
  const geoResponse = await fetch(geoUrl, { signal: AbortSignal.timeout(8000) });
  if (!geoResponse.ok) throw new Error('سرویس پیدا کردن شهر در دسترس نیست.');
  const geo = await geoResponse.json();
  const place = geo.results?.[0];
  if (!place) throw new Error('این شهر در سرویس آب‌وهوا پیدا نشد.');

  const forecastUrl = new URL('https://api.open-meteo.com/v1/forecast');
  forecastUrl.search = new URLSearchParams({
    latitude: String(place.latitude),
    longitude: String(place.longitude),
    current: 'temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m',
    daily: 'temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset',
    forecast_days: '1', timezone: 'auto'
  }).toString();
  const forecastResponse = await fetch(forecastUrl, { signal: AbortSignal.timeout(8000) });
  if (!forecastResponse.ok) throw new Error('سرویس پیش‌بینی آب‌وهوا پاسخ نداد.');
  const forecast = await forecastResponse.json();
  if (!forecast.current) throw new Error('دادهٔ فعلی آب‌وهوا دریافت نشد.');

  return {
    city: place.name,
    country: place.country,
    timezone: forecast.timezone,
    current: forecast.current,
    today: forecast.daily ? {
      date: forecast.daily.time?.[0],
      temperature_max: forecast.daily.temperature_2m_max?.[0],
      temperature_min: forecast.daily.temperature_2m_min?.[0],
      precipitation_probability_max: forecast.daily.precipitation_probability_max?.[0],
      sunrise: forecast.daily.sunrise?.[0],
      sunset: forecast.daily.sunset?.[0]
    } : null,
    source: 'Open-Meteo'
  };
}"""
app = patch_once(app, weather_helper_old, weather_helper_new, "weather helper")

builtin_tools_old = """
];

// MCP Server State"""
builtin_tools_new = r"""
  },
  {
    name: "weather.get_current",
    description: "Get current weather and today's forecast for any city worldwide. Always call this tool for weather questions; never guess current conditions.",
    parameters: {
      type: "object",
      properties: {
        city: { type: "string", description: "City name, preferably in the language used by the user." }
      },
      required: ["city"],
      additionalProperties: false
    }
  },
  {
    name: "hajali.end_conversation",
    description: "End the current voice conversation after saying a brief natural goodbye. Return the device to idle wake-word standby; do not power off the device or disconnect Wi-Fi.",
    parameters: { type: "object", properties: {}, additionalProperties: false }
  }
];

// MCP Server State"""
app = patch_once(app, builtin_tools_old, builtin_tools_new, "built-in tool declarations")

app = patch_once(app, "config.prompt = deviceConfig.prompt;",
    'config.prompt = [deviceConfig.prompt, HAJALI_VOICE_PROMPT].filter(Boolean).join("\\\\n\\\\n");',
    "append Haj Ali instructions for existing devices")
app = patch_once(app, "  let modelDone = false;",
    "  let modelDone = false;\\n  let endConversationAfterTurn = false;",
    "goodbye session flag")

scheduler_old = r"""          if (isSpeaking) {
            isSpeaking = false;
            const payload = { type: 'tts', state: 'stop', session_id: sessionId };
            logger.debug('Sending TTS stop to Xiaozhi');
            if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
          }
          clearInterval(audioSendInterval);"""
scheduler_new = r"""          if (isSpeaking) {
            isSpeaking = false;
            const payload = { type: 'tts', state: 'stop', session_id: sessionId };
            logger.debug('Sending TTS stop to Xiaozhi');
            if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
          }
          if (endConversationAfterTurn && ws.readyState === WebSocket.OPEN) {
            endConversationAfterTurn = false;
            const stopPayload = { type: 'listen', state: 'stop', session_id: sessionId };
            logger.info('Returning device to idle wake-word standby after farewell.');
            ws.send(JSON.stringify(stopPayload));
          }
          clearInterval(audioSendInterval);"""
app = patch_once(app, scheduler_old, scheduler_new, "return to wake-word standby")

handler_old = r"""      newProvider.on('tool_call', (callId, name, args) => {
          logger.info('Provider requested tool call: ' + name);

          if (name === 'server.get_pending_devices') {"""
handler_new = r"""      newProvider.on('tool_call', (callId, name, args) => {
          logger.info('Provider requested tool call: ' + name);

          if (name === 'weather.get_current') {
              getWeatherForCity(args.city)
                  .then(weather => provider?.sendToolResponse(callId, name, JSON.stringify(weather)))
                  .catch(error => {
                      logger.warn('Weather lookup failed: ' + error.message);
                      provider?.sendToolResponse(callId, name, JSON.stringify({ success: false, error: error.message }));
                  });
              return;
          }

          if (name === 'hajali.end_conversation') {
              endConversationAfterTurn = true;
              provider?.sendToolResponse(callId, name, JSON.stringify({
                  success: true,
                  message: "The current reply will finish, then the device will return to idle wake-word standby."
              }));
              return;
          }

          if (name === 'server.get_pending_devices') {"""
app = patch_once(app, handler_old, handler_new, "weather and farewell handlers")

env_lines = env.splitlines()
if not any(line.startswith("GEMINI_MODEL=") for line in env_lines):
    env_lines.append("GEMINI_MODEL=gemini-3.8-live")
if not any(line.startswith("GEMINI_VOICE=") for line in env_lines):
    env_lines.append("GEMINI_VOICE=Charon")
env = "\n".join(env_lines) + "\n"

changes = [
    (config_path, config),
    (app_path, app),
    (env_path, env),
    (gemini_provider_path, gemini_provider),
]
stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
for path, content in changes:
    original = path.read_text(encoding="utf-8")
    if original == content:
        continue
    backup = path.with_suffix(path.suffix + f".{stamp}.bak")
    backup.write_text(original, encoding="utf-8")
    path.write_text(content, encoding="utf-8")
    print(f"UPDATED {path.relative_to(root)} (backup: {backup.name})")

print("Gemini 3.8 Live is enabled. Set GEMINI_API_KEY in the local .env file, then restart the server.")
