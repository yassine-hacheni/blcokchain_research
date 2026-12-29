# TrustChain-IoT : simulation, backend, dashboard et prototype Fabric

Projet de simulation locale et reproductible des compromis centraux de
**TrustChain-IoT** : ancrage Merkle par lots sur un ledger de type Hyperledger
Fabric, révocation par réputation, et interaction entre les deux.

> **Distinction importante**
> * Le **moteur SimPy** (`src/`) et le **ledger simulé** (`src/core/ledger.py`)
>   sont un modèle de simulation : ils ne constituent **pas** un réseau
>   Hyperledger Fabric déployé.
> * Le **backend FastAPI** (`backend/`) et l'**interface React/TS**
>   (`frontend/`) pilotent et visualisent uniquement l'état produit par le
>   moteur ; l'UI ne fabrique aucun résultat.
> * Le **prototype Fabric** (`fabric/`) est un petit réseau local réel
>   (chaincode `anchor` + client Gateway + benchmark) séparé du simulateur. Il
>   nécessite Docker et `fabric-samples` et n'est pas exécuté par le simulateur.
> * Les résultats simulés et les mesures Fabric sont stockés dans des dossiers
>   séparés (`results/s*` vs `results/fabric`) et étiquetés comme tels.

Voir `docs/implementation_status.md` pour le tableau
implémenté / simulé / réel, `docs/methodology.md` pour la méthodologie et
`fabric/README.md` / `docs/fabric_prototype.md` pour Fabric.

---

## 1. Problématiques et scénarios

| Scénario | Question | Config |
|---|---|---|
| **S1** ancrage par lots | Effet de la taille de batch `B` et de l'intervalle `T` sur débit, latence, coût d'ancrage et délai de détection de falsification (RQ1) | `configs/s1_batch_interval.yaml` |
| **S1-audit** | Comparaison des stratégies d'audit (`hybrid`, `verify_after_commit`, `periodic_full`, `random_sampling`, `on_demand`) : détection, délai, charge | `configs/s1_audit_strategies.yaml` |
| **S1-tamper** | Scénarios de falsification : `pre_anchoring`, `historical`, `multiple`, `selective`, `repeated` | `configs/s1_tamper_scenarios.yaml` |
| **S1-queue** | Capacité finie de la gateway : saturation à 50/100/200/500 rec/s, files, drops, backpressure | `configs/s1_queue_loads.yaml` |
| **S2** révocation | Fenêtre de dommage `W = t_revoke − t_compromise` contre révocation manuelle / périodique, faux positifs, attaques multi-devices | `configs/s2_revocation.yaml` |
| **S2-profils** | Attaquants multiples (2/5/10 %), intermittent, graduel, faible intensité, coordonné | `configs/s2_attack_profiles.yaml` |
| **S2-réputation** | EWMA vs fenêtre glissante, balayage `τ`, poids de sévérité, seuil fixe vs adaptatif, récupération (`α` configurable, testé à 0.9 dans la grille finale) | `configs/s2_reputation.yaml` |
| **S3** combiné | Ancrage + révocation simultanés, politiques `anchor_all`, `reject_pending`, `anchor_mark_revoked`, ledger ralenti/défaillant pendant l'attaque | `configs/s3_combined.yaml` |
| **Sensibilité** | S1/S3 sous les profils de ledger `fast`, `normal`, `slow`, `congested` | `analysis/sensitivity.py` |

---

## 2. Approche de simulation

- **Événements discrets (SimPy)** : des heures de trafic s'exécutent en quelques secondes.
- **Cryptographie réelle** : signatures Ed25519, SHA-256, arbre de Merkle et
  preuves d'inclusion réels ; coûts CPU mesurés réellement.
- **Ledger simulé paramétrable** (`src/core/ledger.py`) : profils
  `fast/normal/slow/congested`, latence log-normale, `failure_rate` avec
  retries, fenêtres d'indisponibilité, congestion variable dans le temps
  (`time_varying`), suivi des transactions échouées et des ancres en vol.
- **Gateway avec capacité finie** (`src/core/gateway.py`) : file d'entrée
  SimPy (`queue_capacity`), débit de service (`service_rate_rec_s`),
  backpressure avec retries puis drop, métriques de file (longueur, attente,
  overflows, drops). Sans `service_rate_rec_s`, le chemin synchrone historique
  reste disponible.
