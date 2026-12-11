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

# Keep XiaoZhi and MCP approvals across Railway deployments. Railway mounts /data.
data_path_patch = r'''
const DATA_DIR = process.env.DATA_DIR || __dirname;
if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
'''
if "const DATA_DIR = process.env.DATA_DIR || __dirname;" not in app:
    path_marker = "const RESTART_FILE_PATH = path.join(__dirname, 'tmp', 'restart.txt');"
    if path_marker not in app:
        raise SystemExit("ERROR: Could not find persistent data path insertion point.")
    app = app.replace(path_marker, data_path_patch + "\n" + path_marker, 1)
app = app.replace("path.join(__dirname, 'devices.json')", "path.join(DATA_DIR, 'devices.json')")
app = app.replace("path.join(__dirname, 'mcp_devices.json')", "path.join(DATA_DIR, 'mcp_devices.json')")

bootstrap_patch = r'''
// Restore the user's previously approved Haj Ali device after the first persistent-volume mount.
const bootstrapMac = (process.env.BOOTSTRAP_APPROVED_DEVICE_MAC || "").toLowerCase();
const bootstrapUuid = process.env.BOOTSTRAP_APPROVED_DEVICE_UUID || "";
if (bootstrapMac && bootstrapUuid) {
  const existing = devices[bootstrapMac];
  if (existing && existing.uuid && existing.uuid !== bootstrapUuid) {
    logger.warn(`[OTA] Replacing stale UUID for explicitly configured Haj Ali device ${bootstrapMac}.`);
  }
  // The operator supplied both the exact MAC and UUID as deployment variables.
  // Make that pair authoritative even if a stale pending record exists on the volume.
  devices[bootstrapMac] = {
    ...(existing || {}),
    uuid: bootstrapUuid,
    name: (existing && existing.name) || "Haj Ali",
    status: "approved",
    token: (existing && existing.token) || crypto.randomBytes(16).toString("hex"),
    prompt: (existing && existing.prompt) || "You are Haj Ali, a Persian-speaking home assistant.",
    input_transcription: true,
    output_transcription: true,
    enabled_mcp_devices: Array.from(new Set([...(existing && existing.enabled_mcp_devices || []), BUILTIN_MCP_ID]))
  };
  saveDevices();
}
'''
if "Restore the user's previously approved Haj Ali device" not in app:
    save_marker = "function saveDevices() {"
    if save_marker not in app:
        raise SystemExit("ERROR: Could not find device persistence insertion point.")
    app = app.replace(save_marker, bootstrap_patch + "\n" + save_marker, 1)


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

env_lines = env.splitlines()
if not any(line.startswith("GEMINI_MODEL=") for line in env_lines):
    env_lines.append("GEMINI_MODEL=gemini-3.8-live")
if not any(line.startswith("GEMINI_VOICE=") for line in env_lines):
    env_lines.append("GEMINI_VOICE=Charon")
env = "\n".join(env_lines) + "\n"

# Make approved external MCP devices available to Gemini sessions.
# Upstream otherwise exposes only explicitly enabled IDs (usually just the
# built-in dashboard), even when the device is approved and its tools are listed.
old_mcp_enable = """      const enabledMcpSet = new Set(deviceConfig.enabled_mcp_devices || []);"""
new_mcp_enable = """      const enabledMcpSet = new Set(deviceConfig.enabled_mcp_devices || []);

      // Approved connected MCP devices are enabled automatically.
      for (const [mcpWs, info] of mcpClients.entries()) {
        if (mcpDevices[info.id]?.status === 'approved' && info.tools?.length) {
          enabledMcpSet.add(info.id);
        }
      }"""
if "Approved connected MCP devices are enabled automatically." not in app:
    if old_mcp_enable not in app:
        raise SystemExit("ERROR: Could not find MCP enablement block. No files changed.")
    app = app.replace(old_mcp_enable, new_mcp_enable, 1)

# Require the temperature argument so Gemini cannot silently invoke the
# water-heater tool without a setpoint.
old_temp_schema = """            if (t.inputSchema && t.inputSchema.properties && Object.keys(t.inputSchema.properties).length > 0) {
              toolDef.parameters = JSON.parse(JSON.stringify(t.inputSchema));"""
