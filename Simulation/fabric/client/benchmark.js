#!/usr/bin/env node
/*
 * TrustChain-IoT -- real Hyperledger Fabric anchor submission benchmark.
 *
 * Submits N anchors (unique sequence numbers) through the Fabric Gateway and
 * measures submission-to-commit latency (endorsement + ordering + commit wait).
 *
 * Raw rows  : results/fabric/fabric_benchmark.csv
 * Summary   : results/fabric/fabric_benchmark_summary.json
 *
 * Usage:
 *   node benchmark.js [--n 50] [--concurrency 1] [--seq-start <int>]
 *                     [--n-records 10] [--gateway-id benchmark-gateway]
 *                     [--sig <hex>] [--root-mode sha256|random]
 *                     [--out <csv>] [--summary-out <json>] [--out-dir <dir>]
 *                     [--outage-test] [--outage-after <k>] [--outage-count <m>]
 *                     [--outage-wait-ms 20000] [--recovery-wait-ms 20000]
 *                     [--quiet] [--skip-preflight] [--fail-on-error]
 *
 * IMPORTANT: this measures a small local fabric-samples test network. It is a
 * real Fabric prototype, but it is NOT a large-scale performance benchmark.
 * The SimPy ledger in src/core/ledger.py is simulated and completely separate.
 */

import { promises as fs } from 'node:fs';
import * as path from 'node:path';
import * as os from 'node:os';
import * as crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

// Load lib.js lazily so `--help` and argument errors work before `npm install`.
let lib = null;
let libLoadError = null;
try {
  lib = await import('./lib.js');
} catch (err) {
  libLoadError = err;
}

function requireLib() {
  if (!lib) {
    throw new Error(
      'Fabric client dependencies are not installed. Run "npm install" in fabric/client first. ' +
        `(import error: ${libLoadError ? libLoadError.message : 'unknown'})`
    );
  }
  return lib;
}

function formatError(err) {
  return lib ? lib.formatError(err) : err && err.message ? err.message : String(err);
}

function isUnavailableError(err) {
  if (lib) return lib.isUnavailableError(err);
  return /dependencies are not installed/i.test(formatError(err));
}

const CLIENT_DIR = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(CLIENT_DIR, '..', '..');
const DEFAULT_OUT_DIR = path.join(REPO_ROOT, 'results', 'fabric');

const BOOLEAN_FLAGS = new Set([
  'outage-test',
  'quiet',
  'skip-preflight',
  'fail-on-error',
  'help',
]);

const USAGE = `Usage: node benchmark.js [options]

Options:
  --n, --count <N>            number of anchors to submit (default 50)
  --concurrency <C>           concurrent in-flight submissions (default 1)
  --seq-start <int>           first batch sequence number (default: epoch ms)
  --n-records <int>           nRecords stored in each anchor (default 10)
  --gateway-id <id>           gatewayId stored in each anchor (default benchmark-gateway)
  --sig <hex>                 optional gatewaySignatureHex for every anchor
  --root-mode <mode>          sha256 (default) or random
  --run-id <id>               label hashed into deterministic roots
  --out <csv>                 raw rows CSV (default results/fabric/fabric_benchmark.csv)
  --summary-out <json>        summary JSON (default results/fabric/fabric_benchmark_summary.json)
  --out-dir <dir>             directory for both outputs
  --outage-test               run normal / outage / recovery phases with pausing
  --outage-after <k>          anchors before outage phase (default floor(0.4*N))
  --outage-count <m>          anchors submitted during outage (default floor(0.2*N))
  --outage-wait-ms <ms>       pause to let operator stop Fabric (default 20000)
  --recovery-wait-ms <ms>     pause to let operator restart Fabric (default 20000)
  --quiet                     do not print per-anchor progress
  --skip-preflight            skip the initial evaluateTransaction connectivity check
  --fail-on-error             exit 1 if any anchor failed (default: exit 0)
  -h, --help                  show this help

Environment: FABRIC_CHANNEL, FABRIC_CHAINCODE, FABRIC_PEER_ENDPOINT,
FABRIC_CERT, FABRIC_KEY, FABRIC_COMMIT_TIMEOUT_MS, ... (see lib.js / README.md).
Exit codes: 0 benchmark completed, 1 --fail-on-error or fatal error, 2 usage,
3 Fabric unavailable during preflight.
`;