- **Audit** (`src/core/auditor.py`) : ré-audit complet, vérification à la
  commission, échantillonnage par preuves, audit à la demande ; métriques de
  charge (records/preuves vérifiés, records/s, CPU d'audit).
- **Réputation** : EWMA ou fenêtre glissante, poids de sévérité par type de
  violation, seuil fixe ou adaptatif, historique et métriques de récupération.
- **Comparaison fair de S2** : toutes les stratégies (manuelle, périodique,
  réputation) consomment le **même signal d'alerte observé**
  (`gateway.on_violation`) ; la vérité terrain de l'injecteur ne sert qu'au
  scoring.
- **Reproductibilité** : chaque run est défini par `(config, seed)` ; les
  stratégies comparées partagent les mêmes seeds et le même plan d'attaque ;
  les runs API sauvegardent config, seed, version logicielle, CSV bruts et
  métadonnées.

### Architecture logique

```
 Devices simulés ──► Gateway (file finie + worker SimPy) ──► Ledger simulé
 (Ed25519, compteur,   (vérif. signature, fraîcheur,           (latence, profils,
  sel, timestamp)       batch, Merkle, réputation,              pannes, retries,
                        politiques de révocation)              flags in-flight)
                              │
                              ▼
                        Store off-chain ◄── Auditeur (audit complet / sampling)
                              ▲
                  Injecteur d'attaques (labels = ground truth)
                              │
                       Collecteur de métriques ──► CSV ──► Analyse / figures
                              │
                     Backend FastAPI (REST + SSE + SQLite) ──► UI React/TS
```

Le prototype Fabric (`fabric/`) est un chemin séparé : chaincode
`anchor` → Gateway client → service d'intégration HTTP → éventuel adaptateur
Python `src/adapters/fabric_http.py`.

---

## 3. Technologies

| Domaine | Technologie | Rôle |
|---|---|---|
| Simulation | Python 3.10+/3.12, SimPy 4.1 | Moteur à événements discrets, files |
| Crypto | `cryptography` 43 | Ed25519 |
| Données / stats | NumPy 2.1, pandas 2.2, SciPy 1.14 | Charges, métriques, tests appariés, IC bootstrap |
| Visualisation | Matplotlib 3.9 | Figures d'analyse |
| Backend | FastAPI, Pydantic, Uvicorn, SQLite, SSE | Config validation, runs, sessions live, dashboard |
| Frontend | React + TypeScript + Vite, React Flow, Recharts | Éditeur de scénario, visualisation live, dashboard |
| Fabric (séparé) | JavaScript chaincode, Node.js Fabric Gateway, Docker | Prototype réel local + benchmark de latence |
| Tests | pytest, httpx/TestClient | Unitaires, scénarios, API, live |
| Conteneurs | Docker / Compose (optionnel) | Exécution isolée |

Versions figées dans `requirements.txt`.

---

## 4. Structure du dépôt

```
trustchain-sim/
├── Dockerfile, docker-compose.yml, Makefile, requirements.txt
├── configs/
│   ├── s1_batch_interval.yaml, s1_audit_strategies.yaml,
│   ├── s1_tamper_scenarios.yaml, s1_queue_loads.yaml
│   ├── s2_revocation.yaml, s2_attack_profiles.yaml, s2_reputation.yaml
│   └── s3_combined.yaml
├── src/
│   ├── core/        device, gateway (file, réputation, politiques),
│   │                merkle, ledger (profils, pannes), offchain, auditor
│   ├── attacks/     injector (tamper, plans de compromission, labels)
│   ├── metrics/     collector, trace (séries temporelles UI)
│   ├── scenarios/   common, s1_batch_interval, s2_revocation, s3_combined
│   ├── adapters/    interface ledger : simulated / fabric HTTP
│   ├── version.py
│   └── run.py       CLI batch
├── backend/         app (FastAPI), models (Pydantic), runner, live, results, store
├── frontend/        React + TS + Vite (React Flow, Recharts)
├── fabric/          chaincode anchor, client Gateway, scripts, service, benchmark
├── analysis/        analyze.py, sensitivity.py
├── docs/            methodology.md, implementation_status.md, fabric_prototype.md
├── tests/           core, scénarios, queueing, ledger, tamper/audit, S2, S3, API
└── results/         sorties brutes CSV/JSON, figures, runs API
```

---

## 5. Modèle commun (mise à jour)

### Enregistrement et signature
- `m = encode(ID, t, n, D)` ; sel `r` ; `h = SHA256(0x00 ‖ r ‖ m)` ;
  signature Ed25519 de `h`.
- Les feuilles internes Merkle utilisent un préfixe de domaine distinct.

### Gateway
- Acceptation si signature valide, device actif, compteur strictement
  croissant, timestamp dans la fenêtre (`rejected_signature`, `rejected_replay`,
  `rejected_stale`, `rejected_revoked`).
- Violations douces (acceptées mais `x < 1` pour la réputation) : trou de
  compteur, payload `POLICY:...`, rafale au-delà de `burst_limit` dans
  `burst_window_s`.
- Batch scellé si `pending ≥ B` ou `T` secondes après le premier record en
  attente. La racine Merkle et la transaction d'ancrage
  `⟨seq, R, n, t, G, σ_G⟩` sont signées réellement.
- **File finie** : si `gateway.service_rate_rec_s` est configuré et qu'un
  environnement SimPy existe, les records passent par une `Store` SimPy
  (capacité `queue_capacity`, service `1/service_rate_rec_s` par record,
  backpressure `max_retries`/`retry_delay_s`). Les drops et overflows sont
  comptés.
- **Révocation** : `revoked_at`, politique `anchor_all` / `reject_pending` /
  `anchor_mark_revoked`, hooks `on_revoke`, `on_pending_decision`.

### Ledger simulé
- `LedgerConditions` : `profile` (`fast`, `normal`, `slow`, `congested`),
  `median_s`, `sigma`, `failure_rate`, `max_retries`, `retry_delay_s`,
  `unavailable_windows`, `time_varying`.
- Une ancre peut échouer définitivement (`committed=False`,
  `committed_at=inf`, `attempts`, `failed_attempts`) ; `flag_in_flight` marque
  les sources révoquées sur les ancres scellées non encore commitées.

### Réputation
- EWMA : `S_i(t) = α S_i(t−1) + (1−α)(1 − severity)` ; fenêtre glissante :
  moyenne des `x` sur `window_size` événements.
- Sévérité : poids par type (`severity_weights`, défaut 1, `replay` 0.5).
- Quarantaine si `S < τ` (fixe) ou `τ_eff = clip(mean − k·std, min, max)`
  (adaptatif, flotte ≥ 3 devices).
- L'historique `reputation_history` alimente les métriques et la UI.

### Charge
- `N` devices, taux global `λ`, par device `λ/N`, processus de Poisson avec
  flux RNG indépendants ; mode `bursty` (`period_s`, `burst_duration_s`,
  `burst_multiplier`, `phase_s`).

---

## 6. Détails des scénarios

### S1 — batch / intervalle

- Grille : `B ∈ {1,10,50,100}` × `T ∈ {1,5,15,30}` × 30 seeds, 600 s
  (warm-up 60 s), `λ = 50 rec/s` (`lambda_levels: [50, 200]` pour la variante).
- **Baseline S1-b** (`include_baseline: true`) : base de données seule, sans
  ancrage, détection 0 % par construction.
- **Falsification** : `pre_anchoring` (défaut, record encore non ancré),
  `historical` (record déjà ancré), `multiple` (plusieurs records),
  `selective` (champ choisi : payload, timestamp, counter, salt, device_id),
  `repeated` (plusieurs événements). Les labels ground truth sont produits par
  l'injecteur (`n_ground_truth_tamper_labels`).
- **Audit** : `hybrid` (défaut), `verify_after_commit`, `periodic_full`,
  `random_sampling` (`sample_fraction`), `on_demand` (`on_demand_times_s`).
  `verify_after_commit` seul ne détecte pas une falsification post-commit ;
  c'est un résultat attendu.
- **Métriques** : débit offert/accepté, drops/overflows/retries, attente et
  longueur de file, latences bout-en-bout (moyenne, p50, p95, p99), latence
  d'ancrage (p50/p95), ancres échouées/retries/attentes d'indisponibilité,
  charge d'audit (records/preuves vérifiés, records/s, CPU), détection et
  délai, coût octets/record et CPU/record.
- **Frontière de Pareto** coût d'ancrage vs délai de détection.

### S1 queue — capacité gateway

`λ ∈ {50, 100, 200, 500}` rec/s, gateway 150 rec/s, file 200, backpressure.
En dessous de la capacité : aucun drop, débit ≈ offert. Au-dessus : le débit
accepté sature (~150 rec/s), la file se remplit et les records sont droppés
après les retries.

### S2 — révocation

Stratégies comparées à signaux d'alerte identiques (`fairness.alert_threshold`,
`fairness.alert_window_s`) :

