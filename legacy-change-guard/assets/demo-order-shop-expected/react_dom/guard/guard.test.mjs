import {after, test} from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const guardDir = path.dirname(fileURLToPath(import.meta.url));
const runDir = path.dirname(guardDir);
const projectRoot = path.resolve(process.env.LCG_PROJECT_ROOT || process.cwd());
const side = process.env.LCG_SIDE;
const attempt = Number(process.env.LCG_ATTEMPT || '1');
const runId = process.env.LCG_RUN_ID;
const resultsPath = path.resolve(process.env.LCG_RESULTS_PATH);
const summaryPath = path.join(runDir, `${process.env.LCG_ARTIFACT_STEM || side}.summary.json`);
const cases = fs.readFileSync(path.join(runDir, 'cases.jsonl'), 'utf8')
  .split(/\r?\n/)
  .filter(line => line.trim())
  .map(line => JSON.parse(line));
const manifest = JSON.parse(fs.readFileSync(path.join(guardDir, 'manifest.json'), 'utf8'));
const expectedPath = path.join(runDir, 'expected.results.jsonl');
const expected = fs.existsSync(expectedPath)
  ? fs.readFileSync(expectedPath, 'utf8').split(/\r?\n/).filter(line => line.trim()).map(line => JSON.parse(line))
  : [];
const records = [];

fs.mkdirSync(path.dirname(resultsPath), {recursive: true});
if (process.env.LCG_APPEND === '1') {
  fs.closeSync(fs.openSync(resultsPath, 'a'));
} else {
  fs.writeFileSync(resultsPath, '', 'utf8');
}

function environmentFor(caseDefinition) {
  return {
    runtime: 'node',
    runtime_version: process.versions.node,
    platform: process.platform,
    timezone: caseDefinition.controls.timezone,
    locale: caseDefinition.controls.locale,
    random_seed: caseDefinition.controls.random_seed,
    fake_time: caseDefinition.controls.fake_time,
    harness_version: '1.0',
  };
}

function errorValue(message, code) {
  return {
    $lcg: 'error',
    name: 'Error',
    message,
    code,
    properties: {},
    cause: null,
  };
}

function timeoutRecord(caseDefinition, startedAt, durationMs) {
  return {
    schema_version: '1.0',
    run_id: runId,
    case_id: caseDefinition.case_id,
    case_sha256: manifest.case_sha256[caseDefinition.case_id],
    side,
    attempt,
    sequence: 0,
    execution: {
      status: 'TIMEOUT',
      started_at: startedAt,
      duration_ms: durationMs,
      exit_code: null,
      timed_out: true,
    },
    observation: null,
    environment: environmentFor(caseDefinition),
    error: errorValue(`Case exceeded ${caseDefinition.controls.timeout_ms} ms`, 'LCG_CASE_TIMEOUT'),
  };
}

