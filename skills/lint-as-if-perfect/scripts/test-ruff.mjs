#!/usr/bin/env node
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempDisposable, mkdir, readFile, writeFile, realpath, readdir, rm} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {test} from 'node:test';
import {isStableRuffVersion, ruleDocumentFilename} from './ruff.mjs';

const script = fileURLToPath(new URL('lint.mjs', import.meta.url));
await using temporary = await mkdtempDisposable(path.join(os.tmpdir(), 'lint-ruff-tests-'));
const root = await realpath(temporary.path);
process.env.UNICORN_LINT_CACHE ??= path.join(root, 'cache');
const project = path.join(root, 'project');
await mkdir(project);
const source = 'import unavailable_business_dependency\n\ndef first(items=[]):\n    return list(items)[0]\n';
await writeFile(path.join(project, 'sample.py'), source);
function execute(args, env = process.env) {
  const result = spawnSync(process.execPath, [script, '--cwd', project, '--format', 'json', ...args],
    {encoding: 'utf8', env, timeout: 240_000, maxBuffer: 32 * 1024 * 1024});
  if (result.error) throw result.error;
  return result;
}
function resultOf(args, status) {
  const result = execute(args);
  assert.equal(result.status, status, `${result.stderr}\n${result.stdout}`);
  return JSON.parse(result.stdout);
}
const findings = output => output.files.flatMap(file => file.messages);
await test('Rule document filenames are stable and portable for opaque identifiers', () => {
  const ids = ['F401', 'f401', '../Group\\Rule:检查', 'CON', 'x'.repeat(300)];
  const filenames = ids.map(ruleDocumentFilename);
  assert.deepEqual(ids.map(ruleDocumentFilename), filenames);
  assert.equal(new Set(filenames.map(name => name.toLowerCase())).size, ids.length);
  for (const filename of filenames) {
    assert.equal(path.posix.basename(filename), filename);
    assert.equal(path.win32.basename(filename), filename);
    assert.ok(filename.endsWith('.md') && filename.length < 255);
  }
});
let first;
await test('Python prepares only its isolated runtime and emits version-matched rule metadata', async () => {
  first = resultOf(['--', 'sample.py'], 1);
  assert.deepEqual(first.profiles, ['python']);
  assert.equal(first.pythonVersion, 'py311');
  const release = path.dirname(first.repair.ruffRulesDocumentationPath);
  const loader = pathToFileURL(path.join(release, '..', 'runtime-loader.mjs'));
  const {default: importDependency} = await import(loader.href);
  const {parse} = await importDependency('@renovatebot/pep440');
  assert.ok(isStableRuffVersion(first.versions.ruff, parse));
  assert.equal(isStableRuffVersion('1.2.3.post1', parse), true);
  for (const version of ['1.2.3rc1', '1.2.3.dev0', '1.2.3+local', '../1.2.3', undefined]) {
    assert.equal(isStableRuffVersion(version, parse), false, String(version));
  }
  assert.equal(first.versions.eslint, undefined);
  const rules = JSON.parse(await readFile(path.join(first.repair.ruffRulesDocumentationPath, '..', 'rules.json'), 'utf8'));
  for (const message of findings(first)) {
    assert.equal(message.engine, 'ruff');
    const rule = rules.find(item => `ruff/${item.code ?? item.name}` === message.ruleId);
    assert.ok(rule?.explanation.trim(), message.ruleId);
    assert.ok((await readFile(message.documentationPath, 'utf8')).includes(rule.explanation.trim()), message.ruleId);
    assert.ok(message.documentationUrl);
    assert.ok(['correctness', 'suspicious', 'security', 'performance', 'complexity'].includes(message.category));
  }
  assert.equal(await readFile(path.join(project, 'sample.py'), 'utf8'), source);
});
await test('Selected categories identify correctness, security, performance and simplification risks', async () => {
  const name = 'risks.py';
  await writeFile(path.join(project, name), 'import pickle\n\ndef first(items=[]):\n    if missing_name:\n        return True\n    else:\n        return False\n\ndef load(data):\n    return pickle.loads(data)\n\ndef head(items):\n    return list(items)[0]\n');
  const output = resultOf(['--no-install', '--', name], 1);
  const categories = new Set(findings(output).map(message => message.category));
  for (const category of ['correctness', 'suspicious', 'security', 'performance', 'complexity']) assert.ok(categories.has(category), JSON.stringify(findings(output)));
  assert.ok(findings(output).some(message => message.ruleId === 'ruff/RUF015'));
  assert.ok(findings(output).some(message => message.preview));
});
await test('Style, naming, formatting and arbitrary restrictions stay out of the audit', async () => {
  await writeFile(path.join(project, 'OddName.py'), "def camelCase():\n return '" + 'a'.repeat(160) + "'\n\nprint(camelCase())\nassert True\n");
  const output = resultOf(['--no-install', '--', 'OddName.py'], 0);
  assert.equal(output.summary.total, 0);
});
await test('Standalone files and stubs ignore broken project configuration and suppression directives', async () => {
  await writeFile(path.join(project, 'ruff.toml'), 'not valid toml !!!');
  await writeFile(path.join(project, 'pyproject.toml'), 'not valid toml !!!');
  await writeFile(path.join(project, 'suppressed.py'), '# ruff: noqa\n# ruff: disable[F401]\nimport unavailable_business_dependency  # noqa: F401\n');
  await writeFile(path.join(project, 'sample.pyi'), 'from unavailable_business_dependency import Thing\ndef f(value: Thing) -> Missing: ...\n');
  const output = resultOf(['--no-install', '--', 'suppressed.py', 'sample.pyi'], 1);
  assert.ok(findings(output).some(message => message.ruleId === 'ruff/F401'));
  assert.ok(findings(output).some(message => message.ruleId === 'ruff/F821'));
  await rm(path.join(project, 'ruff.toml'));
  await rm(path.join(project, 'pyproject.toml'));
});
await test('Ruff environment overrides cannot hide findings or redirect output', async () => {
  const outputFile = path.join(root, 'redirected.json');
  const result = execute(['--no-install', '--', 'sample.py'], {...process.env,
    RUFF_OUTPUT_FILE: outputFile, RUFF_OUTPUT_FORMAT: 'text', RUFF_NO_CACHE: 'true'});
  assert.equal(result.status, 1, result.stderr);
  assert.ok(findings(JSON.parse(result.stdout)).some(message => message.ruleId === 'ruff/F401'));
  assert.ok(!(await readdir(root)).includes('redirected.json'));
});
await test('Safe fixes preview without writes; unsafe multi-edit repairs stay review-only', async () => {
  const output = resultOf(['--no-install', '--', 'sample.py'], 1);
  const messages = findings(output);
  assert.ok(messages.find(message => message.ruleId === 'ruff/F401').fix);
  const mutable = messages.find(message => message.ruleId === 'ruff/B006');
  assert.equal(mutable.fix, undefined);
  assert.equal(mutable.ruffFix.applicability, 'unsafe');
  assert.equal(mutable.ruffFix.edits.length, 2);
  assert.equal(mutable.suggestions.length, 1);
  const preview = resultOf(['--no-install', '--fix', '--dry-run', '--', 'sample.py'], 1);
  assert.equal(preview.repair.mode, 'preview');
  assert.ok(!preview.files[0].output.includes('import unavailable'));
  assert.ok(preview.files[0].output.includes('items=[]'));
  assert.equal(await readFile(path.join(project, 'sample.py'), 'utf8'), source);
  const applied = resultOf(['--no-install', '--fix', '--', 'sample.py'], 1);
  assert.equal(applied.repair.mode, 'applied');
  assert.equal(await readFile(path.join(project, 'sample.py'), 'utf8'), preview.files[0].output);
  assert.ok(findings(applied).some(message => message.ruleId === 'ruff/B006'));
  await writeFile(path.join(project, 'sample.py'), source);
});
await test('Native Unicode and CRLF positions convert to applicable UTF-16 suggestion ranges', async () => {
  const name = 'unicode.py';
  const content = 'def f(items):\r\n    label = "😀汉字"; return list(items)[0]\r\n';
  await writeFile(path.join(project, name), content);
  const output = resultOf(['--no-install', '--', name], 1);
  const message = findings(output).find(item => item.ruleId === 'ruff/RUF015');
  const fix = message.suggestions[0].fix;
  assert.equal(content.slice(...fix.range), 'list(items)[0]');
  const changed = content.slice(0, fix.range[0]) + fix.text + content.slice(fix.range[1]);
  assert.ok(changed.includes('return next(iter(items))'));
  await writeFile(path.join(project, name), changed);
  assert.ok(!findings(resultOf(['--no-install', '--', name], 1)).some(item => item.ruleId === 'ruff/RUF015'));
});
await test('Snapshot comparison preserves existing findings and identifies new findings', async () => {
  const snapshot = path.join(root, 'snapshot');
  resultOf(['--snapshot', snapshot, '--', 'sample.py'], 0);
  assert.equal(resultOf(['--baseline', snapshot, '--no-install', '--', 'sample.py'], 0).summary.new, 0);
  await writeFile(path.join(project, 'sample.py'), `${source}\ndef extra():\n    return missing_name\n`);
  const output = resultOf(['--baseline', snapshot, '--no-install', '--', 'sample.py'], 1);
  assert.ok(output.summary.existing > 0);
  assert.ok(findings(output).some(message => message.ruleId === 'ruff/F821' && message.status === 'new'));
  const preview = resultOf(['--baseline', snapshot, '--no-install', '--fix', '--dry-run', '--', 'sample.py'], 1);
  assert.ok(preview.repair.fixedFiles.length);
  const mismatched = execute(['--baseline', snapshot, '--python-version', 'py39', '--no-install', '--', 'sample.py']);
  assert.equal(mismatched.status, 2);
  assert.match(mismatched.stderr, /configuration differs/u);
  await writeFile(path.join(project, 'sample.py'), source);
});
await test('Current and baseline parse failures block every selected source write', async () => {
  const name = 'broken.py';
  await writeFile(path.join(project, name), 'def broken(:\n');
  const snapshot = path.join(root, 'broken-snapshot');
  resultOf(['--snapshot', snapshot, '--', name], 0);
  const broken = resultOf(['--no-install', '--fix', '--', name, 'sample.py'], 2);
  assert.equal(broken.repair.blocked, true);
  assert.ok(findings(broken).some(message => message.fatal && message.status === 'unknown'));
  assert.equal(await readFile(path.join(project, 'sample.py'), 'utf8'), source);
  await writeFile(path.join(project, name), source);
  const baseline = resultOf(['--baseline', snapshot, '--no-install', '--fix', '--', name], 2);
  assert.equal(baseline.repair.blocked, true);
  assert.ok(baseline.files[0].baselineErrors.length);
  assert.equal(await readFile(path.join(project, name), 'utf8'), source);
});
await test('Compatibility target is explicit, reported, and validated without project inference', async () => {
  await writeFile(path.join(project, 'target.py'), 'from typing import List\ndef f(items: List[int]) -> List[int]:\n    return items\n');
  const older = resultOf(['--python-version', 'py38', '--no-install', '--', 'target.py'], 0);
  assert.equal(older.pythonVersion, 'py38');
  const newer = resultOf(['--python-version', 'py311', '--no-install', '--', 'target.py'], 1);
  assert.ok(findings(newer).some(message => message.ruleId === 'ruff/UP006'));
  assert.equal(execute(['--python-version', 'invalid', '--', 'target.py']).status, 2);
});
await test('Git ignore filtering, changed selection, new files and renames preserve the index', async () => {
  function git(...args) {
    const result = spawnSync('git', ['-C', project, ...args], {encoding: 'utf8'});
    assert.equal(result.status, 0, result.stderr);
    return result.stdout;
  }
  git('init', '--quiet');
  await writeFile(path.join(project, '.gitignore'), 'ignored.py\ntracked.py\n');
  await writeFile(path.join(project, 'ignored.py'), source);
  await writeFile(path.join(project, 'tracked.py'), source);
  git('add', '--', 'sample.py', '.gitignore');
  git('add', '-f', '--', 'tracked.py');
  git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '--quiet', '-m', 'Baseline');
  const ignored = resultOf(['--no-install', '--', 'ignored.py', 'tracked.py'], 1);
  assert.equal(ignored.files.length, 1);
  assert.equal(ignored.selection.ignoredFiles.length, 1);
  const noCheck = execute(['--snapshot', path.join(root, 'ignored-snapshot'), '--', 'ignored.py'], {...process.env, UNICORN_LINT_CACHE: path.join(root, 'absent-cache')});
  assert.equal(noCheck.status, 0);
  assert.equal(JSON.parse(noCheck.stdout).checked, false);
  await writeFile(path.join(project, 'added.py'), source);
  const index = git('diff', '--cached', '--raw');
  const changed = resultOf(['--base', 'HEAD', '--changed', '--no-install', '--', 'sample.py', 'added.py', 'ignored.py'], 1);
  assert.equal(changed.files.length, 1);
  assert.ok(findings(changed).every(message => message.status === 'new'));
  const old = path.join(project, 'sample.py');
  const renamed = path.join(project, 'renamed.py');
  const {rename} = await import('node:fs/promises');
  await rename(old, renamed);
  git('add', '--', 'sample.py', 'renamed.py');
  const staged = git('diff', '--cached', '--raw');
  const output = resultOf(['--base', 'HEAD', '--no-install', '--', 'renamed.py'], 0);
  assert.ok(findings(output).every(message => message.status === 'existing'));
  assert.equal(git('diff', '--cached', '--raw'), staged);
  assert.equal(index, '');
});
await test('Python and ESLint mixed batches match separate engine results', async () => {
  await writeFile(path.join(project, 'mixed.js'), 'export function f(value) { return value.indexOf("x") !== -1; }\n');
  const mixed = resultOf(['--', 'mixed.js', 'renamed.py'], 1);
  const python = resultOf(['--no-install', '--', 'renamed.py'], 1);
  const javascript = resultOf(['--no-install', '--', 'mixed.js'], 1);
  assert.deepEqual(mixed.files.find(file => file.filePath.endsWith('renamed.py')).messages, python.files[0].messages);
  assert.deepEqual(mixed.files.find(file => file.filePath.endsWith('mixed.js')).messages, javascript.files[0].messages);
  assert.ok(mixed.versions.eslint);
  assert.ok(mixed.versions.ruff);
});
await test('Offline reuse detects missing or corrupt resources and leaves no temporary directories', async () => {
  const missing = execute(['--no-install', '--', 'renamed.py'], {...process.env, UNICORN_LINT_CACHE: path.join(root, 'missing-cache')});
  assert.equal(missing.status, 2);
  const document = findings(first)[0].documentationPath;
  const content = await readFile(document, 'utf8');
  try {
    await writeFile(document, 'corrupt');
    const corrupt = execute(['--no-install', '--', 'renamed.py']);
    assert.equal(corrupt.status, 2);
    assert.match(corrupt.stderr, /missing or invalid/u);
  } finally {
    await writeFile(document, content);
  }
  const release = path.dirname(path.dirname(document));
  const runtime = path.dirname(release);
  assert.ok((await readdir(runtime)).every(name => !/^\.(?:ruff-|loader-)/u.test(name)));
  assert.ok((await readdir(release)).every(name => !name.startsWith('baseline-')));
  resultOf(['--no-install', '--', 'renamed.py'], 1);
});