| Stratégie | Règle |
|---|---|
| Manuelle | Alerte cumulée ≥ seuil sur la fenêtre, puis délai LogNormal (profils `normal`, `delayed`, `missed` avec `miss_prob` ; la config finale utilise `normal` et `missed`) |
| Périodique | À chaque tick `P`, révoque les devices dont la somme des alertes du tick dépasse le seuil |
| Réputation | EWMA / fenêtre glissante, poids de sévérité, seuil fixe ou adaptatif ; quarantaine si `S < τ` |

- Sous-scénarios : `s2a` (30 % violations, 1 compromis), `s2b` (5 % discret),
  `s2c` (anomalies bénignes seules), `s2d` (mixte pour courbe ROC).
- Profils étendus : `compromise_fraction` (multi-devices), `intermittent`,
  `gradual`, faible intensité, `coordinated` (fenêtres partagées).
- Métriques : `damage_window_s` (médiane par device, détectés seulement),
  `malicious_accepted` avant révocation, `fp_rate` / `fn_rate`,
  `accepted_ratio`, `compromised_revocation_rate`, récupération de réputation
  après anomalies bénignes (`benign_reputation_dips`,
  `benign_recovery_time_mean_s`), métriques de file.

### S3 — combiné ancrage + révocation

- Attaques pendant que des records du device révoqué sont encore **pending**
  (batch ouvert) ou **in-flight** (ancre scellée non encore commitée).
