// 把本期的白板时间轴编成一份全片表演谱。浏览器运行时负责绘制肢体和表情。
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');

const ACTIONS = new Set(['idle', 'greet', 'explain', 'look', 'point', 'count1', 'count2', 'count3', 'think', 'caution', 'compare', 'confirm', 'close']);
const readJson = (file) => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const clamp = (n) => Math.max(0, Math.min(1, n));
const sizeForPerformance = (manifest) => manifest.size ?? { width: 480, height: 477 };

function semanticAction(text, fallback = 'explain') {
  if (/再见|下期见|感谢收看|讲到这里|谢谢大家|告别|收尾|farewell|outro/i.test(text)) return 'close';
  if (/大家好|欢迎|你好呀|welcome/i.test(text)) return 'greet';
  if (/小心|务必警惕|千万不要|切勿|警告|caution|warning/i.test(text)) return 'caution';
  const step = text.match(/(?:^|[，。！？、\s])第([一二三123])(?:步|点|项)/);
  if (step) return 'count' + ('一二三'.includes(step[1]) ? '一二三'.indexOf(step[1]) + 1 : step[1]);
  if (/对比|比较|两者的区别|相比|compare/i.test(text)) return 'compare';
  if (/箭头所指|指向|指的是这里|这个位置|point\b/i.test(text)) return 'point';
  if (/核对|确认|核实|验证结果|得出结论|答案是|结果表明|没错|总结|confirm|summary|verify/i.test(text)) return 'confirm';
  if (/看看|看这|看图|看反馈|看白板|看屏幕|观察|板书|图解|左[侧边]|右[侧边]|look\b|diagram/i.test(text)) return 'look';
  if (/为什么|怎么|怎样|想一想|思考|[？?]|think|question/i.test(text)) return 'think';
  return fallback;
}

function defaultCues(scenes, duration, lead) {
  const cues = [], minHold = 0.55;
  function add(time, action, boundary = false) {
    const last = cues.at(-1);
    if (time < 0 || time >= duration || last?.action === action) return;
    if (last && (time <= last.time || (!boundary && time - last.time + 1e-9 < minHold))) return;
    cues.push(cues.length ? { time, action } : { time, action, transition: 0 });
  }
  for (const scene of scenes) {
    const { start, end, info, segments, captions } = scene;
    if (scene.isCard) { add(start, 'close', true); continue; }
    const first = start === 0;
    if (first) add(0, 'greet');
    const lines = captions.length ? captions : info.segmentStarts.map((at, i) => ({
      text: segments[i] ?? info.segments?.[i] ?? '', start: lead + at,
      end: lead + (info.segmentStarts[i + 1] ?? info.duration) }));
    const greetingEnd = first ? Math.min(0.9, (end - start) * 0.6) : 0;
    const fallback = semanticAction(scene.name);
    let previousEnd = 0;
    function restUntil(nextStart) {
      if (nextStart - previousEnd < 1.15) return;
      const earliest = (cues.at(-1)?.time ?? -1) + minHold;
      const time = Math.max(start + previousEnd + 0.2, start + greetingEnd, earliest);
      if (time + minHold <= start + nextStart) add(time, 'idle', true);
    }
    for (const [i, line] of lines.entries()) {
      restUntil(line.start);
      const localTime = i === 0 && line.start < 1.15 ? greetingEnd : Math.max(greetingEnd, line.start);
      if (start + localTime < end) add(start + localTime, semanticAction(line.text, fallback), i === 0);
      previousEnd = line.end;
    }
    if (!lines.length) add(start + greetingEnd, fallback);
    if (lines.length) restUntil(end - start);
    if (scene === scenes.at(-1)) add(end - Math.min(0.8, (end - start) / 3), 'close', true);
  }
  return cues;
}

function resolveCues(cues, scenes, duration, lead, actions) {
  if (!Array.isArray(cues)) throw new Error('讲师表演谱 cues 需要是数组');
  const byName = new Map(scenes.map((scene) => [scene.name, scene]));
  const estimated = scenes.some((scene) => scene.info.estimated);
  const resolved = cues.map((cue, i) => {
    const fail = (message) => { throw new Error(`讲师表演谱第 ${i + 1} 个 cue：${message}`); };
    if (!cue || !actions.has(cue.action)) fail(`未知动作 ${cue?.action}`);
    if (cue.transition !== undefined && (!Number.isFinite(cue.transition) || cue.transition < 0)) fail('transition 需要是非负秒数');
    if (cue.intensity !== undefined && !Number.isFinite(cue.intensity)) fail('intensity 需要是有限数值');
    const { scene: name, segment, offset = 0, ...result } = cue;
    let time = cue.time;
    if (name !== undefined) {
      const scene = byName.get(name);
      if (!scene) fail(`找不到场景 ${name}`);
      if (time !== undefined) fail('time 和 scene 只能选一个');
      time = scene.start;
      if (segment !== undefined) {
        if (scene.isCard || !Number.isInteger(segment) || segment < 1 || segment > scene.segments.length || !Number.isFinite(scene.info.segmentStarts[segment - 1])) fail(`场景 ${name} 缺少第 ${segment} 段旁白`);
        time += lead + scene.info.segmentStarts[segment - 1];
      }
    } else if (segment !== undefined) fail('段落锚点需要 scene');
    if (!Number.isFinite(time) || !Number.isFinite(offset)) fail('时间和偏移量需要是有限秒数');
    time += offset;
    if (time < 0 || (!estimated && time > duration + 1e-6)) fail(`时间 ${time} 超出全片范围`);
    return { ...result, time };
  }).sort((a, b) => a.time - b.time);
  if (resolved.some((cue, i) => i && Math.abs(cue.time - resolved[i - 1].time) < 1e-9)) throw new Error('讲师表演谱有两个动作落在同一时刻');
  if (!resolved.length || resolved[0].time > 0) resolved.unshift({ time: 0, action: 'idle', transition: 0 });
  return resolved;
}