new_temp_schema = """            if (t.inputSchema && t.inputSchema.properties && Object.keys(t.inputSchema.properties).length > 0) {
              toolDef.parameters = JSON.parse(JSON.stringify(t.inputSchema));
              if (t.name === 'water_heater.set_temperature') {
                toolDef.parameters.required = ['temperature'];
              }"""
if "toolDef.parameters.required = ['temperature'];" not in app:
    if old_temp_schema not in app:
        raise SystemExit("ERROR: Could not find MCP tool schema conversion block. No files changed.")
    app = app.replace(old_temp_schema, new_temp_schema, 1)

# An explicitly approved MAC remains authorized if firmware regenerates its UUID.
# Keep the UUID in sync so subsequent OTA requests use the current device identity.
old_ota_registration = """    if (devices[macAddress]) {
      if (devices[macAddress].status === 'approved' && devices[macAddress].uuid === uuid) {
        isAllowed = true;
      }
    } else {"""
new_ota_registration = """    if (devices[macAddress]) {
      if (devices[macAddress].status === 'approved') {
        if (devices[macAddress].uuid !== uuid) {
          logger.info(`[OTA] Updating UUID for approved device ${macAddress}.`);
          devices[macAddress].uuid = uuid;
          saveDevices();
        }
        if (!devices[macAddress].token) {
          devices[macAddress].token = crypto.randomBytes(16).toString('hex');
          saveDevices();
        }
        isAllowed = true;
      }
    } else {"""
if "Updating UUID for approved device" not in app:
    if old_ota_registration not in app:
        raise SystemExit("ERROR: Could not find the expected OTA device-registration block. No files changed.")
    app = app.replace(old_ota_registration, new_ota_registration, 1)


# Add a real city-weather function and a graceful end-of-conversation tool.
market_news_helpers = r'''async function getMarketRates() {
  const ids = ["usd", "eur", "gold-18k", "gold-mesghal", "coin-emami"];
  const rates = await Promise.all(ids.map(async id => {
    const response = await fetch("https://nerkhara.com/api/v1/latest/" + id + ".json", { signal: AbortSignal.timeout(10000) });
    if (!response.ok) throw new Error("Market data service returned HTTP " + response.status + " for " + id);
    const data = await response.json(), item = data.item || {};
    return { id: item.id || id, name_fa: item.name?.fa || id, price: item.price, unit: item.unit || "IRT",
      change_24h_percent: item.change_pct ?? null, updated_at_utc: item.updated_utc || data.generated_utc || null,
      stale: item.stale === true, source: "NerkhAra" };
  }));
  return { success: true, status: "ok", currency_unit_note: "IRT means Iranian toman (not rial).", rates };
}
async function getLatestNews(category, count = 6) {
  const key = String(category || "iran").toLowerCase();
  const queries = { iran: "ایران OR تهران", world: "اخبار جهان", technology: "فناوری OR تکنولوژی OR هوش مصنوعی", economy: "اقتصاد ایران OR بازار ارز OR اقتصاد جهان" };
  if (!Object.prototype.hasOwnProperty.call(queries, key)) return { success: false, status: "invalid_category", message: "Choose iran, world, technology, or economy." };
  const url = new URL("https://news.google.com/rss/search");
  url.search = new URLSearchParams({ q: queries[key], hl: "fa", gl: "IR", ceid: "IR:fa" }).toString();
  const response = await fetch(url, { headers: { "User-Agent": "HajAliAssistant/1.0" }, signal: AbortSignal.timeout(12000) });
  if (!response.ok) throw new Error("News RSS returned HTTP " + response.status);
  const xml = await response.text();
  const decode = value => String(value || "").replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1")
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  const blocks = [...xml.matchAll(/<item>([\s\S]*?)<\/item>/gi)].slice(0, Math.max(1, Math.min(Number(count) || 6, 10)));
  const articles = blocks.map(match => {
    const block = match[1];
    const get = tag => { const m = block.match(new RegExp("<" + tag + "[^>]*>([\\s\\S]*?)<\\/" + tag + ">", "i")); return m ? decode(m[1]).trim() : ""; };
    const source = block.match(/<source[^>]*>([\s\S]*?)<\/source>/i);
    return { title: get("title"), url: get("link"), published: get("pubDate"), source: source ? decode(source[1]).trim() : "Google News RSS" };
  }).filter(a => a.title && a.url);
  return { success: true, status: "ok", category: key, count: articles.length, articles, source: "Google News RSS", note: "Headlines and links only." };
}'''

