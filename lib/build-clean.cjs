// 标准渲染的清理凭据。只登记这次实际写出的文件，绝不扫描目录认领旧产物。
const fs = require('node:fs');
const path = require('node:path');
const { createHash, createHmac, randomBytes, randomUUID } = require('node:crypto');

const stat = (file) => fs.lstatSync(file, { bigint: true, throwIfNoEntry: false });
const fold = (name) => name.normalize('NFC').toUpperCase();
const reserved = new Set(['99-BRAND.MP4', 'MASTER.MP4', 'FINAL.MP4']);
const validScene = (name) => typeof name === 'string' && name.length && name === name.trim() &&
  !/[\\/:*?"'<>|\x00-\x1f]|\.$|^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)/i.test(name);

// 从根向下检查，包含 work 以上的父目录及 Windows 目录联接。允许尚未创建的目录。
function directory(dir) {
  const parent = path.dirname(dir);
  if (parent !== dir && !directory(parent)) return;
  const s = stat(dir);
  if (s && !s.isDirectory()) throw new Error(`拒绝链接或非目录：${dir}`);
  return s;
}

function regular(file) {
  const s = stat(file);
  if (s && (!s.isFile() || s.nlink !== 1n)) throw new Error(`拒绝链接或非普通文件：${file}`);
  return s;
}

function identity(dir) {
  const s = directory(dir);
  return `${fs.realpathSync.native(dir)}:${s.dev}:${s.ino}`;
}

function stamp(file) {
  const s = regular(file);
  return s && `${s.dev}:${s.ino}:${s.size}:${s.mtimeNs}:${s.ctimeNs}`;
}

// 上一轮同名成片可能仍在。写入前后比较文件身份和纳秒时间，允许重新渲染出完全相同的内容。
function outputStamp(file) {
  directory(path.dirname(file));
  return stamp(file) || '';
}

function verifyOutput(file, previous, label) {
  const current = outputStamp(file);
  if (!current || !regular(file).size) throw new Error(`未找到${label}或文件为空，保留中间文件 ${file}`);
  if (previous === current) throw new Error(`${label}未更新，保留中间文件 ${file}`);
}

// 分段可能很大，逐块读取。
function digest(file) {
  const hash = createHash('sha256');
  const buf = Buffer.allocUnsafe(256 * 1024);
  const fd = fs.openSync(file, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0));
  try {
    let n;
    while ((n = fs.readSync(fd, buf, 0, buf.length, null))) hash.update(buf.subarray(0, n));
    return hash.digest('hex');
  } finally { fs.closeSync(fd); }
}

// 清单不提供路径。每种类型只接受渲染器自己的文件名，目录固定。
function destination(P, kind, name) {
  if (typeof name === 'string') {
    if (kind === 'still' && validScene(/^(.*)-(?:mid|beat[1-9]\d*)\.png$/.exec(name)?.[1])) return path.join(P.frames, name);
    if (kind === 'segment' && validScene(/^(.*)\.mp4$/.exec(name)?.[1]) && !reserved.has(fold(name))) return path.join(P.out, name);
    if (kind === 'concat' && (name === 'list.txt' || /^\.wb-concat-[0-9a-f-]{36}\.txt$/.test(name))) return path.join(P.out, name);
  }
  throw new Error(`非法清理项：${kind} ${name}`);
}

function loadRecords(P) {
  const project = identity(P.project);
  const manifest = path.join(P.build, '.wb-build-clean.json');
  const secret = path.join(P.build, '.wb-build-clean.key');
  const previous = stamp(manifest);
  const files = new Map();
  // 独立密钥防止单改清单就能添加一条带正确摘要的删除指令。
  let key = regular(secret) && fs.readFileSync(secret);
  const sign = (data) => createHmac('sha256', key).update(JSON.stringify(data)).digest('hex');
  if (key && key.length !== 32) throw new Error(`清理密钥无效：${secret}`);
  if (previous) {
    const { mac, ...data } = JSON.parse(fs.readFileSync(manifest, 'utf8'));
    if (!key || mac !== sign(data) || data.version !== 1 || data.project !== project ||
        data.work !== identity(P.build) || !Array.isArray(data.files)) {
      throw new Error(`清理记录校验失败或不属于当前工程：${manifest}`);
    }
    for (const entry of data.files) {
      const file = destination(P, entry.kind, entry.name);
      if (files.has(file) || typeof entry.stamp !== 'string' || !/^[a-f0-9]{64}$/.test(entry.sha256)) throw new Error(`清理记录无效：${manifest}`);
      files.set(file, entry);
    }
  }

  function save() {
    const data = { version: 1, project, work: identity(P.build), files: [...files.values()] };
    const exclusive = { flag: 'wx', mode: 0o600 };
    if (stamp(manifest) !== previous) throw new Error(`清理记录已变动：${manifest}`);
    if (!key) {
      key = randomBytes(32);
      fs.writeFileSync(secret, key, exclusive);
    }
    const tmp = `${manifest}.${randomUUID()}`;
    fs.writeFileSync(tmp, JSON.stringify({ ...data, mac: sign(data) }), exclusive);
    fs.renameSync(tmp, manifest);
  }
  return { files, save };
}