function checkedSpeech(speech) {
  const bytes = (a) => Array.isArray(a) && a.every((v) => Number.isInteger(v) && v >= 0 && v <= 255);
  if (!speech || !Number.isFinite(speech.fps) || speech.fps <= 0 || !bytes(speech.level) ||
      (speech.round !== undefined && (!bytes(speech.round) || speech.round.length !== speech.level.length))) {
    throw new Error('讲师表演谱 speech 需要正数 fps 和 0…255 的 level 采样，round 可选且应与 level 等长');
  }
  return speech;
}

function narrationSpeech(scenes, duration, fps, lead) {
  if (!scenes.some((s) => s.audio)) return undefined;
  const length = Math.ceil(duration * fps), level = new Array(length).fill(0), round = new Array(length).fill(0);
  const rate = 12000, lowPass = 1 - Math.exp(-2 * Math.PI * 700 / rate);
  for (const scene of scenes) {
    if (!scene.audio) continue;
    // 与输出音轨的毫秒级 adelay 一致；片头留白、场间停顿和静音尾卡均从零开始。
    const start = scene.start + Math.round(lead * 1000) / 1000, seconds = scene.end - start;
    if (seconds <= 0) continue;
    const pcm = execFileSync('ffmpeg', ['-nostdin', '-v', 'error', '-i', scene.audio, '-map', '0:a:0',
      '-t', String(seconds), '-ac', '1', '-ar', String(rate), '-f', 's16le', 'pipe:1'],
      { maxBuffer: Math.ceil(seconds * rate * 2) + 65536 });
    let low = 0;
    for (let k = Math.ceil(start * fps - 1e-9); k < length && k / fps < scene.end; k++) {
      const from = Math.max(0, Math.round((k / fps - start) * rate));
      const to = Math.min(pcm.length / 2, Math.round(((k + 1) / fps - start) * rate));
      if (from >= to) break;
      let power = 0, bass = 0;
      for (let j = from; j < to; j++) {
        const v = pcm.readInt16LE(j * 2) / 32768;
        low += lowPass * (v - low); power += v * v; bass += low * low;
      }
      const db = 10 * Math.log10(power / (to - from) || 1e-12);
      level[k] = Math.round(255 * clamp((db + 48) / 36));
      // 低频能量只调节圆唇程度。它与 RMS 组成口部运动包络。
      round[k] = Math.round(level[k] * clamp((bass / (power || 1) - 0.35) / 0.55));
    }
  }
  return { fps, level, round };
}

function loadPerformance(manifestPath, project, scenes, options) {
  const { fps, lead, watermark, ink, accent } = options;
  const spec = readJson(manifestPath), base = path.dirname(manifestPath);
  const size = sizeForPerformance(spec);
  if (spec.version !== 2 || !Array.isArray(spec.scripts) || !spec.scripts.length ||
      !Number.isFinite(spec.performanceFps) || spec.performanceFps <= 0 ||
      ![size.width, size.height].every((n) => Number.isSafeInteger(n) && n > 0)) throw new Error(`讲师表演清单参数无效：${manifestPath}`);
  const scripts = spec.scripts.map((file) => fs.readFileSync(path.resolve(base, file), 'utf8'));
  const body = readJson(path.resolve(base, spec.body)), face = readJson(path.resolve(base, spec.face));
  const scoreFile = [path.join(project, 'visual-v1', '讲师表演谱.json'), path.join(project, '讲师表演谱.json')].find((p) => fs.existsSync(p));
  const score = scoreFile ? readJson(scoreFile) : {};
  if (!score || typeof score !== 'object' || Array.isArray(score)) throw new Error(`讲师表演谱需要 JSON 对象：${scoreFile}`);
  const duration = scenes.at(-1)?.end ?? 0;
  const actions = spec.actions ? new Set(Object.keys(spec.actions)) : ACTIONS;
  const cues = score.cues === undefined ? defaultCues(scenes, duration, lead) : resolveCues(score.cues, scenes, duration, lead, actions);
  const speech = score.speech === undefined ? narrationSpeech(scenes, duration, spec.performanceFps, lead) : checkedSpeech(score.speech);
  const track = { ...score, duration, cues };
  if (speech) track.speech = speech;
  const hash = createHash('sha256');
  for (const value of [spec, scripts, body, face, track, fps, watermark, ink, accent, scenes.map((s) => [s.name, s.start, s.end])]) hash.update(JSON.stringify(value) ?? 'null').update('\0');
  const scoreSource = score.cues === undefined ? '场景与字幕' : scoreFile;
  const speechSource = score.speech !== undefined ? '单集谱' : speech ? '旁白干声' : '无音频，闭口';
  return { scripts, body, face, track, scoreSource, speechSource, cacheKey: hash.digest('hex'),
    videoFps: fps, performanceFps: spec.performanceFps, frameWidth: size.width, frameHeight: size.height };
}

module.exports = { loadPerformance, sizeForPerformance };
