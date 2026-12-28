// 渲染：把每个场景按帧截图喂给 ffmpeg，和旁白合成，最后串成 out/master.mp4（无 BGM）。
// 用法：node lib/render.js <projectDir>            渲染全部
//       node lib/render.js <projectDir> --stills   只导出每个 beat 结束时的静帧到 frames/（检查排版）
//       node lib/render.js <projectDir> 03-xxx     只渲染指定场景
//       node lib/render.js <projectDir> --clean    只清除有生成记录且未改的静帧、拼接清单和过期分段
// 并行：seek(t) 每帧整屏重画、只由 t 决定，所以开 render.workers 路（各一个 Chromium）交错出帧（第 k 路出 k, k+N, k+2N…），
// 主进程按帧号顺序喂 ffmpeg；截图参数不变，workers=1 与 workers=4 出的帧逐字节一致。
const fs = require('fs');
const path = require('path');
const { spawn, execFileSync } = require('child_process');
const { createHash } = require('crypto');
const { chromium } = require('playwright');

const { cfg, projectPaths, expand } = require('./paths.cjs');
const { openBuild, outputStamp, verifyOutput } = require('./build-clean.cjs');
const { cuesForScene, writeSrt } = require('./captions.cjs');
const { brandEndCard, hasAnimatedWatermark } = require('./scene-dsl');
const { loadPerformance } = require('./lecturer-performance.cjs');
const LIB = __dirname;
const args = process.argv.slice(2);
const P = projectPaths(args[0] || '.');
const stills = args.includes('--stills');
const coverMode = args.includes('--cover');
const cleanMode = args.includes('--clean');
const only = args.slice(1).filter((a) => !a.startsWith('--'));
const FPS = cfg.render.fps, HOLD = cfg.render.holdSeconds, LEAD = cfg.render.leadSeconds;
const WORKERS = Math.max(1, Number(cfg.render.workers) || 1);
const BRAND = cfg.brand || {};

function loadLogoAnimation() {
  const manifestPath = expand(BRAND.logoAnimation);
  const spec = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const dimensions = ['columns', 'frameCount', 'frameWidth', 'frameHeight'];
  if (!dimensions.every((k) => Number.isSafeInteger(spec[k]) && spec[k] > 0) ||
      !Number.isFinite(spec.fps) || spec.fps <= 0 || typeof spec.image !== 'string' || !spec.image.trim()) {
    throw new Error(`讲师动作图集参数无效：${manifestPath}`);
  }
  const image = fs.readFileSync(path.resolve(path.dirname(manifestPath), spec.image));
  if (image.toString('ascii', 0, 4) !== 'RIFF' || image.toString('ascii', 8, 12) !== 'WEBP' ||
      (image.toString('ascii', 12, 16) === 'VP8X' && (image[20] & 2))) {
    throw new Error(`讲师动作图集需要静态 WebP：${spec.image}`);
  }
  const cacheKey = createHash('sha256').update(image)
    .update(JSON.stringify([spec, FPS, BRAND.watermark, BRAND.accent, BRAND.ink])).digest('hex');
  return { ...spec, dataURL: 'data:image/webp;base64,' + image.toString('base64'), videoFps: FPS, cacheKey };
}

// 已装载的表演或图集提供讲师尺寸。两者都未启用时沿用 PNG 或文字水印。
function brandPayload(animation) {
  const b = { name: BRAND.name || '', accent: BRAND.accent, ink: BRAND.ink, watermark: BRAND.watermark || { enabled: false }, logo: '' };
  if (animation) {
    b.logoAspect = animation.frameWidth / animation.frameHeight;
  } else if (BRAND.logo) {
    const f = expand(BRAND.logo);
    if (!fs.existsSync(f)) throw new Error(`brand.logo 不存在：${f}`);
    const buf = fs.readFileSync(f);
    b.logo = 'data:image/png;base64,' + buf.toString('base64');
    b.logoAspect = buf.readUInt32BE(16) / buf.readUInt32BE(20);
  }
  return b;
}

