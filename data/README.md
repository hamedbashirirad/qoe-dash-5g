# Data

Neither the video dataset nor the 5G traces are included in this repository
(size and third-party licensing). Download them as follows.

## 1. DASH video dataset (Big Buck Bunny, 30 fps)

The client expects this layout, served by Caddy:

```
data/video/
└── bbb_30fps/
    ├── godash_bbb.mpd
    ├── bbb_30fps_320x180_200k/bbb_30fps_320x180_200k_1.m4v ...
    ├── ...
    └── bbb_30fps_1920x1080_8000k/...
```

Nine representations from 200k to 8000k are used (see `REPRESENTATIONS` in
`client/dash_client.py`). The segments come from the DASH dataset distributed
with the GoDASH / ITEC DASH datasets (4-second segments). Point
`DASH_VIDEO_DIR` (Mininet) or the `hostPath` (Kubernetes) to `data/video`.

## 2. 5G bandwidth traces

5G production dataset by Raca et al. (MMSys 2020), collected on an Irish
mobile operator:

- https://github.com/uccmisl/5Gdataset

The experiment uses `5G-production-dataset/Download/Driving/B_2019.12.16_11.49.59.csv`
(column `DL_bitrate`, kbps). Convert it with:

```bash
python3 tools/extract_trace.py <path/to/B_2019.12.16_11.49.59.csv> data/5g_trace.txt --count 60
```

`data/5g_trace.txt` is a plain list of 60 bandwidth values in Mbps (one per
4-second segment). The Mininet controller clips them to 0.1–6 Mbps.
