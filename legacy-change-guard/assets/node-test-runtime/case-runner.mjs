import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import tls from 'node:tls';
import {spawn, spawnSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath, pathToFileURL} from 'node:url';

const RealDate = Date;
const startedAt = new RealDate().toISOString();
const startedClock = performance.now();
const projectRoot = process.cwd();
const caseDefinition = JSON.parse(fs.readFileSync(process.env.LCG_CASE_FILE, 'utf8'));
const resultFile = process.env.LCG_CASE_RESULT_PATH;
const controls = caseDefinition.controls;
const nodeArgs = JSON.parse(process.env.LCG_NODE_ARGS || '[]');
const projectRequire = createRequire(path.join(projectRoot, 'package.json'));

function normalizeOutput(value) {
  return String(value).split(projectRoot).join('<PROJECT>');
}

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
      message: normalizeOutput(value.message),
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
  if (value instanceof Map || value instanceof Set || value instanceof WeakMap || value instanceof WeakSet) {
    throw unsupported(value.constructor.name);
  }
  if (Array.isArray(value)) {
    return value.map((item, index) => {
      if (!(index in value)) return {$lcg: 'hole'};
      return normalizeValue(item, nextAncestors, `${currentPath}/${index}`);
    });
  }
  const prototype = Object.getPrototypeOf(value);
  if (prototype !== Object.prototype && prototype !== null) {
    const properties = {};
    for (const key of Object.keys(value).sort()) {
      if (key === 'constructor') continue;
      properties[key] = normalizeValue(value[key], nextAncestors, `${currentPath}/properties/${pointer(key)}`);
    }
    return {$lcg: 'class_instance', name: value.constructor?.name || null, properties};
  }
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

function captureStream(sink, chunk, encoding, callback) {
  if (typeof encoding === 'function') callback = encoding;
  sink.value += Buffer.isBuffer(chunk) ? chunk.toString('utf8') : String(chunk);
  if (typeof callback === 'function') queueMicrotask(callback);
  return true;
}

function snapshotFiles(root) {
  const snapshot = {};
  function walk(directory) {
    for (const entry of fs.readdirSync(directory, {withFileTypes: true})) {
      if (['node_modules', '.git', '.legacy-change-guard', '__pycache__'].includes(entry.name)) continue;
      const full = path.join(directory, entry.name);
      const relative = path.relative(root, full).split(path.sep).join('/');
      if (entry.isDirectory()) walk(full);
      else if (entry.isFile()) snapshot[relative] = crypto.createHash('sha256').update(fs.readFileSync(full)).digest('hex');
      else if (entry.isSymbolicLink()) snapshot[relative] = `link:${fs.readlinkSync(full)}`;
    }
  }
  walk(root);
  return snapshot;
}

function safeRelative(root, value, allowRoot = false) {
  if (typeof value !== 'string' || !value || value.includes('\0')) throw new Error(`Unsafe relative path: ${value}`);
  const resolved = path.resolve(root, value);
  const relative = path.relative(root, resolved);
  if ((relative === '' && !allowRoot) || relative.startsWith('..') || path.isAbsolute(relative)) {
    throw new Error(`Path escapes project sandbox: ${value}`);
  }
  return {resolved, relative: relative.split(path.sep).join('/')};
}

function verifyFileEffects(before) {
  const after = snapshotFiles(projectRoot);
  const allowed = new Set(controls.filesystem?.writes || []);
  const unexpected = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter(file => before[file] !== after[file] && !allowed.has(file))
    .sort();
  if (unexpected.length) {
    const error = new Error(`Undeclared filesystem effects: ${unexpected.join(', ')}`);
    error.code = 'LCG_UNDECLARED_FILE_WRITE';
    throw error;
  }
}

function captureOutputFiles() {
  return (caseDefinition.capture.output_files || []).map(file => {
    const {resolved, relative} = safeRelative(projectRoot, file);
    if (!fs.existsSync(resolved)) {
      return {path: relative, encoding: null, content: null, sha256: null, missing: true};
    }
    const bytes = fs.readFileSync(resolved);
    const text = bytes.toString('utf8');
    const utf8 = Buffer.from(text, 'utf8').equals(bytes);
    return {
      path: relative,
      encoding: utf8 ? 'utf8' : 'base64',
      content: utf8 ? text : bytes.toString('base64'),
      sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
      missing: false,
    };
  }).sort((left, right) => left.path < right.path ? -1 : left.path > right.path ? 1 : 0);
}

