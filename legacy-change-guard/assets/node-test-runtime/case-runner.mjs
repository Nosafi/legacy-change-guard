import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const RealDate = Date;
const startedAt = new RealDate().toISOString();
const startedClock = performance.now();
const caseFile = process.env.LCG_CASE_FILE;
const resultFile = process.env.LCG_CASE_RESULT_PATH;
const caseDefinition = JSON.parse(fs.readFileSync(caseFile, 'utf8'));
const controls = caseDefinition.controls;

function pointer(token) {
  return String(token).replaceAll('~', '~0').replaceAll('/', '~1');
}

function unsupported(type) {
  const error = new Error(`Unsupported observation value: ${type}`);
  error.code = 'LCG_UNSUPPORTED_VALUE';
  return error;
}

function normalizeValue(value, ancestors = [], currentPath = '') {
  if (value === undefined) return {$lcg: 'undefined'};
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return value;
  if (typeof value === 'number') {
    if (Number.isNaN(value)) return {$lcg: 'number', value: 'NaN'};
    if (value === Infinity) return {$lcg: 'number', value: 'Infinity'};
    if (value === -Infinity) return {$lcg: 'number', value: '-Infinity'};
    if (Object.is(value, -0)) return {$lcg: 'number', value: '-0'};
    return value;
  }
  if (typeof value === 'bigint') return {$lcg: 'bigint', value: value.toString()};
  if (typeof value === 'function' || typeof value === 'symbol') throw unsupported(typeof value);
  const circular = ancestors.find(entry => entry.value === value);
  if (circular) return {$lcg: 'circular', path: circular.path};
  const nextAncestors = [...ancestors, {value, path: currentPath}];
  if (value instanceof RealDate) {
    const timestamp = RealDate.prototype.getTime.call(value);
    return {$lcg: 'date', value: Number.isNaN(timestamp) ? 'Invalid Date' : new RealDate(timestamp).toISOString()};
  }
  if (value instanceof Error) {
    const properties = {};
    for (const key of Object.keys(value).sort()) {
      if (!['name', 'message', 'code', 'cause', 'stack'].includes(key)) {
        properties[key] = normalizeValue(value[key], nextAncestors, `${currentPath}/properties/${pointer(key)}`);
      }
    }
    return {
      $lcg: 'error',
      name: value.name,
      message: value.message,
      code: value.code === undefined ? null : normalizeValue(value.code, nextAncestors, `${currentPath}/code`),
      properties,
      cause: value.cause === undefined || value.cause === null
        ? null
        : normalizeValue(value.cause, nextAncestors, `${currentPath}/cause`),
    };
  }
  if (Buffer.isBuffer(value) || value instanceof Uint8Array) {
    return {$lcg: 'bytes', encoding: 'base64', value: Buffer.from(value).toString('base64')};
  }
  if (Array.isArray(value)) {
    return value.map((item, index) => {
      if (!(index in value)) return {$lcg: 'hole'};
      return normalizeValue(item, nextAncestors, `${currentPath}/${index}`);
    });
  }
  const prototype = Object.getPrototypeOf(value);
  if (prototype !== Object.prototype && prototype !== null) throw unsupported(value.constructor?.name || 'class instance');
  if (Object.hasOwn(value, '$lcg')) {
    return {
      $lcg: 'object',
      entries: Object.keys(value).sort().map(key => [
        key,
        normalizeValue(value[key], nextAncestors, `${currentPath}/${pointer(key)}`),
      ]),
    };
  }
  const normalized = {};
  for (const key of Object.keys(value).sort()) {
    normalized[key] = normalizeValue(value[key], nextAncestors, `${currentPath}/${pointer(key)}`);
  }
  return normalized;
}

function restoreValue(value) {
  if (value === null || typeof value !== 'object') return value;
  if (Array.isArray(value)) return value.map(restoreValue);
  if (Object.hasOwn(value, '$lcg')) {
    switch (value.$lcg) {
      case 'undefined': return undefined;
      case 'hole': return undefined;
      case 'number':
        if (value.value === 'NaN') return NaN;
        if (value.value === 'Infinity') return Infinity;
        if (value.value === '-Infinity') return -Infinity;
        if (value.value === '-0') return -0;
        break;
      case 'bigint': return BigInt(value.value);
      case 'date': return new RealDate(value.value);
      case 'bytes': return Buffer.from(value.value, 'base64');
      case 'object': return Object.fromEntries(value.entries.map(([key, item]) => [key, restoreValue(item)]));
      case 'error': {
        const error = new Error(value.message);
        error.name = value.name;
        if (value.code !== null) error.code = restoreValue(value.code);
        Object.assign(error, restoreValue(value.properties));
        if (value.cause) error.cause = restoreValue(value.cause);
        return error;
      }
      default: throw unsupported(`input tag ${value.$lcg}`);
    }
  }
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, restoreValue(item)]));
}

