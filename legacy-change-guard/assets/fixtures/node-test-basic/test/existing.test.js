'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {add} = require('../src/index.js');

test('existing project test', () => {
  assert.equal(add(2, 3), 5);
});
