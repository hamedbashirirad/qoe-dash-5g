#!/usr/bin/env python3
"""
Mininet topology for the DASH QoE experiment.

    server (10.0.0.1) --100 Mbps-- s1 ==bottleneck (5G trace)== s2 --6 Mbps-- client (10.0.0.2)

The s1-s2 link bandwidth is updated every 4 seconds (one DASH segment)
from a 5G downlink trace using `tc ... tbf`. Caddy is started on the
server host to serve the DASH dataset.

Run as root:
    sudo python3 mininet/topology.py --trace data/5g_trace.txt --caddyfile mininet/Caddyfile
"""

import argparse
import os
import threading
import time

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import OVSController

SEGMENT_DURATION = 4    # seconds per DASH segment = bandwidth update interval
MAX_BW_MBPS      = 6.0  # paper's maximum bandwidth
MIN_BW_MBPS      = 0.1


def load_trace(path):
    """Each line is a bandwidth value in Mbps, clipped to [0.1, 6] Mbps."""
    with open(path) as f:
        return [max(MIN_BW_MBPS, min(float(l.strip()), MAX_BW_MBPS))
                for l in f if l.strip()]


def bottleneck_intf(net):
    """Return the s1-side interface of the s1-s2 link."""
    link = net.get('s1').connectionsTo(net.get('s2'))[0]
    return link[0]


# ── Dynamic bandwidth controller ──────────────────────────────────────────────
def update_bandwidth(net, trace, stop_event):
    """
    Changes the s1-s2 link bandwidth every 4 seconds using real 5G
    operator trace values, simulating what a mobile user experiences.
    """
    intf = bottleneck_intf(net)

    print("\n*** Dynamic bandwidth controller started")
    print(f"*** Using {len(trace)} bandwidth values from 5G trace\n")

    for i, bw in enumerate(trace):
        if stop_event.is_set():
            break
        # use tc (traffic control) to change bandwidth on the link
        os.system(f"tc qdisc change dev {intf.name} root "
                  f"tbf rate {bw:.3f}mbit burst 15k latency 400ms")
        print(f"  BW [{i + 1:2d}/{len(trace)}]: {bw:.2f} Mbps")
        time.sleep(SEGMENT_DURATION)

    print("\n*** Bandwidth trace finished")


# ── Main topology function ────────────────────────────────────────────────────
def run(trace_file, caddyfile):
    trace = load_trace(trace_file)

    net = Mininet(controller=OVSController, link=TCLink)
    net.addController('c0')

    server = net.addHost('server', ip='10.0.0.1')
    client = net.addHost('client', ip='10.0.0.2')
    s1 = net.addSwitch('s1')
    s2 = net.addSwitch('s2')

    # server -> s1: high bandwidth (no bottleneck here)
    net.addLink(server, s1, bw=100)
    # s1 -> s2: bottleneck with 30 ms delay (5G trace applied here)
    net.addLink(s1, s2, bw=6, delay='30ms', loss=0)
    # s2 -> client: 6 Mbps with 10 ms delay
    net.addLink(s2, client, bw=6, delay='10ms', loss=0)

    net.start()

    # initialise a tbf qdisc on the bottleneck so it can be changed later
    intf = bottleneck_intf(net)
    os.system(f"tc qdisc add dev {intf.name} root "
              f"tbf rate 6mbit burst 15k latency 400ms 2>/dev/null || "
              f"tc qdisc change dev {intf.name} root "
              f"tbf rate 6mbit burst 15k latency 400ms")

    # start Caddy inside the Mininet server host
    print("\n*** Starting Caddy DASH server on 10.0.0.1...")
    server.cmd(f'caddy start --config {os.path.abspath(caddyfile)} &')
    time.sleep(3)

    status = server.cmd('curl -s -o /dev/null -w "%{http_code}" '
                        'http://10.0.0.1:8080/bbb_30fps/godash_bbb.mpd')
    print(f"*** Caddy HTTP status: {status.strip()}")

    print(f"\n*** 5G trace loaded: {len(trace)} values")
    print(f"*** Bandwidth range: {min(trace):.2f} - {max(trace):.2f} Mbps")
    print("""
+------------------------------------------------------------+
|  INSTRUCTIONS                                              |
|  1. Type 'bw' to start the dynamic bandwidth controller    |
|  2. Then run:                                              |
|     client python3 client/dash_client.py bba results/bba.csv
|  3. After BBA finishes, restart 'bw' and run Logistic:     |
|     client python3 client/dash_client.py logistic results/logistic.csv
|  4. Type 'exit' when done                                  |
+------------------------------------------------------------+
""")

    stop_event = threading.Event()

    def bw_cmd(self, args):
        """Start dynamic bandwidth controller in background."""
        t = threading.Thread(target=update_bandwidth,
                             args=(net, trace, stop_event), daemon=True)
        t.start()

    # add a custom 'bw' command to the Mininet CLI
    CLI.do_bw = bw_cmd
    CLI(net)

    stop_event.set()
    server.cmd('caddy stop')
    net.stop()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description="Mininet topology for DASH QoE experiment")
    p.add_argument("--trace", default="data/5g_trace.txt",
                   help="bandwidth trace, one Mbps value per line")
    p.add_argument("--caddyfile", default="mininet/Caddyfile")
    args = p.parse_args()

    setLogLevel('info')
    run(args.trace, args.caddyfile)
