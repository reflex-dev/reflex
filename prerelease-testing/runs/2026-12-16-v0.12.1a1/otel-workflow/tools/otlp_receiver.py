"""Tiny OTLP/HTTP receiver: records every export request as one JSON line.

usage: <venv-with-opentelemetry-proto>/bin/python -I otlp_receiver.py <port> <outdir>

Writes <outdir>/{traces,metrics,logs}.jsonl; each line is
{"t": <unix time received>, "src": <user-agent>, "body": <request as dict>}.
Accepts application/x-protobuf and application/json, answers CORS preflights
(the browser bundle posts JSON from the app origin).
"""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from google.protobuf.json_format import MessageToDict, Parse
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import (
    ExportLogsServiceRequest,
)
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)

PORT = int(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
KINDS = {
    "/v1/traces": ("traces", ExportTraceServiceRequest),
    "/v1/metrics": ("metrics", ExportMetricsServiceRequest),
    "/v1/logs": ("logs", ExportLogsServiceRequest),
}


class H(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", self.headers.get("Origin") or "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self):
        kind = KINDS.get(self.path.split("?")[0])
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if kind is None:
            self.send_response(404)
            self.end_headers()
            return
        name, cls = kind
        msg = cls()
        ctype = self.headers.get("Content-Type", "")
        try:
            if "json" in ctype:
                Parse(raw.decode(), msg, ignore_unknown_fields=True)
            else:
                msg.ParseFromString(raw)
            body = MessageToDict(msg)
        except Exception as e:  # record what could not be parsed
            body = {"parse_error": repr(e), "ctype": ctype, "len": len(raw)}
        with (OUT / f"{name}.jsonl").open("a") as f:
            f.write(
                json.dumps(
                    {"t": time.time(), "src": self.headers.get("User-Agent", ""), "body": body}
                )
                + "\n"
            )
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", ctype or "application/x-protobuf")
        self.end_headers()
        self.wfile.write(b"{}" if "json" in ctype else b"")

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