// 优先读 Obsidian 插件格式 .excalidraw.md（从 ```json 块或压缩块里取 JSON），否则读裸 .excalidraw
function loadDrawing(name) {
  const md = path.join(P.scenes, `${name}.excalidraw.md`);
  if (fs.existsSync(md)) {
    const txt = fs.readFileSync(md, 'utf8');
    let doc;
    const m = txt.match(/```json\s*([\s\S]*?)```/);
    const c = txt.match(/```compressed-json\s*([\s\S]*?)```/);
    if (m) doc = JSON.parse(m[1]);
    else if (c) { const { decompressFromBase64 } = require('lz-string'); doc = JSON.parse(decompressFromBase64(c[1].replace(/\s+/g, ''))); }
    else throw new Error(`${name}.excalidraw.md 里没找到 Drawing JSON`);
    // Embedded Files: "<fileId>: [[xxx.png]]" → 从 scenes/ 或 assets/ 读 png
    doc.files = doc.files || {};
    const emb = txt.match(/## Embedded Files\n([\s\S]*?)\n\n/);
    if (emb) for (const line of emb[1].split('\n')) {
      const mm = line.match(/^(\S+):\s*\[\[([^\]|]+)/); if (!mm) continue;
      const fname = path.basename(mm[2]);
      const cand = [path.join(P.scenes, fname), path.join(P.assets, fname)].find((f) => fs.existsSync(f));
      if (!cand) throw new Error(`找不到嵌入图片 ${fname}`);
      doc.files[mm[1]] = { id: mm[1], mimeType: 'image/png', dataURL: 'data:image/png;base64,' + fs.readFileSync(cand).toString('base64') };
    }
    return doc;
  }
  throw new Error(`缺少 scenes/${name}.excalidraw.md，先跑 wb scenes`);
}

// 旁白时间信息：有音频就用真实时长；没有（还没跑 tts）就按 286 字/分估算，只供 --stills 检查排版
function infoFor(sc, allowEstimate = stills) {
  const f = path.join(P.audio, `${sc.name}.json`);
  if (fs.existsSync(f)) return JSON.parse(fs.readFileSync(f));
  if (!allowEstimate) throw new Error(`缺少 audio/${sc.name}.json，先跑 wb tts`);
  const cps = (286 / 60) * Number(cfg.tts.speed || 1), starts = []; let t = 0;
  for (const seg of sc.segments) { starts.push(t); t += [...seg].filter((c) => /[\p{L}\p{N}]/u.test(c)).length / cps + 0.4; }
  return { duration: t, segmentStarts: starts, estimated: true };
}

const sceneSeconds = (info) => info.total || info.duration + LEAD + HOLD;
const narrationFile = (sc) => ['wav', 'mp3'].map((ext) => path.join(P.audio, `${sc.name}.${ext}`)).find((file) => fs.existsSync(file));

// 定向重渲复用分段前，核对实际帧数、图集和起始帧。旧静态尾卡也会在这里失效。
function cachedLogoSegment(segment) {
  const probe = JSON.parse(execFileSync('ffprobe', ['-v', 'error', '-select_streams', 'v:0',
    '-show_entries', 'stream=nb_frames:format_tags=comment', '-of', 'json', segment], { encoding: 'utf8' }));
  const frames = Number(probe.streams[0]?.nb_frames);
  if (!Number.isSafeInteger(frames) || frames < 1) throw new Error(`无法读取分段帧数：${segment}`);
  return { frames, tag: probe.format?.tags?.comment };
}

function beatsFor(info) {
  const st = info.segmentStarts, d = info.duration;
  return st.map((t, i) => [t + LEAD, (i + 1 < st.length ? st[i + 1] : d) + LEAD]);
}

function run(cmd, argv) {
  return new Promise((res, rej) => {
    const c = spawn(cmd, argv, { stdio: 'inherit' });
    c.on('close', (code) => (code === 0 ? res() : rej(new Error(`${cmd} exit ${code}`))));
  });
}

// 一个 worker = 一个 Chromium + 一个页面。同一个浏览器里多开页面，截图会卡在浏览器主进程（实测 4 页也只有约 113 帧/秒），
// 各开各的浏览器才真正并行（4 路约 180 帧/秒）
async function openPage() {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  await page.goto('file://' + path.join(LIB, 'render.html'));
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);
  await page.evaluate((o) => window.setPen(o), { ...(cfg.render.pen || {}), color: BRAND.pen && BRAND.pen.color });
  return { browser, page };
}

async function shot(page, t, videoFrame) {
  await page.evaluate(([t, frame]) => window.seek(t, frame), [t, videoFrame]);
  for (let tries = 0; ; ) {
    try { return await page.screenshot({ type: 'jpeg', quality: 92, timeout: 20000 }); }
    catch (e) { if (++tries >= 3) throw e; console.warn(`\n  截图重试 ${tries}: ${e.message.split('\n')[0]}`); }
  }
}

// 各页交错出帧，按帧号顺序写进 ffmpeg；返回 ffmpeg 收尾的 promise（不必等它编完就能开始下一个场景）
async function encodeFrames(pages, frames, ff, label, firstFrame) {
  const ready = new Map(); let next = 0, wake = null, err = null; const t0 = Date.now();
  const closed = new Promise((res, rej) => ff.on('close', (c) => (c === 0 ? res() : rej(new Error(`ffmpeg ${label} exit ${c}`)))));
  closed.catch(() => {});   // 由调用方 await；这里只防"还没 await 就先失败"被当成未处理
  const workers = Promise.all(pages.map(async (page, k) => {
    for (let i = k; i < frames && !err; i += pages.length) {
      while (i - next > pages.length * 3 && !err) await new Promise((r) => setTimeout(r, 5));   // 别让某页跑太远，控内存
      ready.set(i, await shot(page, i / FPS, firstFrame + i)); if (wake) wake();
    }
  })).catch((e) => { err = e; if (wake) wake(); });
  while (next < frames) {
    if (err) { ff.kill(); throw err; }
    if (!ready.has(next)) { await new Promise((r) => (wake = r)); wake = null; continue; }
    const buf = ready.get(next); ready.delete(next);
    if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
    if (next % 150 === 0) process.stdout.write(`\r${label}: ${next}/${frames} frames  ${((Date.now() - t0) / 1000).toFixed(0)}s`);
    next++;
  }
  await workers;
  ff.stdin.end();
  return { seconds: (Date.now() - t0) / 1000, closed };
}

async function main() {
  const build = coverMode && !cleanMode ? null : openBuild(P, { cleanMode, stills });
  if (cleanMode) return build.clean();
  const script = build ? build.script : JSON.parse(fs.readFileSync(P.script));
  fs.mkdirSync(P.out, { recursive: true });
  if (stills) fs.mkdirSync(P.frames, { recursive: true });
  // 静帧与封面只截几张，一页够了；出片开 WORKERS 路并行
  const workers = await Promise.all(Array.from({ length: stills || coverMode ? 1 : WORKERS }, openPage));
  const pages = workers.map((w) => w.page), page = pages[0];
  const closeAll = () => Promise.all(workers.map((w) => w.browser.close()));

  // 封面：scenes/cover.json 列出的每个画幅，全部画完的静帧 → <期>/封面-<ratio>.png
  if (coverMode) {
    const cj = path.join(P.scenes, 'cover.json');
    if (!fs.existsSync(cj)) throw new Error('scenes.js 里没定义封面：build(__dirname, scenes, { cover: (s, ratio) => s.coverLayout({...}) })');
    for (const c of JSON.parse(fs.readFileSync(cj))) {
      const doc = loadDrawing(c.name);
      await page.setViewportSize({ width: c.width, height: c.height });
      await page.evaluate(({ w, h }) => window.setCanvas(w, h), { w: c.width, h: c.height });
      await page.evaluate(({ elements, beatOf, files }) => window.loadScene(elements, beatOf, [[0, 5]], files, 6), { elements: doc.elements, beatOf: c.beatOf, files: doc.files || {} });
      await page.evaluate(() => { window.setBrand(null); window.setCaptions([]); window.seek(100); });
      const out = path.join(P.project, `封面-${c.ratio.replace(':', 'x')}.png`);
      const previous = outputStamp(out);
      await page.screenshot({ path: out });
      verifyOutput(out, previous, '封面');
      console.log(`封面 ${c.ratio} ${c.width}×${c.height} → ${path.basename(out)}`);
    }
    await closeAll();
    return;
  }
  const keepCornerLogo = hasAnimatedWatermark(BRAND);
  const usePerformance = keepCornerLogo && !!BRAND.lecturerPerformance;
  const atlas = keepCornerLogo && !usePerformance && !stills ? loadLogoAnimation() : null;
  const wmDraw = !keepCornerLogo && BRAND.watermark?.enabled !== false && BRAND.watermark?.drawInSeconds;

  // 待渲染队列：正片场景 + （整片渲染时）片尾品牌卡
  const requested = (sc) => !only.length || only.includes(sc.name);
  let queue = script.map((sc) => ({ sc, isCard: false }));
  const wantCard = BRAND.endCard && BRAND.endCard.enabled && BRAND.name;
  if (wantCard && (usePerformance || atlas || !only.length || only.includes('99-brand'))) {
    // 片尾卡：总长 seconds，其中最后 holdSeconds 静止展示（画完再停一会儿）
    const secs = BRAND.endCard.seconds || 5.5, hold = BRAND.endCard.holdSeconds == null ? 1.5 : BRAND.endCard.holdSeconds;
    const doc = brandEndCard(BRAND).toRenderDoc();
    queue.push({ sc: { name: '99-brand', beatOf: doc.beatOf, segments: doc.segments }, isCard: true, doc, info: { duration: Math.max(1, secs - LEAD - HOLD - hold), segmentStarts: [0], total: secs, drawEnd: secs - hold } });
  }

  const segmentFile = (sc) => path.join(P.out, `${sc.name}.mp4`);
  let performance = null;
  if (usePerformance) {
    // 出片或重拼所覆盖的区间使用实测时间。定向渲染时仅允许还未制作的后续场景估时。
    const lastNeeded = queue.findLastIndex(({ sc }) => requested(sc) || fs.existsSync(segmentFile(sc)));
    let nextFrame = 0;
    const timeline = queue.map((item, index) => {
      const { sc, isCard } = item;
      item.info ??= infoFor(sc, stills || index > lastNeeded);
      const info = item.info;
      item.firstFrame = nextFrame;
      item.frameCount = Math.ceil(sceneSeconds(info) * FPS);
      nextFrame += item.frameCount;
      item.captions = info.wordList?.length ? cuesForScene({ ...info, segments: sc.segments }) : [];
      return { name: sc.name, segments: sc.segments, info, isCard, captions: item.captions,
        start: item.firstFrame / FPS, end: nextFrame / FPS, audio: isCard ? null : narrationFile(sc) };
    });
    performance = loadPerformance(expand(BRAND.lecturerPerformance), P.project, timeline,
      { fps: FPS, lead: LEAD, watermark: BRAND.watermark, ink: BRAND.ink, accent: BRAND.accent });
    const { scripts, body, face, track, videoFps, performanceFps, frameWidth, frameHeight } = performance;
    await Promise.all(pages.map(async (pg) => {
      for (const content of scripts) await pg.addScriptTag({ content });
      await pg.evaluate((data) => window.setLecturerPerformance(data), { body, face, track, videoFps, performanceFps, frameWidth, frameHeight });
    }));
    console.log(`讲师动作取自${performance.scoreSource}（${track.cues.length} 个提示），口部驱动：${performance.speechSource}`);
  } else if (atlas) {
    await Promise.all(pages.map((pg) => pg.evaluate((a) => window.setLogoAnimation(a), atlas)));
  }
  const animation = stills ? null : performance || atlas;
  const brand = brandPayload(performance || atlas);
  if (animation && only.length && queue.some(({ sc }) => requested(sc))) {
    const last = queue.findLastIndex(({ sc }) => requested(sc) || fs.existsSync(segmentFile(sc)));
    queue = queue.slice(0, last + 1);
  } else {
    queue = queue.filter(({ sc }) => requested(sc));
  }
  const encodes = [];
  const rendered = new Map();
  const tAll = Date.now();
  let firstFrame = 0;
  for (const entry of queue) {
    const { sc, isCard } = entry;
    const outMp4 = segmentFile(sc);
    const tag = animation && `wb-logo:${animation.cacheKey}:${firstFrame}`;
    if (!requested(sc)) {
      if (!fs.existsSync(outMp4)) {
        firstFrame += entry.frameCount ?? Math.ceil(sceneSeconds(entry.info || infoFor(sc)) * FPS);
        continue;
      }
      const cached = cachedLogoSegment(outMp4);
      if (cached.tag === tag && (entry.frameCount === undefined || cached.frames === entry.frameCount)) { firstFrame += cached.frames; continue; }
      console.log(`${sc.name}：按当前讲师素材、时间轴和起始帧 ${firstFrame} 更新分段`);
    }
    const info = entry.info || infoFor(sc);
    const doc = entry.doc || loadDrawing(sc.name);
    const beats = beatsFor(info);
    const total = sceneSeconds(info), frames = entry.frameCount ?? Math.ceil(total * FPS);
    // 常驻讲师与场景动画分别绘制，片尾中央继续写系列名。
    const isFirst = script.length && sc.name === script[0].name;
    const cues = cfg.captions.enabled && info.wordList ? entry.captions || cuesForScene(info) : [];
    // 每个页面各自装同一个场景（排期是纯计算，各页结果相同），等贴纸解码完再开拍
    const [n] = await Promise.all(pages.map(async (pg) => {
      const n = await pg.evaluate(({ elements, beatOf, beats, files, total }) => window.loadScene(elements, beatOf, beats, files, total), { elements: doc.elements, beatOf: sc.beatOf, beats, files: doc.files || {}, total: info.drawEnd || total });
      await pg.evaluate(({ brand, win }) => window.setBrand(brand, win), { brand: isCard && !keepCornerLogo ? null : brand, win: isFirst && wmDraw ? [0.1, 0.1 + wmDraw] : null });
      await pg.evaluate(({ cues, style }) => window.setCaptions(cues, style), { cues, style: cfg.captions });
      await pg.evaluate(() => window.imagesReady());
      return n;
    }));

    if (stills) {
      const seekStill = (t) => {
        const frame = Math.max(0, Math.min(frames - 1, Math.floor(t * FPS)));
        return page.evaluate(([time, n]) => window.seek(time, n), [performance ? frame / FPS : t, (entry.firstFrame || 0) + frame]);
      };
      const saveStill = async (part) => {
        const file = build.output('still', `${sc.name}-${part}.png`);
        await page.screenshot({ path: file });
        build.written(file);
      };
      for (let i = 0; i < beats.length; i++) {
        // 最后一个 beat 允许画到 HOLD 里，静帧取场景末尾
        await seekStill(i + 1 === beats.length ? total - 0.05 : beats[i][1] - 0.02);
        await saveStill(`beat${i + 1}`);
      }
      if (!isCard) {
        await seekStill(beats[0][0] + (beats[0][1] - beats[0][0]) * 0.4);
        await saveStill('mid');
      }
      console.log(`${sc.name}: ${n} items, ${beats.length} stills`);
      continue;
    }

    const audio = isCard ? null : narrationFile(sc);
    if (!isCard && !audio) throw new Error(`缺少旁白音频 audio/${sc.name}.wav，先跑 wb tts`);
    const audioIn = isCard ? ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo'] : ['-i', audio];
    // 让补静音的音轨覆盖最后一帧，后续混音按最短流收尾时才能保留完整尾卡。
    const outputLimit = animation ? ['-t', String(frames / FPS), '-metadata', `comment=${tag}`] : ['-shortest'];
    if (!isCard) build.output('segment', `${sc.name}.mp4`);
    rendered.set(outMp4, outputStamp(outMp4));
    const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(FPS), '-i', '-',
      ...audioIn,
      '-filter_complex', `[1:a]adelay=${Math.round(LEAD * 1000)}|${Math.round(LEAD * 1000)},apad,aformat=sample_rates=48000:channel_layouts=stereo[a]`,
      '-map', '0:v', '-map', '[a]', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', String(FPS),
      '-c:a', 'aac', '-b:a', '192k', ...outputLimit, outMp4], { stdio: ['pipe', 'inherit', 'inherit'] });
    const r = await encodeFrames(pages, frames, ff, sc.name, firstFrame);
    firstFrame += frames;
    console.log(`\r${sc.name}: done ${frames} frames in ${r.seconds.toFixed(0)}s  (${total.toFixed(1)}s)`);
    build.written(outMp4, r.closed);
    encodes.push(r.closed);
  }
  await closeAll();
  await Promise.all(encodes);
  if (!stills) console.log(`出帧 ${((Date.now() - tAll) / 1000).toFixed(0)}s，${pages.length} 路并行`);

  // 拼 master：按 script 顺序（+ 片尾卡）取 out/ 里的分段；只渲染了部分场景时，只要其余分段还在就照样重拼，wb mix 即可出新成片
  if (!stills) {
    const names = script.map((sc) => sc.name).concat(wantCard ? ['99-brand'] : []);
    const all = names.map((n) => path.join(P.out, `${n}.mp4`));
    const missing = all.filter((f) => !fs.existsSync(f)).map((f) => path.basename(f));
    if (missing.length) {
      const message = `缺少分段 ${missing.join(', ')}，没拼 master；跑一次完整 wb render`;
      if (!only.length) throw new Error(message);
      console.log(message);
      return;
    }
    for (const [segment, previous] of rendered) verifyOutput(segment, previous, '分段');
    const list = build.output('concat');
    fs.writeFileSync(list, all.map((p) => `file '${p}'`).join('\n'));
    build.written(list);
    // 动图按首个视频帧计时，保留视频从零开始的时间戳和 AAC 的预卷包。
    const master = path.join(P.out, 'master.mp4');
    const previous = outputStamp(master);
    await run('ffmpeg', ['-y', '-loglevel', 'error', ...(animation ? ['-copyts'] : []), '-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', master]);
    verifyOutput(master, previous, '母版');
    console.log(`master: ${path.relative(process.cwd(), master)}（无 BGM，下一步 wb mix）`);
    if (cfg.captions.enabled) { const r = writeSrt(P.project); console.log(`字幕 ${r.count} 条 → ${path.basename(r.file)}`); }
  }
  build.commit();
}
main().catch((e) => { console.error(e); process.exit(1); });
