# RECON AI — System Experiment & Root-Cause Validation Report
- **Generated:** 2026-12-19T09:23:50.248153+00:00

## Experiment 1: CPU Bottleneck vs Network Congestion Separation
- **Input:** CPU=98.0%, Network Bandwidth=35.0%, Latency=19.0 ms
- **Diagnosed Bottleneck:** `CPU bottleneck` (confidence=0.88)
- **Network Rerouting Recommended?** `False`
- **Explanation:** Network rerouting alone will NOT resolve this issue: CPU utilization is 98.0% while network utilization is only 35.0%. Compute optimization, worker balancing, or request throttling is required.

## Experiment 2: True Network Bandwidth Congestion
- **Input:** Bandwidth=92.0%, Loss=3.8%, Latency=158.0 ms, CPU=45.0%
- **Diagnosed Bottleneck:** `Network bandwidth congestion` (confidence=0.84)
- **Network Rerouting Recommended?** `True`
- **Explanation:** Alternative network paths exist and link saturation/queueing is the primary cause; multi-objective path optimization and load distribution are appropriate.