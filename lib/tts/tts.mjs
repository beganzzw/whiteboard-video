import path from 'node:path';
import { getDuration, mimoSettings, synthesizeMimo } from './mimo-tts.mjs';
import * as cache from './content-cache.mjs';

const env = mimoSettings([path.resolve(import.meta.dirname, '../../.env')]);
export { getDuration };

export async function synthesize(text, outWav, options = {}) {
  const voice = options.voice || env.MIMO_TTS_VOICE || '茉莉';
  const result = await synthesizeMimo(text, outWav, {
    cache,
    env,
    voice,
    speed: options.speed ?? Number(env.MIMO_TTS_SPEED || 1.2),
    style: env.MIMO_TTS_STYLE ?? '自然清楚地讲解，句间留出自然停顿，按提供的原文朗读。',
  });
  return { ...result, voice };
}
