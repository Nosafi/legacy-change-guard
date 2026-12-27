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

module.exports = {add, asyncAdd, increment, rejected, specialValues, never, randomValue, fakeNow};