function unchanged(file, entry) {
  return entry && stamp(file) === entry.stamp && digest(file) === entry.sha256 && stamp(file) === entry.stamp;
}

function openBuild(P, { cleanMode, stills }) {
  directory(P.scenes);
  regular(P.script);
  const script = JSON.parse(fs.readFileSync(P.script, 'utf8'));
  if (!Array.isArray(script) || !script.length || !script.every((sc) => validScene(sc?.name))) {
    throw new Error(`场景表为空或场景名不安全：${P.script}`);
  }
  const keep = new Set(script.map((sc) => fold(`${sc.name}.mp4`)));
  directory(P.frames);
  directory(P.out);
  const { files, save } = loadRecords(P);

  function clean() {
    const remove = new Map();
    const before = files.size;
    for (const [file, entry] of files) {
      if (entry.kind === 'segment' && keep.has(fold(entry.name))) continue;
      if (unchanged(file, entry)) remove.set(file, entry.stamp);
      // 已消失或被改过的文件也撤销凭据，之后即使放回同名文件也不清。
      files.delete(file);
    }
    // 先撤销清理凭据。若记录写回失败，不动任何产物。
    if (files.size !== before) save();
    let removed = 0;
    for (const [file, expected] of remove) {
      directory(path.dirname(file));
      if (stamp(file) !== expected) continue;
      fs.unlinkSync(file);
      removed++;
    }
    console.log(removed ? `清理中间产物：${removed} 个文件` : '没有要清的中间产物');
  }

  // 定向重拼也会读取未重渲的缓存，但不能把它们加入本次生成记录。
  if (!cleanMode && !stills) {
    for (const name of [...script.map((sc) => sc.name), '99-brand', 'master']) regular(path.join(P.out, `${name}.mp4`));
  }
  const pending = new Map();
  function output(kind, name) {
    if (kind === 'concat') {
      directory(P.out);
      regular(path.join(P.out, 'master.mp4'));
      const list = path.join(P.out, 'list.txt');
      // 遇到用户的 list.txt 或失败现场，另写本次拼接清单。
      name = regular(list) && !unchanged(list, files.get(list)) ? `.wb-concat-${randomUUID()}.txt` : 'list.txt';
    }
    if (kind === 'segment' && reserved.has(fold(name))) return path.join(P.out, name);
    const file = destination(P, kind, name);
    directory(path.dirname(file));
    pending.set(file, { kind, name, before: stamp(file) });
    return file;
  }

  // 各文件写完立即记下身份。后续场景或拼接期间被人修改的文件不能算作本次输出。
  function written(file, closed) {
    const entry = pending.get(file);
    if (!entry) return;
    const capture = () => { entry.stamp = stamp(file); };
    if (closed) closed.then(capture).catch(() => pending.delete(file)); // 编码失败仍由 render 等待原 promise 处理
    else capture();
  }

  // 截图、所有编码、拼接和字幕都成功后才一次性提交。失败或缺段不更新旧记录。
  function commit() {
    if (!pending.size) return;
    directory(P.frames);
    directory(P.out);
    for (const [file, entry] of pending) {
      const { kind, name, before, stamp: captured } = entry;
      if (!captured || captured === before || stamp(file) !== captured) continue;
      const sha256 = digest(file);
      if (stamp(file) === captured) files.set(file, { kind, name, stamp: captured, sha256 });
    }
    save();
  }

  return { script, clean, output, written, commit };
}

module.exports = { openBuild, outputStamp, verifyOutput };
