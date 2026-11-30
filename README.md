# QoE-Aware DASH Streaming over 5G: Mininet & Kubernetes

Reproduction and cloud-native extension of the adaptive-bitrate experiment from
**Sultan & El Sayed, _"QoE-Aware Analysis and Management of Multimedia Services in 5G and Beyond Heterogeneous Networks"_, IEEE Access, 2023** ([DOI 10.1109/ACCESS.2023.3298556](https://doi.org/10.1109/ACCESS.2023.3298556)).

The project compares two **Adaptive Bitrate Streaming (ABS)** algorithms for **DASH** video over a link that follows **real 5G bandwidth traces**, and measures the QoE metrics users actually feel: stalls, bitrate, and delivery latency.

| | |
|---|---|
| **Algorithms** | BBA (buffer-based) vs Logistic (throughput-history-based) |
| **Network** | Mininet bottleneck link shaped every 4 s from a 5G driving trace (0.5–6 Mbps) |
| **Server** | Caddy HTTP server hosting Big Buck Bunny DASH segments (9 quality levels) |
| **Client** | Custom, fully instrumented Python DASH client |
| **Cloud extension** | Same experiment declared as Kubernetes manifests (k0s) |

---

## Why this project

Networks keep getting faster, but users still see freezes and blurry video.
Engineers measure **QoS** (throughput, loss, RTT), while users experience **QoE**
(stalls, startup delay, quality switches). The adaptive bitrate algorithm in the
player sits exactly between the two.

## Architecture

```
 5G trace (Irish operator, driving)        Mininet
 ┌──────────────────────┐      ┌───────────────────────────────────────────────┐
 │ tools/extract_trace  │─────▶│  server 10.0.0.1 ──100 Mbps── s1               │
 │ 60 values, Mbps      │      │                               ║ tc tbf,       │
 └──────────────────────┘      │                               ║ updated / 4 s │
                               │  client 10.0.0.2 ── 6 Mbps ── s2              │
                               └───────────┬───────────────────────────────────┘
        Caddy (:8080)  ◀── HTTP GET ───────┘
        MPD + segments         client/dash_client.py  (BBA | Logistic)
                                         │
                                         ▼
                               results/*.csv ──▶ tools/plot_results.py
```

## The two algorithms

**BBA – Buffer-Based Adaptation**
- Buffer ≤ 8 s (reservoir) → lowest quality
- Buffer ≥ 30 s (cushion) → highest quality
- In between → linear mapping across the 9 quality levels

**Logistic – throughput history**
- Harmonic mean of the last 3 segment download rates
- Safe bandwidth = 0.85 × estimate (15% margin)
- Pick the highest quality whose bitrate fits under the safe bandwidth

## Results

### Mininet (5G trace, BBA vs Logistic)

![BBA vs Logistic in Mininet](docs/images/mininet_bba_vs_logistic.png)

| Aspect | BBA | Logistic |
|---|---|---|
| Decision input | Buffer level | Recent throughput |
| Bitrate | Climbs aggressively, reaches the top level (~9.9 Mbps) late in the stream | More conservative, tops out around 3 Mbps |
| Delivery latency | Larger spikes when it overshoots the available bandwidth | Generally flatter, still spikes on sharp trace drops |
| Stalls | Initial startup stall plus one extra stall after an overshoot (~seg 37) | Initial startup stall only |

**Takeaway:** the classic ABR trade-off. Higher quality comes with higher stall and delay risk. BBA maximises quality when the buffer allows it; Logistic avoids risk with conservative bandwidth estimation.

### Kubernetes (BBA, single-node k0s)

![BBA on Kubernetes](docs/images/kubernetes_bba.png)

| Metric | BBA |
|---|---|
| Total stall | 0 ms |
| Average selected bitrate | 8,988 kbps |
| Max quality | Q9 (1920×1080, 9.9 Mbps), reached at segment 9 |

> In the Kubernetes run **no bandwidth shaping was applied**: client and server
> pods share one node, so the link runs at near-loopback speed. These results
> validate the deployment and the BBA logic, not the 5G behaviour. Applying the
> 5G trace inside the cluster (e.g. a `tc` sidecar) is listed under future work.

## Why a custom client instead of GoDASH

The paper uses GoDASH. During reproduction it had Go dependency conflicts on
Ubuntu 24.04, could not parse the available MPD/segment format, and exposed
metrics as a black box. A ~200-line Python client keeps the **same 9 quality
levels, 60 × 4 s segments, bandwidth range and algorithm logic**, while making
the buffer model and every per-segment metric inspectable.

## Why Kubernetes

| Mininet pain point | Kubernetes answer |
|---|---|
| `mn -c` wipes all state | Declarative YAML, `kubectl apply` recreates it identically |
| Hardcoded IPs and paths | ConfigMaps + Service DNS (`caddy-service`) |
| One algorithm at a time | One Job per algorithm, can run in parallel |
| Client may start before server is up | initContainer waits for Caddy to serve the MPD |
| Server crash fails silently | Deployment restarts the pod; readiness probe |

> *Reproducibility should be a property of the system, not a skill of the operator.*

---

## Repository layout

```
client/dash_client.py        DASH client: BBA + Logistic, CSV logging
mininet/topology.py          Mininet topology + dynamic 5G bandwidth controller
mininet/Caddyfile            Caddy config for the Mininet run
tools/extract_trace.py       Build a bandwidth trace from the 5G dataset
tools/plot_results.py        Plot metrics and print a summary table
kubernetes/                  Namespace, ConfigMap, Deployment, Service, Job, run.sh
data/README.md               Where to get the video dataset and 5G traces
docs/images/                 Result figures
```

## Running it

### Prerequisites
- Ubuntu (tested on 24.04), Python 3.10+
- [Mininet](http://mininet.org/) and Open vSwitch
- [Caddy](https://caddyserver.com/)
- For the Kubernetes part: [k0s](https://k0sproject.io/) (or any cluster + `kubectl`)
- Dataset and trace: see [`data/README.md`](data/README.md)

```bash
pip install -r requirements.txt
```

### 1. Prepare the bandwidth trace
```bash
python3 tools/extract_trace.py \
  ~/5Gdataset/5G-production-dataset/Download/Driving/B_2019.12.16_11.49.59.csv \
  data/5g_trace.txt --count 60
```

### 2. Run in Mininet
```bash
export DASH_VIDEO_DIR=$PWD/data/video       # folder containing bbb_30fps/
sudo -E python3 mininet/topology.py --trace data/5g_trace.txt --caddyfile mininet/Caddyfile
```
Inside the Mininet CLI:
```
mininet> bw
mininet> client python3 client/dash_client.py bba results/bba.csv
mininet> bw
mininet> client python3 client/dash_client.py logistic results/logistic.csv
mininet> exit
```

### 3. Plot
```bash
python3 tools/plot_results.py results/bba.csv results/logistic.csv -o results/results.png
```

### 4. Run on Kubernetes
Edit the `hostPath` in `kubernetes/deployment-caddy.yaml` to point to your video folder, then:
```bash
./kubernetes/run.sh                    # BBA and Logistic jobs in parallel
KUBECTL=kubectl ./kubernetes/run.sh    # if you are not using k0s
python3 tools/plot_results.py results/k8s/bba.csv results/k8s/logistic.csv -o results/k8s/results.png
```

## Logged metrics (CSV)

| Column | Meaning |
|---|---|
| `segment` | Segment index (1–60) |
| `algorithm` | `bba` or `logistic` |
| `quality` | Selected quality level (1–9) |
| `bandwidth_bps` | Nominal bitrate of the selected representation |
| `rtt_ms` | Segment download time (request → last byte). A delivery-latency proxy, **not** a network RTT; named as in the paper's figures |
| `delivery_kbps` | Segment size × 8 / download time |
| `stall_ms` | Time the playback froze because the buffer was empty |
| `buffer_s` | Simulated playback buffer after the segment |

## Limitations

- **Simplified player model:** the client downloads segments back-to-back and does not pause when the buffer is full, and the buffer is simulated rather than driven by real decoding.
- **Single client:** the paper uses two competing GoDASH clients; here one client has the whole link.
- **Different trace slice:** same 5G dataset, but a different 60-value window than the paper.
- **No ITU-T P.1203 MOS:** QoE is analysed from raw metrics (stall, bitrate, latency, delivery rate).
- **Kubernetes run is unshaped:** no 5G bandwidth limits inside the cluster (see above).
- The Logistic Kubernetes Job uses the same template as BBA, but only the BBA job was run in the original experiment.

## Future work

- Apply the 5G trace inside Kubernetes with a `tc` sidecar or a CNI bandwidth plugin
- Add more ABR algorithms (BOLA, MPC, RobustMPC)
- Compute ITU-T P.1203 MOS scores
- Multiple competing clients and mobility (handover) traces

## References

- M. T. Sultan, H. El Sayed, "QoE-Aware Analysis and Management of Multimedia Services in 5G and Beyond Heterogeneous Networks," *IEEE Access*, vol. 11, 2023. DOI: 10.1109/ACCESS.2023.3298556
- D. Raca, D. Leahy, C. J. Sreenan, J. J. Quinlan, "Beyond Throughput, The Next Generation: A 5G Dataset with Channel and Context Metrics," *ACM MMSys*, 2020.
- T.-Y. Huang et al., "A Buffer-Based Approach to Rate Adaptation," *ACM SIGCOMM*, 2014.

## Author

**Hamed Bashirirad**, MSc project for Multimedia Networking, supervised by Prof. Alessandro Guidotti (2026).

## License

Code released under the [MIT License](LICENSE). The video dataset and 5G traces are third-party and are **not** included; see [`data/README.md`](data/README.md).
