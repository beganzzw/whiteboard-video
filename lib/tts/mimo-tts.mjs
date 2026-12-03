import { execFile, execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { parseEnv, promisify } from 'node:util';

const run = promisify(execFile);
const alignScript = fileURLToPath(new URL('./whisper-align.py', import.meta.url));

function readEnv(file) {
  try {
    return parseEnv(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    return {};
  }
}

export function mimoSettings(envFiles = []) {
  const shared = readEnv(path.join(os.homedir(), '.config', 'simon-skills', 'mimo.env'));
  const local = Object.assign({}, ...envFiles.map(readEnv));
  const source = process.env.MIMO_ENV_FILE || local.MIMO_ENV_FILE || shared.MIMO_ENV_FILE;
  const inherited = source ? readEnv(source) : {};
  const settings = { ...inherited, ...shared, ...local, ...process.env };
  settings.MIMO_API_KEY = [process.env, local, shared, inherited]
    .map(env => env.MIMO_API_KEY).find(key => key?.trim());
  return settings;
}

export function getDuration(file) {
  const duration = Number(execFileSync('ffprobe', [
    '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', file,
  ], { encoding: 'utf8' }).trim());
  if (!Number.isFinite(duration) || duration <= 0) throw new Error(`无效 WAV 时长 ${file}`);
  return duration;
}

async function requestWav(endpoint, apiKey, request) {
  for (let attempt = 0; ; attempt++) {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Authorization': `Bearer ${apiKey}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      signal: AbortSignal.timeout(120_000),
    });
    if (response.ok) {
      const result = await response.json();
      const choice = result.choices?.[0];
      const audio = choice?.message?.audio?.data;
      if (choice?.finish_reason !== 'stop' || typeof audio !== 'string' || !audio) {
        throw new Error(`MiMo TTS 没有返回完整音频（${choice?.finish_reason || '无音频'}）`);
      }
      return Buffer.from(audio, 'base64');
    }
    await response.body?.cancel();
    if (attempt >= 2 || (response.status !== 429 && response.status < 500)) {
      throw new Error(`MiMo TTS HTTP ${response.status}。请核对小米平台的 Key、接口地址和模型权限。`);
    }
    const retryAfter = Number(response.headers.get('Retry-After'));
    const retrySeconds = retryAfter > 0 ? Math.min(retryAfter, 30) : 2 ** (attempt + 1);
    await delay(retrySeconds * 1000);
  }
}

export async function synthesizeMimo(text, outWav, { cache, env, voice, speed, style }) {
  const { digest, readAudioCache, writeAudioCache } = cache;
  const model = 'mimo-v2.5-tts';
  const base = (env.MIMO_BASE_URL || 'https://api.xiaomimimo.com/v1').replace(/\/+$/, '');
  const whisperModel = env.MIMO_WHISPER_MODEL || 'small';
  const language = env.MIMO_WHISPER_LANGUAGE || 'zh';
  const python = env.MIMO_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
  if (!text.trim()) throw new Error('配音文本为空');
  if (!Number.isFinite(speed) || speed < 0.5 || speed > 2) throw new Error('MiMo 配音倍率须在 0.5–2 之间');

  const identity = { engine: 'mimo', version: 1, base, model, voice, speed, style, text, whisperModel, language };
  const key = digest(identity);
  const cached = env.FORCE_TTS !== '1' && readAudioCache(outWav, key);
  if (cached?.words.length) return cached;
  if (!env.MIMO_API_KEY?.trim()) throw new Error('缺少 MIMO_API_KEY。请配置环境变量、项目 .env 或 ~/.config/simon-skills/mimo.env。');

  fs.mkdirSync(path.dirname(outWav), { recursive: true });
  const temp = fs.mkdtempSync(path.join(path.dirname(outWav), '.mimo-'));
  try {
    const request = {
      model,
      messages: [
        ...(style ? [{ role: 'user', content: style }] : []),
        { role: 'assistant', content: text },
      ],
      audio: { format: 'wav', voice },
      stream: false,
    };
    const rawFile = path.join(temp, 'raw.wav');
    fs.writeFileSync(rawFile, await requestWav(`${base}/chat/completions`, env.MIMO_API_KEY.trim(), request));
    const ready = path.join(temp, 'ready.wav');
    await run('ffmpeg', ['-nostdin', '-v', 'error', '-i', rawFile, '-af', `atempo=${speed}`,
      '-ar', '44100', '-ac', '2', '-c:a', 'pcm_s16le', ready], { windowsHide: true });
    const duration = getDuration(ready);
    const transcript = path.join(temp, 'text.txt');
    fs.writeFileSync(transcript, text, 'utf8');
    let alignment;
    try {
      const { stdout } = await run(python, [alignScript, ready, transcript, whisperModel, language, String(duration)],
        { windowsHide: true });
      alignment = JSON.parse(stdout);
      if (!Array.isArray(alignment) || alignment.length === 0) throw new Error('没有可用的字幕时间戳');
    } catch (error) {
      const detail = error.stderr?.trim().split(/\r?\n/).at(-1) || error.code || error.message;
      throw new Error(`MiMo 音频的本地字幕对齐失败：${detail}`);
    }
    fs.renameSync(ready, outWav);
    const result = { path: outWav, duration, words: alignment };
    writeAudioCache(outWav, key, result);
    return result;
  } finally {
    fs.rmSync(temp, { force: true, recursive: true });
  }
}