- Politiques :
  * `anchor_all` : tous les records acceptés restent ancrés ;
  * `reject_pending` : les records du device dans le batch ouvert sont retirés
    avant scellement (`on_pending_decision`) ;
  * `anchor_mark_revoked` : les records restent ancrés mais la source est
    marquée révoquée sur les ancres en vol et les batches scellés ensuite.
- « Pending at revocation » = records acceptés du device non encore dans une
  ancre **commitée** au moment de la révocation (ouvert + in-flight). Chaque
  record pending est classé en `pending_anchored`, `pending_rejected`,
  `pending_marked` ou `pending_failed_anchor`.
- Le ledger peut être ralenti/défaillant pendant la fenêtre d'attaque
  (`ledger.time_varying`), avec métriques de latence de commit globale et
  pendant l'attaque, retries, échecs et vérification d'intégrité finale.

---

## 7. Backend API et interface

### Backend FastAPI (`backend/`)

Lancer : `python -m backend.app` (ou `make backend`) → `http://127.0.0.1:8000`,
documentation interactive sur `/docs`.

- **Configs** : `GET /api/configs/defaults/{s1|s2|s3}` (validées par Pydantic),
  `POST /api/configs/validate`.
- **Runs batch reproductibles** : `POST /api/runs` exécute
  `python -m src.run` dans un sous-processus isolé, sauvegarde `config.yaml`,
  `config.json`, `metadata.json` (version, Python, seeds), `run.log`,
  `runs.csv` et `traces/`; suivi de progression, annulation, export CSV/JSON.
  Le moteur reste totalement indépendant de l'API.
- **Sessions live** (`/api/live/sessions`) : le moteur SimPy tourne dans un
  thread backend ; start/pause/resume/step/reset/speed ; événements horodatés ;
  flux **SSE** (`/stream`), séries temporelles (file, débit, réputation),
  records/batches/devices inspectables, politiques S3 et alertes S2 visibles.
- **Dashboard** : lit les CSV bruts (`results/*/runs.csv`) :
  `GET /api/experiments`, `/filters`, `/rows`, `/summary` (moyenne, écart-type,
  médiane, p95, IC), `/export`, et `POST /api/compare` pour les comparaisons
  côte à côte. Toute métrique affichée est dérivée des sorties brutes.

### Frontend React/TS (`frontend/`)

