# RECON AI — Machine Learning Evaluation Report
- **Generated:** 2026-12-19T09:23:50.248153+00:00
- **Dataset:** `datasets/reproducible_telemetry.csv` (1,800 sequential samples, seed=42, **explicitly tagged simulation_synthetic**)
- **Split Policy:** Strict chronological 80% train / 20% test (zero random shuffling, zero future feature leakage)

## Model 1: Congestion Prediction (Random Forest vs Alternative Gradient Boosting)
| Horizon | Selected | Accuracy | Precision | Recall | F1-Score | FPR | Inference Latency (ms/sample) |
|---|---|---|---|---|---|---|---|
| 1 min | RandomForest | 0.9750 | 0.9245 | 0.9899 | 0.9561 | 0.0307 | 0.1601 |
| 5 min | RandomForest | 0.9248 | 0.8034 | 0.9592 | 0.8744 | 0.0881 | 0.3237 |
| 10 min | RandomForest | 0.8464 | 0.6780 | 0.8247 | 0.7442 | 0.1456 | 0.1956 |

## Model 2: Anomaly Detection (Isolation Forest)
- **Version:** `iso_20261219_092400`
- **Baseline Train Samples:** 1469
- **Observed Anomaly Rate on Mixed Dataset:** 0.2333

## Model 3: Bottleneck Classification (7-Class with Insufficient-Evidence Gate)
- **Version:** `bn_20261219_092401`
- **Accuracy:** 0.9944
- **Macro Precision / Recall / F1:** 0.8271 / 0.8274 / 0.8272
- **Classes Observed:** Application processing bottleneck, CPU bottleneck, Connection or queue bottleneck, Database bottleneck, Network bandwidth congestion, RAM bottleneck, Unknown or insufficient evidence