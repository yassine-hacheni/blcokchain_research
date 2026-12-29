/*
 * TrustChain-IoT -- Hyperledger Fabric Gateway client library.
 *
 * Connects to the Org1 peer (gateway) of a local fabric-samples test-network
 * using the standard test-network identities and TLS certificates. Every path
 * can be overridden through environment variables; see loadConfig().
 *
 * Required environment (all optional, defaults target fabric-samples):
 *   FABRIC_NETWORK_DIR       path to fabric-samples/test-network
 *   FABRIC_CHANNEL           channel name                (default mychannel)
 *   FABRIC_CHAINCODE         chaincode name              (default anchor)
 *   FABRIC_MSP_ID            client MSP id               (default Org1MSP)
 *   FABRIC_PEER_ENDPOINT     gateway peer endpoint      (default localhost:7051)
 *   FABRIC_PEER_HOST         TLS server name override   (default peer0.org1.example.com)
 *   FABRIC_PEER_TLS_CERT     peer TLS CA certificate path
 *   FABRIC_CERT              client X.509 certificate path (PEM)
 *   FABRIC_KEY               client private key file OR keystore directory
 *   FABRIC_USER              org1 user name              (default User1@org1.example.com)
 *   FABRIC_ORG_DOMAIN        org1 domain                  (default org1.example.com)
 *   FABRIC_EVALUATE_TIMEOUT_MS     (default 5000)
 *   FABRIC_ENDORSE_TIMEOUT_MS      (default 15000)
 *   FABRIC_SUBMIT_TIMEOUT_MS       (default 5000)
 *   FABRIC_COMMIT_TIMEOUT_MS       (default 60000)
 *
 * NOTE: @hyperledger/fabric-gateway is pinned to ~1.7.x in package.json so the
 * client keeps working on Node 18 (newer releases require Node 20.9+/22.12+).
 */

import * as grpc from '@grpc/grpc-js';
import { connect, hash, signers } from '@hyperledger/fabric-gateway';
import { promises as fs } from 'node:fs';
import * as crypto from 'node:crypto';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';

const CLIENT_DIR = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(CLIENT_DIR, '..', '..');

function parseIntEnv(value, fallback, label) {
  if (value === undefined || value === null || value === '') return fallback;
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    throw new Error(`${label} must be a positive number (got ${JSON.stringify(value)})`);
  }
  return Math.floor(parsed);
}

async function pathExists(target) {
  try {
    await fs.access(target);
    return true;
  } catch {
    return false;
  }
}

/**
 * Locate fabric-samples/test-network. Order:
 *   1. FABRIC_NETWORK_DIR (explicit, resolved relative to cwd)
 *   2. <repo>/fabric-samples/test-network  (sibling of fabric/)
 *   3. <repo>/fabric/fabric-samples/test-network (sibling of client/)
 */
export async function resolveNetworkDir(env = process.env) {
  if (env.FABRIC_NETWORK_DIR) {
    return path.resolve(env.FABRIC_NETWORK_DIR);
  }
  const candidates = [
    path.join(REPO_ROOT, 'fabric-samples', 'test-network'),
    path.join(CLIENT_DIR, '..', 'fabric-samples', 'test-network'),
  ];
  for (const candidate of candidates) {
    if (await pathExists(candidate)) return path.resolve(candidate);
  }
  // Fall back to the documented default; connection will fail with a clear
  // file-not-found error listing the missing path.
  return path.resolve(candidates[0]);
}

/**
 * Build the client configuration from environment variables.
 * Files are not read here; see connectFabric().
 */