function blocked() {
  const error = new Error('Real network requests are forbidden by legacy-change-guard');
  error.code = 'LCG_NETWORK_BLOCKED';
  throw error;
}

function loopbackHostname(hostname) {
  return ['127.0.0.1', '::1', 'localhost'].includes(String(hostname || '').replace(/^\[|\]$/g, ''));
}

function loopbackRequest(args) {
  const first = args[0];
  if (Array.isArray(first)) return loopbackRequest(first);
  if (typeof first === 'number') return loopbackHostname(args[1]);
  try {
    if (first instanceof URL) return loopbackHostname(first.hostname);
    if (typeof first === 'string' && first.startsWith('http')) return loopbackHostname(new URL(first).hostname);
    if (first && typeof first === 'object') {
      return loopbackHostname(first.hostname || first.host || first.href && new URL(first.href).hostname);
    }
  } catch {
    return false;
  }
  return false;
}

function installNetworkMocks() {
  const originals = {
    fetch: globalThis.fetch,
    httpRequest: http.request,
    httpGet: http.get,
    httpsRequest: https.request,
    httpsGet: https.get,
    netConnect: net.connect,
    socketConnect: net.Socket.prototype.connect,
    tlsConnect: tls.connect,
  };
  const routes = controls.network?.routes || [];
  const allowLoopback = caseDefinition.interface === 'http';
  globalThis.fetch = async function(input, init = {}) {
    const url = typeof input === 'string' ? input : input.url;
    if (allowLoopback && loopbackHostname(new URL(url).hostname)) return originals.fetch(input, init);
    const method = (init.method || input.method || 'GET').toUpperCase();
    const route = routes.find(item => item.url === url && (item.method || 'GET').toUpperCase() === method);
    if (!route) blocked();
    return new Response(route.body ?? '', {status: route.status ?? 200, headers: route.headers ?? {}});
  };
  function guardRequest(original, args) {
    if (allowLoopback && loopbackRequest(args)) return original(...args);
    return blocked();
  }
  http.request = function(...args) { return guardRequest(originals.httpRequest, args); };
  http.get = function(...args) { return guardRequest(originals.httpGet, args); };
  https.request = blocked;
  https.get = blocked;
  net.connect = function(...args) {
    if (allowLoopback && loopbackRequest(args)) return originals.netConnect(...args);
    return blocked();
  };
  net.Socket.prototype.connect = function(...args) {
    if (allowLoopback && loopbackRequest(args)) return originals.socketConnect.apply(this, args);
    return blocked();
  };
  tls.connect = blocked;
  return () => {
    globalThis.fetch = originals.fetch;
    http.request = originals.httpRequest;
    http.get = originals.httpGet;
    https.request = originals.httpsRequest;
    https.get = originals.httpsGet;
    net.connect = originals.netConnect;
    net.Socket.prototype.connect = originals.socketConnect;
    tls.connect = originals.tlsConnect;
  };
}

async function invoke(callable, thisArg, args) {
  let returned;
  try {
    returned = callable.apply(thisArg, args);
  } catch (error) {
    return {type: 'throw', value: normalizeValue(error)};
  }
  if (returned && typeof returned.then === 'function') {
    const keepAlive = setInterval(() => {}, 1000);
    try {
      return {type: 'resolve', value: normalizeValue(await returned)};
    } catch (error) {
      return {type: 'reject', value: normalizeValue(error)};
    } finally {
      clearInterval(keepAlive);
    }
  }
  return {type: 'return', value: normalizeValue(returned)};
}

async function executeModule() {
  const target = caseDefinition.target;
  const namespace = await import(pathToFileURL(path.resolve(projectRoot, target.module)).href);
  let exported = namespace[target.export];
  if (exported === undefined && namespace.default && typeof namespace.default === 'object') {
    exported = namespace.default[target.export];
  }
  if (typeof exported !== 'function') throw new Error(`Export ${target.export} is not a function or class`);
  if (target.kind === 'function') return invoke(exported, undefined, (target.args || []).map(restoreValue));

  if (target.kind === 'constructor') {
    try {
      const instance = new exported(...(target.args || []).map(restoreValue));
      return {type: 'return', value: normalizeValue(instance)};
    } catch (error) {
      return {type: 'throw', value: normalizeValue(error)};
    }
  }
  if (target.kind !== 'class_method') throw new Error(`Unsupported node_module kind: ${target.kind}`);
  let instance;
  try {
    instance = new exported(...(target.constructor_args || []).map(restoreValue));
  } catch (error) {
    return {type: 'throw', value: normalizeValue(error)};
  }
  if (typeof instance[target.method] !== 'function') throw new Error(`Method ${target.method} is missing`);
  const outcome = await invoke(instance[target.method], instance, (target.args || []).map(restoreValue));
  outcome.instance = normalizeValue(instance);
  return outcome;
}

