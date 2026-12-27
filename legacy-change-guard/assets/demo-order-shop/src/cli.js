#!/usr/bin/env node
'use strict';
const {calculateOrder} = require('./order.js');

async function main() {
  let input = '';
  for await (const chunk of process.stdin) input += chunk;
  const payload = input.trim() || process.argv[2] || '{}';
  try {
    const result = calculateOrder(JSON.parse(payload));
    process.stdout.write(`${JSON.stringify(result)}\n`);
    process.stderr.write('order:created\n');
  } catch (error) {
    process.stderr.write(`${JSON.stringify({name: error.name, message: error.message, code: error.code})}\n`);
    process.exitCode = 2;
  }
}

main();