if "async function getMarketRates" not in app:
    marker = "const INVALID_TEST_TOKEN = process.env.INVALID_TEST_TOKEN || 'invalid_token';"
    if marker not in app:
        raise SystemExit("ERROR: Could not find app.js market/news helper insertion point. No files changed.")
    app = app.replace(marker, marker + "\n\n" + market_news_helpers, 1)

weather_helper = r'''async function getCityWeather(city, country) {
  const cityName = String(city || "").trim();
  if (!cityName || cityName.length > 100) {
    return { success: false, status: "invalid_city", message: "A valid city name is required." };
  }

  const geoUrl = new URL("https://geocoding-api.open-meteo.com/v1/search");
  geoUrl.search = new URLSearchParams({
    name: cityName, count: "5", language: "en", format: "json"
  }).toString();

  const geoResponse = await fetch(geoUrl, { signal: AbortSignal.timeout(10000) });
  if (!geoResponse.ok) throw new Error("Weather geocoding service returned HTTP " + geoResponse.status);
  const geo = await geoResponse.json();
  const candidates = Array.isArray(geo.results) ? geo.results : [];
  if (candidates.length === 0) {
    return { success: false, status: "city_not_found", city: cityName, message: "City not found. Try its English name or add its country." };
  }

  const countryName = String(country || "").trim().toLowerCase();
  const place = (countryName
    ? candidates.find(item =>
        String(item.country || "").toLowerCase().includes(countryName) ||
        String(item.country_code || "").toLowerCase() === countryName)
    : null) || candidates[0];

  const forecastUrl = new URL("https://api.open-meteo.com/v1/forecast");
  forecastUrl.search = new URLSearchParams({
    latitude: String(place.latitude),
    longitude: String(place.longitude),
    current: "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
    daily: "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    timezone: "auto",
    forecast_days: "1"
  }).toString();

  const weatherResponse = await fetch(forecastUrl, { signal: AbortSignal.timeout(10000) });
  if (!weatherResponse.ok) throw new Error("Weather forecast service returned HTTP " + weatherResponse.status);
  const data = await weatherResponse.json();
  if (!data.current) throw new Error("Weather service did not return current conditions.");

  const labels = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    56: "Freezing drizzle", 57: "Dense freezing drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    66: "Freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail"
  };
  const current = data.current;
  const daily = data.daily || {};
  return {
    success: true,
    status: "ok",
    location: {
      city: place.name,
      region: place.admin1 || null,
      country: place.country || null,
      timezone: data.timezone || null
    },
    current: {
      temperature_c: current.temperature_2m,
      feels_like_c: current.apparent_temperature,
      condition: labels[current.weather_code] || "Unknown",
      humidity_percent: current.relative_humidity_2m,
      wind_speed_kmh: current.wind_speed_10m,
      precipitation_mm: current.precipitation,
      observed_at: current.time
    },
    today: {
      high_c: Array.isArray(daily.temperature_2m_max) ? daily.temperature_2m_max[0] : null,
      low_c: Array.isArray(daily.temperature_2m_min) ? daily.temperature_2m_min[0] : null,
      precipitation_probability_percent: Array.isArray(daily.precipitation_probability_max) ? daily.precipitation_probability_max[0] : null
    },
    source: "Open-Meteo"
  };
}'''