function snapshotDomElement(element) {
  if (!element) return null;
  const attributes = {};
  for (const attribute of [...element.attributes].sort((left, right) => left.name < right.name ? -1 : 1)) {
    attributes[attribute.name] = attribute.value;
  }
  const state = {};
  for (const property of ['value', 'checked', 'disabled']) {
    if (property in element) state[property] = element[property];
  }
  return {
    tag: element.tagName.toLowerCase(),
    text: element.textContent,
    attributes,
    state,
    children: [...element.children].map(snapshotDomElement),
  };
}

async function executeReactDom() {
  const target = caseDefinition.target;
  const library = process.env.LCG_DOM_LIBRARY;
  let window;
  if (library === 'jsdom') {
    const {JSDOM} = projectRequire('jsdom');
    window = new JSDOM('<!doctype html><html><body></body></html>', {url: 'http://localhost/'}).window;
  } else if (library === 'happy-dom') {
    const {Window} = await import(pathToFileURL(projectRequire.resolve('happy-dom')).href);
    window = new Window({url: 'http://localhost/'});
  } else {
    throw new Error('No verified DOM environment is configured');
  }
  const names = ['window', 'document', 'navigator', 'HTMLElement', 'Node', 'Event', 'MouseEvent', 'KeyboardEvent', 'IS_REACT_ACT_ENVIRONMENT'];
  const previous = new Map(names.map(name => [name, Object.getOwnPropertyDescriptor(globalThis, name)]));
  let container;
  let root;
  let act;
  try {
    const domGlobals = {
      window,
      document: window.document,
      navigator: window.navigator,
      HTMLElement: window.HTMLElement,
      Node: window.Node,
      Event: window.Event,
      MouseEvent: window.MouseEvent,
      KeyboardEvent: window.KeyboardEvent,
      IS_REACT_ACT_ENVIRONMENT: true,
    };
    for (const [name, value] of Object.entries(domGlobals)) {
      Object.defineProperty(globalThis, name, {value, writable: true, enumerable: true, configurable: true});
    }
    const React = projectRequire('react');
    const {createRoot} = projectRequire('react-dom/client');
    act = React.act || projectRequire('react-dom/test-utils').act;
    const namespace = await import(pathToFileURL(path.resolve(projectRoot, target.module)).href);
    let Component = namespace[target.export];
    if (Component === undefined && namespace.default && typeof namespace.default === 'object') {
      Component = namespace.default[target.export];
    }
    if (Component === undefined && namespace.default) Component = namespace.default;
    if (typeof Component !== 'function') throw new Error(`React export ${target.export} is not a component`);
    container = window.document.createElement('div');
    window.document.body.appendChild(container);
    root = createRoot(container);
    let outcome = {type: 'none', value: null};
    let initial = null;
    const afterEvents = [];
    try {
      await act(async () => {
        root.render(React.createElement(Component, restoreValue(target.props || {})));
      });
      initial = snapshotDomElement(container);
      for (const [index, eventDefinition] of (target.events || []).entries()) {
        const element = container.querySelector(eventDefinition.target);
        if (!element) throw new Error(`DOM event target is missing: ${eventDefinition.target}`);
        const payload = {...(eventDefinition.payload || {})};
        for (const property of ['value', 'checked']) {
          if (payload[property] !== undefined) {
            element[property] = payload[property];
            delete payload[property];
          }
        }
        const init = {bubbles: true, cancelable: true, ...payload};
        let event;
        if (eventDefinition.type.startsWith('key')) event = new window.KeyboardEvent(eventDefinition.type, init);
        else if (eventDefinition.type === 'click' || eventDefinition.type.startsWith('mouse')) {
          event = new window.MouseEvent(eventDefinition.type, init);
        } else event = new window.Event(eventDefinition.type, init);
        await act(async () => {
          element.dispatchEvent(event);
        });
        afterEvents.push({
          index,
          type: eventDefinition.type,
          target: eventDefinition.target,
          root: snapshotDomElement(container),
        });
      }
    } catch (error) {
      outcome = {type: 'throw', value: normalizeValue(error)};
    }
    await act(async () => {
      root.unmount();
    });
    const cleanup = {
      child_count: container.childNodes.length,
      text: container.textContent,
      unmounted: true,
    };
    return {outcome, dom: {initial, after_events: afterEvents, cleanup}};
  } finally {
    container?.remove();
    window.close?.();
    for (const name of names) {
      if (previous.get(name) === undefined) delete globalThis[name];
      else Object.defineProperty(globalThis, name, previous.get(name));
    }
  }
}

