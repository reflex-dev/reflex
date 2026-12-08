

# findings_a2: report the backend worker's GC state (thresholds, freeze count) and RSS
class GcInfo(rx.State):
    info: str = ""

    @rx.event
    def load(self):
        import gc
        import json
        import os
        import resource

        rss = 0
        with open(f"/proc/{os.getpid()}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) // 1024
        self.info = json.dumps(
            {
                "pid": os.getpid(),
                "threshold": gc.get_threshold(),
                "freeze_count": gc.get_freeze_count(),
                "enabled": gc.isenabled(),
                "rss_MB": rss,
                "maxrss_MB": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
            }
        )


def gcinfo() -> rx.Component:
    return rx.text(GcInfo.info, id="gcinfo")


app.add_page(gcinfo, route="/gcinfo", on_load=GcInfo.load)