search_helper = r'''async function searchWithGoogle(query) {
  const searchQuery = String(query || "").trim();
  if (!searchQuery || searchQuery.length > 300) return { success: false, status: "invalid_query", message: "A valid search query is required." };
  const url = new URL("https://api.gdeltproject.org/api/v2/doc/doc");
  url.search = new URLSearchParams({ query: searchQuery, mode: "ArtList", format: "json", maxrecords: "8", sort: "HybridRel", timespan: "7d" }).toString();
  const response = await fetch(url, { signal: AbortSignal.timeout(12000) });
  if (!response.ok) throw new Error("Free web index returned HTTP " + response.status);
  const data = await response.json();
  const articles = Array.isArray(data.articles) ? data.articles : [];
  return { success: true, status: "ok", query: searchQuery, result_count: articles.length,
    results: articles.map(a => ({ title: a.title || "", url: a.url || "", source: a.domain || a.source || "", published: a.seendate || "", language: a.language || "" })),
    source: "GDELT DOC 2.0", note: "Free public news index; results are links and metadata, not full article text." };
}'''
if "async function searchWithGoogle" not in app:
    marker = "const INVALID_TEST_TOKEN = process.env.INVALID_TEST_TOKEN || 'invalid_token';"
    if marker not in app:
        raise SystemExit("ERROR: Could not find app.js helper insertion point for search.")
    app = app.replace(marker, marker + "\n\n" + search_helper, 1)

if "async function getCityWeather" not in app:
    marker = "const INVALID_TEST_TOKEN = process.env.INVALID_TEST_TOKEN || 'invalid_token';"
    if marker not in app:
        raise SystemExit("ERROR: Could not find app.js helper insertion point. No files changed.")
    app = app.replace(marker, marker + "\n\n" + weather_helper, 1)

weather_tools = """,
  {
    name: "web.search",
    description: "Search the public web for current facts, recent developments, news, or general online research. Do not use for outdoor city weather; use weather.get_city_weather instead.",
    parameters: {
      type: "object",
      properties: {
        query: { type: "string", description: "A concise search query in the user's language." }
      },
      required: ["query"],
      additionalProperties: false
    }
  },
  {
    name: "weather.get_city_weather",
    description: "Get current outdoor weather and today's high/low for any city worldwide. Use the English city name; include country to disambiguate.",
    parameters: {
      type: "object",
      properties: {
        city: { type: "string", description: "City name in English transliteration." },
        country: { type: "string", description: "Optional country name or ISO country code." }
      },
      required: ["city"],
      additionalProperties: false
    }
  },
  {
    name: "market.get_rates",
    description: "Get latest Tehran free-market USD, EUR, 18K gold, melted gold and Emami coin prices in toman, including source timestamps and stale-data flags.",
    parameters: { type: "object", properties: {}, additionalProperties: false }
  },
  {
    name: "news.get_latest",
    description: "Get recent Persian news headlines and source links. Category: iran, world, technology, or economy.",
    parameters: { type: "object", properties: { category: { type: "string", enum: ["iran", "world", "technology", "economy"] }, count: { type: "integer", minimum: 1, maximum: 10 } }, required: ["category"], additionalProperties: false }
  },
  {
    name: "assistant.end_conversation",
    description: "When the user says goodbye, queue the end-of-conversation action. After the tool response, speak a short farewell; the server returns the device to local wake-word standby only after the farewell audio finishes. This does not power off the device.",
    parameters: { type: "object", properties: {}, additionalProperties: false }
  },
"""
if "weather.get_city_weather" not in app:
    marker = "];\n\n// MCP Server State"
    if marker not in app:
        raise SystemExit("ERROR: Could not find built-in tools insertion point. No files changed.")
    app = app.replace(marker, weather_tools + marker, 1)

if "let pendingEndConversation = false;" not in app:
    marker = "  let currentTtsDelay = 0;"
    if marker not in app:
        raise SystemExit("ERROR: Could not find audio queue state insertion point. No files changed.")
    app = app.replace(marker, marker + "\n  let pendingEndConversation = false;\n  let endConversationReady = false;", 1)

old_drain = """          clearInterval(audioSendInterval);
          audioSendInterval = null;
          modelDone = false;
        }
      }, FRAME_DURATION_MS);"""
