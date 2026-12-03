import fs from 'node:fs';
import path from 'node:path';
import paths from './paths.cjs';
import { synthesize } from './tts/tts.mjs';
import { atomicJSON } from './tts/content-cache.mjs';

const { cfg, projectPaths } = paths;
const project = projectPaths(process.argv[2] || '.');
const selected = new Set(process.argv.slice(3));
const scenes = JSON.parse(fs.readFileSync(project.script, 'utf8'));
const normLength = (text) => [...text.matchAll(/[\p{L}\p{N}]/gu)].length;

for (const name of selected) {
  if (!scenes.some(scene => scene.name === name)) throw new Error(`找不到场景 ${name}`);
}
for (const scene of scenes) {
  if (selected.size && !selected.has(scene.name)) continue;
  const { name, segments } = scene;
  const wav = path.join(project.audio, `${name}.wav`);
  const speed = Number(cfg.tts.speed ?? 1.2);
  const { duration, words, voice } = await synthesize(segments.join(''), wav, { voice: cfg.tts.voice, speed });
  let wordIndex = 0;
  let wordOffset = 0;
  let segmentOffset = 0;
  const segmentStarts = segments.map((segment, index) => {
    while (wordIndex + 1 < words.length && wordOffset + normLength(words[wordIndex].word) <= segmentOffset) {
      wordOffset += normLength(words[wordIndex].word);
      wordIndex++;
    }
    segmentOffset += normLength(segment);
    return index === 0 ? 0 : words[wordIndex].startTime;
  });
  atomicJSON(path.join(project.audio, `${name}.json`), {
    name, duration, segmentStarts, segments, voice,
    words: words.length,
    normChars: segmentOffset,
    wordList: words.map(({ word, startTime, endTime }) => ({ w: word, s: startTime, e: endTime })),
  });
  console.log(`${name}: ${duration.toFixed(2)} 秒 @${speed}x，已对齐 ${words.length} 字`);
}
