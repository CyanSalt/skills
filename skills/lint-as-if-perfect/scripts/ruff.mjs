import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {chmod, mkdir, mkdtempDisposable, readFile, rename, rm, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {setTimeout} from 'node:timers/promises';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {prepareRuntime} from './runtime.mjs';

const configFile = new URL('../assets/ruff.toml', import.meta.url);
const manifestFile = new URL('../assets/ruff-runtime.json', import.meta.url);
const digest = content => createHash('sha256').update(content).digest('hex');

export function ruleDocumentFilename(id) {
  return `${digest(JSON.stringify(id))}.md`;
}

function hasRuleDocumentation(rule) {
  return typeof rule?.name === 'string' && rule.name.length > 0
    && (rule.code === null || (typeof rule.code === 'string' && rule.code.length > 0))
    && typeof rule.explanation === 'string';
}

function execute(binary, arguments_, options = {}) {
  const environment = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('RUFF_')));
  const result = spawnSync(binary, arguments_, {encoding: 'utf8', shell: false, timeout: 120_000, env: environment,
    maxBuffer: 128 * 1024 * 1024, ...options});
  if (result.error) throw result.error;
  if (result.signal || ![0, 1].includes(result.status)) throw new Error(`Ruff failed (${result.status}): ${result.stderr || result.stdout}`);
  return result;
}

async function download(url, limit) {
  const response = await fetch(url, {signal: AbortSignal.timeout(90_000)});
  if (!response.ok) throw new Error(`Ruff download failed (${response.status}): ${url}`);
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > limit) throw new Error(`Ruff download exceeds ${limit} bytes: ${url}`);
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

async function readJson(file) {
  try {return JSON.parse(await readFile(file, 'utf8'));} catch (error) {
    if (error.code === 'ENOENT' || error instanceof SyntaxError) return;
    throw error;
  }
}

function platformKey() {
  const isMusl = process.platform === 'linux' && !process.report.getReport().header.glibcVersionRuntime;
  return `${process.platform}-${process.arch}${isMusl ? '-musl' : ''}`;
}

export function isStableRuffVersion(version, parse) {
  const parsed = typeof version === 'string' && version === version.trim() && parse(version);
  return Boolean(parsed && !parsed.pre && !parsed.dev && !parsed.local);
}