new_drain = """          clearInterval(audioSendInterval);
          audioSendInterval = null;
          modelDone = false;
          if (pendingEndConversation && endConversationReady) {
            pendingEndConversation = false;
            endConversationReady = false;
            if (ws.readyState === WebSocket.OPEN) {
              ws.send(JSON.stringify({ type: 'custom', payload: { action: 'end_conversation' } }));
              logger.info('[' + sessionId + '] Returned device to wake-word standby after farewell.');
            }
          }
        }
      }, FRAME_DURATION_MS);"""
if "Returned device to wake-word standby after farewell." not in app:
    if old_drain not in app:
        raise SystemExit("ERROR: Could not find audio-drain insertion point. No files changed.")
    app = app.replace(old_drain, new_drain, 1)

old_turn = """          modelDone = true;
      });"""
new_turn = """          modelDone = true;
          if (pendingEndConversation) {
              endConversationReady = true;
              scheduleAudioSend();
          }
      });"""
if "if (pendingEndConversation) scheduleAudioSend();" not in app:
    if old_turn not in app:
        raise SystemExit("ERROR: Could not find turn-complete handler. No files changed.")
    app = app.replace(old_turn, new_turn, 1)

old_interrupt = """          isSpeaking = false;
          modelDone = false;
          audioOutputQueue = [];
          ttsTextQueue = [];"""
new_interrupt = """          isSpeaking = false;
          modelDone = false;
          pendingEndConversation = false;
          endConversationReady = false;
          audioOutputQueue = [];
          ttsTextQueue = [];"""
if "endConversationReady = false;\n          audioOutputQueue" not in app:
    if old_interrupt not in app:
        raise SystemExit("ERROR: Could not find interruption handler. No files changed.")
    app = app.replace(old_interrupt, new_interrupt, 1)

tool_handlers = """          if (name === 'web.search') {
              searchWithGoogle(args.query)
                  .then(result => {
                      if (provider) provider.sendToolResponse(callId, name, JSON.stringify(result));
                  })
                  .catch(error => {
                      logger.error('[' + sessionId + '] Google Search failed: ' + error.message);
                      if (provider) provider.sendToolResponse(callId, name, JSON.stringify({
                          success: false, status: 'search_service_error',
                          message: 'Web search failed: ' + error.message
                      }));
                  });
              return;
          }

          if (name === 'market.get_rates') {
              getMarketRates().then(result => { if (provider) provider.sendToolResponse(callId, name, JSON.stringify(result)); })
                .catch(error => { logger.error('[' + sessionId + '] Market rates failed: ' + error.message); if (provider) provider.sendToolResponse(callId, name, JSON.stringify({ success:false, status:'market_data_error', message:'Market data unavailable: ' + error.message })); });
              return;
          }
          if (name === 'news.get_latest') {
              getLatestNews(args.category, args.count).then(result => { if (provider) provider.sendToolResponse(callId, name, JSON.stringify(result)); })
                .catch(error => { logger.error('[' + sessionId + '] News RSS failed: ' + error.message); if (provider) provider.sendToolResponse(callId, name, JSON.stringify({ success:false, status:'news_service_error', message:'News feed unavailable: ' + error.message })); });
              return;
          }

          if (name === 'weather.get_city_weather') {
              getCityWeather(args.city, args.country)
                  .then(result => {
                      if (provider) provider.sendToolResponse(callId, name, JSON.stringify(result));
                  })
                  .catch(error => {
                      logger.error('[' + sessionId + '] City weather lookup failed: ' + error.message);
                      if (provider) provider.sendToolResponse(callId, name, JSON.stringify({
                          success: false, status: 'weather_service_error',
                          message: 'Weather lookup failed: ' + error.message
                      }));
                  });
              return;
          }

          if (name === 'assistant.end_conversation') {
              pendingEndConversation = true;
              endConversationReady = false;
              modelDone = false;
              if (provider) provider.sendToolResponse(callId, name, JSON.stringify({
                  success: true, status: 'farewell_queued',
                  message: 'Now speak a short farewell to the user. The device will return to wake-word standby after the farewell audio finishes.'
              }));
              return;
          }

"""
if "name === 'weather.get_city_weather'" not in app:
    marker = "          if (name === 'server.get_pending_devices') {"
    if marker not in app:
        raise SystemExit("ERROR: Could not find MCP tool handler insertion point. No files changed.")
    app = app.replace(marker, tool_handlers + marker, 1)