export async function loadConfig(env = process.env) {
  const networkDir = await resolveNetworkDir(env);
  const orgDomain = env.FABRIC_ORG_DOMAIN || 'org1.example.com';
  const orgDir = path.join(networkDir, 'organizations', 'peerOrganizations', orgDomain);
  const user = env.FABRIC_USER || `User1@${orgDomain}`;
  const peerEndpoint = env.FABRIC_PEER_ENDPOINT || 'localhost:7051';
  const peerHost =
    env.FABRIC_PEER_HOST ||
    (/^(localhost|127\.0\.0\.1)(:|$)/.test(peerEndpoint)
      ? `peer0.${orgDomain}`
      : peerEndpoint.split(':')[0]);

  const userMspDir = path.join(orgDir, 'users', user, 'msp');
  const tlsCertPath = env.FABRIC_PEER_TLS_CERT
    ? path.resolve(env.FABRIC_PEER_TLS_CERT)
    : path.join(orgDir, 'peers', `peer0.${orgDomain}`, 'tls', 'ca.crt');
  const certPath = env.FABRIC_CERT
    ? path.resolve(env.FABRIC_CERT)
    : path.join(userMspDir, 'signcerts', `${user}-cert.pem`);
  const keyPath = env.FABRIC_KEY
    ? path.resolve(env.FABRIC_KEY)
    : path.join(userMspDir, 'keystore');

  return {
    clientDir: CLIENT_DIR,
    repoRoot: REPO_ROOT,
    networkDir,
    orgDir,
    user,
    mspId: env.FABRIC_MSP_ID || 'Org1MSP',
    channelName: env.FABRIC_CHANNEL || 'mychannel',
    chaincodeName: env.FABRIC_CHAINCODE || 'anchor',
    peerEndpoint,
    peerHost,
    tlsCertPath,
    certPath,
    keyPath,
    evaluateTimeoutMs: parseIntEnv(env.FABRIC_EVALUATE_TIMEOUT_MS, 5000, 'FABRIC_EVALUATE_TIMEOUT_MS'),
    endorseTimeoutMs: parseIntEnv(env.FABRIC_ENDORSE_TIMEOUT_MS, 15000, 'FABRIC_ENDORSE_TIMEOUT_MS'),
    submitTimeoutMs: parseIntEnv(env.FABRIC_SUBMIT_TIMEOUT_MS, 5000, 'FABRIC_SUBMIT_TIMEOUT_MS'),
    commitStatusTimeoutMs: parseIntEnv(env.FABRIC_COMMIT_TIMEOUT_MS, 60000, 'FABRIC_COMMIT_TIMEOUT_MS'),
    hashAlgorithm: 'SHA-256',
  };
}

/**
 * Resolve the private key file. If keyPath is a directory (the default
 * test-network keystore layout) the first non-hidden file is used.
 */
export async function resolveKeyFile(keyPath) {
  let stat;
  try {
    stat = await fs.stat(keyPath);
  } catch (err) {
    throw new Error(
      `Fabric client private key not found at ${keyPath}. ` +
        'Run fabric/scripts/deploy.sh or set FABRIC_KEY to a key file/keystore directory. ' +
        `(${err.code || err.message})`
    );
  }
  if (stat.isFile()) return keyPath;
  if (!stat.isDirectory()) {
    throw new Error(`Fabric client key path is neither a file nor a directory: ${keyPath}`);
  }
  const entries = await fs.readdir(keyPath);
  const candidates = entries.filter((name) => !name.startsWith('.')).sort();
  if (candidates.length === 0) {
    throw new Error(`No private key file found in keystore directory ${keyPath}`);
  }
  return path.join(keyPath, candidates[0]);
}

async function readRequiredFile(filePath, label) {
  try {
    return await fs.readFile(filePath);
  } catch (err) {
    throw new Error(
      `${label} not found at ${filePath}. Check FABRIC_NETWORK_DIR / certificate env vars. ` +
        `(${err.code || err.message})`
    );
  }
}

export async function newGrpcConnection(config) {
  const tlsRootCert = await readRequiredFile(config.tlsCertPath, 'Peer TLS CA certificate');
  const credentials = grpc.credentials.createSsl(tlsRootCert);
  return new grpc.Client(config.peerEndpoint, credentials, {
    'grpc.ssl_target_name_override': config.peerHost,
    'grpc.default_authority': config.peerHost,
  });
}

export async function newIdentity(config) {
  const credentials = await readRequiredFile(config.certPath, 'Client certificate');
  return { credentials, mspId: config.mspId };
}