export async function prepareRuff(cache, noInstall) {
  const manifest = JSON.parse(await readFile(manifestFile, 'utf8'));
  const platform = platformKey();
  const tag = manifest.platforms[platform];
  if (!tag) throw new Error(`No Ruff wheel configured for ${platform}.`);
  const runtime = path.join(cache, 'ruff', digest(JSON.stringify(manifest)).slice(0, 24));
  const versions = await prepareRuntime(runtime, manifest.dependencies, noInstall);
  const {default: importDependency} = await import(pathToFileURL(path.join(runtime, 'runtime-loader.mjs')).href);
  const {unzipSync} = await importDependency('fflate');
  const {parse} = await importDependency('@renovatebot/pep440');
  const {diffLines} = await importDependency('diff');
  const resolutionFile = path.join(runtime, `resolved-${platform}.json`);
  async function ready(record) {
    if (!record || record.platform !== platform || !isStableRuffVersion(record.version, parse)
      || !/^[a-f\d]{64}$/u.test(record.archiveHash ?? '')) return false;
    const release = path.join(runtime, `${platform}-${record.version}-${record.archiveHash}`);
    try {
      if (digest(await readFile(path.join(release, process.platform === 'win32' ? 'ruff.exe' : 'ruff'))) !== record.binaryHash) return false;
      const rulesContent = await readFile(path.join(release, 'rules.json'));
      if (digest(rulesContent) !== record.rulesHash) return false;
      const rules = JSON.parse(rulesContent);
      if (!Array.isArray(rules) || rules.length !== Object.keys(record.documents ?? {}).length) return false;
      for (const rule of rules) {
        if (!hasRuleDocumentation(rule)) return false;
        const name = ruleDocumentFilename(rule.code ?? rule.name);
        if (digest(await readFile(path.join(release, 'rules', name))) !== record.documents[name]) return false;
      }
      return release;
    } catch (error) {
      if (error.code === 'ENOENT') return false;
      throw error;
    }
  }
  let record = await readJson(resolutionFile);
  let release;
  if (noInstall) {
    release = await ready(record);
    if (!release) throw new Error('Ruff binary or matching rule documentation is missing or invalid. Run without --no-install once.');
  } else {
    const metadata = JSON.parse(await download(manifest.metadataUrl, 16 * 1024 * 1024));
    const version = metadata.info?.version;
    if (!isStableRuffVersion(version, parse)) throw new Error('PyPI did not resolve a stable Ruff release.');
    const wheel = metadata.urls?.find(item => item.filename === `ruff-${version}-py3-none-${tag}.whl` && !item.yanked);
    if (!wheel || !/^[a-f\d]{64}$/u.test(wheel.digests?.sha256 ?? '')) throw new Error(`No verified Ruff wheel for ${platform} at ${version}.`);
    const lock = path.join(runtime, '.ruff-install-lock');
    const deadline = Date.now() + 180_000;
    while (true) {
      try {await mkdir(lock); break;} catch (error) {
        if (error.code !== 'EEXIST') throw error;
        if (Date.now() > deadline) throw new Error(`Ruff install lock timed out: ${lock}`, {cause: error});
        await setTimeout(250);
      }
    }
    await using lockCleanup = new AsyncDisposableStack();
    lockCleanup.defer(() => rm(lock, {recursive: true, force: true}));
    record = await readJson(resolutionFile);
    release = record?.version === version && record?.archiveHash === wheel.digests.sha256 ? await ready(record) : false;
    if (!release) {
      const archive = await download(wheel.url, 64 * 1024 * 1024);
      if (digest(archive) !== wheel.digests.sha256) throw new Error('Ruff wheel checksum mismatch.');
      const entryName = `ruff-${version}.data/scripts/${process.platform === 'win32' ? 'ruff.exe' : 'ruff'}`;
      // Extract only the executable; package code and archive paths never reach the filesystem.
      const entries = unzipSync(archive, {filter: entry => entry.name === entryName && entry.originalSize <= 128 * 1024 * 1024});
      const binaryContent = entries[entryName];
      if (!binaryContent?.length) throw new Error('Ruff wheel has no executable.');
      await using staging = await mkdtempDisposable(path.join(runtime, '.ruff-stage-'));
      const binary = path.join(staging.path, process.platform === 'win32' ? 'ruff.exe' : 'ruff');
      await writeFile(binary, binaryContent);
      await chmod(binary, 0o755);
      if (execute(binary, ['--version']).stdout.trim() !== `ruff ${version}`) throw new Error('Ruff executable version differs from metadata.');
      const rulesOutput = execute(binary, ['rule', '--all', '--output-format', 'json']).stdout;
      const rules = JSON.parse(rulesOutput);
      if (!Array.isArray(rules) || rules.length === 0) throw new Error('Ruff returned no rule metadata.');
      await writeFile(path.join(staging.path, 'rules.json'), rulesOutput);
      await mkdir(path.join(staging.path, 'rules'));
      const documents = {};
      for (const rule of rules) {
        if (!hasRuleDocumentation(rule)) throw new Error('Invalid Ruff rule metadata.');
        const id = rule.code ?? rule.name;
        const content = `# ${id}: ${rule.name}\n\n${rule.explanation}\n`;
        const name = ruleDocumentFilename(id);
        await writeFile(path.join(staging.path, 'rules', name), content);
        documents[name] = digest(content);
      }
      record = {platform, version, archiveHash: wheel.digests.sha256, binaryHash: digest(binaryContent),
        rulesHash: digest(rulesOutput), documents};
      release = path.join(runtime, `${platform}-${version}-${record.archiveHash}`);
      // Invalid cached releases are replaced only while holding this runtime's installation lock.
      await rm(release, {recursive: true, force: true});
      await rename(staging.path, release);
    }
    await using publication = await mkdtempDisposable(path.join(runtime, '.ruff-resolution-'));
    const recordFile = path.join(publication.path, 'resolved.json');
    await writeFile(recordFile, JSON.stringify(record));
    await rename(recordFile, resolutionFile);
  }
  const rulesContent = await readFile(path.join(release, 'rules.json'), 'utf8');
  const rules = new Map(JSON.parse(rulesContent).map(rule => [rule.code ?? rule.name, rule]));
  return {binary: path.join(release, process.platform === 'win32' ? 'ruff.exe' : 'ruff'), release, rules, diffLines,
    versions: {...versions, ruff: record.version}, cache: path.join(runtime, 'results')};
}

