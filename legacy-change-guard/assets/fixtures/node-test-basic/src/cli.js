#!/usr/bin/env node
'use strict';
const fs = require('node:fs');
const path = require('node:path');

async function main() {
  let input = '';
  for await (const chunk of process.stdin) input += chunk;
  const args = process.argv.slice(2);
  console.log(`cli:${args.join(',')}:${process.env.LCG_TEST || ''}:${path.basename(process.cwd())}:${input}`);
  console.error(`cli-stderr:${args.join(',')}`);
  if (args.includes('--write')) {
    fs.writeFileSync('result.txt', `time:${Date.now()};random:${Math.random()};input:${input}\n`);
  }
  if (args.includes('--undeclared')) fs.writeFileSync('unexpected.txt', 'not allowed\n');
  if (args.includes('--never')) setInterval(() => {}, 1000);
  if (args.includes('--fail')) process.exitCode = 7;
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
