import http from 'node:http';
import https from 'node:https';
import net from 'node:net';
import tls from 'node:tls';

const RealDate = Date;
const fixed = process.env.LCG_FAKE_TIME ? RealDate.parse(process.env.LCG_FAKE_TIME) : null;
const seed = process.env.LCG_RANDOM_SEED ? Number(process.env.LCG_RANDOM_SEED) : null;
const routes = JSON.parse(process.env.LCG_NETWORK_ROUTES || '[]');

if (typeof fixed === 'number' && !Number.isNaN(fixed)) {
  function FakeDate(...args) {
    if (!new.target) return new RealDate(fixed).toString();
    return args.length ? new RealDate(...args) : new RealDate(fixed);
  }
  FakeDate.prototype = RealDate.prototype;
  Object.setPrototypeOf(FakeDate, RealDate);
  FakeDate.now = () => fixed;
  globalThis.Date = FakeDate;
}

if (typeof seed === 'number' && Number.isFinite(seed)) {
  let state = seed >>> 0;
  Math.random = function() {
    state += 0x6D2B79F5;
    let value = state;
    value = Math.imul(value ^ value >>> 15, value | 1);
    value ^= value + Math.imul(value ^ value >>> 7, value | 61);
    return ((value ^ value >>> 14) >>> 0) / 4294967296;
  };
}

function blocked() {
  const error = new Error('Real network requests are forbidden by legacy-change-guard');
  error.code = 'LCG_NETWORK_BLOCKED';
  throw error;
}

globalThis.fetch = async function(input, init = {}) {
  const url = typeof input === 'string' ? input : input.url;
  const method = (init.method || input.method || 'GET').toUpperCase();
  const route = routes.find(item => item.url === url && (item.method || 'GET').toUpperCase() === method);
  if (!route) blocked();
  return new Response(route.body ?? '', {
    status: route.status ?? 200,
    headers: route.headers ?? {},
  });
};

for (const protocol of [http, https]) {
  protocol.request = blocked;
  protocol.get = blocked;
}
net.connect = blocked;
net.Socket.prototype.connect = blocked;
tls.connect = blocked;