function offsetAt(source, location) {
  const lines = source.split('\n');
  const before = lines.slice(0, location.row - 1).join('\n');
  const prefix = [...(lines[location.row - 1] ?? '')].slice(0, location.column - 1).join('');
  return before.length + (location.row > 1 ? 1 : 0) + prefix.length;
}

function replacement(source, edits) {
  const changes = edits.map(edit => ({start: offsetAt(source, edit.location), end: offsetAt(source, edit.end_location), text: edit.content}));
  const start = Math.min(...changes.map(edit => edit.start));
  const end = Math.max(...changes.map(edit => edit.end));
  let text = source.slice(start, end);
  const ordered = changes.toSorted((a, b) => b.start - a.start);
  for (const edit of ordered) text = text.slice(0, edit.start - start) + edit.text + text.slice(edit.end - start);
  return {range: [start, end], text};
}

export async function lintPython(files, cwd, runtime, options, cacheLabel) {
  const reports = [];
  for (const file of files) {
    const original = await readFile(file, 'utf8');
    let source = original;
    const arguments_ = ['check', '--config', fileURLToPath(configFile), '--ignore-noqa', '--no-respect-gitignore', '--no-force-exclude',
      '--target-version', options['python-version'] ?? 'py311', '--cache-dir', path.join(runtime.cache, cacheLabel),
      '--stdin-filename', file];
    if (options['no-cache']) arguments_.push('--no-cache');
    if (options.fix) source = execute(runtime.binary, [...arguments_, '--fix-only', '--no-unsafe-fixes', '-'], {cwd, input: source}).stdout;
    const diagnostics = JSON.parse(execute(runtime.binary, [...arguments_, '--no-fix', '--output-format', 'json', '-'], {cwd, input: source}).stdout);
    if (!Array.isArray(diagnostics)) throw new TypeError('Ruff returned invalid diagnostics.');
    const messages = diagnostics.map(item => {
      const rule = runtime.rules.get(item.code ?? item.name);
      const isFatal = item.name === 'invalid-syntax' || item.code === 'E902';
      const fix = item.fix?.edits?.length ? replacement(source, item.fix.edits) : undefined;
      return {engine: 'ruff', ruleId: isFatal ? null : `ruff/${item.code ?? item.name}`, messageId: item.name, message: item.message,
        severity: item.severity === 'warning' ? 1 : 2, fatal: isFatal, line: item.location.row, column: item.location.column,
        endLine: item.end_location.row, endColumn: item.end_location.column,
        category: rule?.category, preview: rule?.preview,
        ...(item.url && {documentationUrl: item.url}),
        ...(rule && {documentationPath: path.join(runtime.release, 'rules', ruleDocumentFilename(rule.code ?? rule.name))}),
        ...(fix && {ruffFix: item.fix, ...(item.fix.applicability === 'safe' ? {fix} :
          {suggestions: [{desc: `${item.fix.message} (${item.fix.applicability}; review required)`, fix}]})}),
      };
    });
    const fatalErrorCount = messages.filter(message => message.fatal).length;
    if (options.fix && !options['dry-run'] && !fatalErrorCount && source !== original) {
      if (await readFile(file, 'utf8') !== original) throw new Error(`Source changed during Ruff repair: ${file}`);
      await writeFile(file, source);
    }
    reports.push({filePath: file, messages, fatalErrorCount,
      ...(options['dry-run'] && source !== original && {output: source})});
  }
  return reports;
}