- **Live Simulation** : éditeur de configuration S1/S2/S3, contrôles
  start/pause/resume/step/reset/vitesse, diagramme **React Flow**
  (devices → file gateway → batching → ancres → ledger simulé → auditeur),
  inspection des records/batches/devices, graphiques Recharts (file, débit,
  réputation), flux d'événements, KPI. Libellé explicite : ledger simulé, pas
  un réseau Fabric déployé.
- **Batch Runs** : soumission de runs, progression, résultats, log, export.
- **Metrics Dashboard** : filtres (seed, scénario/attaque, stratégie, méthode,
  politique, stratégie d'audit, scénario de falsification), tableaux de
  groupes, graphiques, export CSV/JSON, comparateur multi-spécifications.
- **About / Methodology** : statut implémenté/simulé/réel et traçabilité.

```bash
# Terminal 1
python -m backend.app

# Terminal 2
cd frontend
npm install
npm run dev        # http://localhost:5173 (proxy /api -> 127.0.0.1:8000)
# ou build servi par FastAPI : npm run build puis http://127.0.0.1:8000
```

---

## 8. Prototype Hyperledger Fabric (`fabric/`)

Prototype réel séparé pour valider l'ancrage de racines Merkle sur un réseau
Fabric local (`fabric-samples/test-network`) :

- `fabric/chaincode/anchor/` : chaincode JavaScript `AnchorContract`
  (`anchorBatch`, `getAnchor`, `anchorExists`, `getAllAnchors`), stocke
  uniquement racine + métadonnées (pas les payloads), émet `AnchorCommitted`.
- `fabric/client/` : client Node.js Fabric Gateway (`cli.js`, `benchmark.js`)
  mesurant la latence submit→commit et écrivant
  `results/fabric/fabric_benchmark.csv` + résumé JSON.
- `fabric/scripts/` : `deploy.sh` (réseau + déploiement chaincode),
  `run_benchmark.sh`.
- `fabric/service/app.py` : service FastAPI (port 8100) appelant le client CLI.
- `fabric/compare_with_sim.py` : compare les mesures réelles aux latences du
  ledger simulé (`results/fabric/comparison.csv`), avec étiquetage clair.
- Adaptateur Python : `src/adapters/fabric_http.py` (`FabricAdapter`) et
  `src/adapters/simulated.py` (`SimulatedAdapter`).

**Prérequis** : Docker, binaires Fabric, `fabric-samples`, Node 18+.
Voir `fabric/README.md` et `docs/fabric_prototype.md`. Ce prototype n'est pas
un benchmark à grande échelle et n'a pas été exécuté dans l'environnement de
développement sans Docker.

---

## 9. Utilisation

### Installation locale (sans Docker)

```bash
python3 -m pip install --user -r requirements.txt   # ou dans un venv
python3 -m pytest -q
```

### CLI batch

```bash
# Scénario (remplacer --quick par le run complet 30 seeds)
python3 -m src.run --config configs/s1_batch_interval.yaml --quick --jobs 4
python3 -m src.run --config configs/s2_revocation.yaml --quick --jobs 4
python3 -m src.run --config configs/s3_combined.yaml --quick --jobs 4

# Variantes
python3 -m src.run --config configs/s1_queue_loads.yaml --jobs 8
python3 -m src.run --config configs/s1_audit_strategies.yaml --jobs 8
python3 -m src.run --config configs/s1_tamper_scenarios.yaml --jobs 8
python3 -m src.run --config configs/s2_attack_profiles.yaml --jobs 8
python3 -m src.run --config configs/s2_reputation.yaml --jobs 8

# Sensibilité (profils de ledger) + analyse
python3 analysis/sensitivity.py --seeds 10 --jobs 8
python3 analysis/analyze.py
```

Options CLI : `--config`, `--output`, `--quick`, `--seeds N`, `--jobs N`,
`--duration S`.

`--quick` réduit grilles/seeds/durées pour une démonstration rapide : les
résultats produits sont **illustratifs**, pas des preuves finales. Les configs
par défaut prévoient **30 seeds** ; `--jobs` parallélise sans changer les
métriques déterministes (les colonnes CPU réelles varient).

### Docker / Make

```bash
make build
make test                 # pytest dans le conteneur
make s1 s2 s3 analyze     # grilles complètes
make s1-quick s2-quick s3-quick demo
make queue audit tamper profiles reputation sensitivity
make api                  # service FastAPI dans Docker (port 8000)
make test-local s1-local s2-local s3-local queue-local audit-local \
     tamper-local profiles-local reputation-local sensitivity-local analyze-local
```

### Tests

La suite (`pytest -q`) couvre : Merkle, signatures, rejeu, déterminisme,
collecte, file d'attente gateway et saturation 50/100/200/500, conditions du
ledger (profils, pannes, indisponibilité, congestion temporelle), falsification
et stratégies d'audit, S2 (équité, profils multi/intermittent/graduel,
réputation EWMA/fenêtre/adaptatif, récupération), S3 (politiques et
intégrité), API backend (configs, runs, live S1/S2/S3, SSE, dashboard).