function parseArgs(argv) {
  const raw = {};
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === '-h' || token === '--help') {
      raw.help = true;
      continue;
    }
    if (!token.startsWith('--')) continue;
    const eq = token.indexOf('=');
    if (eq !== -1) {
      raw[token.slice(2, eq)] = token.slice(eq + 1);
      continue;
    }
    const key = token.slice(2);
    if (BOOLEAN_FLAGS.has(key)) {
      raw[key] = true;
    } else if (i + 1 < argv.length) {
      raw[key] = argv[i + 1];
      i += 1;
    } else {
      raw[key] = true;
    }
  }
  return raw;
}

class UsageError extends Error {
  constructor(message) {
    super(message);
    this.name = 'UsageError';
  }
}

function parseNumberOption(raw, names, fallback, { integer = true, min = 1, allowZero = false } = {}) {
  let value;
  for (const name of names) {
    if (raw[name] !== undefined) {
      value = raw[name];
      break;
    }
  }
  if (value === undefined) return fallback;
  if (value === true || value === '') {
    throw new UsageError(`Option --${names[0]} requires a value`);
  }
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || (integer && !Number.isInteger(parsed))) {
    throw new UsageError(`Option --${names[0]} must be an integer (got ${JSON.stringify(value)})`);
  }
  if (allowZero ? parsed < 0 : parsed < min) {
    throw new UsageError(
      `Option --${names[0]} must be ${allowZero ? '>= 0' : `>= ${min}`} (got ${JSON.stringify(value)})`
    );
  }
  return parsed;
}

function parseStringOption(raw, names, fallback) {
  for (const name of names) {
    if (raw[name] !== undefined) {
      if (raw[name] === true) throw new UsageError(`Option --${name} requires a value`);
      return String(raw[name]);
    }
  }
  return fallback;
}

function parseOptions(argv) {
  const raw = parseArgs(argv);
  if (raw.help) return { help: true };

  const n = parseNumberOption(raw, ['n', 'count'], 50, { min: 1 });
  const concurrency = parseNumberOption(raw, ['concurrency'], 1, { min: 1 });
  const nRecords = parseNumberOption(raw, ['n-records'], 10, { min: 1 });
  const seqStart = parseStringOption(raw, ['seq-start'], String(Date.now()));
  if (!/^[1-9][0-9]*$/.test(seqStart)) {
    throw new UsageError(`Option --seq-start must be a positive integer (got ${JSON.stringify(seqStart)})`);
  }
  const gatewayId = parseStringOption(raw, ['gateway-id'], 'benchmark-gateway');
  const signature = parseStringOption(raw, ['sig'], '');
  const rootMode = parseStringOption(raw, ['root-mode'], 'sha256');
  if (!['sha256', 'random'].includes(rootMode)) {
    throw new UsageError(`Option --root-mode must be "sha256" or "random" (got ${rootMode})`);
  }
  const runId =
    parseStringOption(raw, ['run-id'], null) ||
    `${new Date().toISOString().replace(/[:.]/g, '-')}-${process.pid}`;

  const outDirRaw = parseStringOption(raw, ['out-dir'], null);
  // Explicit --out / --summary-out resolve relative to cwd; defaults live in
  // <repo>/results/fabric (or inside --out-dir when provided).
  const baseOutDir = outDirRaw ? path.resolve(outDirRaw) : DEFAULT_OUT_DIR;
  const outCsvRaw = parseStringOption(raw, ['out'], null);
  const summaryRaw = parseStringOption(raw, ['summary-out'], null);
  const outCsv = outCsvRaw ? path.resolve(outCsvRaw) : path.join(baseOutDir, 'fabric_benchmark.csv');
  const summaryOut = summaryRaw
    ? path.resolve(summaryRaw)
    : path.join(baseOutDir, 'fabric_benchmark_summary.json');

  const outageTest = Boolean(raw['outage-test']);
  let outageAfter = parseNumberOption(raw, ['outage-after'], null, { min: 0, allowZero: true });
  let outageCount = parseNumberOption(raw, ['outage-count'], null, { min: 1 });
  const outageWaitMs = parseNumberOption(raw, ['outage-wait-ms'], 20000, { min: 0, allowZero: true });
  const recoveryWaitMs = parseNumberOption(raw, ['recovery-wait-ms'], 20000, { min: 0, allowZero: true });

  if (outageTest) {
    if (n < 3) throw new UsageError('--outage-test requires --n >= 3');
    if (outageAfter === null) outageAfter = Math.max(1, Math.floor(n * 0.4));
    if (outageCount === null) outageCount = Math.max(1, Math.floor(n * 0.2));
    outageAfter = Math.min(outageAfter, n - 1);
    outageCount = Math.max(1, Math.min(outageCount, n - outageAfter));
  }

  return {
    help: false,
    n,
    concurrency,
    nRecords,
    seqStart,
    gatewayId,
    signature,
    rootMode,
    runId,
    outCsv,
    summaryOut,
    outageTest,
    outageAfter,
    outageCount,
    outageWaitMs,
    recoveryWaitMs,
    quiet: Boolean(raw.quiet),
    skipPreflight: Boolean(raw['skip-preflight']),
    failOnError: Boolean(raw['fail-on-error']),
  };
}

