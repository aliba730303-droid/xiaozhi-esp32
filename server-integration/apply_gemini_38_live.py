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