function requestLocalHttp({port, method, requestPath, headers, body}) {
  return new Promise((resolve, reject) => {
    const request = http.request({
      hostname: '127.0.0.1',
      port,
      path: requestPath,
      method,
      headers,
    }, response => {
      const chunks = [];
      response.on('data', chunk => chunks.push(chunk));
      response.on('error', reject);
      response.on('end', () => resolve({
        status: response.statusCode,
        rawHeaders: response.rawHeaders,
        body: Buffer.concat(chunks),
      }));
    });
    request.on('error', reject);
    if (body !== undefined) request.write(body);
    request.end();
  });
}

async function executeHttp() {
  const target = caseDefinition.target;
  const namespace = await import(pathToFileURL(path.resolve(projectRoot, target.module)).href);
  let factory = namespace[target.export];
  if (factory === undefined && namespace.default && typeof namespace.default === 'object') {
    factory = namespace.default[target.export];
  }
  if (typeof factory !== 'function') throw new Error(`HTTP export ${target.export} is not a server factory`);
  const server = await factory();
  if (!server || typeof server.listen !== 'function' || typeof server.close !== 'function') {
    throw new Error('HTTP factory must return a closable server');
  }
  try {
    if (!server.listening) {
      await new Promise((resolve, reject) => {
        server.once('error', reject);
        server.listen(0, '127.0.0.1', resolve);
      });
    }
    const address = server.address();
    if (!address || !loopbackHostname(address.address)) throw new Error('HTTP server is not loopback');
    const headers = {...(target.headers || {})};
    let body;
    if (target.body !== undefined && target.body !== null) {
      if (typeof target.body === 'string') body = target.body;
      else {
        body = JSON.stringify(restoreValue(target.body));
        if (!Object.keys(headers).some(name => name.toLowerCase() === 'content-type')) {
          headers['content-type'] = 'application/json';
        }
      }
    }
    const response = await requestLocalHttp({
      port: address.port,
      method: target.method,
      requestPath: target.path,
      headers,
      body,
    });
    const bytes = response.body;
    const contentTypeIndex = response.rawHeaders.findIndex((value, index) => index % 2 === 0 && value.toLowerCase() === 'content-type');
    const contentType = contentTypeIndex >= 0 ? response.rawHeaders[contentTypeIndex + 1] : '';
    let responseBody;
    if (/application\/json|\+json/i.test(contentType)) {
      responseBody = normalizeValue(JSON.parse(bytes.toString('utf8')));
    } else {
      const text = bytes.toString('utf8');
      responseBody = Buffer.from(text, 'utf8').equals(bytes)
        ? text
        : {$lcg: 'bytes', encoding: 'base64', value: bytes.toString('base64')};
    }
    const responseHeaders = {};
    const requestedNames = [...new Set((caseDefinition.capture.http_headers || []).map(name => name.toLowerCase()))].sort();
    for (const name of requestedNames) {
      const values = [];
      for (let index = 0; index < response.rawHeaders.length; index += 2) {
        if (response.rawHeaders[index].toLowerCase() === name) values.push(response.rawHeaders[index + 1]);
      }
      responseHeaders[name] = values.length > 1 ? values : values.length === 1 ? values[0] : null;
    }
    return {
      outcome: {type: 'none', value: null},
      http: {
        method: target.method,
        path: target.path,
        status: response.status,
        headers: responseHeaders,
        body: responseBody,
      },
    };
  } finally {
    server.closeAllConnections?.();
    if (server.listening) await new Promise(resolve => server.close(resolve));
  }
}