export async function newSigner(config) {
  const keyFilePath = await resolveKeyFile(config.keyPath);
  const privateKeyPem = await readRequiredFile(keyFilePath, 'Client private key');
  const privateKey = crypto.createPrivateKey(privateKeyPem);
  return signers.newPrivateKeySigner(privateKey);
}

/**
 * Connect to the Fabric Gateway and return the anchor contract handle.
 *
 * @param {object} [env] environment variables (defaults to process.env)
 * @returns {Promise<{config: object, client: grpc.Client, gateway: object, contract: object, disconnect: () => void}>}
 */
export async function connectFabric(env = process.env) {
  const config = await loadConfig(env);
  let client;
  try {
    client = await newGrpcConnection(config);
    const identity = await newIdentity(config);
    const signer = await newSigner(config);
    const gateway = connect({
      client,
      identity,
      signer,
      // Default hashing is SHA-256; state it explicitly for clarity.
      hash: hash.sha256,
      evaluateOptions: () => ({ deadline: Date.now() + config.evaluateTimeoutMs }),
      endorseOptions: () => ({ deadline: Date.now() + config.endorseTimeoutMs }),
      submitOptions: () => ({ deadline: Date.now() + config.submitTimeoutMs }),
      commitStatusOptions: () => ({ deadline: Date.now() + config.commitStatusTimeoutMs }),
    });
    const network = gateway.getNetwork(config.channelName);
    const contract = network.getContract(config.chaincodeName);
    return {
      config,
      client,
      gateway,
      contract,
      disconnect: () => disconnect(gateway, client),
    };
  } catch (err) {
    if (client) {
      try {
        client.close();
      } catch {
        /* ignore close errors */
      }
    }
    throw err;
  }
}

/** Close the Gateway and underlying gRPC client. Safe to call with undefined args. */
export function disconnect(gateway, client) {
  if (gateway) {
    try {
      gateway.close();
    } catch {
      /* ignore */
    }
  }
  if (client) {
    try {
      client.close();
    } catch {
      /* ignore */
    }
  }
}

/** Convert an anchor object to the positional arguments expected by anchorBatch(). */
export function anchorArguments(anchor) {
  if (!anchor || typeof anchor !== 'object') {
    throw new TypeError('anchor must be an object');
  }
  const missing = [];
  for (const field of ['seq', 'rootHex', 'nRecords', 'sealedAt', 'gatewayId']) {
    if (anchor[field] === undefined || anchor[field] === null || anchor[field] === '') {
      missing.push(field);
    }
  }
  if (missing.length > 0) {
    throw new TypeError(`anchor is missing required field(s): ${missing.join(', ')}`);
  }
  const signature =
    anchor.gatewaySignatureHex === undefined || anchor.gatewaySignatureHex === null
      ? ''
      : String(anchor.gatewaySignatureHex);
  return [
    String(anchor.seq),
    String(anchor.rootHex),
    String(anchor.nRecords),
    String(anchor.sealedAt),
    String(anchor.gatewayId),
    signature,
  ];
}

/**
 * Submit an anchor via the Fabric Gateway and WAIT for it to commit.
 *
 * Implementation note: contract.submitAsync() endorses + submits the
 * transaction; submitted.getStatus() blocks until the transaction is
 * committed and validates successfully (this is exactly what
 * contract.submitTransaction() does internally, except it also exposes the
 * transaction id and block number needed for the benchmark).
 *
 * Latency measured by callers spans endorsement + ordering + commit wait.
 *
 * @returns {Promise<object>} stored anchor record plus blockNumber
 */