function csvEscape(value) {
  const text = value === null || value === undefined ? '' : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function percentile(sortedValues, p) {
  if (sortedValues.length === 0) return null;
  if (sortedValues.length === 1) return sortedValues[0];
  const rank = (p / 100) * (sortedValues.length - 1);
  const lo = Math.floor(rank);
  const hi = Math.ceil(rank);
  return sortedValues[lo] + (sortedValues[hi] - sortedValues[lo]) * (rank - lo);
}

function round(value, digits = 3) {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

function summarizeLatencies(latenciesMs) {
  if (latenciesMs.length === 0) {
    return { mean: null, p50: null, p95: null, p99: null, min: null, max: null };
  }
  const sorted = [...latenciesMs].sort((a, b) => a - b);
  const sum = sorted.reduce((acc, value) => acc + value, 0);
  return {
    mean: round(sum / sorted.length),
    p50: round(percentile(sorted, 50)),
    p95: round(percentile(sorted, 95)),
    p99: round(percentile(sorted, 99)),
    min: round(sorted[0]),
    max: round(sorted[sorted.length - 1]),
  };
}

async function readPackageInfo(name) {
  try {
    const text = await fs.readFile(path.join(CLIENT_DIR, 'node_modules', name, 'package.json'), 'utf8');
    return JSON.parse(text).version;
  } catch {
    try {
      const own = JSON.parse(await fs.readFile(path.join(CLIENT_DIR, 'package.json'), 'utf8'));
      return own.dependencies ? own.dependencies[name] || null : null;
    } catch {
      return null;
    }
  }
}

function buildTasks(opts) {
  const tasks = [];
  for (let i = 0; i < opts.n; i += 1) {
    const seq = (BigInt(opts.seqStart) + BigInt(i)).toString();
    let rootHex;
    if (opts.rootMode === 'random') {
      rootHex = crypto.randomBytes(32).toString('hex');
    } else {
      rootHex = crypto.createHash('sha256').update(`${opts.runId}:${seq}`).digest('hex');
    }
    tasks.push({ index: i, seq, rootHex, nRecords: opts.nRecords, phase: 'normal' });
  }
  return tasks;
}

async function runOneTask(task, opts) {
  const anchor = {
    seq: task.seq,
    rootHex: task.rootHex,
    nRecords: opts.nRecords,
    sealedAt: new Date().toISOString(),
    gatewayId: opts.gatewayId,
    gatewaySignatureHex: opts.signature,
  };
  const submitTimeIso = new Date().toISOString();
  const startNs = process.hrtime.bigint();
  let ok = false;
  let error = '';
  let txId = '';
  let blockNumber = '';
  try {
    const result = await requireLib().submitAnchor(opts.contract, anchor);
    ok = true;
    txId = result.txId ? String(result.txId) : '';
    blockNumber =
      result.blockNumber !== null && result.blockNumber !== undefined ? String(result.blockNumber) : '';
  } catch (err) {
    error = formatError(err);
    if (err && err.txId) txId = String(err.txId);
    if (err && err.blockNumber !== undefined && err.blockNumber !== null) {
      blockNumber = String(err.blockNumber);
    }
  }
  const latencyMs = Number(process.hrtime.bigint() - startNs) / 1e6;
  return {
    seq: task.seq,
    submit_time_iso: submitTimeIso,
    latency_ms: latencyMs,
    ok,
    error,
    tx_id: txId,
    block_number: blockNumber,
    root_hex: task.rootHex,
    n_records: opts.nRecords,
    taskPhase: task.phase,
  };
}

/** Run tasks with a fixed-size pool of workers; rows are stored at task.index. */
async function runTasks(tasks, concurrency, rows, opts, progress) {
  let next = 0;
  const workerCount = Math.max(1, Math.min(concurrency, tasks.length));
  async function worker() {
    for (;;) {
      const myIndex = next;
      next += 1;
      if (myIndex >= tasks.length) return;
      const task = tasks[myIndex];
      const row = await runOneTask(task, opts);
      rows[task.index] = row;
      if (!opts.quiet) {
        progress.completed += 1;
        const status = row.ok ? 'ok' : 'FAILED';
        const where = row.ok
          ? `tx=${row.tx_id.slice(0, 12)}... block=${row.block_number}`
          : `error=${row.error.slice(0, 180)}`;
        process.stderr.write(
          `[${progress.completed}/${opts.n}] phase=${task.phase} seq=${row.seq} ` +
            `${status} latency=${row.latency_ms.toFixed(1)}ms ${where}\n`
        );
      }
    }
  }
  await Promise.all(Array.from({ length: workerCount }, () => worker()));
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function writeCsv(rows) {
  const header = [
    'seq',
    'submit_time_iso',
    'latency_ms',
    'ok',
    'error',
    'tx_id',
    'block_number',
    'root_hex',
    'n_records',
  ];
  const lines = [header.join(',')];
  for (const row of rows) {
    lines.push(
      [
        csvEscape(row.seq),
        csvEscape(row.submit_time_iso),
        row.latency_ms.toFixed(3),
        row.ok ? 'true' : 'false',
        csvEscape(row.error),
        csvEscape(row.tx_id),
        csvEscape(row.block_number),
        csvEscape(row.root_hex),
        csvEscape(row.n_records),
      ].join(',')
    );
  }
  return lines.join('\n') + '\n';
}

function phaseStats(rows, phasesToReport) {
  const stats = {};
  for (const phase of phasesToReport) {
    const phaseRows = rows.filter((row) => row.taskPhase === phase);
    stats[phase] = {
      n: phaseRows.length,
      ok: phaseRows.filter((row) => row.ok).length,
      failed: phaseRows.filter((row) => !row.ok).length,
    };
  }
  return stats;
}

async function runBenchmark(opts) {
  const { connectFabric, anchorExists } = requireLib();
  const connection = await connectFabric();
  const startedWall = new Date().toISOString();
  try {
    if (!opts.skipPreflight) {
      try {
        // Cheap evaluateTransaction (no ordering/commit) to verify the channel,
        // chaincode and identity before running the whole benchmark.
        await anchorExists(connection.contract, '1');
      } catch (err) {
        process.stderr.write(
          `Preflight check failed (Fabric unavailable or chaincode not deployed): ${formatError(err)}\n` +
            'Hint: run fabric/scripts/deploy.sh and check FABRIC_* environment variables.\n'
        );
        return 3;
      }
    }

    const tasks = buildTasks(opts);
    const rows = new Array(opts.n);
    const benchmarkStartNs = process.hrtime.bigint();
    let pauseMs = 0;
    const progress = { completed: 0 };
    const contract = connection.contract;
    const runOpts = { ...opts, contract };

    if (!opts.outageTest) {
      await runTasks(tasks, opts.concurrency, rows, runOpts, progress);
    } else {
      const after = opts.outageAfter;
      const outageEnd = after + opts.outageCount;
      for (const task of tasks) {
        if (task.index < after) task.phase = 'normal';
        else if (task.index < outageEnd) task.phase = 'outage';
        else task.phase = 'recovery';
      }
      const normalTasks = tasks.slice(0, after);
      const outageTasks = tasks.slice(after, outageEnd);
      const recoveryTasks = tasks.slice(outageEnd);

      if (normalTasks.length > 0) {
        await runTasks(normalTasks, opts.concurrency, rows, runOpts, progress);
      }

      process.stderr.write(
        '\n=== OUTAGE TEST: stop Fabric now ===\n' +
          'Stop one or more containers in another terminal, e.g.:\n' +
          '  docker stop peer0.org1.example.com\n' +
          '  (or: docker stop orderer.example.com)\n' +
          `Waiting ${opts.outageWaitMs} ms, then submitting ${outageTasks.length} anchor(s) during the outage...\n\n`
      );
      const pauseStart1 = process.hrtime.bigint();
      await sleep(opts.outageWaitMs);
      pauseMs += Number(process.hrtime.bigint() - pauseStart1) / 1e6;

      await runTasks(outageTasks, opts.concurrency, rows, runOpts, progress);

      if (recoveryTasks.length > 0) {
        process.stderr.write(
          '\n=== OUTAGE TEST: restart Fabric now ===\n' +
            'Restart the container(s) you stopped, e.g.:\n' +
            '  docker start peer0.org1.example.com\n' +
            '  (or: docker start orderer.example.com)\n' +
            `Waiting ${opts.recoveryWaitMs} ms, then submitting ${recoveryTasks.length} recovery anchor(s)...\n\n`
        );
        const pauseStart2 = process.hrtime.bigint();
        await sleep(opts.recoveryWaitMs);
        pauseMs += Number(process.hrtime.bigint() - pauseStart2) / 1e6;
        await runTasks(recoveryTasks, opts.concurrency, rows, runOpts, progress);
      }
    }

    const endNs = process.hrtime.bigint();
    const elapsedS = Number(endNs - benchmarkStartNs) / 1e9;
    const pauseS = pauseMs / 1000;
    const activeElapsedS = Math.max(elapsedS - pauseS, 1e-9);

    const okRows = rows.filter((row) => row.ok);
    const failedRows = rows.filter((row) => !row.ok);
    const latenciesMs = okRows.map((row) => row.latency_ms);
    const latencyStats = summarizeLatencies(latenciesMs);

    const summary = {
      kind: 'real_fabric_prototype_benchmark',
      note:
        'Measured submission-to-commit latency on a local Hyperledger Fabric test network ' +
        '(endorsement + ordering + commit wait). This is a real Fabric prototype, not a ' +
        'large-scale benchmark, and is separate from the SimPy simulated ledger.',
      started_at: startedWall,
      finished_at: new Date().toISOString(),
      results_csv: opts.outCsv,
      config: {
        n: opts.n,
        concurrency: opts.concurrency,
        seq_start: opts.seqStart,
        n_records: opts.nRecords,
        gateway_id: opts.gatewayId,
        signature_provided: Boolean(opts.signature),
        root_mode: opts.rootMode,
        run_id: opts.runId,
        channel: connection.config.channelName,
        chaincode: connection.config.chaincodeName,
        msp_id: connection.config.mspId,
        peer_endpoint: connection.config.peerEndpoint,
        peer_host: connection.config.peerHost,
        network_dir: connection.config.networkDir,
        evaluate_timeout_ms: connection.config.evaluateTimeoutMs,
        endorse_timeout_ms: connection.config.endorseTimeoutMs,
        submit_timeout_ms: connection.config.submitTimeoutMs,
        commit_timeout_ms: connection.config.commitStatusTimeoutMs,
        outage_test: opts.outageTest,
        outage_after: opts.outageTest ? opts.outageAfter : null,
        outage_count: opts.outageTest ? opts.outageCount : null,
        outage_wait_ms: opts.outageTest ? opts.outageWaitMs : null,
        recovery_wait_ms: opts.outageTest ? opts.recoveryWaitMs : null,
      },
      software: {
        node: process.version,
        v8: process.versions.v8,
        platform: process.platform,
        arch: process.arch,
        os_release: os.release(),
        hostname: os.hostname(),
        cpu_model: os.cpus() && os.cpus().length > 0 ? os.cpus()[0].model : null,
        cpu_count: os.cpus() ? os.cpus().length : null,
        total_memory_mb: Math.round((os.totalmem() / (1024 * 1024)) * 10) / 10,
        '@hyperledger/fabric-gateway': await readPackageInfo('@hyperledger/fabric-gateway'),
        '@grpc/grpc-js': await readPackageInfo('@grpc/grpc-js'),
        '@hyperledger/fabric-protos': await readPackageInfo('@hyperledger/fabric-protos'),
      },
      summary: {
        n: opts.n,
        ok: okRows.length,
        failed: failedRows.length,
        success_rate: opts.n > 0 ? round(okRows.length / opts.n, 6) : null,
        latency_ms: latencyStats,
        elapsed_s: round(elapsedS, 6),
        pause_wait_s: round(pauseS, 6),
        active_elapsed_s: round(activeElapsedS, 6),
        throughput_tx_s: round(okRows.length / activeElapsedS, 3),
        attempted_throughput_tx_s: round(opts.n / activeElapsedS, 3),
      },
    };
    if (opts.outageTest) {
      summary.phases = phaseStats(rows, ['normal', 'outage', 'recovery']);
    }

    // Strip the internal taskPhase helper before writing the raw CSV.
    const csvRows = rows.map((row) => ({ ...row }));
    await fs.mkdir(path.dirname(opts.outCsv), { recursive: true });
    await fs.writeFile(opts.outCsv, writeCsv(csvRows), 'utf8');
    await fs.mkdir(path.dirname(opts.summaryOut), { recursive: true });
    await fs.writeFile(opts.summaryOut, JSON.stringify(summary, null, 2) + '\n', 'utf8');

    process.stderr.write(
      `\nDone: ${okRows.length}/${opts.n} committed, ${failedRows.length} failed, ` +
        `elapsed=${elapsedS.toFixed(2)}s, throughput=${summary.summary.throughput_tx_s} tx/s\n` +
        `Raw rows: ${opts.outCsv}\nSummary : ${opts.summaryOut}\n`
    );
    process.stdout.write(JSON.stringify(summary, null, 2) + '\n');
    if (opts.failOnError && failedRows.length > 0) return 1;
    return 0;
  } finally {
    connection.disconnect();
  }
}

async function main() {
  let opts;
  try {
    opts = parseOptions(process.argv.slice(2));
  } catch (err) {
    if (err instanceof UsageError || (err && err.name === 'UsageError')) {
      process.stderr.write(`Error: ${err.message}\n\n${USAGE}`);
      return 2;
    }
    throw err;
  }
  if (opts.help) {
    process.stdout.write(USAGE);
    return 0;
  }
  if (opts.outageTest) {
    process.stderr.write(
      'Outage test mode: you will be prompted to stop and restart Fabric containers during the run.\n' +
        'Tip: set FABRIC_COMMIT_TIMEOUT_MS=15000 (or similar) so commit waits do not block for 60s.\n'
    );
  }
  try {
    return await runBenchmark(opts);
  } catch (err) {
    const kind = isUnavailableError(err) ? 'Fabric unavailable' : 'Benchmark failed';
    process.stderr.write(`${kind}: ${formatError(err)}\n`);
    return isUnavailableError(err) ? 3 : 1;
  }
}

main()
  .then((code) => {
    process.exitCode = code;
  })
  .catch((err) => {
    process.stderr.write(`Fatal error: ${formatError(err)}\n`);
    process.exitCode = 1;
  });