function cliEnvironment(target) {
  const allowed = ['PATH', 'SystemRoot', 'windir', 'ComSpec', 'PATHEXT', 'TEMP', 'TMP', 'HOME', 'USERPROFILE'];
  const environment = {};
  for (const key of allowed) if (process.env[key] !== undefined) environment[key] = process.env[key];
  for (const [key, value] of Object.entries(target.env || {})) environment[key] = String(value);
  environment.TZ = controls.timezone;
  environment.LCG_FAKE_TIME = controls.fake_time ?? '';
  environment.LCG_RANDOM_SEED = String(controls.random_seed ?? '');
  environment.LCG_NETWORK_ROUTES = JSON.stringify(controls.network?.routes || []);
  const bootstrap = pathToFileURL(path.join(path.dirname(fileURLToPath(import.meta.url)), 'mock-bootstrap.mjs')).href;
  environment.NODE_OPTIONS = `--import=${bootstrap}`;
  return environment;
}

async function executeCli() {
  const target = caseDefinition.target;
  const entry = safeRelative(projectRoot, target.entry).resolved;
  const cwd = safeRelative(projectRoot, target.cwd || '.', true).resolved;
  const child = spawn(process.execPath, [...nodeArgs, entry, ...(target.args || [])], {
    cwd,
    env: cliEnvironment(target),
    stdio: ['pipe', 'pipe', 'pipe'],
    detached: process.platform !== 'win32',
    windowsHide: true,
  });
  let stdout = '';
  let stderr = '';
  let timedOut = false;
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stdout.on('data', chunk => { stdout += chunk; });
  child.stderr.on('data', chunk => { stderr += chunk; });
  child.stdin.on('error', () => {});
  child.stdin.end(target.stdin ?? '');
  const timer = setTimeout(() => {
    timedOut = true;
    if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F']);
    else {
      try { process.kill(-child.pid, 'SIGKILL'); } catch { child.kill('SIGKILL'); }
    }
  }, controls.timeout_ms);
  const exitCode = await new Promise((resolve, reject) => {
    child.once('error', reject);
    child.once('close', code => resolve(code));
  }).finally(() => clearTimeout(timer));
  if (timedOut) {
    const error = new Error(`CLI exceeded ${controls.timeout_ms} ms`);
    error.code = 'LCG_CASE_TIMEOUT';
    throw error;
  }
  if (exitCode === null) throw new Error('CLI terminated by signal');
  return {outcome: {type: 'none', value: null}, stdout, stderr, exitCode};
}

let stdout = {value: ''};
let stderr = {value: ''};
const originalStdout = process.stdout.write;
const originalStderr = process.stderr.write;
const originalRandom = Math.random;
const originalFetch = globalThis.fetch;
let restoreNetwork = () => {};
let record;

try {
  process.stdout.write = function(chunk, encoding, callback) {
    return captureStream(stdout, chunk, encoding, callback);
  };
  process.stderr.write = function(chunk, encoding, callback) {
    return captureStream(stderr, chunk, encoding, callback);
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
  restoreNetwork = installNetworkMocks();
  const beforeFiles = snapshotFiles(projectRoot);
  let outcome;
  let exitCode = null;
  let httpObservation = null;
  let domObservation = null;
  if (caseDefinition.interface === 'cli') {
    const cli = await executeCli();
    outcome = cli.outcome;
    stdout.value = cli.stdout;
    stderr.value = cli.stderr;
    exitCode = cli.exitCode;
  } else if (caseDefinition.interface === 'node_module') {
    outcome = await executeModule();
  } else if (caseDefinition.interface === 'http') {
    const result = await executeHttp();
    outcome = result.outcome;
    httpObservation = result.http;
  } else if (caseDefinition.interface === 'react_dom') {
    const result = await executeReactDom();
    outcome = result.outcome;
    domObservation = result.dom;
  } else {
    throw new Error(`Unsupported interface: ${caseDefinition.interface}`);
  }
  verifyFileEffects(beforeFiles);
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
      stdout: normalizeOutput(stdout.value),
      stderr: normalizeOutput(stderr.value),
      exit_code: exitCode,
      output_files: captureOutputFiles(),
      http: httpObservation,
      dom: domObservation,
    },
    error: null,
  };
} catch (error) {
  const timedOut = error?.code === 'LCG_CASE_TIMEOUT';
  record = {
    execution: {
      status: timedOut ? 'TIMEOUT' : 'FAILED',
      started_at: startedAt,
      duration_ms: Math.round((performance.now() - startedClock) * 1000) / 1000,
      exit_code: timedOut ? null : 1,
      timed_out: timedOut,
    },
    observation: null,
    error: normalizeValue(error),
  };
} finally {
  restoreNetwork();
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