export async function submitAnchor(contract, anchor) {
  const args = anchorArguments(anchor);
  const submitted = await contract.submitAsync('anchorBatch', { arguments: args });
  const txId = submitted.getTransactionId();
  const resultBytes = submitted.getResult();

  let status;
  try {
    status = await submitted.getStatus();
  } catch (err) {
    if (err && typeof err === 'object' && err.txId === undefined) {
      err.txId = txId;
    }
    throw err;
  }

  const blockNumber =
    status && status.blockNumber !== undefined && status.blockNumber !== null
      ? Number(status.blockNumber)
      : null;

  if (!status || !status.successful) {
    const err = new Error(
      `Transaction ${status && status.transactionId ? status.transactionId : txId} ` +
        `failed to commit with status code ${status ? status.code : 'UNKNOWN'}`
    );
    err.name = 'FabricCommitError';
    err.txId = (status && status.transactionId) || txId;
    err.blockNumber = blockNumber;
    err.code = status ? status.code : undefined;
    throw err;
  }

  const text = Buffer.from(resultBytes).toString('utf8');
  let record;
  try {
    record = JSON.parse(text);
  } catch (err) {
    throw new Error(`anchorBatch returned non-JSON result: ${JSON.stringify(text.slice(0, 200))}`);
  }
  return {
    ...record,
    txId: record.txId || status.transactionId || txId,
    blockNumber,
  };
}

/** Evaluate getAnchor and return the raw JSON string (no commit). */
export async function evaluateAnchor(contract, seq) {
  const resultBytes = await contract.evaluateTransaction('getAnchor', String(seq));
  return Buffer.from(resultBytes).toString('utf8');
}

/** Evaluate getAnchor and return the parsed anchor record. */
export async function queryAnchor(contract, seq) {
  const text = await evaluateAnchor(contract, seq);
  try {
    return JSON.parse(text);
  } catch (err) {
    throw new Error(`getAnchor returned non-JSON result: ${JSON.stringify(text.slice(0, 200))}`);
  }
}

/** Evaluate anchorExists and return a boolean. */
export async function anchorExists(contract, seq) {
  const resultBytes = await contract.evaluateTransaction('anchorExists', String(seq));
  return Buffer.from(resultBytes).toString('utf8').trim() === 'true';
}

/** Evaluate getAllAnchors and return the parsed array. */
export async function queryAllAnchors(contract) {
  const resultBytes = await contract.evaluateTransaction('getAllAnchors');
  const text = Buffer.from(resultBytes).toString('utf8');
  try {
    return JSON.parse(text);
  } catch (err) {
    throw new Error(`getAllAnchors returned non-JSON result: ${JSON.stringify(text.slice(0, 200))}`);
  }
}

/** Evaluate getAnchorHistory and return the parsed array. */
export async function queryAnchorHistory(contract, seq) {
  const resultBytes = await contract.evaluateTransaction('getAnchorHistory', String(seq));
  const text = Buffer.from(resultBytes).toString('utf8');
  try {
    return JSON.parse(text);
  } catch (err) {
    throw new Error(`getAnchorHistory returned non-JSON result: ${JSON.stringify(text.slice(0, 200))}`);
  }
}

/** Extract a readable message (including gateway error details) from any error. */
export function formatError(err) {
  if (!err) return 'unknown error';
  let message = err.message || String(err);
  if (Array.isArray(err.details) && err.details.length > 0) {
    const detailText = err.details
      .map((detail) => (detail && detail.message ? detail.message : String(detail)))
      .filter(Boolean)
      .join('; ');
    if (detailText && !message.includes(detailText)) {
      message += ` | details: ${detailText}`;
    }
  }
  if (err.code !== undefined && err.code !== null) {
    message += ` [code=${typeof err.code === 'bigint' ? err.code.toString() : err.code}]`;
  }
  return message;
}

/**
 * Heuristic: does this error mean Fabric itself is unreachable/unresponsive
 * (as opposed to a chaincode validation / duplicate-anchor rejection)?
 */
export function isUnavailableError(err) {
  if (!err) return false;
  const code = typeof err.code === 'number' ? err.code : Number(err.code);
  // gRPC status codes: 4 = DEADLINE_EXCEEDED, 14 = UNAVAILABLE.
  if (code === 14 || code === 4) return true;
  const text = `${err.name || ''} ${err.message || ''} ${formatError(err)}`;
  return /UNAVAILABLE|DEADLINE_EXCEEDED|Failed to connect|No connection established|ECONNREFUSED|connection (?:closed|refused|reset)|timed? ?out|deadline exceeded/i.test(
    text
  );
}