# Fetch every MCP tools/list page. Older XiaoZhi firmware returns a nextCursor
# after 11 tools; ignoring it silently hides later device capabilities.
mcp_pagination_helper = r'''async function listAllMcpTools(ws) {
  const allTools = [];
  const seenCursors = new Set();
  let cursor = null;

  for (let page = 0; page < 20; page++) {
    const params = cursor ? { cursor } : {};
    const response = await sendMcpRequest(ws, 'tools/list', params);
    const pageTools = response && response.result && response.result.tools;
    if (!Array.isArray(pageTools)) break;
    allTools.push(...pageTools);

    const nextCursor = response.result.nextCursor || response.result.next_cursor || null;
    if (!nextCursor || seenCursors.has(nextCursor)) break;
    seenCursors.add(nextCursor);
    cursor = nextCursor;
  }

  return allTools;
}'''
if "async function listAllMcpTools" not in app:
    marker = "function setupMcpClient(ws, clientId, isXiaozhi = false) {"
    if marker not in app:
        raise SystemExit("ERROR: Could not find MCP client setup insertion point.")
    app = app.replace(marker, mcp_pagination_helper + "\n\n" + marker, 1)

if "return listAllMcpTools(ws);" not in app:
    import re
    app = app.replace("return sendMcpRequest(ws, 'tools/list', {});",
                      "return listAllMcpTools(ws);", 1)

    initial_pattern = re.compile(
        r"""\}\)\.then\(\(res\) => \{\n\s*const info = mcpClients\.get\(ws\);\n\s*if \(info && res\.result && res\.result\.tools\) \{\n\s*info\.tools = res\.result\.tools;\n\s*logger\.info\([^\n]*\);\n\s*\}\n\s*return info;\n\s*\}\)\.catch\(e => \{"""
    )
    initial_replacement = """}).then((tools) => {
    const info = mcpClients.get(ws);
    if (info) {
      info.tools = tools;
      logger.info("[MCP] Device " + clientId + " registered " + tools.length + " tools across all pages.");
    }
    return info;
  }).catch(e => {"""
    app, count = initial_pattern.subn(initial_replacement, app, count=1)
    if count != 1:
        raise SystemExit("ERROR: Could not patch initial MCP tools/list response.")

    approval_pattern = re.compile(
        r"""sendMcpRequest\(ws, 'tools/list', \{\}\)\.then\(res => \{\n\s*if \(res\.result && res\.result\.tools\) \{\n\s*info\.tools = res\.result\.tools;\n\s*logger\.info\([^\n]*\);\n\s*\}\n\s*\}\)\.catch\(e => logger\.error\([^\n]*\)\);"""
    )
    approval_replacement = """listAllMcpTools(ws).then(tools => {
        info.tools = tools;
        logger.info("[MCP] Device " + id + " registered " + tools.length + " tools after approval.");
      }).catch(e => logger.error("[MCP] Error requesting tools for " + id + ": " + e.message));"""
    app, count = approval_pattern.subn(approval_replacement, app, count=1)
    if count != 1:
        raise SystemExit("ERROR: Could not patch MCP approval route tools/list handler.")

    tool_approval_pattern = re.compile(
        r"""sendMcpRequest\(ws, 'tools/list', \{\}\)\.then\(res => \{\n\s*if \(res\.result && res\.result\.tools\) info\.tools = res\.result\.tools;\n\s*\}\)\.catch\(\(\) => \{\}\);"""
    )
    tool_approval_replacement = "listAllMcpTools(ws).then(tools => { info.tools = tools; }).catch(() => {});"
    app, count = tool_approval_pattern.subn(tool_approval_replacement, app, count=1)
    if count != 1:
        raise SystemExit("ERROR: Could not patch server.approve_device tools/list handler.")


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