---

## 10. Sorties et analyse

| Fichier | Contenu |
|---|---|
| `results/s1/runs.csv` | Une ligne par run S1 : B, T, seed, audit, tamper, file, ledger, détection, charge d'audit |
| `results/s1_queue/runs.csv` | Charges 50–500 rec/s : débit offert/accepté, drops, attente, file |
| `results/s1_audit/runs.csv`, `results/s1_tamper/runs.csv` | Comparaisons stratégies d'audit / scénarios de falsification |
| `results/s2/runs.csv` | Stratégies, profils manuels, α/τ, W, FP/FN, multi-devices |
| `results/s2_profiles/runs.csv`, `results/s2_reputation/runs.csv` | Profils d'attaque et balayage réputation |
| `results/s3/runs.csv` | Politiques S3 : pending classés, latences ledger, intégrité |
| `results/sensitivity/runs.csv` | Sensibilité aux profils de ledger |
| `results/s*_summary.csv`, `results/stats_summary.csv`, `results/sensitivity_summary.csv` | Tableaux agrégés (moyenne, std, médiane, IQR, p95, IC bootstrap, Wilcoxon apparié, Cliff's delta, Holm) |
| `results/figures/*.png` | Figures (S1, queue, audit, tamper, S2/ROC/profils/réputation, S3, sensibilité) |
| `results/api/runs/<id>/` | Config, seeds, version, log, CSV, JSON, traces d'un run API |
| `results/fabric/` | Mesures réelles Fabric (CSV + résumé + comparaison) |

`analysis/analyze.py` lit tous les dossiers présents et produit les tableaux,
figures et `stats_summary.csv` (test de Wilcoxon apparié par seed, IC bootstrap
95 % de la différence médiane, taille d'effet Cliff's delta, correction de
Holm). Voir `docs/methodology.md` pour les définitions exactes.

---

## 11. Limites et menaces à la validité

| Type | Risque | Mitigation |
|---|---|---|
| Interne | Warm-up, ordre d'exécution | Warm-up écarté, seeds multiples, flux RNG indépendants |
| Construct | Détection scorée avec les logs du système | Labels indépendants de l'injecteur |
| Externe | Ledger simulé, pas un vrai Fabric | Profils + sensibilité ; prototype Fabric séparé pour mesures réelles |
| Conclusion | Petits échantillons, tests multiples | 30 seeds par défaut, IC bootstrap, Cliff's delta, Holm ; quick-runs étiquetés illustratifs |
| Modèle | File gateway mono-serveur FIFO, abstraction CPU/réseau | Paramètres configurables + expérience de saturation dédiée |

**Limite assumée** : dans S1–S3 la latence et les pannes du ledger sont des
paramètres du modèle, pas des mesures. Les conclusions sur le compromis B/T
sont conditionnelles à ce modèle ; la sensibilité varie les profils et le
prototype Fabric fournit des mesures réelles pour comparaison.

---

## 12. Références

- Papier source : *TrustChain-IoT: A Hyperledger Fabric-Based Gateway Framework
  for Verifiable Data Integrity and Auditable Access Control in the Internet of
  Things*
- Pajooh et al., *Experimental performance analysis of a scalable distributed
  Hyperledger Fabric for a large-scale IoT testbed*, Sensors, 2022
- Bernstein et al., *High-speed high-security signatures* (Ed25519), 2012
- Merkle, *A digital signature based on a conventional encryption function*, 1988
- Hyperledger Fabric documentation (Gateway, chaincode, test-network)
