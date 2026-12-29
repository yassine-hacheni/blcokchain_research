#!/usr/bin/env node
/*
 * TrustChain-IoT -- command line client for the anchor chaincode.
 *
 * Usage:
 *   node cli.js submit --seq <n> --root <64-hex> --n <count> \
 *        --sealed-at <iso> --gateway-id <id> [--sig <hex>]
 *   node cli.js query --seq <n>
 *
 * On success a single JSON document is written to stdout.
 * On failure a single JSON error document is written to stderr and the
 * process exits with:
 *   2  usage error
 *   3  Fabric unavailable / timeout (service maps this to HTTP 503)
 *   4  transaction rejected (validation error, duplicate anchor, ...)
 *   5  anchor not found
 */

// Load lib.js lazily so `--help` works before `npm install` has been run.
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

const USAGE = `Usage:
  node cli.js submit --seq <n> --root <64-hex> --n <count> --sealed-at <iso> --gateway-id <id> [--sig <hex>]
  node cli.js query --seq <n>
  node cli.js --help

Options:
  --seq <positive integer>      batch sequence number (world-state key anchor:<seq>)
  --root, --root-hex <64 hex>   32-byte SHA-256 Merkle root
  --n, --n-records <count>      number of records in the batch (>= 1)
  --sealed-at <timestamp>       seal timestamp (ISO-8601 string or epoch)
  --gateway-id <id>             identifier of the sealing gateway
  --sig, --gateway-signature-hex <hex>   optional gateway signature (hex)

Environment: see fabric/README.md and loadConfig() in lib.js
  (FABRIC_NETWORK_DIR, FABRIC_CHANNEL, FABRIC_CHAINCODE, FABRIC_MSP_ID,
   FABRIC_PEER_ENDPOINT, FABRIC_PEER_TLS_CERT, FABRIC_CERT, FABRIC_KEY).

Exit codes: 0 ok, 2 usage, 3 Fabric unavailable, 4 rejected, 5 not found.
`;

class UsageError extends Error {
  constructor(message) {
    super(message);
    this.name = 'UsageError';
  }
}

/** Minimal long-option parser: supports "--opt value" and "--opt=value". */
function parseArgs(argv) {
  const options = {};
  const positional = [];
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === '--') {
      positional.push(...argv.slice(i + 1));
      break;
    }
    if (token === '-h' || token === '--help') {
      options.help = true;
    } else if (token.startsWith('--')) {
      const eq = token.indexOf('=');
      if (eq !== -1) {
        options[token.slice(2, eq)] = token.slice(eq + 1);
      } else if (i + 1 < argv.length && !argv[i + 1].startsWith('--')) {
        options[token.slice(2)] = argv[i + 1];
        i += 1;
      } else {
        options[token.slice(2)] = true;
      }
    } else {
      positional.push(token);
    }
  }
  return { options, positional };
}

function getOption(options, names) {
  for (const name of names) {
    const value = options[name];
    if (value !== undefined && value !== true) return String(value);
  }
  return undefined;
}

function requireOption(options, names, label) {
  const value = getOption(options, names);
  if (value === undefined || value === '') {
    throw new UsageError(`Missing required option ${label}`);
  }
  return value;
}

function emitError(kind, message, extra = {}) {
  process.stderr.write(JSON.stringify({ error: message, kind, ...extra }) + '\n');
}

function errorText(err) {
  return lib ? lib.formatError(err) : err && err.message ? err.message : String(err);
}

function classifyError(err) {
  if (err instanceof UsageError || (err && err.name === 'UsageError')) {
    return { kind: 'usage', exitCode: 2 };
  }
  const message = errorText(err);
  if (/Anchor not found/i.test(message)) {
    return { kind: 'not_found', exitCode: 5 };
  }
  if (lib && lib.isUnavailableError(err)) {
    return { kind: 'unavailable', exitCode: 3 };
  }
  if (/dependencies are not installed/i.test(message)) {
    return { kind: 'unavailable', exitCode: 3 };
  }
  return { kind: 'rejected', exitCode: 4 };
}

async function runSubmit(options) {
  const seq = requireOption(options, ['seq'], '--seq');
  const rootHex = requireOption(options, ['root', 'root-hex'], '--root');
  const nRecords = requireOption(options, ['n', 'n-records'], '--n');
  const sealedAt = requireOption(options, ['sealed-at'], '--sealed-at');
  const gatewayId = requireOption(options, ['gateway-id'], '--gateway-id');
  const signature = getOption(options, ['sig', 'gateway-signature-hex']) || '';
  const { connectFabric, submitAnchor } = requireLib();

  const connection = await connectFabric();
  try {
    const result = await submitAnchor(connection.contract, {
      seq,
      rootHex,
      nRecords,
      sealedAt,
      gatewayId,
      gatewaySignatureHex: signature,
    });
    return result;
  } finally {
    connection.disconnect();
  }
}

async function runQuery(options) {
  const seq = requireOption(options, ['seq'], '--seq');
  const { connectFabric, queryAnchor } = requireLib();
  const connection = await connectFabric();
  try {
    return await queryAnchor(connection.contract, seq);
  } finally {
    connection.disconnect();
  }
}

async function main(argv) {
  const { options, positional } = parseArgs(argv);
  if (options.help || positional.length === 0 || positional[0] === 'help') {
    process.stdout.write(USAGE);
    return options.help || positional[0] === 'help' ? 0 : 2;
  }
  const command = positional[0];
  let result;
  if (command === 'submit') {
    result = await runSubmit(options);
  } else if (command === 'query') {
    result = await runQuery(options);
  } else {
    throw new UsageError(`Unknown command: ${command}`);
  }
  process.stdout.write(JSON.stringify(result, null, 2) + '\n');
  return 0;
}

main(process.argv.slice(2))
  .then((code) => {
    process.exitCode = code;
  })
  .catch((err) => {
    const { kind, exitCode } = classifyError(err);
    const message = errorText(err);
    const extra = {};
    if (err && err.txId) extra.tx_id = String(err.txId);
    if (err && err.blockNumber !== undefined && err.blockNumber !== null) {
      extra.block_number = err.blockNumber;
    }
    if (err && err.code !== undefined && err.code !== null && typeof err.code !== 'number') {
      extra.code = String(err.code);
    }
    if (kind === 'usage') {
      process.stderr.write(USAGE + '\n');
    }
    emitError(kind, message, extra);
    process.exitCode = exitCode;
  });
