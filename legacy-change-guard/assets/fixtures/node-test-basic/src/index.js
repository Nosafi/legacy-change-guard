'use strict';
let counter = 0;

function add(a, b) {
  console.log(`add:${a}:${b}`);
  return a + b;
}

async function asyncAdd(a, b) {
  return add(a, b);
}

function increment() {
  counter += 1;
  return counter;
}

function rejected() {
  const error = new Error('rejected by fixture');
  error.code = 'E_FIXTURE_REJECT';
  return Promise.reject(error);
}

function specialValues() {
  const value = {
    undefinedValue: undefined,
    nan: NaN,
    infinity: Infinity,
    negativeZero: -0,
    bigint: 12345678901234567890n,
    date: new Date(0),
  };
  value.self = value;
  return value;
}

function never() {
  return new Promise(() => {});
}

function randomValue() {
  return Math.random();
}

function fakeNow() {
  return Date.now();
}

class Counter {
  constructor(start = 0) {
    this.value = start;
  }

  add(amount) {
    this.value += amount;
    return this.value;
  }

  async addAsync(amount) {
    return this.add(amount);
  }
}

async function fetchValue(url) {
  const response = await fetch(url);
  return {status: response.status, body: await response.text()};
}

function writeDeclaredFile() {
  require('node:fs').writeFileSync('result.txt', `time:${Date.now()};random:${Math.random()}\n`);
  return 'written';
}

function writeUndeclaredFile() {
  require('node:fs').writeFileSync('unexpected.txt', 'not allowed\n');
}

module.exports = {
  add, asyncAdd, increment, rejected, specialValues, never, randomValue, fakeNow,
  Counter, fetchValue, writeDeclaredFile, writeUndeclaredFile,
};