async function executeCase(caseDefinition) {
  const work = fs.mkdtempSync(path.join(os.tmpdir(), 'lcg-node-test-'));
  const casePath = path.join(work, 'case.json');
  const resultPath = path.join(work, 'result.json');
  const caseRoot = path.join(work, 'project');
  const startedAt = new Date().toISOString();
  const startedClock = performance.now();
  fs.cpSync(projectRoot, caseRoot, {recursive: true});
  fs.writeFileSync(casePath, JSON.stringify(caseDefinition), 'utf8');
  const nodeArgs = manifest.node_args || [];
  const child = spawn(process.execPath, [...nodeArgs, path.join(guardDir, 'case-runner.mjs')], {
    cwd: caseRoot,
    env: {
      ...process.env,
      LCG_CASE_FILE: casePath,
      LCG_CASE_RESULT_PATH: resultPath,
      LCG_CASE_SHA256: manifest.case_sha256[caseDefinition.case_id],
      LCG_NODE_ARGS: JSON.stringify(nodeArgs),
      LCG_DOM_LIBRARY: manifest.dom_environment?.dom_library || '',
      TZ: caseDefinition.controls.timezone,
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let timedOut = false;
  let childStdout = '';
  let childStderr = '';
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stdout.on('data', chunk => { childStdout += chunk; });
  child.stderr.on('data', chunk => { childStderr += chunk; });
  const timer = setTimeout(() => {
    timedOut = true;
    child.kill('SIGKILL');
  }, caseDefinition.controls.timeout_ms + Math.min(1000, Math.max(100, caseDefinition.controls.timeout_ms * 0.1)));
  const exitCode = await new Promise((resolve, reject) => {
    child.once('error', reject);
    child.once('close', code => resolve(code));
  }).finally(() => clearTimeout(timer));
  const duration = Math.round((performance.now() - startedClock) * 1000) / 1000;
  try {
    if (timedOut) return {record: timeoutRecord(caseDefinition, startedAt, duration), childStdout, childStderr};
    if (!fs.existsSync(resultPath)) {
      return {
        record: {
          schema_version: '1.0',
          run_id: runId,
          case_id: caseDefinition.case_id,
          case_sha256: manifest.case_sha256[caseDefinition.case_id],
          side,
          attempt,
          sequence: 0,
          execution: {
            status: 'FAILED', started_at: startedAt, duration_ms: duration,
            exit_code: exitCode, timed_out: false,
          },
          observation: null,
          environment: environmentFor(caseDefinition),
          error: errorValue(`Case runner produced no result (exit ${exitCode})`, 'LCG_RUNNER_NO_RESULT'),
        },
        childStdout,
        childStderr,
      };
    }
    const record = JSON.parse(fs.readFileSync(resultPath, 'utf8'));
    if (exitCode !== 0 && record.execution.status === 'COMPLETED') {
      record.execution.status = 'FAILED';
      record.execution.exit_code = exitCode;
      record.observation = null;
      record.error = errorValue(`Case runner exited with ${exitCode}`, 'LCG_RUNNER_EXIT');
    }
    return {record, childStdout, childStderr};
  } finally {
    fs.rmSync(work, {recursive: true, force: true});
  }
}

function expectedFor(caseDefinition) {
  return expected.filter(record =>
    record.case_id === caseDefinition.case_id &&
    record.attempt === attempt &&
    record.sequence === 0 &&
    record.execution?.status === 'COMPLETED'
  );
}

test('guard has planned cases', {concurrency: false}, () => {
  assert.ok(cases.length > 0, 'zero planned cases cannot constitute a successful guard');
});

for (const caseDefinition of cases) {
  test(caseDefinition.case_id, {concurrency: false}, async context => {
    const {record, childStdout, childStderr} = await executeCase(caseDefinition);
    if (childStdout) context.diagnostic(`runner stdout: ${childStdout.trim()}`);
    if (childStderr) context.diagnostic(`runner stderr: ${childStderr.trim()}`);
    records.push(record);
    fs.appendFileSync(resultsPath, `${JSON.stringify(record)}\n`, 'utf8');
    assert.equal(record.execution.status, 'COMPLETED', record.error?.message || 'case execution failed');
    const matchingExpected = expectedFor(caseDefinition);
    if (expected.length > 0) {
      assert.equal(matchingExpected.length, 1, `expected baseline observation missing for ${caseDefinition.case_id}`);
      assert.deepStrictEqual(
        record.observation,
        matchingExpected[0].observation,
        `observed behavior differs for ${caseDefinition.case_id}`,
      );
    }
  });
}

after(() => {
  const summary = {
    schema_version: '1.0',
    run_id: runId,
    side,
    attempt,
    planned_cases: cases.length,
    actual_cases: records.length,
    completed_cases: records.filter(record => record.execution.status === 'COMPLETED').length,
    failed_cases: records.filter(record => record.execution.status === 'FAILED').length,
    timeout_cases: records.filter(record => record.execution.status === 'TIMEOUT').length,
  };
  fs.writeFileSync(summaryPath, `${JSON.stringify(summary, null, 2)}\n`, 'utf8');
});