function captureStream(original, sink, chunk, encoding, callback) {
  if (typeof encoding === 'function') callback = encoding;
  sink.value += Buffer.isBuffer(chunk) ? chunk.toString('utf8') : String(chunk);
  if (typeof callback === 'function') queueMicrotask(callback);
  return true;
}

let stdout = {value: ''};
let stderr = {value: ''};
const originalStdout = process.stdout.write;
const originalStderr = process.stderr.write;
const originalRandom = Math.random;
const originalFetch = globalThis.fetch;
let record;

try {
  process.stdout.write = function(chunk, encoding, callback) {
    return captureStream(originalStdout, stdout, chunk, encoding, callback);
  };
  process.stderr.write = function(chunk, encoding, callback) {
    return captureStream(originalStderr, stderr, chunk, encoding, callback);
  };
  if (typeof controls.random_seed === 'number') {
    let state = controls.random_seed >>> 0;
    Math.random = function() {
      state += 0x6D2B79F5;
      let value = state;
      value = Math.imul(value ^ value >>> 15, value | 1);
      value ^= value + Math.imul(value ^ value >>> 7, value | 61);
      return ((value ^ value >>> 14) >>> 0) / 4294967296;
    };
  }
  if (typeof controls.fake_time === 'string') {
    const fixed = RealDate.parse(controls.fake_time);
    if (Number.isNaN(fixed)) throw new Error(`Invalid fake_time: ${controls.fake_time}`);
    function FakeDate(...args) {
      if (!new.target) return new RealDate(fixed).toString();
      return args.length ? new RealDate(...args) : new RealDate(fixed);
    }
    FakeDate.prototype = RealDate.prototype;
    Object.setPrototypeOf(FakeDate, RealDate);
    FakeDate.now = () => fixed;
    globalThis.Date = FakeDate;
  }
  if (controls.network?.mode === 'deny') {
    globalThis.fetch = async function() {
      const error = new Error('Real network requests are forbidden by legacy-change-guard');
      error.code = 'LCG_NETWORK_BLOCKED';
      throw error;
    };
  }

  const target = caseDefinition.target;
  const modulePath = path.resolve(process.cwd(), target.module);
  const namespace = await import(pathToFileURL(modulePath).href);
  let callable = namespace[target.export];
  if (callable === undefined && namespace.default && typeof namespace.default === 'object') {
    callable = namespace.default[target.export];
  }
  if (target.kind !== 'function' || typeof callable !== 'function') {
    throw new Error(`Export ${target.export} is not a supported function`);
  }
  const args = (target.args || []).map(restoreValue);
  let outcome;
  let returned;
  try {
    returned = callable(...args);
  } catch (error) {
    outcome = {type: 'throw', value: normalizeValue(error)};
  }
  if (outcome === undefined) {
    if (returned && typeof returned.then === 'function') {
      const keepAlive = setInterval(() => {}, 1000);
      try {
        outcome = {type: 'resolve', value: normalizeValue(await returned)};
      } catch (error) {
        outcome = {type: 'reject', value: normalizeValue(error)};
      } finally {
        clearInterval(keepAlive);
      }
    } else {
      outcome = {type: 'return', value: normalizeValue(returned)};
    }
  }

  record = {
    execution: {
      status: 'COMPLETED',
      started_at: startedAt,
      duration_ms: Math.round((performance.now() - startedClock) * 1000) / 1000,
      exit_code: 0,
      timed_out: false,
    },
    observation: {
      outcome,
      stdout: stdout.value,
      stderr: stderr.value,
      exit_code: null,
      output_files: [],
      http: null,
      dom: null,
    },
    error: null,
  };
} catch (error) {
  record = {
    execution: {
      status: 'FAILED',
      started_at: startedAt,
      duration_ms: Math.round((performance.now() - startedClock) * 1000) / 1000,
      exit_code: 1,
      timed_out: false,
    },
    observation: null,
    error: normalizeValue(error),
  };
} finally {
  process.stdout.write = originalStdout;
  process.stderr.write = originalStderr;
  Math.random = originalRandom;
  globalThis.Date = RealDate;
  globalThis.fetch = originalFetch;
  const completed = {
    schema_version: '1.0',
    run_id: process.env.LCG_RUN_ID,
    case_id: caseDefinition.case_id,
    case_sha256: process.env.LCG_CASE_SHA256,
    side: process.env.LCG_SIDE,
    attempt: Number(process.env.LCG_ATTEMPT),
    sequence: 0,
    ...record,
    environment: {
      runtime: 'node',
      runtime_version: process.versions.node,
      platform: process.platform,
      timezone: controls.timezone,
      locale: controls.locale,
      random_seed: controls.random_seed,
      fake_time: controls.fake_time,
      harness_version: '1.0',
    },
  };
  fs.writeFileSync(resultFile, JSON.stringify(completed), {encoding: 'utf8', flag: 'w'});
  if (record.execution.status !== 'COMPLETED') process.exitCode = 1;
}
